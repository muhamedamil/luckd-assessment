"""Persistence for restaurants, which every search shares."""

from datetime import datetime
from uuid import UUID

from psycopg_pool import ConnectionPool

from backend.discovery.merge import KnownRestaurant
from backend.discovery.names import name_key
from backend.discovery.ranking import Candidate


class RestaurantRepository:
    """Reads and writes `restaurants` through a connection pool."""

    def __init__(self, pool: ConnectionPool) -> None:
        self._pool = pool

    def all_known(self) -> list[KnownRestaurant]:
        """Return every stored restaurant with its aliases."""
        with self._pool.connection() as conn:
            rows = conn.execute(
                "select id, name, aliases from restaurants order by name"
            ).fetchall()
        return [KnownRestaurant(row[0], row[1], tuple(row[2])) for row in rows]

    def save(self, candidate: Candidate, now: datetime) -> UUID:
        """Return the candidate's restaurant id, creating it the first time.

        A restaurant seen before keeps its name and area and gains any new
        aliases. Saving the same candidate again changes nothing.
        """
        aliases = list(candidate.aliases)
        with self._pool.connection() as conn:
            if candidate.restaurant_id is not None:
                row = conn.execute(
                    "update restaurants set aliases = array(select distinct"
                    " unnest(aliases || %s::text[]) order by 1),"
                    " area = coalesce(area, %s)"
                    " where id = %s returning id",
                    (aliases, candidate.area, candidate.restaurant_id),
                ).fetchone()
            else:
                row = conn.execute(
                    "insert into restaurants"
                    " (name, name_key, aliases, area, created_at)"
                    " values (%s, %s, %s, %s, %s)"
                    " on conflict (name_key) do update set aliases = array("
                    "select distinct unnest(restaurants.aliases || excluded.aliases)"
                    " order by 1), area = coalesce(restaurants.area, excluded.area)"
                    " returning id",
                    (
                        candidate.name,
                        name_key(candidate.name),
                        sorted(aliases),
                        candidate.area,
                        now,
                    ),
                ).fetchone()
        if row is None:
            raise RuntimeError(f"restaurant {candidate.restaurant_id} vanished")
        return row[0]
