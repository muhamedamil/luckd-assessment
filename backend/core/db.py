"""Postgres connection pool and startup migrations."""

import logging
from pathlib import Path

from psycopg_pool import ConnectionPool

from backend.settings import Settings

_MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "migrations"

logger = logging.getLogger(__name__)


def open_pool(settings: Settings) -> ConnectionPool:
    """Open a small connection pool and verify the database is reachable.

    Connections are in autocommit mode: a single statement is one round
    trip, not three (BEGIN, statement, COMMIT), which matters when the
    database is a few hundred milliseconds away. Code that needs several
    statements to succeed together opens `conn.transaction()` itself.
    """
    pool = ConnectionPool(
        conninfo=settings.database_url,
        min_size=settings.pool_min_size,
        max_size=settings.pool_max_size,
        kwargs={"autocommit": True},
        open=False,
    )
    pool.open(wait=True, timeout=30)
    return pool


def apply_migrations(pool: ConnectionPool) -> list[str]:
    """Apply pending SQL migrations in filename order and return their names.

    Each migration runs in its own transaction and is recorded in
    `schema_migrations`, so running this again applies nothing new.
    """
    applied_now: list[str] = []
    with pool.connection() as conn:
        conn.execute(
            "create table if not exists schema_migrations ("
            " version text primary key,"
            " applied_at timestamptz not null default now())"
        )
        already_applied = {
            row[0] for row in conn.execute("select version from schema_migrations")
        }
        for migration in sorted(_MIGRATIONS_DIR.glob("*.sql")):
            if migration.name in already_applied:
                continue
            with conn.transaction():
                conn.execute(migration.read_text(encoding="utf-8"))
                conn.execute(
                    "insert into schema_migrations (version) values (%s)",
                    (migration.name,),
                )
            applied_now.append(migration.name)
            logger.info("Applied migration %s", migration.name)
    return applied_now
