"""The background worker that advances one search at a time, stage by stage."""

import logging
import threading

import psycopg

from backend.core.clock import Clock
from backend.pipeline import Stage, StageContext
from backend.searches import Search, SearchRepository

logger = logging.getLogger(__name__)

_UNEXPECTED_FAILURE_NOTE = (
    "Something went wrong while running this search. Nothing that was already "
    "collected was lost."
)


class Worker:
    """Runs searches from a single first-in, first-out queue.

    `process_one_step` advances the next search by exactly one stage, which
    lets tests drive the worker synchronously. `run_forever` repeats it on a
    background thread.
    """

    def __init__(
        self,
        searches: SearchRepository,
        stages: list[Stage],
        clock: Clock,
        idle_poll_seconds: float,
    ) -> None:
        self._searches = searches
        self._stages = stages
        self._clock = clock
        self._idle_poll_seconds = idle_poll_seconds

    def process_one_step(self) -> bool:
        """Run the next stage of the next search; return False if idle."""
        search = self._searches.next_to_process()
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

    def _run_next_stage(self, search: Search) -> None:
        stage = self._stages[search.stages_completed]
        context = StageContext(
            search=search, counts=dict(search.counts), clock=self._clock
        )
        try:
            result = stage.run(context)
        except psycopg.OperationalError:
            raise
        except Exception:
            # Translate any stage bug or unexpected error into a failed search
            # with a plain note; the details stay in the log only.
            logger.exception("search=%s stage=%s failed", search.id, stage.key)
            self._searches.mark_failed(
                search.id, _UNEXPECTED_FAILURE_NOTE, self._clock.now()
            )
            return

        counts = {**search.counts, **result.counts}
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
            self._searches.record_stage(search.id, stages_completed, counts)
            return

        outcome = result.outcome or "results"
        self._searches.mark_completed(
            search.id,
            stages_completed=stages_completed,
            counts=counts,
            outcome=outcome,
            finished_at=self._clock.now(),
            result_snapshot=result.result_snapshot,
            run_summary=None,
        )
        logger.info("search=%s completed outcome=%s", search.id, outcome)
