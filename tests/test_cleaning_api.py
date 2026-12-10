"""S6 through the API: collected mentions come back cleaned, with reasons."""

from typing import Any

from fastapi.testclient import TestClient

from backend.cleaning.clean import EXCLUSION_REASONS
from backend.worker import Worker
from tests.conftest import StartApp

QUESTION = "best food spots in Indiranagar"
CLEANING_STEPS = [
    "drop_unusable",
    "normalize",
    "deduplicate",
    "tag_language",
    "flag_promos",
    "resolve_restaurants",
    "exclude_outside_bengaluru",
    "drop_short",
    "cap",
]


def _run(client: TestClient, worker: Worker, path: str, body: Any) -> dict[str, Any]:
    search_id = client.post(path, json=body).json()["search_id"]
    worker.run_until_idle()
    return client.get(f"/api/searches/{search_id}").json()


def _mentions(client: TestClient, search: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        mention
        for restaurant in search["frozen_list"]
        for mention in client.get(
            f"/api/searches/{search['id']}/restaurants/{restaurant['restaurant_id']}"
        ).json()["mentions"]
    ]


def test_collected_mentions_are_cleaned_with_counts_and_reasons(
    start_app: StartApp,
) -> None:
    with start_app() as app:
        search = _run(app.client, app.worker, "/api/searches", {"query": QUESTION})
        mentions = _mentions(app.client, search)
        resolve_calls = app.ai.calls_by_prompt["resolve_mentions"]

    counts = search["counts"]
    assert search["outcome"] == "results"
    assert counts["restaurants_cleaned"] == 18
    assert [step["step"] for step in counts["cleaning_steps"]] == CLEANING_STEPS
    assert counts["cleaning_steps"][0]["before"] == counts["mentions_collected"]
    assert counts["cleaning_steps"][-1]["after"] == counts["mentions_kept"]
    assert counts["mentions_kept"] + counts["mentions_excluded"] == len(mentions)
    # Uncertain one-word matches ("toit", "umesh") were asked about once.
    assert resolve_calls == counts["resolution_calls"] == 1

    excluded = [m for m in mentions if m["exclusion_reason"] is not None]
    assert len(excluded) == counts["mentions_excluded"] > 0
    assert all(m["exclusion_reason"] in EXCLUSION_REASONS for m in excluded)
    assert all(m["language"] for m in mentions)
    assert all(m["relevant_sentence"] in m["text"] for m in mentions)


def test_a_reused_restaurant_keeps_its_cleaning_and_asks_the_ai_nothing(
    start_app: StartApp,
) -> None:
    with start_app() as app:
        first = _run(app.client, app.worker, "/api/searches", {"query": QUESTION})
        first_mentions = _mentions(app.client, first)
        calls_before = app.ai.calls_by_prompt["resolve_mentions"]
        second = _run(
            app.client, app.worker, f"/api/searches/{first['id']}/run-again", None
        )
        second_mentions = _mentions(app.client, second)
        calls_after = app.ai.calls_by_prompt["resolve_mentions"]

    assert second["counts"]["restaurants_reused"] == 18
    assert second["counts"]["restaurants_cleaned"] == 0
    assert second["counts"]["mentions_kept"] == first["counts"]["mentions_kept"]
    assert calls_after == calls_before
    assert second_mentions == first_mentions
