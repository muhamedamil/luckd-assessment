"""Persistence for each restaurant's totals, summary and explanation."""

from datetime import datetime
from typing import Any
from uuid import UUID

from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from backend.scoring.aggregate import AspectStats

AspectTotals = dict[str, AspectStats]


class RestaurantScoreRepository:
    """Reads and writes `restaurant_scores`."""

    def __init__(self, pool: ConnectionPool) -> None:
        self._pool = pool

    def save(
        self,
        restaurant_id: UUID,
        stats: AspectTotals,
        search_id: UUID,
        scored_at: datetime,
    ) -> None:
        """Store a restaurant's totals, replacing any earlier ones."""
        with self._pool.connection() as conn:
            conn.execute(
                "insert into restaurant_scores"
                " (restaurant_id, stats, scored_by_search, scored_at)"
                " values (%s, %s, %s, %s) on conflict (restaurant_id) do update"
                " set stats = excluded.stats,"
                " scored_by_search = excluded.scored_by_search,"
                " scored_at = excluded.scored_at",
                (
                    restaurant_id,
                    Jsonb({a: totals.to_json() for a, totals in stats.items()}),
                    search_id,
                    scored_at,
                ),
            )

    def save_summary(
        self, restaurant_id: UUID, summary: dict[str, Any], summarized_at: datetime
    ) -> None:
        """Store a restaurant's evidence summary, replacing any earlier one.

        The restaurant's totals must be stored first.
        """
        with self._pool.connection() as conn:
            conn.execute(
                "update restaurant_scores set summary = %s, summarized_at = %s"
                " where restaurant_id = %s",
                (Jsonb(summary), summarized_at, restaurant_id),
            )

    def current_summaries(self, restaurant_ids: list[UUID]) -> dict[UUID, Any]:
        """Return the evidence summaries up to date with each restaurant."""
        with self._pool.connection() as conn:
            rows = conn.execute(
                "select s.restaurant_id, s.summary from restaurant_scores s"
                " join restaurants r on r.id = s.restaurant_id"
                " where s.restaurant_id = any(%s) and s.summary is not null"
                " and s.summarized_at >= coalesce(r.last_collected_at, '-infinity')",
                (restaurant_ids,),
            ).fetchall()
        return {row[0]: row[1] for row in rows}

    def save_explanation(
        self, restaurant_id: UUID, explanation: dict[str, Any], explained_at: datetime
    ) -> None:
        """Store a restaurant's explanation (or why it has none), replacing any.

        The restaurant's totals must be stored first.
        """
        with self._pool.connection() as conn:
            conn.execute(
                "update restaurant_scores set explanation = %s, explained_at = %s"
                " where restaurant_id = %s",
                (Jsonb(explanation), explained_at, restaurant_id),
            )

    def current_explanations(self, restaurant_ids: list[UUID]) -> dict[UUID, Any]:
        """Return the explanations up to date with each restaurant's mentions."""
        with self._pool.connection() as conn:
            rows = conn.execute(
                "select s.restaurant_id, s.explanation from restaurant_scores s"
                " join restaurants r on r.id = s.restaurant_id"
                " where s.restaurant_id = any(%s) and s.explanation is not null"
                " and s.explained_at >= coalesce(r.last_collected_at, '-infinity')",
                (restaurant_ids,),
            ).fetchall()
        return {row[0]: row[1] for row in rows}

    def scored_restaurants(self) -> dict[UUID, str]:
        """Return every restaurant scored so far, by id, with its name."""
        with self._pool.connection() as conn:
            rows = conn.execute(
                "select r.id, r.name from restaurant_scores s"
                " join restaurants r on r.id = s.restaurant_id"
            ).fetchall()
        return {row[0]: row[1] for row in rows}

    def current(self, restaurant_ids: list[UUID]) -> dict[UUID, AspectTotals]:
        """Return the totals that are up to date with each restaurant.

        Totals written before the restaurant was last collected describe
        older mentions, so they are left out until it is scored again.
        """
        with self._pool.connection() as conn:
            rows = conn.execute(
                "select s.restaurant_id, s.stats from restaurant_scores s"
                " join restaurants r on r.id = s.restaurant_id"
                " where s.restaurant_id = any(%s)"
                " and s.scored_at >= coalesce(r.last_collected_at, '-infinity')",
                (restaurant_ids,),
            ).fetchall()
        return {row[0]: _totals(row[1]) for row in rows}


def _totals(stored: dict[str, dict[str, object]]) -> AspectTotals:
    return {aspect: AspectStats.from_json(raw) for aspect, raw in stored.items()}
