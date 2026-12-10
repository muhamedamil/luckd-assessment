"""S5 through the API: mentions collected by name, reuse and the evidence."""

import json
from collections import Counter
from dataclasses import replace
from typing import Any

import psycopg
from fastapi.testclient import TestClient

from backend.settings import load_settings
from backend.worker import Worker
from tests.conftest import StartApp
from tests.reddit_fixtures import FIXTURES_DIR, FakeRedditClient, is_name_search

QUESTION = "best food spots in Indiranagar"


def _run_search(client: TestClient, worker: Worker) -> dict[str, Any]:
    search_id = client.post("/api/searches", json={"query": QUESTION}).json()[
        "search_id"
    ]
    worker.run_until_idle()
    return client.get(f"/api/searches/{search_id}").json()


def _evidence(client: TestClient, search: dict[str, Any]) -> dict[str, list[dict]]:
    """Return each frozen restaurant's mentions, by restaurant name."""
    return {
        restaurant["name"]: client.get(
            f"/api/searches/{search['id']}/restaurants/{restaurant['restaurant_id']}"
        ).json()["mentions"]
        for restaurant in search["frozen_list"]
    }


def _name_searches(reddit: FakeRedditClient) -> list[str]:
    return [
        str(params["q"])
        for path, params in reddit.requests
        if path.endswith("/search") and is_name_search(params)
    ]


def _recorded_author_handles() -> set[str]:
    handles: set[str] = set()
    for fixture in FIXTURES_DIR.glob("*.json"):
        text = fixture.read_text(encoding="utf-8")
        handles.update(
            value
            for value in _values_of(json.loads(text), "author")
            if isinstance(value, str)
        )
    return handles - {"[deleted]"}


def _values_of(node: Any, key: str) -> list[Any]:
    if isinstance(node, dict):
        found = [node[key]] if key in node else []
        return found + [v for child in node.values() for v in _values_of(child, key)]
    if isinstance(node, list):
        return [v for child in node for v in _values_of(child, key)]
    return []


def test_each_frozen_restaurant_is_collected_by_name(
    start_app: StartApp, empty_database: str
) -> None:
    with start_app() as app:
        search = _run_search(app.client, app.worker)
        evidence = _evidence(app.client, search)
        queries = _name_searches(app.reddit)

    assert search["outcome"] == "results"
    counts = search["counts"]
    assert counts["restaurants_collected"] == 18
    assert counts["restaurants_reused"] == 0
    assert counts["mentions_collected"] == sum(len(m) for m in evidence.values())
    assert all(evidence.values()), "every frozen restaurant has mentions"

    # At most two name searches per restaurant, each a quoted name; the
    # food qualifier only for one-word names.
    assert len(queries) <= 2 * 18
    assert all(query.startswith('"') for query in queries)
    assert '"Toit" food' in queries
    assert '"Burma Burma"' in queries

    mentions = [mention for found in evidence.values() for mention in found]
    assert len({mention["id"] for mention in mentions}) == len(mentions)
    for mention in mentions:
        assert mention["platform"] == "reddit"
        assert mention["relevant_sentence"] in mention["text"]
        assert mention["url"].startswith("https://www.reddit.com/r/")
    comment = next(m for m in evidence["Toit"] if m["source_type"] == "comment")
    assert comment["parent_context"]

    # Authors are stored only as salted hashes.
    handles = _recorded_author_handles()
    with psycopg.connect(empty_database, autocommit=True) as conn:
        stored = conn.execute("select author_hash from mentions").fetchall()
    hashes = {row[0] for row in stored if row[0] is not None}
    assert hashes and not hashes & handles
    assert not any(handle in json.dumps(evidence) for handle in handles)


def test_a_restaurant_collected_by_an_earlier_search_is_reused(
    start_app: StartApp, empty_database: str
) -> None:
    with start_app() as app:
        first = _run_search(app.client, app.worker)
        # Forget every cached response: a reused restaurant must make no
        # Reddit request because it is reused, not because it is cached.
        with psycopg.connect(empty_database, autocommit=True) as conn:
            conn.execute("truncate api_cache")
        name_searches_before = len(_name_searches(app.reddit))
        thread_fetches_before = Counter(
            path for path, _ in app.reddit.requests if path.startswith("comments/")
        )
        again = app.client.post(f"/api/searches/{first['id']}/run-again").json()
        app.worker.run_until_idle()
        second = app.client.get(f"/api/searches/{again['search_id']}").json()
        name_searches_after = len(_name_searches(app.reddit))
        thread_fetches_after = Counter(
            path for path, _ in app.reddit.requests if path.startswith("comments/")
        )
        first_evidence = _evidence(app.client, first)
        second_evidence = _evidence(app.client, second)

    assert second["outcome"] == "results"
    assert second["counts"]["restaurants_reused"] == 18
    assert second["counts"]["restaurants_collected"] == 0
    assert (
        second["counts"]["mentions_collected"] == first["counts"]["mentions_collected"]
    )
    assert name_searches_after == name_searches_before
    # Only the broad pass fetched threads again (its cache was emptied).
    fetched_again = thread_fetches_after - thread_fetches_before
    assert sum(fetched_again.values()) == first["counts"]["threads_found"]
    assert second_evidence == first_evidence


def test_after_the_reuse_window_a_restaurant_is_collected_afresh(
    start_app: StartApp,
) -> None:
    with start_app() as app:
        first = _run_search(app.client, app.worker)
        name_searches_before = len(_name_searches(app.reddit))
        app.clock.advance(days=8)
        again = app.client.post(f"/api/searches/{first['id']}/run-again").json()
        app.worker.run_until_idle()
        second = app.client.get(f"/api/searches/{again['search_id']}").json()
        name_searches_after = len(_name_searches(app.reddit))
        first_evidence = _evidence(app.client, first)

    assert second["counts"]["restaurants_reused"] == 0
    assert second["counts"]["restaurants_collected"] == 18
    # Stale cached answers were not reused: Reddit was asked again.
    assert name_searches_after == 2 * name_searches_before
    # The earlier search still shows the evidence it finished with.
    assert (
        sum(len(m) for m in first_evidence.values())
        == (first["counts"]["mentions_collected"])
    )


def test_evidence_needs_a_restaurant_of_that_search(start_app: StartApp) -> None:
    with start_app() as app:
        search = _run_search(app.client, app.worker)
        other = "00000000-0000-0000-0000-000000000000"
        missing_restaurant = app.client.get(
            f"/api/searches/{search['id']}/restaurants/{other}"
        )
        missing_search = app.client.get(
            f"/api/searches/{other}/restaurants/"
            f"{search['frozen_list'][0]['restaurant_id']}"
        )

    assert missing_restaurant.status_code == 404
    assert missing_search.status_code == 404


def test_without_an_author_salt_the_search_fails_plainly(
    start_app: StartApp, empty_database: str
) -> None:
    settings = replace(
        load_settings(database_url=empty_database),
        stub_stage_seconds=0,
        author_hash_salt=None,
    )
    with start_app(settings=settings) as app:
        search = _run_search(app.client, app.worker)

    assert search["status"] == "failed"
    assert search["stages_completed"] == 4
    assert "AUTHOR_HASH_SALT" in search["status_note"]
