"""A search travels from the API through every stage to a result snapshot."""

from tests.conftest import Harness


def test_a_search_completes_with_a_snapshot(harness: Harness) -> None:
    created = harness.client.post(
        "/api/searches", json={"query": "  best food spots in Indiranagar "}
    )
    assert created.status_code == 201
    search_id = created.json()["search_id"]

    queued = harness.client.get(f"/api/searches/{search_id}").json()
    assert queued["status"] == "queued"
    assert queued["query"] == "best food spots in Indiranagar"
    assert len(queued["stages"]) == 8

    harness.clock.advance(seconds=30)
    steps = harness.worker.run_until_idle()

    finished = harness.client.get(f"/api/searches/{search_id}").json()
    assert steps == 8
    assert finished["status"] == "completed"
    assert finished["outcome"] == "results"
    assert finished["stages_completed"] == 8
    assert finished["counts"]["threads_found"] > 0
    restaurants = finished["result_snapshot"]["restaurants"]
    assert [r["rank"] for r in restaurants] == list(range(1, len(restaurants) + 1))
    assert finished["started_at"] is not None
    assert finished["finished_at"] is not None


def test_progress_is_visible_after_each_stage(harness: Harness) -> None:
    search_id = harness.client.post(
        "/api/searches", json={"query": "good cafes in Koramangala"}
    ).json()["search_id"]

    harness.worker.process_one_step()
    harness.worker.process_one_step()

    midway = harness.client.get(f"/api/searches/{search_id}").json()
    assert midway["status"] == "running"
    assert midway["stages_completed"] == 2
    assert midway["result_snapshot"] is None


def test_searches_are_listed_newest_first(harness: Harness) -> None:
    first = harness.client.post("/api/searches", json={"query": "biryani"}).json()
    harness.clock.advance(minutes=1)
    second = harness.client.post("/api/searches", json={"query": "cafes"}).json()

    listed = harness.client.get("/api/searches").json()

    assert [s["id"] for s in listed] == [second["search_id"], first["search_id"]]


def test_blank_and_overlong_questions_are_rejected(harness: Harness) -> None:
    blank = harness.client.post("/api/searches", json={"query": "   "})
    overlong = harness.client.post("/api/searches", json={"query": "x" * 201})

    assert blank.status_code == 422
    assert overlong.status_code == 422
    assert harness.client.get("/api/searches").json() == []


def test_unknown_search_returns_404(harness: Harness) -> None:
    response = harness.client.get("/api/searches/00000000-0000-0000-0000-000000000000")
    assert response.status_code == 404
