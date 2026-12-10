"""Queue position, Cancel, Retry, restart resume and identical-search reuse."""

from collections.abc import Callable
from typing import Any

from backend.pipeline import Stage, StageContext, StageResult
from tests.conftest import Harness, StartApp

ITEMS = ["thread-1", "thread-2", "thread-3", "thread-4"]


class FlakyReddit:
    """Fake Reddit that fails once on one item, then answers normally."""

    def __init__(self, fail_on: str | None = None) -> None:
        self.calls: list[str] = []
        self._fail_on = fail_on

    def fetch(self, item: str) -> dict[str, Any]:
        """Return a canned thread, failing the first fetch of `fail_on`."""
        self.calls.append(item)
        if item == self._fail_on:
            self._fail_on = None
            raise ConnectionError("Reddit unavailable after retries")
        return {"id": item, "comments": 3}


def _stages(
    reddit: FlakyReddit,
    ran: list[str],
    after_each_item: Callable[[], None] = lambda: None,
) -> list[Stage]:
    """Three stages; the middle one fetches each item through guarded Reddit."""

    def record(key: str) -> Callable[[StageContext], StageResult]:
        def run(context: StageContext) -> StageResult:
            ran.append(key)
            return StageResult(counts={key: 1})

        return run

    def collect(context: StageContext) -> StageResult:
        ran.append("collect")
        for fetched, item in enumerate(ITEMS, start=1):
            context.stop_if_cancelled()
            context.services["reddit"].call(
                context.search.id,
                {"endpoint": "thread", "id": item},
                lambda item=item: reddit.fetch(item),
            )
            context.record_progress({"threads_fetched": fetched})
            after_each_item()
        return StageResult()

    def snapshot(context: StageContext) -> StageResult:
        ran.append("snapshot")
        return StageResult(outcome="results", result_snapshot={"restaurants": []})

    return [
        Stage("check", "Check", record("check")),
        Stage("collect", "Collect", collect),
        Stage("snapshot", "Snapshot", snapshot),
    ]


def _create(app: Harness, query: str) -> str:
    return app.client.post("/api/searches", json={"query": query}).json()["search_id"]


def _get(app: Harness, search_id: str) -> dict[str, Any]:
    return app.client.get(f"/api/searches/{search_id}").json()


def test_searches_run_first_in_first_out_and_report_queue_position(
    harness: Harness,
) -> None:
    # Created in the same instant: the queue still follows submission order.
    first = _create(harness, "biryani")
    second = _create(harness, "dosa")
    third = _create(harness, "cafes")

    assert [_get(harness, s)["queue_position"] for s in (first, second, third)] == [
        0,
        1,
        2,
    ]

    harness.worker.process_one_step()

    assert _get(harness, first)["status"] == "running"
    assert _get(harness, first)["queue_position"] is None
    assert _get(harness, second)["queue_position"] == 1
    assert _get(harness, third)["queue_position"] == 2

    while _get(harness, first)["status"] == "running":
        harness.worker.process_one_step()
    assert _get(harness, second)["status"] == "queued"

    harness.worker.process_one_step()
    assert _get(harness, second)["status"] == "running"
    assert _get(harness, third)["queue_position"] == 1

    harness.worker.run_until_idle()
    finished = [_get(harness, s)["finished_at"] for s in (first, second, third)]
    assert all(finished)


def test_cancel_stops_a_running_search_and_keeps_its_progress(
    start_app: StartApp,
) -> None:
    reddit = FlakyReddit()
    ran: list[str] = []
    cancel_after_two: list[Callable[[], None]] = []

    def after_each_item() -> None:
        if len(reddit.calls) == 2:
            cancel_after_two[0]()

    with start_app(stages=_stages(reddit, ran, after_each_item)) as app:
        search_id = _create(app, "biryani")
        waiting = _create(app, "dosa")
        cancel_after_two.append(
            lambda: app.client.post(f"/api/searches/{search_id}/cancel")
        )

        app.worker.run_until_idle()

        cancelled = _get(app, search_id)
        assert cancelled["status"] == "cancelled"
        assert cancelled["stages_completed"] == 1
        assert cancelled["counts"]["threads_fetched"] == 2
        assert "cancelled" in cancelled["status_note"]
        # The cancelled search stopped between batches; the next one ran.
        assert reddit.calls.count("thread-3") == 1
        assert _get(app, waiting)["status"] == "completed"

        sidebar = {s["id"]: s["status"] for s in app.client.get("/api/searches").json()}
        assert sidebar[search_id] == "cancelled"


def test_cancel_removes_a_queued_search_from_the_queue(harness: Harness) -> None:
    first = _create(harness, "biryani")
    second = _create(harness, "dosa")

    response = harness.client.post(f"/api/searches/{second}/cancel")

    assert response.status_code == 200
    assert response.json()["status"] == "cancelled"
    harness.worker.run_until_idle()
    assert _get(harness, first)["status"] == "completed"
    assert _get(harness, second)["status"] == "cancelled"
    assert _get(harness, second)["stages_completed"] == 0


