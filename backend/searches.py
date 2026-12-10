"""Persistence for searches: the only module that writes SQL for that table."""

import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

ACTIVE_STATUSES = ("queued", "running", "paused")

# A completed search this recent is reopened instead of running again.
REUSE_WINDOW = timedelta(days=7)

CANCELLED_NOTE = "You cancelled this search. Anything it collected before that is kept."

_SEARCH_COLUMNS = (
    "id, query, normalized_query, status, outcome, stages_completed, counts,"
    " status_note, resume_at, created_at, queue_seq, started_at, finished_at,"
    " result_snapshot, run_summary, variations"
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
    # Place in the FIFO queue; Retry assigns a new, later one.
    queue_seq: int
    started_at: datetime | None
    finished_at: datetime | None
    result_snapshot: dict[str, Any] | None
    run_summary: dict[str, Any] | None
    # Query variations from stage S1 with the model and prompt version.
    variations: dict[str, Any] | None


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

    def find_reusable(self, query: str, now: datetime) -> Search | None:
        """Return the newest completed search of the same question, if recent.

        Questions match after normalization; only searches that finished
        within `REUSE_WINDOW` of `now` count.
        """
        return self._fetch_one(
            f"select {_SEARCH_COLUMNS} from searches"
            " where normalized_query = %s and status = 'completed'"
            " and finished_at >= %s"
            " order by finished_at desc limit 1",
            (normalize_query(query), now - REUSE_WINDOW),
        )

    def queue_position(self, search: Search) -> int | None:
        """Return how many searches are ahead of a queued one, else None.

        The running or paused search counts as ahead, as does every search
        that joined the queue earlier.
        """
        if search.status != "queued":
            return None
        return self.count_ahead(search.queue_seq)

    def count_ahead(self, queue_seq: int) -> int:
        """Return how many searches go before queue place `queue_seq`.

        The running or paused search, and every search queued earlier.
        """
        with self._pool.connection() as conn:
            row = conn.execute(
                "select count(*) from searches"
                " where status in ('running', 'paused')"
                " or (status = 'queued' and queue_seq < %s)",
                (queue_seq,),
            ).fetchone()
        return int(row[0]) if row is not None else 0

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
            " order by (status = 'running') desc, queue_seq asc limit 1",
            (),
        )

    def mark_running(self, search_id: UUID, started_at: datetime) -> None:
        """Move a queued search to running."""
        self._execute(
            "update searches set status = 'running',"
            " started_at = coalesce(started_at, %s), status_note = null"
            " where id = %s and status = 'queued'",
            (started_at, search_id),
        )

    def record_stage(
        self,
        search_id: UUID,
        stages_completed: int,
        counts: dict[str, Any],
        variations: dict[str, Any] | None = None,
    ) -> None:
        """Persist progress after a stage so a restart resumes from here.

        `variations` is saved in the same statement when the stage produced
        them, so a resumed run never sees the stage done without them.
        """
        self._execute(
            "update searches set stages_completed = %s, counts = %s,"
            " variations = coalesce(%s, variations) where id = %s",
            (stages_completed, Jsonb(counts), _jsonb_or_none(variations), search_id),
        )

    def record_counts(self, search_id: UUID, counts: dict[str, Any]) -> None:
        """Persist live counts in the middle of a stage."""
        self._execute(
            "update searches set counts = %s where id = %s",
            (Jsonb(counts), search_id),
        )

    def mark_paused(self, search_id: UUID, note: str, resume_at: datetime) -> bool:
        """Pause a running search until `resume_at`, keeping its progress.

        Returns False if the search was no longer running (cancelled).
        """
        return self._execute(
            "update searches set status = 'paused', status_note = %s,"
            " resume_at = %s where id = %s and status = 'running'",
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
        note: str | None = None,
        variations: dict[str, Any] | None = None,
    ) -> bool:
        """Record the final stage and finish the search in one update.

        Doing both in a single statement means a crash can never leave a
        search running with no stages left to run. `note` is shown with
        the outcome (the polite reply to an out-of-scope question).
        Returns False if the search was no longer running (cancelled).
        """
        return self._execute(
            "update searches set status = 'completed', stages_completed = %s,"
            " counts = %s, outcome = %s, finished_at = %s, result_snapshot = %s,"
            " run_summary = %s, status_note = %s,"
            " variations = coalesce(%s, variations)"
            " where id = %s and status = 'running'",
            (
                stages_completed,
                Jsonb(counts),
                outcome,
                finished_at,
                _jsonb_or_none(result_snapshot),
                _jsonb_or_none(run_summary),
                note,
                _jsonb_or_none(variations),
                search_id,
            ),
        )

    def mark_failed(self, search_id: UUID, note: str, finished_at: datetime) -> bool:
        """Stop a running search with a plain-language failure note.

        Returns False if the search was no longer running (cancelled).
        """
        return self._execute(
            "update searches set status = 'failed', status_note = %s,"
            " finished_at = %s where id = %s and status = 'running'",
            (note, finished_at, search_id),
        )

    def cancel(self, search_id: UUID, now: datetime) -> Search | None:
        """Cancel a queued, running or paused search, keeping its progress.

        Returns the cancelled search, or None if it was not active.
        """
        return self._fetch_one(
            "update searches set status = 'cancelled', status_note = %s,"
            " resume_at = null, finished_at = %s"
            " where id = %s and status in ('queued', 'running', 'paused')"
            f" returning {_SEARCH_COLUMNS}",
            (CANCELLED_NOTE, now, search_id),
        )

    def is_cancelled(self, search_id: UUID) -> bool:
        """Return whether the search has been cancelled."""
        with self._pool.connection() as conn:
            row = conn.execute(
                "select status = 'cancelled' from searches where id = %s",
                (search_id,),
            ).fetchone()
        return bool(row and row[0])

    def requeue_failed(self, search_id: UUID) -> Search | None:
        """Put a failed search back at the end of the queue.

        Its completed stages and counts are kept, so the run continues
        from the last completed stage. Returns None if it had not failed.
        """
        return self._fetch_one(
            "update searches set status = 'queued', status_note = null,"
            " finished_at = null,"
            " queue_seq = nextval(pg_get_serial_sequence('searches', 'queue_seq'))"
            f" where id = %s and status = 'failed' returning {_SEARCH_COLUMNS}",
            (search_id,),
        )

    def _fetch_one(self, sql: str, params: tuple[Any, ...]) -> Search | None:
        with self._pool.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
            cur.execute(sql, params)
            row = cur.fetchone()
            return Search(**row) if row is not None else None

    def _execute(self, sql: str, params: tuple[Any, ...]) -> bool:
        """Run one statement; return whether it changed any row."""
        with self._pool.connection() as conn:
            return conn.execute(sql, params).rowcount > 0


def _jsonb_or_none(value: dict[str, Any] | None) -> Jsonb | None:
    return Jsonb(value) if value is not None else None
