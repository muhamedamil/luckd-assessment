"""Hitting the daily AI cap pauses a search, which resumes after the reset."""

from dataclasses import replace
from datetime import UTC, datetime

from backend.core.cache import ai_signature
from backend.pipeline import Stage, StageContext, StageResult
from backend.settings import Settings, load_settings
from tests.conftest import StartApp
from tests.fakes import FakeAiService, FakeClock

ITEMS_TO_SCORE = ["m1", "m2", "m3", "m4", "m5"]
DAILY_AI_CAP = 3
# 22:00 on 9 December in Pacific time; the Gemini day resets at 08:00 UTC.
START = datetime(2026, 12, 10, 6, 0, tzinfo=UTC)
PACIFIC_MIDNIGHT = "2026-12-10T08:00:00Z"


def _stub_stages(ai: FakeAiService) -> list[Stage]:
    def collect(context: StageContext) -> StageResult:
        return StageResult(counts={"mentions_collected": len(ITEMS_TO_SCORE)})

    def score(context: StageContext) -> StageResult:
        gemini = context.services["gemini"]
        for scored, item in enumerate(ITEMS_TO_SCORE, start=1):
            gemini.call(
                context.search.id,
                ai_signature("fake-model", "score.v1", item),
                lambda item=item: ai.score(item),
            )
            context.record_progress(
                {"mentions_scored": scored, "mentions_to_score": len(ITEMS_TO_SCORE)}
            )
        return StageResult()

    def snapshot(context: StageContext) -> StageResult:
        return StageResult(outcome="results", result_snapshot={"restaurants": []})

    return [
        Stage("collect", "Collect", collect),
        Stage("score", "Score", score),
        Stage("snapshot", "Snapshot", snapshot),
    ]


def _settings_with_small_ai_cap(database_url: str) -> Settings:
    settings = load_settings(database_url=database_url)
    gemini = replace(settings.services["gemini"], daily_cap=DAILY_AI_CAP)
    return replace(settings, services={**settings.services, "gemini": gemini})


def test_the_daily_ai_cap_pauses_then_resumes_after_midnight_pacific(
    start_app: StartApp, empty_database: str
) -> None:
    ai = FakeAiService()
    clock = FakeClock(START)
    settings = _settings_with_small_ai_cap(empty_database)

    with start_app(clock=clock, stages=_stub_stages(ai), settings=settings) as app:
        first = app.client.post("/api/searches", json={"query": "biryani"}).json()
        second = app.client.post("/api/searches", json={"query": "dosa"}).json()

        app.worker.run_until_idle()

        paused = app.client.get(f"/api/searches/{first['search_id']}").json()
        assert paused["status"] == "paused"
        assert "midnight Pacific time" in paused["status_note"]
        assert "Traceback" not in paused["status_note"]
        assert paused["resume_at"].replace("+00:00", "Z") == PACIFIC_MIDNIGHT
        # Partial progress stays visible: the first stage and 3 of 5 scores.
        assert paused["stages_completed"] == 1
        assert paused["counts"]["mentions_scored"] == DAILY_AI_CAP
        assert ai.calls == DAILY_AI_CAP

        # The queue waits behind the paused search.
        waiting = app.client.get(f"/api/searches/{second['search_id']}").json()
        assert waiting["status"] == "queued"

        # An hour later it is still before the reset, so nothing moves.
        clock.advance(hours=1)
        assert app.worker.run_until_idle() == 0

        clock.advance(hours=1, minutes=1)
        app.worker.run_until_idle()

        finished = app.client.get(f"/api/searches/{first['search_id']}").json()
        assert finished["status"] == "completed"
        assert finished["status_note"] is None
        assert finished["counts"]["mentions_scored"] == len(ITEMS_TO_SCORE)
        # The three answers from before the pause came from the cache.
        assert ai.calls == len(ITEMS_TO_SCORE)

        # The second search asks identical questions: zero new calls.
        after = app.client.get(f"/api/searches/{second['search_id']}").json()
        assert after["status"] == "completed"
        assert ai.calls == len(ITEMS_TO_SCORE)


def test_a_paused_search_resumes_after_a_backend_restart(
    start_app: StartApp, empty_database: str
) -> None:
    ai = FakeAiService()
    clock = FakeClock(START)
    settings = _settings_with_small_ai_cap(empty_database)
    stages = _stub_stages(ai)

    with start_app(clock=clock, stages=stages, settings=settings) as app:
        search_id = app.client.post("/api/searches", json={"query": "biryani"}).json()[
            "search_id"
        ]
        app.worker.run_until_idle()
        assert app.client.get(f"/api/searches/{search_id}").json()["status"] == (
            "paused"
        )

    clock.advance(hours=3)
    with start_app(clock=clock, stages=stages, settings=settings) as restarted:
        restarted.worker.run_until_idle()
        resumed = restarted.client.get(f"/api/searches/{search_id}").json()

    assert resumed["status"] == "completed"
