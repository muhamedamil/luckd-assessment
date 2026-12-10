"""Persistence for evaluations: the only module that writes SQL for that table."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

ACTIVE_EVALUATION_STATUSES = ("queued", "running", "paused")

_COLUMNS = (
    "id, status, queue_seq, status_note, resume_at, created_at, started_at,"
    " finished_at, report"
)


@dataclass(frozen=True)
class Evaluation:
    """One "Run evaluation" request and, once done, its report."""

    id: UUID
    status: str
    # Place in the queue shared with searches.
    queue_seq: int
    status_note: str | None
    resume_at: datetime | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    report: dict[str, Any] | None


class EvaluationRepository:
    """Reads and writes `evaluations`."""

    def __init__(self, pool: ConnectionPool) -> None:
        self._pool = pool

    def create(self, created_at: datetime) -> Evaluation:
        """Queue a new evaluation behind everything already queued."""
        evaluation = self._fetch_one(
            "insert into evaluations (status, created_at) values ('queued', %s)"
            f" returning {_COLUMNS}",
            (created_at,),
        )
        if evaluation is None:
            raise RuntimeError("Insert into evaluations returned no row")
        return evaluation

    def active(self) -> Evaluation | None:
        """Return the evaluation queued, running or paused, if any."""
        return self._fetch_one(
            f"select {_COLUMNS} from evaluations"
            " where status in ('queued', 'running', 'paused')"
            " order by queue_seq limit 1",
            (),
        )

    def latest(self) -> Evaluation | None:
        """Return the most recently requested evaluation."""
        return self._fetch_one(
            f"select {_COLUMNS} from evaluations order by queue_seq desc limit 1", ()
        )

    def next_to_process(self) -> Evaluation | None:
        """Return the running evaluation, else the first queued one."""
        return self._fetch_one(
            f"select {_COLUMNS} from evaluations"
            " where status in ('running', 'queued')"
            " order by (status = 'running') desc, queue_seq asc limit 1",
            (),
        )

    def mark_running(self, evaluation_id: UUID, started_at: datetime) -> None:
        """Move a queued evaluation to running."""
        self._execute(
            "update evaluations set status = 'running',"
            " started_at = coalesce(started_at, %s), status_note = null"
            " where id = %s and status = 'queued'",
            (started_at, evaluation_id),
        )

    def mark_paused(self, evaluation_id: UUID, note: str, resume_at: datetime) -> None:
        """Pause a running evaluation until `resume_at`."""
        self._execute(
            "update evaluations set status = 'paused', status_note = %s,"
            " resume_at = %s where id = %s and status = 'running'",
            (note, resume_at, evaluation_id),
        )

    def resume_due(self, now: datetime) -> list[UUID]:
        """Set paused evaluations whose resume time has passed back to running."""
        with self._pool.connection() as conn:
            rows = conn.execute(
                "update evaluations set status = 'running', status_note = null,"
                " resume_at = null"
                " where status = 'paused' and resume_at <= %s returning id",
                (now,),
            ).fetchall()
        return [row[0] for row in rows]

    def has_paused(self) -> bool:
        """Return whether an evaluation is paused, which holds the queue."""
        with self._pool.connection() as conn:
            row = conn.execute(
                "select exists (select 1 from evaluations where status = 'paused')"
            ).fetchone()
        return bool(row and row[0])

    def mark_completed(
        self, evaluation_id: UUID, report: dict[str, Any], finished_at: datetime
    ) -> None:
        """Store the report and finish the evaluation."""
        self._execute(
            "update evaluations set status = 'completed', report = %s,"
            " finished_at = %s, status_note = null where id = %s",
            (Jsonb(report), finished_at, evaluation_id),
        )

    def mark_failed(
        self, evaluation_id: UUID, note: str, finished_at: datetime
    ) -> None:
        """Finish the evaluation with a plain note saying why it stopped."""
        self._execute(
            "update evaluations set status = 'failed', status_note = %s,"
            " finished_at = %s where id = %s",
            (note, finished_at, evaluation_id),
        )

    def _fetch_one(self, sql: str, params: tuple[Any, ...]) -> Evaluation | None:
        with self._pool.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
            row = cur.execute(sql, params).fetchone()
        return Evaluation(**row) if row is not None else None

    def _execute(self, sql: str, params: tuple[Any, ...]) -> None:
        with self._pool.connection() as conn:
            conn.execute(sql, params)
