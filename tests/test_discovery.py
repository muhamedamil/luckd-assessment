"""S3 and S4 through the API: names found, the frozen list and thin discussion."""

from dataclasses import replace
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from backend.settings import Settings, load_settings
from backend.worker import Worker
from tests.conftest import StartApp

QUESTION = "best food spots in Indiranagar"


def _settings_keeping(database_url: str, threads: int) -> Settings:
    settings = load_settings(database_url=database_url)
    return replace(
        settings,
        reddit=replace(settings.reddit, broad_pass_threads=threads),
    )


def _run_search(
    client: TestClient, worker: Worker, question: str = QUESTION
) -> dict[str, Any]:
    search_id = client.post("/api/searches", json={"query": question}).json()[
        "search_id"
    ]
    worker.run_until_idle()
    return client.get(f"/api/searches/{search_id}").json()


def test_the_most_discussed_restaurants_are_frozen(start_app: StartApp) -> None:
    with start_app() as app:
        search = _run_search(app.client, app.worker)

    frozen = search["frozen_list"]
    assert search["status"] == "completed"
    assert search["outcome"] == "results"
    assert search["counts"]["restaurants_qualifying"] == 20
    assert search["counts"]["restaurants_frozen"] == 18
    assert search["counts"]["names_found"] == 115
    assert [r["rank"] for r in frozen] == list(range(1, 19))
    # Ranked by threads, then authors, then upvotes, and all qualify.
    order = [(-r["threads"], -r["authors"], -r["upvotes"]) for r in frozen]
    assert order == sorted(order)
    assert all(r["threads"] >= 2 and r["authors"] >= 2 for r in frozen)
    assert frozen[0]["name"] == "Rameshwaram Cafe"
    names = [r["name"] for r in frozen]
    # "umesh" and "Umesh Refreshment" merged into one restaurant.
    assert names.count("Umesh Refreshments") == 1
    assert not any(name.casefold() == "umesh" for name in names)
    # A dish ("Filter coffee") never becomes a restaurant.
    assert "Filter coffee" not in names
    assert "The Filter Coffee" in names
    # Every frozen restaurant reaches the snapshot, scored or not.
    snapshot_ids = {r["id"] for r in search["result_snapshot"]["restaurants"]}
    assert snapshot_ids == {r["restaurant_id"] for r in frozen}


def test_names_are_read_from_cached_threads_with_few_ai_calls(
    start_app: StartApp,
) -> None:
    with start_app() as app:
        search_id = app.client.post("/api/searches", json={"query": QUESTION}).json()[
            "search_id"
        ]
        for _ in range(2):  # S1 and S2
            app.worker.process_one_step()
        reddit_calls_after_broad_pass = app.reddit.calls
        for _ in range(2):  # S3 and S4
            app.worker.process_one_step()
        reddit_calls_after_freeze = app.reddit.calls
        app.worker.run_until_idle()
        search = app.client.get(f"/api/searches/{search_id}").json()

    assert search["outcome"] == "results"
    assert reddit_calls_after_freeze == reddit_calls_after_broad_pass
    assert app.ai.calls_by_prompt["extract_names"] == 1
    assert app.ai.calls_by_prompt["disambiguate_names"] == 1


def test_too_little_discussion_completes_as_not_enough_discussion(
    start_app: StartApp, empty_database: str
) -> None:
    # One thread: no restaurant can be discussed in two.
    with start_app(settings=_settings_keeping(empty_database, threads=1)) as app:
        search = _run_search(app.client, app.worker)

    assert search["status"] == "completed"
    assert search["outcome"] == "not_enough_discussion"
    assert search["stages_completed"] == 4
    assert "broader area or cuisine" in search["status_note"]
    assert search["frozen_list"] == []
    candidates = search["result_snapshot"]["candidates"]
    assert candidates
    assert not any(candidate["qualifies"] for candidate in candidates)
    assert all(candidate["threads"] == 1 for candidate in candidates)


def test_restaurants_are_shared_and_a_frozen_list_never_changes(
    start_app: StartApp, empty_database: str
) -> None:
    with start_app() as app:
        first = _run_search(app.client, app.worker)
        again = app.client.post(f"/api/searches/{first['id']}/run-again").json()
        app.worker.run_until_idle()
        second = app.client.get(f"/api/searches/{again['search_id']}").json()
        first_after = app.client.get(f"/api/searches/{first['id']}").json()

    assert first_after["frozen_list"] == first["frozen_list"]
    assert [r["restaurant_id"] for r in second["frozen_list"]] == [
        r["restaurant_id"] for r in first["frozen_list"]
    ]
    with psycopg.connect(empty_database, autocommit=True) as conn:
        restaurants = conn.execute("select count(*) from restaurants").fetchone()
        aliases = conn.execute(
            "select aliases from restaurants where name = 'Umesh Refreshments'"
        ).fetchone()
        assert restaurants is not None and restaurants[0] == 18
        assert aliases is not None
        assert {"umesh", "Umesh Refreshment", "Umesh Refreshments"} <= set(aliases[0])
        with pytest.raises(psycopg.errors.RaiseException):
            conn.execute("update search_frozen set rank = rank + 100")
