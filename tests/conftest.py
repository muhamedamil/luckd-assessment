"""Seam 1 harness: the real HTTP API against a disposable Docker Postgres.

Start the database with `docker compose up -d` and set `TEST_DATABASE_URL`
(see `.env.example`). Without it, the API-level tests are skipped.
"""

import os
from collections.abc import Iterator
from dataclasses import dataclass

import psycopg
import pytest
from dotenv import load_dotenv
from fastapi.testclient import TestClient
from psycopg.conninfo import conninfo_to_dict

from backend.app import create_app
from backend.settings import load_settings
from backend.worker import Worker
from tests.fakes import FakeClock

load_dotenv()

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
    """What an API-level test drives: the HTTP client, the worker and time."""

    client: TestClient
    worker: Worker
    clock: FakeClock


@pytest.fixture
def harness(test_database_url: str) -> Iterator[Harness]:
    """Start the app with a fake clock and no background thread."""
    with psycopg.connect(test_database_url, autocommit=True) as conn:
        conn.execute(
            "do $$ begin"
            " if to_regclass('public.searches') is not null then"
            " truncate searches; end if; end $$"
        )
    clock = FakeClock()
    app = create_app(
        settings=load_settings(database_url=test_database_url),
        clock=clock,
        start_worker=False,
    )
    with TestClient(app) as client:
        yield Harness(client=client, worker=app.state.worker, clock=clock)
