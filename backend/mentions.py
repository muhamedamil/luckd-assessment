"""Persistence for mentions and each restaurant's collection state."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from backend.cleaning.clean import MentionRecord
from backend.collection.mentions import CollectedMention
from backend.scoring.aggregate import ScoredMention
from backend.scoring.signals import MentionToScore, Signal

# A mention counts toward scores when cleaning kept it.
_KEPT = "exclusion_reason is null and clean_text is not null"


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
    # `full`, `partial` or `none`, and the search that set it (None
    # before any search has).
    instagram_coverage: str
    instagram_collected_by_search: UUID | None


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
    # Set by S6: the text the AI reads; evidence spans are substrings of it.
    clean_text: str | None
    # Set by S6; None until the mention is cleaned.
    language: str | None
    exclusion_reason: str | None
    # Set by S7: the AI's checked reading (see `Signal.to_json`), or
    # `signal_failed` when it could not be read after a retry.
    signal: dict[str, Any] | None
    signal_failed: bool


@dataclass(frozen=True)
class PendingMention:
    """A kept mention S7 has not scored yet."""

    restaurant_id: UUID
    mention: MentionToScore


class MentionRepository:
    """Reads and writes `mentions` and the collection columns of `restaurants`."""

    def __init__(self, pool: ConnectionPool) -> None:
        self._pool = pool

    def collection_targets(self, search_id: UUID) -> list[CollectionTarget]:
        """Return the search's frozen restaurants in rank order."""
        with self._pool.connection() as conn:
            rows = conn.execute(
                "select r.id, r.name, r.aliases, r.last_collected_at,"
                " r.last_collected_by_search, r.instagram_coverage,"
                " r.instagram_collected_by_search from search_frozen f"
                " join restaurants r on r.id = f.restaurant_id"
                " where f.search_id = %s order by f.rank",
                (search_id,),
            ).fetchall()
        return [
            CollectionTarget(
                row[0], row[1], tuple(row[2]), row[3], row[4], row[5], row[6]
            )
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

    def save_instagram(
        self,
        search_id: UUID,
        mentions: dict[UUID, list[CollectedMention]],
        coverage: dict[UUID, str],
        collected_at: datetime,
    ) -> None:
        """Store caption mentions and each restaurant's coverage, atomically.

        Each restaurant in `coverage` is marked as covered by `search_id`.
        A mention already stored (same id) is kept as it was.
        """
        with (
            self._pool.connection() as conn,
            conn.transaction(),
            conn.cursor() as cur,
        ):
            rows = [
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
                for restaurant_mentions in mentions.values()
                for mention in restaurant_mentions
            ]
            if rows:
                cur.executemany(
                    "insert into mentions (id, restaurant_id, platform, source_type,"
                    " source_id, url, raw_text, relevant_sentence, parent_context,"
                    " upvotes, posted_at, author_hash, flags, collected_at)"
                    " values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,"
                    " %s) on conflict (id) do nothing",
                    rows,
                )
            cur.executemany(
                "update restaurants set instagram_coverage = %s,"
                " instagram_collected_by_search = %s where id = %s",
                [
                    (level, search_id, restaurant_id)
                    for restaurant_id, level in coverage.items()
                ],
            )

    def restaurants_with_uncleaned_mentions(
        self, restaurant_ids: list[UUID]
    ) -> set[UUID]:
        """Return which of the restaurants have a mention S6 has not cleaned."""
        with self._pool.connection() as conn:
            rows = conn.execute(
                "select distinct restaurant_id from mentions"
                " where restaurant_id = any(%s) and clean_text is null",
                (restaurant_ids,),
            ).fetchall()
        return {row[0] for row in rows}

    def for_cleaning(self, restaurant_ids: list[UUID]) -> list[MentionRecord]:
        """Return every mention of the restaurants, in a stable order."""
        with self._pool.connection() as conn:
            rows = conn.execute(
                "select id, restaurant_id, platform, source_type, source_id, url,"
                " raw_text, relevant_sentence, parent_context, upvotes, posted_at,"
                " author_hash, collected_at, flags, clean_text, language, script,"
                " exclusion_reason from mentions where restaurant_id = any(%s)"
                " order by restaurant_id, posted_at, id",
                (restaurant_ids,),
            ).fetchall()
        return [MentionRecord(*row) for row in rows]

    def save_cleaned(self, mentions: list[MentionRecord]) -> None:
        """Store S6's result in one transaction.

        A mention split off for another restaurant is inserted; every
        other mention gets its cleaning fields replaced. Collected fields
        never change.
        """
        with (
            self._pool.connection() as conn,
            conn.transaction(),
            conn.cursor() as cur,
        ):
            cur.executemany(
                "insert into mentions (id, restaurant_id, platform, source_type,"
                " source_id, url, raw_text, relevant_sentence, parent_context,"
                " upvotes, posted_at, author_hash, collected_at, flags, clean_text,"
                " language, script, exclusion_reason)"
                " values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,"
                " %s, %s, %s, %s)"
                " on conflict (id) do update set flags = excluded.flags,"
                " clean_text = excluded.clean_text, language = excluded.language,"
                " script = excluded.script,"
                " exclusion_reason = excluded.exclusion_reason",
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
                        mention.collected_at,
                        Jsonb(dict(mention.flags)),
                        mention.clean_text,
                        mention.language,
                        mention.script,
                        mention.exclusion_reason,
                    )
                    for mention in mentions
                ],
            )

    def kept_and_excluded(self, restaurant_ids: list[UUID]) -> tuple[int, int]:
        """Return how many cleaned mentions count and how many are excluded."""
        with self._pool.connection() as conn:
            row = conn.execute(
                "select count(*) filter (where exclusion_reason is null),"
                " count(*) filter (where exclusion_reason is not null)"
                " from mentions where restaurant_id = any(%s)"
                " and clean_text is not null",
                (restaurant_ids,),
            ).fetchone()
        return (row[0], row[1]) if row is not None else (0, 0)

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
                " relevant_sentence, parent_context, upvotes, posted_at, clean_text,"
                " language, exclusion_reason, signal, signal_failed from mentions"
                " where restaurant_id = %s"
                " and (%s::timestamptz is null or collected_at <= %s)"
                " order by upvotes desc, posted_at desc, id",
                (restaurant_id, collected_by, collected_by),
            ).fetchall()
        return [StoredMention(*row) for row in rows]

    def to_score(
        self, restaurant_ids: list[UUID], prompt_version: str
    ) -> list[PendingMention]:
        """Return the kept mentions to read, most upvoted first.

        Those never read (and not failed), and those whose signal came
        from a prompt version other than `prompt_version`.
        """
        with self._pool.connection() as conn:
            rows = conn.execute(
                "select m.restaurant_id, m.id, r.name, m.clean_text,"
                " m.parent_context from mentions m"
                " join restaurants r on r.id = m.restaurant_id"
                f" where m.restaurant_id = any(%s) and {_KEPT}"
                " and ((m.signal is null and not m.signal_failed)"
                " or (m.signal is not null and m.prompt_version <> %s))"
                " order by m.upvotes desc, m.posted_at, m.id",
                (restaurant_ids, prompt_version),
            ).fetchall()
        return [
            PendingMention(row[0], MentionToScore(row[1], row[2], row[3], row[4]))
            for row in rows
        ]

    def for_summary(
        self, restaurant_ids: list[UUID], per_restaurant: int, max_chars: int
    ) -> dict[UUID, list[tuple[str, str]]]:
        """Return each restaurant's most upvoted kept mentions, cut short.

        As (mention id, cleaned text) pairs, at most `per_restaurant` each.
        """
        with self._pool.connection() as conn:
            rows = conn.execute(
                "select restaurant_id, id, left(clean_text, %s) from ("
                " select restaurant_id, id, clean_text, row_number() over ("
                "  partition by restaurant_id"
                "  order by upvotes desc, posted_at, id) as place"
                f" from mentions where restaurant_id = any(%s) and {_KEPT}"
                ") ranked where place <= %s order by restaurant_id, place",
                (max_chars, restaurant_ids, per_restaurant),
            ).fetchall()
        by_restaurant: dict[UUID, list[tuple[str, str]]] = {}
        for restaurant_id, mention_id, text in rows:
            by_restaurant.setdefault(restaurant_id, []).append((mention_id, text))
        return by_restaurant

    def texts(self, mention_ids: list[str], max_chars: int) -> dict[str, str]:
        """Return the cleaned text of each mention, cut to `max_chars`."""
        with self._pool.connection() as conn:
            rows = conn.execute(
                "select id, left(clean_text, %s) from mentions"
                " where id = any(%s) and clean_text is not null",
                (max_chars, mention_ids),
            ).fetchall()
        return {row[0]: row[1] for row in rows}

    def save_signals(
        self, signals: dict[str, Signal], model: str, prompt_version: str
    ) -> None:
        """Store checked signals with the model and prompt behind them."""
        with self._pool.connection() as conn, conn.cursor() as cur:
            cur.executemany(
                "update mentions set signal = %s, model = %s, prompt_version = %s,"
                " signal_failed = false where id = %s",
                [
                    (Jsonb(signal.to_json()), model, prompt_version, mention_id)
                    for mention_id, signal in signals.items()
                ],
            )

    def mark_signal_failed(self, mention_ids: list[str]) -> None:
        """Mark mentions the AI could not read, so they are not asked again."""
        with self._pool.connection() as conn:
            conn.execute(
                "update mentions set signal_failed = true where id = any(%s)",
                (mention_ids,),
            )

    def scored(
        self, restaurant_ids: list[UUID], collected_by: datetime | None = None
    ) -> dict[UUID, list[ScoredMention]]:
        """Return each restaurant's kept mentions that have a signal.

        With `collected_by`, mentions collected later are left out, as
        in `for_restaurant`.
        """
        with self._pool.connection() as conn:
            rows = conn.execute(
                "select restaurant_id, id, platform, author_hash, upvotes, signal"
                f" from mentions where restaurant_id = any(%s) and {_KEPT}"
                " and signal is not null"
                " and (%s::timestamptz is null or collected_at <= %s)"
                " order by restaurant_id, id",
                (restaurant_ids, collected_by, collected_by),
            ).fetchall()
        scored: dict[UUID, list[ScoredMention]] = defaultdict(list)
        for restaurant_id, mention_id, platform, author, upvotes, signal in rows:
            scored[restaurant_id].append(
                ScoredMention(
                    mention_id, platform, author, upvotes, Signal.from_json(signal)
                )
            )
        return scored

    def scored_texts(
        self, restaurant_ids: list[UUID], prompt_version: str
    ) -> list[tuple[MentionToScore, Signal]]:
        """Return kept mentions `prompt_version` read, as sent and as read.

        For reading them again and comparing the two readings.
        """
        with self._pool.connection() as conn:
            rows = conn.execute(
                "select m.id, r.name, m.clean_text, m.parent_context, m.signal"
                " from mentions m join restaurants r on r.id = m.restaurant_id"
                f" where m.restaurant_id = any(%s) and {_KEPT}"
                " and m.signal is not null and m.prompt_version = %s"
                " order by m.id",
                (restaurant_ids, prompt_version),
            ).fetchall()
        return [
            (MentionToScore(row[0], row[1], row[2], row[3]), Signal.from_json(row[4]))
            for row in rows
        ]

    def kept_counts(self, restaurant_ids: list[UUID]) -> dict[UUID, int]:
        """Return how many kept mentions each restaurant has."""
        with self._pool.connection() as conn:
            rows = conn.execute(
                "select restaurant_id, count(*) from mentions"
                f" where restaurant_id = any(%s) and {_KEPT} group by restaurant_id",
                (restaurant_ids,),
            ).fetchall()
        return {row[0]: row[1] for row in rows}

    def signal_progress(
        self, restaurant_ids: list[UUID], prompt_version: str
    ) -> tuple[int, int, int]:
        """Return how many kept mentions there are, read, and failed.

        A mention counts as read once `prompt_version` has read it.
        """
        with self._pool.connection() as conn:
            row = conn.execute(
                "select count(*), count(*) filter (where signal is not null"
                " and prompt_version = %s),"
                " count(*) filter (where signal_failed) from mentions"
                f" where restaurant_id = any(%s) and {_KEPT}",
                (prompt_version, restaurant_ids),
            ).fetchone()
        return (row[0], row[1], row[2]) if row is not None else (0, 0, 0)
