"""Persistence for the restaurants S3 found in a search's threads."""

from uuid import UUID

from psycopg_pool import ConnectionPool

from backend.discovery.ranking import Candidate


class SearchCandidateRepository:
    """Reads and writes `search_candidates` through a connection pool."""

    def __init__(self, pool: ConnectionPool) -> None:
        self._pool = pool

    def replace(
        self,
        search_id: UUID,
        candidates: list[Candidate],
        model: str,
        prompt_versions: list[str],
    ) -> None:
        """Store a search's ranked candidates in place of any earlier ones."""
        with (
            self._pool.connection() as conn,
            conn.transaction(),
            conn.cursor() as cur,
        ):
            cur.execute(
                "delete from search_candidates where search_id = %s", (search_id,)
            )
            cur.executemany(
                "insert into search_candidates (search_id, position, name, aliases,"
                " area, restaurant_id, thread_ids, author_count, upvotes, model,"
                " prompt_versions) values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                [
                    (
                        search_id,
                        position,
                        c.name,
                        list(c.aliases),
                        c.area,
                        c.restaurant_id,
                        list(c.thread_ids),
                        c.authors,
                        c.upvotes,
                        model,
                        prompt_versions,
                    )
                    for position, c in enumerate(candidates, start=1)
                ],
            )

    def ranked(self, search_id: UUID) -> list[Candidate]:
        """Return a search's candidates in the order they were stored."""
        with self._pool.connection() as conn:
            rows = conn.execute(
                "select name, aliases, area, restaurant_id, thread_ids,"
                " author_count, upvotes from search_candidates"
                " where search_id = %s order by position",
                (search_id,),
            ).fetchall()
        return [
            Candidate(
                name=row[0],
                aliases=tuple(row[1]),
                area=row[2],
                restaurant_id=row[3],
                thread_ids=tuple(row[4]),
                authors=row[5],
                upvotes=row[6],
            )
            for row in rows
        ]
