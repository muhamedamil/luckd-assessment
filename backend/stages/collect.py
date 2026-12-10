"""Stage S5: collect each frozen restaurant's mentions from Reddit, then Instagram."""

import logging
from datetime import datetime, timedelta
from uuid import UUID

from backend.collection.mentions import collect_mentions
from backend.collection.queries import is_common_word_name, name_search_queries
from backend.core.errors import UserFacingError
from backend.instagram.client import ApifyClient
from backend.mentions import CollectionTarget, MentionRepository
from backend.pipeline import StageContext, StageFunction, StageResult
from backend.reddit.client import RedditClient
from backend.reddit.listings import Thread, ThreadSummary
from backend.reddit.reader import RedditReader
from backend.settings import CollectionSettings, InstagramSettings, RedditSettings
from backend.stages.broad_pass import select_threads
from backend.stages.instagram_pass import needs_instagram, run_instagram_pass

logger = logging.getLogger(__name__)

MISSING_SALT_NOTE = (
    "AUTHOR_HASH_SALT is not set, so the app cannot store who wrote each "
    "mention without keeping their username. Add any long random string as "
    "AUTHOR_HASH_SALT to .env, restart the backend and use Retry."
)


def is_reused(
    target: CollectionTarget, search_id: UUID, now: datetime, reuse_days: int
) -> bool:
    """Return whether an earlier search collected this restaurant recently.

    A restaurant this same search collected before a restart is not
    reused: collecting it again is free (every request is cached) and
    keeps it counted as this search's own collection.
    """
    return (
        target.last_collected_at is not None
        and target.last_collected_by_search != search_id
        and now - target.last_collected_at < timedelta(days=reuse_days)
    )


def collect_stage(
    client: RedditClient,
    reddit_settings: RedditSettings,
    settings: CollectionSettings,
    author_hash_salt: str | None,
    mentions: MentionRepository,
    apify_client: ApifyClient,
    instagram_settings: InstagramSettings,
) -> StageFunction:
    """Build stage S5 around the Reddit `client` and `apify_client`."""

    def collect(context: StageContext) -> StageResult:
        if author_hash_salt is None:
            raise UserFacingError(MISSING_SALT_NOTE, "AUTHOR_HASH_SALT is not set")
        search = context.search
        # A restaurant is collected again only once its reuse window has
        # passed, so its cached Reddit answers older than that are stale.
        reader = RedditReader(
            context.services["reddit"],
            client,
            reddit_settings,
            context.clock,
            max_age=timedelta(days=settings.reuse_days),
        )
        targets = mentions.collection_targets(search.id)
        now = context.clock.now()
        reused = [
            t for t in targets if is_reused(t, search.id, now, settings.reuse_days)
        ]
        to_collect = [t for t in targets if t not in reused]
        logger.info(
            "search=%s stage=collect frozen=%d reused=%d to_collect=%d",
            search.id,
            len(targets),
            len(reused),
            len(to_collect),
        )

        def counts(collected: int) -> dict[str, int]:
            return {
                "restaurants_collected": collected,
                "restaurants_reused": len(reused),
                "mentions_collected": mentions.count_for(
                    [t.restaurant_id for t in reused + to_collect[:collected]]
                ),
            }

        context.record_progress(counts(0))
        for done, target in enumerate(to_collect, start=1):
            context.stop_if_cancelled()
            threads = _fetch_threads(reader, search.id, target, settings)
            found = collect_mentions(
                threads,
                target.restaurant_id,
                target.name,
                target.aliases,
                author_hash_salt,
                settings,
            )
            mentions.save_collected(
                search.id,
                target.restaurant_id,
                found,
                is_common_word_name(target.name),
                context.clock.now(),
            )
            logger.info(
                "search=%s stage=collect restaurant=%s threads=%d mentions=%d",
                search.id,
                target.restaurant_id,
                len(threads),
                len(found),
            )
            context.record_progress(counts(done))
        context.stop_if_cancelled()
        instagram = run_instagram_pass(
            context,
            apify_client,
            instagram_settings,
            settings,
            author_hash_salt,
            mentions,
            [
                target
                for target in targets
                if needs_instagram(target, search.id, target in reused)
            ],
        )
        return StageResult(
            counts={
                **counts(len(to_collect)),
                **instagram.counts(instagram_settings.actor_id),
            }
        )

    return collect


def _fetch_threads(
    reader: RedditReader,
    search_id: UUID,
    target: CollectionTarget,
    settings: CollectionSettings,
) -> list[Thread]:
    """Search the restaurant by name and fetch its best threads."""
    results: dict[str, list[ThreadSummary]] = {
        query: reader.search(search_id, query, limit=settings.name_search_results)
        for query in name_search_queries(
            target.name, target.aliases, settings.food_qualifier
        )
    }
    kept = select_threads(results, settings.threads_per_restaurant)
    return [reader.fetch_thread(search_id, thread.thread_id) for thread in kept]
