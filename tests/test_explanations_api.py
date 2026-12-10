"""Seam 1: explanations in a finished search's snapshot, with citations that hold."""

from typing import Any

from fastapi.testclient import TestClient

from backend.scoring.explanations import MAX_SENTENCES, MIN_SENTENCES, UNCITED
from tests.conftest import StartApp
from tests.gemini_fixtures import FakeGeminiClient

QUESTION = "best food spots in Indiranagar"


def _start_search(client: TestClient) -> str:
    return client.post("/api/searches", json={"query": QUESTION}).json()["search_id"]


def _get(client: TestClient, search_id: str) -> dict[str, Any]:
    return client.get(f"/api/searches/{search_id}").json()


def _mention_ids(client: TestClient, search_id: str, restaurant_id: str) -> set[str]:
    evidence = client.get(
        f"/api/searches/{search_id}/restaurants/{restaurant_id}"
    ).json()
    return {m["id"] for m in evidence["mentions"] if m["exclusion_reason"] is None}


def test_every_citation_in_a_finished_snapshot_resolves_to_its_restaurant(
    start_app: StartApp,
) -> None:
    with start_app() as app:
        search_id = _start_search(app.client)
        app.worker.run_until_idle()
        search = _get(app.client, search_id)
        rows = search["result_snapshot"]["restaurants"]
        own = {
            row["id"]: _mention_ids(app.client, search_id, row["id"]) for row in rows
        }
        explain_calls = app.ai.calls_by_prompt["explain_scores"]

        again_id = app.client.post(f"/api/searches/{search_id}/run-again").json()[
            "search_id"
        ]
        app.worker.run_until_idle()
        again = _get(app.client, again_id)
        explain_calls_after = app.ai.calls_by_prompt["explain_scores"]

    scored = [row for row in rows if row["headline"]["score"] is not None]
    assert scored, "some restaurants should have a headline"
    for row in rows:
        explanation = row["explanation"]
        if row["headline"]["score"] is None:
            assert explanation is None
            continue
        assert explanation["omitted_reason"] is None
        assert explanation["model"] == "fake-gemini"
        assert explanation["prompt_version"] == "explain_scores.v1"
        assert MIN_SENTENCES <= len(explanation["sentences"]) <= MAX_SENTENCES
        for sentence in explanation["sentences"]:
            assert sentence["mention_ids"]
            assert set(sentence["mention_ids"]) <= own[row["id"]]

    # Three restaurants per call, none rejected.
    assert explain_calls == -(-len(scored) // 3)
    summary = search["run_summary"]
    assert summary["restaurants_with_explanation"] == len(scored)
    assert summary["explanations_omitted"] == 0
    # Running the same question again explains nothing anew.
    assert explain_calls_after == explain_calls
    assert again["result_snapshot"] == search["result_snapshot"]


def test_a_rejected_explanation_is_retried_once_then_omitted_with_a_note(
    start_app: StartApp,
) -> None:
    def uncited(sent: dict[str, Any]) -> dict[str, Any]:
        return {
            "restaurants": [
                {
                    "id": restaurant["id"],
                    "sentences": [{"text": "Everyone loves it.", "mention_ids": []}]
                    * 3,
                }
                for restaurant in sent["restaurants"]
            ]
        }

    ai = FakeGeminiClient("check_in_scope", explain_scores=uncited)
    with start_app(ai=ai) as app:
        search_id = _start_search(app.client)
        app.worker.run_until_idle()
        search = _get(app.client, search_id)

    assert search["status"] == "completed"
    rows = search["result_snapshot"]["restaurants"]
    scored = [row for row in rows if row["headline"]["score"] is not None]
    for row in scored:
        assert row["explanation"]["sentences"] == []
        assert row["explanation"]["omitted_reason"] == UNCITED
    # Each batch of three is asked once, then once more for all three.
    assert ai.calls_by_prompt["explain_scores"] == 2 * -(-len(scored) // 3)
    assert search["run_summary"]["explanations_omitted"] == len(scored)
