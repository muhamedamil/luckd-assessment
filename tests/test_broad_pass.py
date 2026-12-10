"""S2 through the API: threads found, query mapping, caching and outages."""

from dataclasses import replace

from fastapi.testclient import TestClient

from backend.reddit.client import RedditServerError
from backend.settings import Settings, load_settings
from tests.conftest import StartApp
from tests.reddit_fixtures import FakeRedditClient

QUESTION = "best food spots in Indiranagar"
# From the `check_in_scope` Gemini fixture.
VARIATIONS = [
    "best restaurants in Indiranagar Bangalore",
    "where to eat in Indiranagar",
]


def _settings_keeping(database_url: str, threads: int) -> Settings:
    settings = load_settings(database_url=database_url)
    return replace(
        settings,
        stub_stage_seconds=0,
        reddit=replace(settings.reddit, broad_pass_threads=threads),
    )


def _start_search(client: TestClient) -> str:
    return client.post("/api/searches", json={"query": QUESTION}).json()["search_id"]


def _reddit_used(client: TestClient) -> float:
    status = client.get("/api/status").json()
    return next(s["used"] for s in status["services"] if s["service"] == "reddit")


def test_the_broad_pass_collects_threads_and_top_level_comments(
    start_app: StartApp,
) -> None:
    with start_app() as app:
        search_id = _start_search(app.client)
        app.worker.process_one_step()
        app.worker.process_one_step()
        search = app.client.get(f"/api/searches/{search_id}").json()

    assert search["status"] == "running"
    assert search["stages_completed"] == 2
    # Four distinct threads across the three queries.
    assert search["counts"]["threads_found"] == 4
    # Top-level only: replies to comments are left out, and one "load
    # more" request adds the two comments hidden behind it.
    assert search["counts"]["comments_found"] == 10
    assert search["threads_per_query"] == [
        {"query": QUESTION, "threads": 3},
        {"query": VARIATIONS[0], "threads": 2},
        {"query": VARIATIONS[1], "threads": 2},
    ]
    assert app.reddit.calls_by_fixture()["more_1a2b3c"] == 1


def test_only_the_best_threads_are_kept_when_there_are_too_many(
    start_app: StartApp, empty_database: str
) -> None:
    with start_app(settings=_settings_keeping(empty_database, threads=3)) as app:
        search_id = _start_search(app.client)
        app.worker.run_until_idle()
        search = app.client.get(f"/api/searches/{search_id}").json()
        fetched = app.reddit.calls_by_fixture()

    assert search["status"] == "completed"
    assert search["counts"]["threads_found"] == 3
    assert search["counts"]["comments_found"] == 9
    # The one thread found by a single query is the one left out.
    assert fetched["thread_1j0k1l"] == 0
    assert search["threads_per_query"] == [
        {"query": QUESTION, "threads": 3},
        {"query": VARIATIONS[0], "threads": 2},
        {"query": VARIATIONS[1], "threads": 1},
    ]


def test_repeating_the_broad_pass_makes_no_new_reddit_calls(
    start_app: StartApp,
) -> None:
    with start_app() as app:
        first = _start_search(app.client)
        app.worker.run_until_idle()
        calls_after_first = app.reddit.calls
        used_after_first = _reddit_used(app.client)

        again = app.client.post(f"/api/searches/{first}/run-again").json()
        app.worker.run_until_idle()
        rerun = app.client.get(f"/api/searches/{again['search_id']}").json()
        used_after_rerun = _reddit_used(app.client)

    assert rerun["status"] == "completed"
    assert rerun["counts"]["threads_found"] == 4
    assert app.reddit.calls == calls_after_first
    assert used_after_rerun == used_after_first == calls_after_first


def test_a_reddit_outage_fails_plainly_and_retry_skips_cached_calls(
    start_app: StartApp,
) -> None:
    reddit = FakeRedditClient()
    # The initial attempt and all five retries fail.
    reddit.fail_next("thread_1g7h8i", 6, RedditServerError("Reddit answered 503"))

    with start_app(reddit=reddit) as app:
        search_id = _start_search(app.client)
        app.worker.run_until_idle()
        failed = app.client.get(f"/api/searches/{search_id}").json()
        backoff_waits = list(app.clock.sleeps)

        app.client.post(f"/api/searches/{search_id}/retry")
        app.worker.run_until_idle()
        retried = app.client.get(f"/api/searches/{search_id}").json()
        calls = reddit.calls_by_fixture()

    assert failed["status"] == "failed"
    assert "Reddit is not answering" in failed["status_note"]
    assert "503" not in failed["status_note"]
    # Partial progress from before the outage stays visible.
    assert failed["counts"]["threads_found"] == 2
    # Five waits, each longer than the one before.
    assert len(backoff_waits) == 5
    assert backoff_waits == sorted(backoff_waits)
    assert retried["status"] == "completed"
    assert retried["counts"]["threads_found"] == 4
    # Everything that succeeded before the outage came from the cache.
    assert calls["thread_1a2b3c"] == 1
    assert calls["search_best_food_spots_in_indiranagar"] == 1
    assert calls["thread_1g7h8i"] == 7
