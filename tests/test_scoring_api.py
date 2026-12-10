"""S7 and S8 through the API: scored, ranked snapshots and partial results."""

from dataclasses import replace
from typing import Any

from fastapi.testclient import TestClient

from backend.scoring.aggregate import ranking_tier
from backend.settings import Settings, load_settings
from tests.conftest import StartApp
from tests.fakes import FakeClock
from tests.gemini_fixtures import FakeGeminiClient

QUESTION = "best food spots in Indiranagar"
# Stages before scoring: check, broad pass, extract, freeze, collect, clean.
STAGES_BEFORE_SCORING = 6


def _get(client: TestClient, search_id: str) -> dict[str, Any]:
    return client.get(f"/api/searches/{search_id}").json()


def _evidence(client: TestClient, search_id: str, restaurant_id: str) -> dict[str, Any]:
    return client.get(f"/api/searches/{search_id}/restaurants/{restaurant_id}").json()


def _settings_with_ai_cap(database_url: str, cap: int) -> Settings:
    settings = load_settings(database_url=database_url)
    gemini = replace(settings.services["gemini"], daily_cap=cap)
    return replace(settings, services={**settings.services, "gemini": gemini})


def test_a_search_ends_with_a_ranked_snapshot_backed_by_evidence_spans(
    start_app: StartApp,
) -> None:
    with start_app() as app:
        search_id = app.client.post("/api/searches", json={"query": QUESTION}).json()[
            "search_id"
        ]
        app.worker.run_until_idle()
        search = _get(app.client, search_id)
        rows = search["result_snapshot"]["restaurants"]
        evidence = {
            row["id"]: _evidence(app.client, search_id, row["id"]) for row in rows
        }
        score_calls = app.ai.calls_by_prompt["score_mentions"]

    counts = search["counts"]
    assert search["status"] == "completed"
    assert search["partial_results"] is None
    assert counts["mentions_scored"] == counts["mentions_to_score"] > 0
    assert counts["mentions_failed"] == 0
    assert (
        score_calls == counts["signal_batches"] == -(-counts["mentions_scored"] // 25)
    )

    # Ranked by tier (aspects in the headline's basis), then by headline;
    # "not enough evidence" last.
    assert [row["rank"] for row in rows] == list(range(1, len(rows) + 1))
    tiers = [ranking_tier(tuple(row["headline"]["basis"])) for row in rows]
    assert tiers == sorted(tiers)
    for tier in set(tiers) - {3}:
        in_tier = [
            row["headline"]["score"]
            for row in rows
            if row["headline"]["basis"]
            and ranking_tier(tuple(row["headline"]["basis"])) == tier
        ]
        assert in_tier == sorted(in_tier, reverse=True)
    scored = [row for row in rows if row["headline"]["score"] is not None]
    assert scored, "some restaurants should have enough evidence"
    unscored = [row for row in rows if row["headline"]["score"] is None]

    summary = search["run_summary"]
    assert summary["restaurants_ranked"] == len(rows) == len(search["frozen_list"])
    assert summary["restaurants_with_score"] == len(scored)
    assert summary["prompt_version"] == "score_mentions.v2"
    assert summary["restaurants_with_summary"] == sum(
        1 for row in unscored if row["mention_count"] > 0
    )

    notes_checked = 0
    for row in rows:
        panel = evidence[row["id"]]
        assert panel["scores"] == row
        for mention in panel["mentions"]:
            for aspect in mention["aspects"].values():
                assert aspect["evidence"] in mention["clean_text"]
            if mention["exclusion_reason"] is not None:
                assert mention["aspects"] == {}
        # A reading without a score that some mention gives has a note
        # citing only the mentions that gave it; a scored one has none.
        readings_by_mention = {m["id"]: set(m["aspects"]) for m in panel["mentions"]}
        cells = {**row["aspects"], "overall": row["overall"]}
        for reading, cell in cells.items():
            given = cell["positive"] + cell["neutral"] + cell["negative"]
            if cell["score"] is not None or given == 0:
                assert cell["note"] is None
                continue
            notes_checked += 1
            assert any(ch.isdigit() for ch in cell["note"]["text"])
            for mention_id in cell["note"]["mention_ids"]:
                assert reading in readings_by_mention[mention_id]
        # Only a restaurant without a headline has an evidence summary,
        # and it cites only that restaurant's own mentions.
        if row["headline"]["score"] is not None:
            assert row["summary"] is None
        elif row["mention_count"] > 0:
            own = {m["id"] for m in panel["mentions"]}
            for sentence in row["summary"]["sentences"]:
                assert sentence["mention_ids"]
                assert set(sentence["mention_ids"]) <= own
    assert notes_checked > 0, "some readings should be thin but given"


def test_hitting_the_daily_ai_cap_mid_scoring_pauses_with_partial_results(
    start_app: StartApp, empty_database: str
) -> None:
    ai = FakeGeminiClient("check_in_scope")
    clock = FakeClock()  # 22:00 Pacific: the AI day resets in two hours.
    with start_app(clock=clock, ai=ai) as app:
        search_id = app.client.post("/api/searches", json={"query": QUESTION}).json()[
            "search_id"
        ]
        for _ in range(STAGES_BEFORE_SCORING):
            app.worker.process_one_step()
        calls_before_scoring = ai.calls

    # Two more AI calls today: the scoring stage gets two batches in.
    settings = _settings_with_ai_cap(empty_database, calls_before_scoring + 2)
    with start_app(clock=clock, ai=ai, settings=settings) as app:
        app.worker.run_until_idle()
        paused = _get(app.client, search_id)
        partial = paused["partial_results"]
        panel = _evidence(app.client, search_id, partial["restaurants"][0]["id"])

        # The rest of S7 (summaries, explanations) can need more than one
        # day's calls: each reset resumes the run where it paused.
        clock.advance(hours=2, minutes=1)
        app.worker.run_until_idle()
        finished = _get(app.client, search_id)
        for _ in range(3):
            if finished["status"] != "paused":
                break
            clock.advance(hours=24)
            app.worker.run_until_idle()
            finished = _get(app.client, search_id)

    assert paused["status"] == "paused"
    assert "Traceback" not in paused["status_note"]
    assert paused["stages_completed"] == STAGES_BEFORE_SCORING
    assert paused["counts"]["mentions_scored"] == 50
    # The restaurants scored before the pause are shown, ranked.
    assert partial["restaurants"]
    assert len(partial["restaurants"]) < len(paused["frozen_list"])
    assert partial["unscored"]
    assert panel["scores"] == partial["restaurants"][0]

    assert finished["status"] == "completed"
    assert finished["partial_results"] is None
    restaurants = finished["result_snapshot"]["restaurants"]
    assert len(restaurants) == len(finished["frozen_list"])
    # Nothing was read twice: one call per batch of 25 across the pause.
    counts = finished["counts"]
    assert ai.calls_by_prompt["score_mentions"] == -(-counts["mentions_scored"] // 25)


def test_a_restaurant_scored_by_an_earlier_search_costs_no_ai_calls(
    start_app: StartApp,
) -> None:
    with start_app() as app:
        first_id = app.client.post("/api/searches", json={"query": QUESTION}).json()[
            "search_id"
        ]
        app.worker.run_until_idle()
        calls_before = app.ai.calls_by_prompt["score_mentions"]
        second_id = app.client.post(f"/api/searches/{first_id}/run-again").json()[
            "search_id"
        ]
        app.worker.run_until_idle()
        first = _get(app.client, first_id)
        second = _get(app.client, second_id)
        calls_after = app.ai.calls_by_prompt["score_mentions"]

    assert calls_after == calls_before
    assert second["counts"]["signal_batches"] == 0
    assert second["result_snapshot"] == first["result_snapshot"]
    # Each search keeps showing its own snapshot.
    assert first["result_snapshot"]["restaurants"]