def test_a_finished_search_cannot_be_cancelled(harness: Harness) -> None:
    search_id = _create(harness, "biryani")
    harness.worker.run_until_idle()

    response = harness.client.post(f"/api/searches/{search_id}/cancel")

    assert response.status_code == 409
    assert _get(harness, search_id)["status"] == "completed"


def test_a_failure_then_retry_completes_without_repeating_cached_calls(
    start_app: StartApp,
) -> None:
    reddit = FlakyReddit(fail_on="thread-3")
    ran: list[str] = []

    with start_app(stages=_stages(reddit, ran)) as app:
        search_id = _create(app, "biryani")
        app.worker.run_until_idle()

        failed = _get(app, search_id)
        assert failed["status"] == "failed"
        assert "Nothing that was already collected was lost" in failed["status_note"]
        assert "ConnectionError" not in failed["status_note"]
        assert failed["stages_completed"] == 1
        assert failed["counts"]["threads_fetched"] == 2

        retried = app.client.post(f"/api/searches/{search_id}/retry")
        assert retried.status_code == 200
        assert retried.json()["status"] == "queued"
        assert retried.json()["status_note"] is None

        app.worker.run_until_idle()

        finished = _get(app, search_id)
        assert finished["status"] == "completed"
        assert finished["counts"]["threads_fetched"] == len(ITEMS)
        # The completed first stage did not run again.
        assert ran.count("check") == 1
        # Threads 1 and 2 came from the cache; only the failed one was retried.
        assert reddit.calls == [*ITEMS[:3], *ITEMS[2:]]


def test_only_a_failed_search_can_retry(harness: Harness) -> None:
    search_id = _create(harness, "biryani")

    response = harness.client.post(f"/api/searches/{search_id}/retry")

    assert response.status_code == 409
    assert _get(harness, search_id)["status"] == "queued"


def test_a_retried_search_joins_the_back_of_the_queue(start_app: StartApp) -> None:
    reddit = FlakyReddit(fail_on="thread-1")
    with start_app(stages=_stages(reddit, [])) as app:
        failing = _create(app, "biryani")
        app.worker.process_one_step()
        app.worker.process_one_step()
        assert _get(app, failing)["status"] == "failed"
        app.clock.advance(seconds=1)
        waiting = _create(app, "dosa")
        app.clock.advance(seconds=1)

        app.client.post(f"/api/searches/{failing}/retry")

        assert _get(app, waiting)["queue_position"] == 0
        assert _get(app, failing)["queue_position"] == 1


def test_a_restart_mid_run_resumes_from_the_last_completed_stage(
    start_app: StartApp,
) -> None:
    reddit = FlakyReddit()
    ran: list[str] = []
    stages = _stages(reddit, ran)

    with start_app(stages=stages) as app:
        clock = app.clock
        search_id = _create(app, "biryani")
        app.worker.process_one_step()
        app.worker.process_one_step()
        assert _get(app, search_id)["stages_completed"] == 2

    with start_app(clock=clock, stages=stages) as restarted:
        restarted.worker.run_until_idle()
        finished = _get(restarted, search_id)

    assert finished["status"] == "completed"
    assert ran == ["check", "collect", "snapshot"]
    assert reddit.calls == ITEMS


def test_an_identical_question_within_7_days_reuses_the_search(
    harness: Harness,
) -> None:
    original = _create(harness, "Best Biryani in Bengaluru")
    harness.worker.run_until_idle()
    harness.clock.advance(days=6)

    response = harness.client.post(
        "/api/searches", json={"query": "  best   biryani in bengaluru "}
    )

    assert response.status_code == 200
    assert response.json() == {"search_id": original, "reused": True}
    assert len(harness.client.get("/api/searches").json()) == 1


def test_an_identical_question_after_7_days_starts_a_new_search(
    harness: Harness,
) -> None:
    original = _create(harness, "best biryani in bengaluru")
    harness.worker.run_until_idle()
    harness.clock.advance(days=7, minutes=1)

    response = harness.client.post(
        "/api/searches", json={"query": "best biryani in bengaluru"}
    )

    assert response.status_code == 201
    assert response.json()["reused"] is False
    assert response.json()["search_id"] != original


def test_an_unfinished_identical_search_is_not_reused(harness: Harness) -> None:
    first = _create(harness, "biryani")
    harness.client.post(f"/api/searches/{first}/cancel")

    response = harness.client.post("/api/searches", json={"query": "biryani"})

    assert response.json()["reused"] is False


def test_run_again_creates_a_new_search_for_the_same_question(
    harness: Harness,
) -> None:
    original = _create(harness, "best biryani in Bengaluru")
    harness.worker.run_until_idle()

    response = harness.client.post(f"/api/searches/{original}/run-again")

    assert response.status_code == 201
    fresh = response.json()["search_id"]
    assert fresh != original
    assert _get(harness, fresh)["query"] == "best biryani in Bengaluru"
    assert _get(harness, fresh)["status"] == "queued"
    assert _get(harness, original)["status"] == "completed"


def test_run_again_is_refused_while_the_search_is_in_progress(
    harness: Harness,
) -> None:
    search_id = _create(harness, "biryani")

    response = harness.client.post(f"/api/searches/{search_id}/run-again")

    assert response.status_code == 409
