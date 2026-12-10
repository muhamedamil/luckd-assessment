"""Seam 1: S5's Instagram pass through the API, with a fake Apify."""

from dataclasses import replace
from typing import Any

from fastapi.testclient import TestClient

from backend.settings import Settings, load_settings
from backend.stages.instagram_pass import FAILED_NOTE
from backend.worker import Worker
from tests.conftest import StartApp
from tests.instagram_fixtures import FakeApifyClient, pilot_items

QUESTION = "best food spots in Indiranagar"


def _settings(database_url: str, per_search_cap: float = 0.50) -> Settings:
    """Real settings with a (fake) token, so the pass runs against the fake."""
    settings = load_settings(database_url=database_url)
    apify = replace(settings.services["apify"], per_search_cap=per_search_cap)
    return replace(
        settings,
        instagram=replace(settings.instagram, apify_token="test-token"),
        services={**settings.services, "apify": apify},
    )


def _run_search(client: TestClient, worker: Worker) -> dict[str, Any]:
    search_id = client.post("/api/searches", json={"query": QUESTION}).json()[
        "search_id"
    ]
    worker.run_until_idle()
    return client.get(f"/api/searches/{search_id}").json()


def _coverage(search: dict[str, Any]) -> dict[str, str]:
    return {
        row["name"]: row["instagram_coverage"]
        for row in search["result_snapshot"]["restaurants"]
    }


def _platforms(client: TestClient, search: dict[str, Any]) -> set[str]:
    return {
        mention["platform"]
        for restaurant in search["frozen_list"]
        for mention in client.get(
            f"/api/searches/{search['id']}/restaurants/{restaurant['restaurant_id']}"
        ).json()["mentions"]
    }


def test_instagram_failure_finishes_the_search_with_coverage_none(
    start_app: StartApp, empty_database: str
) -> None:
    apify = FakeApifyClient(fail=True)
    with start_app(settings=_settings(empty_database), apify=apify) as app:
        search = _run_search(app.client, app.worker)

        assert search["status"] == "completed"
        assert search["outcome"] == "results"
        assert len(apify.requests) == 1
        assert set(_coverage(search).values()) == {"none"}
        assert search["counts"]["instagram"]["note"] == FAILED_NOTE
        assert _platforms(app.client, search) == {"reddit"}


def test_one_capped_scrape_covers_the_top_ten_restaurants(
    start_app: StartApp, empty_database: str
) -> None:
    apify = FakeApifyClient(items=pilot_items())
    with start_app(settings=_settings(empty_database), apify=apify) as app:
        search = _run_search(app.client, app.worker)

        assert search["outcome"] == "results"
        (request,) = apify.requests
        assert len(request.hashtags) == 10
        assert request.posts_per_hashtag == 15
        assert request.max_charge_usd <= 0.50
        assert "instagram" in _platforms(app.client, search)
        top_ten = {r["name"] for r in search["frozen_list"][:10]}
        for name, coverage in _coverage(search).items():
            assert coverage == ("full" if name in top_ten else "none")
        assert search["counts"]["instagram"]["build"] == "0.0.776"
        # The run's spending limit, not the fake's reported cost.
        assert search["counts"]["instagram"]["charged_usd"] == request.max_charge_usd
        usage = app.client.get("/api/status").json()
        assert any(
            service["service"] == "apify" and service["used"] > 0
            for service in usage["services"]
        )


def test_a_spent_apify_cap_skips_instagram_and_the_search_still_finishes(
    start_app: StartApp, empty_database: str
) -> None:
    apify = FakeApifyClient(items=pilot_items())
    settings = _settings(empty_database, per_search_cap=0.01)
    with start_app(settings=settings, apify=apify) as app:
        search = _run_search(app.client, app.worker)

        assert search["outcome"] == "results"
        assert apify.requests == []
        assert set(_coverage(search).values()) == {"none"}
        assert "cap" in search["counts"]["instagram"]["note"]


def test_a_reused_restaurant_without_instagram_gets_it_on_the_next_search(
    start_app: StartApp, empty_database: str
) -> None:
    apify = FakeApifyClient(items=pilot_items(), fail=True)
    with start_app(settings=_settings(empty_database), apify=apify) as app:
        first = _run_search(app.client, app.worker)
        apify.fail = False
        again = app.client.post(f"/api/searches/{first['id']}/run-again").json()
        app.worker.run_until_idle()
        second = app.client.get(f"/api/searches/{again['search_id']}").json()
        second_platforms = _platforms(app.client, second)
        third_id = app.client.post(f"/api/searches/{second['id']}/run-again").json()[
            "search_id"
        ]
        app.worker.run_until_idle()
        third = app.client.get(f"/api/searches/{third_id}").json()
        first_after = app.client.get(f"/api/searches/{first['id']}").json()

    frozen = [r["name"] for r in second["frozen_list"]]
    assert second["counts"]["restaurants_reused"] == 18
    # Reddit is reused, but the top 10 had no Instagram, so they get it now.
    assert len(apify.requests[1].hashtags) == 10
    assert "instagram" in second_platforms
    for name, coverage in _coverage(second).items():
        assert coverage == ("full" if name in frozen[:10] else "none")
    # The next search covers only the 8 still without Instagram.
    assert len(apify.requests[2].hashtags) == 8
    assert set(_coverage(third).values()) == {"full"}
    # A finished search keeps its own snapshot.
    assert set(_coverage(first_after).values()) == {"none"}
