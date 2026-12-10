"""Seam 1: the evaluation through the API, in the queue shared with searches."""

from dataclasses import replace
from typing import Any

from fastapi.testclient import TestClient

from backend.settings import Settings, load_settings
from tests.conftest import StartApp
from tests.fakes import FakeClock
from tests.gemini_fixtures import FakeGeminiClient

QUESTION = "best food spots in Indiranagar"
GROUPS = {
    "Split-half reliability",
    "Agreement by mention count",
    "Agreement by evidence threshold",
    "Rerun stability",
    "Perturbation",
}


def _search(client: TestClient, query: str = QUESTION) -> str:
    return client.post("/api/searches", json={"query": query}).json()["search_id"]


def _latest(client: TestClient) -> dict[str, Any]:
    return client.get("/api/evaluations/latest").json()


def _settings_with_ai_cap(database_url: str, cap: int) -> Settings:
    settings = load_settings(database_url=database_url)
    gemini = replace(settings.services["gemini"], daily_cap=cap)
    return replace(settings, services={**settings.services, "gemini": gemini})


def test_an_evaluation_reports_every_check_with_a_sentence(
    start_app: StartApp,
) -> None:
    ai = FakeGeminiClient("check_in_scope")
    with start_app(ai=ai) as app:
        assert app.client.get("/api/evaluations/latest").json() is None
        _search(app.client)
        app.worker.run_until_idle()
        score_calls_before = ai.calls_by_prompt["score_mentions"]

        started = app.client.post("/api/evaluations")
        again = app.client.post("/api/evaluations")
        app.worker.run_until_idle()
        report = _latest(app.client)

    assert started.status_code == 201
    # Asking again while one waits returns that one.
    assert again.status_code == 200
    assert again.json()["id"] == started.json()["id"]
    assert report["status"] == "completed"
    body = report["report"]
    assert body["restaurants"] > 0
    assert body["mentions"] > 0
    assert {row["group"] for row in body["rows"]} == GROUPS
    for row in body["rows"]:
        assert row["sentence"].endswith(".")
        assert "Traceback" not in row["sentence"]
    rerun = {
        row["label"]: row for row in body["rows"] if row["group"] == "Rerun stability"
    }
    # Read again with the cache bypassed: new AI calls, same keyword reading.
    assert ai.calls_by_prompt["score_mentions"] - score_calls_before == 2
    assert rerun["Same sentiment direction"]["value"] == 1.0
    assert "30 of 30 mentions" in rerun["Same aspects found"]["detail"]


def test_an_evaluation_waits_its_turn_in_the_search_queue(
    start_app: StartApp,
) -> None:
    with start_app() as app:
        first = _search(app.client)
        evaluation = app.client.post("/api/evaluations").json()
        second = _search(app.client, "best biryani in Bengaluru")

        order: list[str] = []
        while app.worker.process_one_step():
            statuses = {
                "first": app.client.get(f"/api/searches/{first}").json()["status"],
                "evaluation": _latest(app.client)["status"],
                "second": app.client.get(f"/api/searches/{second}").json()["status"],
            }
            for name, status in statuses.items():
                if status == "completed" and name not in order:
                    order.append(name)

    assert evaluation["status"] == "queued"
    assert evaluation["queue_position"] == 1
    assert order == ["first", "evaluation", "second"]


def test_an_evaluation_pauses_at_the_ai_cap_and_resumes_after_the_reset(
    start_app: StartApp, empty_database: str
) -> None:
    ai = FakeGeminiClient("check_in_scope")
    clock = FakeClock()  # 22:00 Pacific: the AI day resets in two hours.
    with start_app(clock=clock, ai=ai) as app:
        _search(app.client)
        app.worker.run_until_idle()
        calls_so_far = ai.calls

    # No AI call left today: the rerun has to wait for the reset.
    settings = _settings_with_ai_cap(empty_database, calls_so_far)
    with start_app(clock=clock, ai=ai, settings=settings) as app:
        app.client.post("/api/evaluations")
        app.worker.run_until_idle()
        paused = _latest(app.client)
        # A paused evaluation holds the queue like a paused search.
        waiting = _search(app.client, "best biryani in Bengaluru")
        app.worker.run_until_idle()
        held = app.client.get(f"/api/searches/{waiting}").json()["status"]

        clock.advance(hours=2, minutes=1)
        app.worker.run_until_idle()
        finished = _latest(app.client)

    assert paused["status"] == "paused"
    assert paused["resume_at"] is not None
    assert "Traceback" not in paused["status_note"]
    assert held == "queued"
    assert finished["status"] == "completed"
    assert finished["report"]["rows"]
