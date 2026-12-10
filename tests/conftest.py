"""Seam 1 harness: the real HTTP API against a disposable Docker Postgres.

Start the database with `docker compose up -d` and set `TEST_DATABASE_URL`
(see `.env.example`). Without it, the API-level tests are skipped.
"""

import os
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass

import psycopg
import pytest
from dotenv import load_dotenv
from fastapi.testclient import TestClient
from psycopg.conninfo import conninfo_to_dict

from backend.app import create_app
from backend.pipeline import Stage
from backend.settings import Settings, load_settings
from backend.worker import Worker
from tests.fakes import FakeClock
from tests.gemini_fixtures import FakeGeminiClient
from tests.instagram_fixtures import FakeApifyClient
from tests.reddit_fixtures import FakeRedditClient

load_dotenv()
# Tests never reach Apify: every scrape is a paid run on the real account.
os.environ["APIFY_TOKEN"] = ""
# S5 hashes author handles with this salt; tests never need the real one.
if not os.environ.get("AUTHOR_HASH_SALT"):
    os.environ["AUTHOR_HASH_SALT"] = "test-salt"

_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


@pytest.fixture(scope="session")
def test_database_url() -> str:
    """Return the test database URL after resetting it to an empty schema."""
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL is not set; run `docker compose up -d`.")
    # The reset below drops every table, so refuse anything but a local database.
    host = conninfo_to_dict(url).get("host")
    if host not in _LOCAL_HOSTS:
        pytest.exit(
            f"TEST_DATABASE_URL must point at the local Docker database, not {host!r}."
        )
    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute("drop schema public cascade")
        conn.execute("create schema public")
    return url


@dataclass
class Harness:
    """What an API-level test drives: the HTTP client, the worker and time.

    `ai`, `reddit` and `apify` are the fakes behind the real stages.
    """

    client: TestClient
    worker: Worker
    clock: FakeClock
    ai: FakeGeminiClient
    reddit: FakeRedditClient
    apify: FakeApifyClient


_TABLES_TO_EMPTY = (
    "evaluations",
    "mentions",
    "search_frozen",
    "search_candidates",
    "restaurants",
    "search_threads",
    "searches",
    "budget_usage",
    "api_cache",
)

StartApp = Callable[..., AbstractContextManager[Harness]]


@pytest.fixture
def empty_database(test_database_url: str) -> str:
    """Empty every data table so each test starts from nothing."""
    with psycopg.connect(test_database_url, autocommit=True) as conn:
        for table in _TABLES_TO_EMPTY:
            conn.execute(
                f"do $$ begin if to_regclass('public.{table}') is not null then"
                f" truncate {table} cascade; end if; end $$"
            )
    return test_database_url


@pytest.fixture
def start_app(empty_database: str) -> StartApp:
    """Start the app on demand; starting it twice simulates a restart.

    Pass `stages` to replace the pipeline, `settings` to change caps,
    `clock` to share time across restarts and `ai` to choose what the fake
    Gemini answers (an in-scope question by default), `reddit` to
    control the fake Reddit and `apify` the fake Apify (no posts by
    default; the real one is never used). The database is not emptied between starts
    within one test.
    """

    @contextmanager
    def start(
        clock: FakeClock | None = None,
        stages: list[Stage] | None = None,
        settings: Settings | None = None,
        ai: FakeGeminiClient | None = None,
        reddit: FakeRedditClient | None = None,
        apify: FakeApifyClient | None = None,
    ) -> Iterator[Harness]:
        resolved_clock = clock or FakeClock()
        resolved_ai = ai or FakeGeminiClient("check_in_scope")
        resolved_reddit = reddit or FakeRedditClient()
        resolved_apify = apify or FakeApifyClient()
        app = create_app(
            settings=settings or _test_settings(empty_database),
            clock=resolved_clock,
            stages=stages,
            start_worker=False,
            ai_client=resolved_ai,
            reddit_client=resolved_reddit,
            apify_client=resolved_apify,
        )
        with TestClient(app) as client:
            yield Harness(
                client=client,
                worker=app.state.worker,
                clock=resolved_clock,
                ai=resolved_ai,
                reddit=resolved_reddit,
                apify=resolved_apify,
            )

    return start


def _test_settings(database_url: str) -> Settings:
    """Load the real settings against the test database."""
    return load_settings(database_url=database_url)


@pytest.fixture
def harness(start_app: StartApp) -> Iterator[Harness]:
    """Start the app with the default stages, a fake clock and no thread."""
    with start_app() as started:
        yield started
