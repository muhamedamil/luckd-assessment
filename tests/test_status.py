"""The status endpoint reports usage against each service's cap."""

from backend.core.cache import ai_signature
from backend.pipeline import Stage, StageContext, StageResult
from tests.conftest import Harness, StartApp
from tests.fakes import FakeAiService


def test_status_starts_with_no_usage_and_names_the_model(harness: Harness) -> None:
    status = harness.client.get("/api/status").json()

    by_service = {service["service"]: service for service in status["services"]}
    assert by_service["gemini"]["used"] == 0
    assert by_service["gemini"]["cap"] == 400
    assert by_service["gemini"]["period"] == "today"
    assert by_service["apify"]["cap"] == 3.5
    assert by_service["apify"]["period"] == "total"
    assert by_service["reddit"]["cap"] is None
    assert status["model"]
    assert isinstance(status["prompt_versions"], dict)


def test_status_counts_calls_made_but_not_cache_hits(start_app: StartApp) -> None:
    ai = FakeAiService()

    def ask_twice(context: StageContext) -> StageResult:
        for item in ["a", "b", "a"]:
            context.services["gemini"].call(
                context.search.id,
                ai_signature("fake-model", "test.v1", item),
                lambda item=item: ai.score(item),
            )
        return StageResult(outcome="results", result_snapshot={"restaurants": []})

    with start_app(stages=[Stage("ask", "Ask", ask_twice)]) as app:
        app.client.post("/api/searches", json={"query": "biryani"})
        app.worker.run_until_idle()
        status = app.client.get("/api/status").json()

    gemini = next(s for s in status["services"] if s["service"] == "gemini")
    assert gemini["used"] == 2
    assert ai.calls == 2
