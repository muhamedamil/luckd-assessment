"""Persistence for mentions and each restaurant's collection state."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from backend.collection.mentions import CollectedMention


@dataclass(frozen=True)
class CollectionTarget:
    """A frozen restaurant as S5 sees it.

    `last_collected_at` and `last_collected_by_search` are None until a
    search has collected it.
    """

    restaurant_id: UUID
    name: str
    aliases: tuple[str, ...]
    last_collected_at: datetime | None
    last_collected_by_search: UUID | None


@dataclass(frozen=True)
class StoredMention:
    """A mention as the evidence panel shows it."""

    id: str
    platform: str
    source_type: str
    url: str
    raw_text: str
    relevant_sentence: str
    parent_context: str | None
    upvotes: int
    posted_at: datetime
    exclusion_reason: str | None


class MentionRepository:
    """Reads and writes `mentions` and the collection columns of `restaurants`."""

    def __init__(self, pool: ConnectionPool) -> None:
        self._pool = pool

    def collection_targets(self, search_id: UUID) -> list[CollectionTarget]:
        """Return the search's frozen restaurants in rank order."""
        with self._pool.connection() as conn:
            rows = conn.execute(
                "select r.id, r.name, r.aliases, r.last_collected_at,"
                " r.last_collected_by_search from search_frozen f"
                " join restaurants r on r.id = f.restaurant_id"
                " where f.search_id = %s order by f.rank",
                (search_id,),
            ).fetchall()
        return [
            CollectionTarget(row[0], row[1], tuple(row[2]), row[3], row[4])
            for row in rows
        ]

    def save_collected(
        self,
        search_id: UUID,
        restaurant_id: UUID,
        mentions: list[CollectedMention],
        common_word: bool,
        collected_at: datetime,
    ) -> None:
        """Store a restaurant's mentions and mark it collected, atomically.

        A mention already stored (same id) is kept as it was.
        """
        with (
            self._pool.connection() as conn,
            conn.transaction(),
            conn.cursor() as cur,
        ):
            cur.executemany(
                "insert into mentions (id, restaurant_id, platform, source_type,"
                " source_id, url, raw_text, relevant_sentence, parent_context,"
                " upvotes, posted_at, author_hash, flags, collected_at)"
                " values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"
                " on conflict (id) do nothing",
                [
                    (
                        mention.id,
                        mention.restaurant_id,
                        mention.platform,
                        mention.source_type,
                        mention.source_id,
                        mention.url,
                        mention.raw_text,
                        mention.relevant_sentence,
                        mention.parent_context,
                        mention.upvotes,
                        mention.posted_at,
                        mention.author_hash,
                        Jsonb(mention.flags),
                        collected_at,
                    )
                    for mention in mentions
                ],
            )
            cur.execute(
                "update restaurants set last_collected_at = %s,"
                " last_collected_by_search = %s, common_word = %s where id = %s",
                (collected_at, search_id, common_word, restaurant_id),
            )

    def count_for(self, restaurant_ids: list[UUID]) -> int:
        """Return how many mentions the given restaurants have in all."""
        with self._pool.connection() as conn:
            row = conn.execute(
                "select count(*) from mentions where restaurant_id = any(%s)",
                (restaurant_ids,),
            ).fetchone()
        return row[0] if row is not None else 0

    def for_restaurant(
        self, restaurant_id: UUID, collected_by: datetime | None
    ) -> list[StoredMention]:
        """Return a restaurant's mentions, most upvoted first.

        With `collected_by`, mentions collected later (by a newer search)
        are left out, so a finished search keeps showing its own evidence.
        """
        with self._pool.connection() as conn:
            rows = conn.execute(
                "select id, platform, source_type, url, raw_text,"
                " relevant_sentence, parent_context, upvotes, posted_at,"
                " exclusion_reason from mentions where restaurant_id = %s"
                " and (%s::timestamptz is null or collected_at <= %s)"
                " order by upvotes desc, posted_at desc, id",
                (restaurant_id, collected_by, collected_by),
            ).fetchall()
        return [StoredMention(*row) for row in rows]
