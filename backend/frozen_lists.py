"""Persistence for each search's frozen list, which never changes once written."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from psycopg_pool import ConnectionPool


@dataclass(frozen=True)
class FrozenEntry:
    """One restaurant of a frozen list with the stats it was chosen by."""

    rank: int
    restaurant_id: UUID
    threads: int
    authors: int
    upvotes: int


@dataclass(frozen=True)
class FrozenRestaurant:
    """A frozen-list entry with the restaurant's name and area, for display."""

    rank: int
    restaurant_id: UUID
    name: str
    area: str | None
    threads: int
    authors: int
    upvotes: int
    # `full`, `partial` or `none`, from the restaurant's latest collection.
    instagram_coverage: str


class FrozenListRepository:
    """Writes a search's frozen list once and reads it back."""

    def __init__(self, pool: ConnectionPool) -> None:
        self._pool = pool

    def freeze(
        self, search_id: UUID, entries: list[FrozenEntry], frozen_at: datetime
    ) -> None:
        """Write the frozen list unless the search already has one.

        Running S4 again (after a restart) keeps the first list as it was.
        """
        with (
            self._pool.connection() as conn,
            conn.transaction(),
            conn.cursor() as cur,
        ):
            cur.execute(
                "select exists (select 1 from search_frozen where search_id = %s)",
                (search_id,),
            )
            row = cur.fetchone()
            if row is not None and row[0]:
                return
            cur.executemany(
                "insert into search_frozen (search_id, rank, restaurant_id,"
                " thread_count, author_count, upvotes, frozen_at)"
                " values (%s, %s, %s, %s, %s, %s, %s)",
                [
                    (
                        search_id,
                        entry.rank,
                        entry.restaurant_id,
                        entry.threads,
                        entry.authors,
                        entry.upvotes,
                        frozen_at,
                    )
                    for entry in entries
                ],
            )

    def frozen_list(self, search_id: UUID) -> list[FrozenRestaurant]:
        """Return the search's frozen list in rank order; empty if none."""
        with self._pool.connection() as conn:
            rows = conn.execute(
                "select f.rank, f.restaurant_id, r.name, r.area, f.thread_count,"
                " f.author_count, f.upvotes, r.instagram_coverage from search_frozen f"
                " join restaurants r on r.id = f.restaurant_id"
                " where f.search_id = %s order by f.rank",
                (search_id,),
            ).fetchall()
        return [FrozenRestaurant(*row) for row in rows]
