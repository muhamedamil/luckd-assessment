"""Persistence for which query found which thread in a search's broad pass."""

from dataclasses import dataclass
from uuid import UUID

from psycopg_pool import ConnectionPool


@dataclass(frozen=True)
class ThreadFound:
    """One query finding one thread, at `query_rank` (from 1) in its results."""

    thread_id: str
    query: str
    query_rank: int


class SearchThreadRepository:
    """Reads and writes `search_threads` through a connection pool."""

    def __init__(self, pool: ConnectionPool) -> None:
        self._pool = pool

    def record(self, search_id: UUID, found: list[ThreadFound]) -> None:
        """Store the broad pass's kept threads; repeating it changes nothing."""
        with (
            self._pool.connection() as conn,
            conn.transaction(),
            conn.cursor() as cur,
        ):
            cur.executemany(
                "insert into search_threads (search_id, thread_id, query, query_rank)"
                " values (%s, %s, %s, %s) on conflict do nothing",
                [(search_id, f.thread_id, f.query, f.query_rank) for f in found],
            )

    def thread_ids(self, search_id: UUID) -> list[str]:
        """Return the ids of the threads the broad pass kept, in id order."""
        with self._pool.connection() as conn:
            rows = conn.execute(
                "select distinct thread_id from search_threads where search_id = %s"
                " order by thread_id",
                (search_id,),
            ).fetchall()
        return [row[0] for row in rows]

    def threads_per_query(self, search_id: UUID) -> dict[str, int]:
        """Return how many kept threads each query found."""
        with self._pool.connection() as conn:
            rows = conn.execute(
                "select query, count(*) from search_threads where search_id = %s"
                " group by query",
                (search_id,),
            ).fetchall()
        return {row[0]: int(row[1]) for row in rows}
