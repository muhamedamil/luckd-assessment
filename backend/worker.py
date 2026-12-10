"""The background worker that advances one search at a time, stage by stage."""

import logging
import threading
from collections.abc import Mapping
from datetime import datetime, timedelta
from typing import Any

import psycopg

from backend.core.budget import BudgetExceededError
from backend.core.clock import Clock
from backend.core.errors import UserFacingError
from backend.core.guarded_calls import GuardedService
from backend.evaluation.run import EvaluationRunner
from backend.evaluations import Evaluation, EvaluationRepository
from backend.pipeline import SearchCancelledError, Stage, StageContext
from backend.searches import Search, SearchRepository

logger = logging.getLogger(__name__)

_UNEXPECTED_FAILURE_NOTE = (
    "Something went wrong while running this search. Nothing that was already "
    "collected was lost."
)
_EVALUATION_FAILURE_NOTE = (
    "Something went wrong while running the evaluation. Use Run evaluation to "
    "try again."
)


class Worker:
    """Runs searches, and evaluations, from a single first-in, first-out queue.

    `process_one_step` advances the next search by exactly one stage, which
    lets tests drive the worker synchronously. `run_forever` repeats it on a
    background thread. A paused search holds the queue until its resume
    time; paused searches are checked on the first step after startup and
    then every `paused_check_seconds`.

    Cancellation is seen between stages (a cancelled search is never picked
    again) and inside stages that call `StageContext.stop_if_cancelled`.
    Every status change from here only applies to a running search, so a
    stage that finishes after its search was cancelled cannot undo that.

    An evaluation takes its turn in the same queue (one step, the whole
    report) and pauses at the AI cap like a search, holding the queue.
    """

    def __init__(
        self,
        searches: SearchRepository,
        stages: list[Stage],
        clock: Clock,
        services: Mapping[str, GuardedService],
        idle_poll_seconds: float,
        paused_check_seconds: float,
        evaluations: EvaluationRepository,
        evaluation_runner: EvaluationRunner,
    ) -> None:
        self._searches = searches
        self._evaluations = evaluations
        self._evaluation_runner = evaluation_runner
        self._stages = stages
        self._clock = clock
        self._services = services
        self._idle_poll_seconds = idle_poll_seconds
        self._paused_check_interval = timedelta(seconds=paused_check_seconds)
        self._next_paused_check: datetime | None = None

    def process_one_step(self) -> bool:
        """Run the next stage of the next search; return False if idle."""
        self._resume_due_paused_searches()
        if self._searches.has_paused() or self._evaluations.has_paused():
            return False
        search = self._searches.next_to_process()
        evaluation = self._next_evaluation(search)
        if evaluation is not None:
            self._run_evaluation(evaluation)
            return True
        if search is None:
            return False
        if search.status == "queued":
            self._searches.mark_running(search.id, self._clock.now())
            logger.info("search=%s started", search.id)
        self._run_next_stage(search)
        return True

    def run_until_idle(self, max_steps: int = 1000) -> int:
        """Process steps until nothing is left to do; return the step count."""
        steps = 0
        while steps < max_steps and self.process_one_step():
            steps += 1
        return steps

    def run_forever(self, stop_event: threading.Event) -> None:
        """Process searches until `stop_event` is set."""
        logger.info("Worker started")
        while not stop_event.is_set():
            try:
                worked = self.process_one_step()
            except psycopg.OperationalError:
                # The database is briefly unreachable (for example the pooler
                # restarted); back off and try again rather than dying.
                logger.warning("Database unavailable; worker will retry", exc_info=True)
                worked = False
            if not worked:
                stop_event.wait(self._idle_poll_seconds)
        logger.info("Worker stopped")

    def _resume_due_paused_searches(self) -> None:
        now = self._clock.now()
        if self._next_paused_check is not None and now < self._next_paused_check:
            return
        self._next_paused_check = now + self._paused_check_interval
        for search_id in self._searches.resume_due(now):
            logger.info("search=%s resumed after pause", search_id)
        for evaluation_id in self._evaluations.resume_due(now):
            logger.info("evaluation=%s resumed after pause", evaluation_id)

    def _next_evaluation(self, search: Search | None) -> Evaluation | None:
        """Return the evaluation whose turn it is, if any.

        A running item finishes first; otherwise the one queued earlier.
        """
        evaluation = self._evaluations.next_to_process()
        if evaluation is None:
            return None
        if evaluation.status == "running":
            return evaluation
        if search is None:
            return evaluation
        if search.status == "running" or search.queue_seq < evaluation.queue_seq:
            return None
        return evaluation

    def _run_evaluation(self, evaluation: Evaluation) -> None:
        """Compute and store the report, or pause or fail with a plain note."""
        evaluations = self._evaluations
        if evaluation.status == "queued":
            evaluations.mark_running(evaluation.id, self._clock.now())
            logger.info("evaluation=%s started", evaluation.id)
        try:
            report = self._evaluation_runner.run(
                evaluation.id, self._services["gemini"]
            )
        except psycopg.OperationalError:
            raise
        except BudgetExceededError as exceeded:
            if exceeded.resume_at is None:
                evaluations.mark_failed(evaluation.id, exceeded.note, self._clock.now())
            else:
                evaluations.mark_paused(
                    evaluation.id, exceeded.note, exceeded.resume_at
                )
            logger.info(
                "evaluation=%s stopped at the %s cap", evaluation.id, exceeded.service
            )
            return
        except UserFacingError as failure:
            logger.warning(
                "evaluation=%s failed: %s (%s)",
                evaluation.id,
                type(failure).__name__,
                failure.detail,
            )
            evaluations.mark_failed(evaluation.id, failure.note, self._clock.now())
            return
        except Exception:
            # Any bug becomes a failed evaluation with a plain note; the
            # details stay in the log only.
            logger.exception("evaluation=%s failed", evaluation.id)
            evaluations.mark_failed(
                evaluation.id, _EVALUATION_FAILURE_NOTE, self._clock.now()
            )
            return
        evaluations.mark_completed(evaluation.id, report, self._clock.now())
        logger.info("evaluation=%s completed", evaluation.id)

    def _run_next_stage(self, search: Search) -> None:
        stage = self._stages[search.stages_completed]
        live_counts = dict(search.counts)

        def record_progress(progress: dict[str, Any]) -> None:
            live_counts.update(progress)
            self._searches.record_counts(search.id, live_counts)

        context = StageContext(
            search=search,
            counts=dict(search.counts),
            clock=self._clock,
            services=self._services,
            record_progress=record_progress,
            is_cancelled=lambda: self._searches.is_cancelled(search.id),
        )
        try:
            result = stage.run(context)
        except psycopg.OperationalError:
            raise
        except SearchCancelledError:
            logger.info("search=%s stage=%s stopped: cancelled", search.id, stage.key)
            return
        except BudgetExceededError as exceeded:
            self._stop_at_cap(search, stage, exceeded)
            return
        except UserFacingError as failure:
            logger.warning(
                "search=%s stage=%s failed: %s (%s)",
                search.id,
                stage.key,
                type(failure).__name__,
                failure.detail,
            )
            if not self._searches.mark_failed(
                search.id, failure.note, self._clock.now()
            ):
                _log_cancelled_meanwhile(search, stage)
            return
        except Exception:
            # Translate any stage bug or unexpected error into a failed search
            # with a plain note; the details stay in the log only.
            logger.exception("search=%s stage=%s failed", search.id, stage.key)
            if not self._searches.mark_failed(
                search.id, _UNEXPECTED_FAILURE_NOTE, self._clock.now()
            ):
                _log_cancelled_meanwhile(search, stage)
            return

        counts = {**live_counts, **result.counts}
        stages_completed = search.stages_completed + 1
        logger.info(
            "search=%s stage=%s done (%d/%d)",
            search.id,
            stage.key,
            stages_completed,
            len(self._stages),
        )

        is_last_stage = stages_completed == len(self._stages)
        if result.outcome is None and not is_last_stage:
            self._searches.record_stage(
                search.id, stages_completed, counts, result.variations
            )
            return

        outcome = result.outcome or "results"
        completed = self._searches.mark_completed(
            search.id,
            stages_completed=stages_completed,
            counts=counts,
            outcome=outcome,
            finished_at=self._clock.now(),
            result_snapshot=result.result_snapshot,
            run_summary=result.run_summary,
            note=result.note,
            variations=result.variations,
        )
        if not completed:
            _log_cancelled_meanwhile(search, stage)
            return
        logger.info("search=%s completed outcome=%s", search.id, outcome)

    def _stop_at_cap(
        self, search: Search, stage: Stage, exceeded: BudgetExceededError
    ) -> None:
        """Pause until the cap resets, or fail if it never resets in this run.

        Stages that can carry on without a service (Instagram's spend caps)
        catch the error themselves; one that reaches here has no way forward.
        """
        if exceeded.resume_at is None:
            logger.warning(
                "search=%s stage=%s service=%s spend cap reached; failing",
                search.id,
                stage.key,
                exceeded.service,
            )
            if not self._searches.mark_failed(
                search.id, exceeded.note, self._clock.now()
            ):
                _log_cancelled_meanwhile(search, stage)
            return
        if not self._searches.mark_paused(search.id, exceeded.note, exceeded.resume_at):
            _log_cancelled_meanwhile(search, stage)
            return
        logger.info(
            "search=%s stage=%s service=%s paused until %s",
            search.id,
            stage.key,
            exceeded.service,
            exceeded.resume_at.isoformat(),
        )


def _log_cancelled_meanwhile(search: Search, stage: Stage) -> None:
    logger.info(
        "search=%s stage=%s finished after the search was cancelled; kept cancelled",
        search.id,
        stage.key,
    )
