"""Persistence for searches: the only module that writes SQL for that table."""

import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

ACTIVE_STATUSES = ("queued", "running", "paused")

_SEARCH_COLUMNS = (
    "id, query, normalized_query, status, outcome, stages_completed, counts,"
    " status_note, resume_at, created_at, started_at, finished_at,"
    " result_snapshot, run_summary"
)


@dataclass(frozen=True)
class Search:
    """One stored search and the state of its run."""

    id: UUID
    query: str
    normalized_query: str
    status: str
    outcome: str | None
    stages_completed: int
    counts: dict[str, Any]
    status_note: str | None
    resume_at: datetime | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    result_snapshot: dict[str, Any] | None
    run_summary: dict[str, Any] | None


def normalize_query(query: str) -> str:
    """Lowercase, trim and collapse inner whitespace so equal questions match."""
    return re.sub(r"\s+", " ", query.strip().lower())


class SearchRepository:
    """Reads and writes searches through a connection pool."""

    def __init__(self, pool: ConnectionPool) -> None:
        self._pool = pool

    def create(self, query: str, created_at: datetime) -> Search:
        """Insert a new queued search."""
        row = self._fetch_one(
            f"insert into searches (query, normalized_query, status, created_at)"
            f" values (%s, %s, 'queued', %s) returning {_SEARCH_COLUMNS}",
            (query, normalize_query(query), created_at),
        )
        if row is None:
            raise RuntimeError("Insert into searches returned no row")
        return row

    def get(self, search_id: UUID) -> Search | None:
        """Return one search, or None if it does not exist."""
        return self._fetch_one(
            f"select {_SEARCH_COLUMNS} from searches where id = %s", (search_id,)
        )

    def list_recent(self, limit: int = 200) -> list[Search]:
        """Return searches newest first, for the sidebar."""
        with self._pool.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                f"select {_SEARCH_COLUMNS} from searches"
                " order by created_at desc limit %s",
                (limit,),
            )
            return [Search(**row) for row in cur.fetchall()]

    def next_to_process(self) -> Search | None:
        """Return the search the worker should advance next.

        A running search always finishes before the next queued one starts,
        which keeps the queue strictly first in, first out.
        """
        return self._fetch_one(
            f"select {_SEARCH_COLUMNS} from searches"
            " where status in ('running', 'queued')"
            " order by (status = 'running') desc, created_at asc limit 1",
            (),
        )

    def mark_running(self, search_id: UUID, started_at: datetime) -> None:
        """Move a queued search to running."""
        self._execute(
            "update searches set status = 'running',"
            " started_at = coalesce(started_at, %s), status_note = null"
            " where id = %s",
            (started_at, search_id),
        )

    def record_stage(
        self, search_id: UUID, stages_completed: int, counts: dict[str, Any]
    ) -> None:
        """Persist progress after a stage so a restart resumes from here."""
        self._execute(
            "update searches set stages_completed = %s, counts = %s where id = %s",
            (stages_completed, Jsonb(counts), search_id),
        )

    def record_counts(self, search_id: UUID, counts: dict[str, Any]) -> None:
        """Persist live counts in the middle of a stage."""
        self._execute(
            "update searches set counts = %s where id = %s",
            (Jsonb(counts), search_id),
        )

    def mark_paused(self, search_id: UUID, note: str, resume_at: datetime) -> None:
        """Pause a running search until `resume_at`, keeping its progress."""
        self._execute(
            "update searches set status = 'paused', status_note = %s,"
            " resume_at = %s where id = %s",
            (note, resume_at, search_id),
        )

    def resume_due(self, now: datetime) -> list[UUID]:
        """Set paused searches whose resume time has passed back to running."""
        with self._pool.connection() as conn:
            rows = conn.execute(
                "update searches set status = 'running', status_note = null,"
                " resume_at = null"
                " where status = 'paused' and resume_at <= %s returning id",
                (now,),
            ).fetchall()
        return [row[0] for row in rows]

    def has_paused(self) -> bool:
        """Return whether any search is paused, which holds the queue."""
        with self._pool.connection() as conn:
            row = conn.execute(
                "select exists (select 1 from searches where status = 'paused')"
            ).fetchone()
        return bool(row and row[0])

    def mark_completed(
        self,
        search_id: UUID,
        stages_completed: int,
        counts: dict[str, Any],
        outcome: str,
        finished_at: datetime,
        result_snapshot: dict[str, Any] | None,
        run_summary: dict[str, Any] | None,
    ) -> None:
        """Record the final stage and finish the search in one update.

        Doing both in a single statement means a crash can never leave a
        search running with no stages left to run.
        """
        self._execute(
            "update searches set status = 'completed', stages_completed = %s,"
            " counts = %s, outcome = %s, finished_at = %s, result_snapshot = %s,"
            " run_summary = %s, status_note = null where id = %s",
            (
                stages_completed,
                Jsonb(counts),
                outcome,
                finished_at,
                Jsonb(result_snapshot) if result_snapshot is not None else None,
                Jsonb(run_summary) if run_summary is not None else None,
                search_id,
            ),
        )

    def mark_failed(self, search_id: UUID, note: str, finished_at: datetime) -> None:
        """Stop a search with a plain-language failure note."""
        self._execute(
            "update searches set status = 'failed', status_note = %s,"
            " finished_at = %s where id = %s",
            (note, finished_at, search_id),
        )

    def _fetch_one(self, sql: str, params: tuple[Any, ...]) -> Search | None:
        with self._pool.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
            cur.execute(sql, params)
            row = cur.fetchone()
            return Search(**row) if row is not None else None

    def _execute(self, sql: str, params: tuple[Any, ...]) -> None:
        with self._pool.connection() as conn:
            conn.execute(sql, params)
