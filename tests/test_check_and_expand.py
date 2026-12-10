"""S1 through the API: scope decision, variations and rejected answers."""

from fastapi.testclient import TestClient

from backend.pipeline import Stage, StageContext, StageResult
from backend.stages.check_and_expand import check_and_expand_stage
from tests.conftest import StartApp
from tests.gemini_fixtures import FakeGeminiClient


class CountingReddit:
    """Stands in for Reddit after S1, so its calls can be counted."""

    def __init__(self) -> None:
        self.calls = 0

    def search(self) -> dict[str, int]:
        """Answer one search request."""
        self.calls += 1
        return {"threads": 3}


def _check_then_reddit(ai: FakeGeminiClient, reddit: CountingReddit) -> list[Stage]:
    def broad_pass(context: StageContext) -> StageResult:
        context.services["reddit"].call(
            context.search.id, {"q": context.search.query}, reddit.search
        )
        return StageResult(counts={"threads_found": 3})

    def snapshot(context: StageContext) -> StageResult:
        return StageResult(outcome="results", result_snapshot={"restaurants": []})

    return [
        Stage("check", "Check", check_and_expand_stage(ai)),
        Stage("broad_pass", "Broad pass", broad_pass),
        Stage("snapshot", "Snapshot", snapshot),
    ]


def _usage(client: TestClient, service: str) -> float:
    status = client.get("/api/status").json()
    return next(s["used"] for s in status["services"] if s["service"] == service)


def test_an_out_of_scope_question_completes_with_zero_reddit_calls(
    start_app: StartApp,
) -> None:
    ai = FakeGeminiClient("check_out_of_scope")
    reddit = CountingReddit()

    with start_app(ai=ai, stages=_check_then_reddit(ai, reddit)) as app:
        search_id = app.client.post(
            "/api/searches", json={"query": "best pizza in Mumbai"}
        ).json()["search_id"]
        app.worker.run_until_idle()
        search = app.client.get(f"/api/searches/{search_id}").json()
        reddit_used = _usage(app.client, "reddit")

    assert search["status"] == "completed"
    assert search["outcome"] == "out_of_scope"
    assert search["stages_completed"] == 1
    assert (
        "only answers questions about restaurants and food in Bengaluru"
        in (search["status_note"])
    )
    assert "Mumbai" in search["status_note"]
    assert search["variations"] == []
    assert search["result_snapshot"] is None
    assert reddit.calls == 0
    assert reddit_used == 0
    assert ai.calls == 1


def test_an_in_scope_question_records_its_variations_for_the_next_stages(
    start_app: StartApp,
) -> None:
    ai = FakeGeminiClient("check_in_scope")
    reddit = CountingReddit()

    with start_app(ai=ai, stages=_check_then_reddit(ai, reddit)) as app:
        search_id = app.client.post(
            "/api/searches", json={"query": "best food spots in Indiranagar"}
        ).json()["search_id"]
        app.worker.process_one_step()
        after_check = app.client.get(f"/api/searches/{search_id}").json()
        app.worker.run_until_idle()
        finished = app.client.get(f"/api/searches/{search_id}").json()

    assert after_check["status"] == "running"
    assert after_check["stages_completed"] == 1
    assert after_check["variations"] == [
        "best restaurants in Indiranagar Bangalore",
        "where to eat in Indiranagar",
    ]
    assert after_check["counts"]["variations"] == 2
    assert '"best food spots in Indiranagar"' in ai.user_inputs[0]
    assert finished["outcome"] == "results"
    assert finished["variations"] == after_check["variations"]
    assert reddit.calls == 1


def test_the_same_question_again_reuses_the_cached_answer(
    start_app: StartApp,
) -> None:
    ai = FakeGeminiClient("check_in_scope")

    with start_app(ai=ai, stages=_check_then_reddit(ai, CountingReddit())) as app:
        first = app.client.post("/api/searches", json={"query": "biryani"}).json()
        app.worker.run_until_idle()
        again = app.client.post(f"/api/searches/{first['search_id']}/run-again").json()
        app.worker.run_until_idle()
        rerun = app.client.get(f"/api/searches/{again['search_id']}").json()
        gemini_used = _usage(app.client, "gemini")

    assert rerun["variations"] == [
        "best restaurants in Indiranagar Bangalore",
        "where to eat in Indiranagar",
    ]
    assert ai.calls == 1
    assert gemini_used == 1


def test_a_rejected_answer_fails_plainly_and_retry_asks_again(
    start_app: StartApp,
) -> None:
    ai = FakeGeminiClient("check_missing_fields")

    with start_app(ai=ai, stages=_check_then_reddit(ai, CountingReddit())) as app:
        search_id = app.client.post(
            "/api/searches", json={"query": "good cafes in Koramangala"}
        ).json()["search_id"]
        app.worker.run_until_idle()
        failed = app.client.get(f"/api/searches/{search_id}").json()

        ai.replay("check_in_scope")
        app.client.post(f"/api/searches/{search_id}/retry")
        app.worker.run_until_idle()
        retried = app.client.get(f"/api/searches/{search_id}").json()

    assert failed["status"] == "failed"
    assert "could not read" in failed["status_note"]
    assert "Traceback" not in failed["status_note"]
    assert "variations" not in failed["status_note"]
    # The rejected answer was never cached, so Retry made a fresh call.
    assert ai.calls == 2
    assert retried["status"] == "completed"
    assert retried["outcome"] == "results"
    assert len(retried["variations"]) == 2


def test_the_status_area_lists_the_check_and_expand_prompt_version(
    start_app: StartApp,
) -> None:
    with start_app() as app:
        status = app.client.get("/api/status").json()

    assert status["prompt_versions"]["check_and_expand"] == "v1"
