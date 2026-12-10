"""Stage S5 (Instagram part): one capped hashtag scrape per search.

It covers the highest-ranked frozen restaurants that need it: those
this search collects, and reused ones with no Instagram coverage yet
(see `needs_instagram`). Any failure, a missing token or a
spent Apify cap skips Instagram with a plain note: the search goes on
with Reddit alone and the coverage says so.
"""

import logging
from dataclasses import dataclass
from datetime import timedelta
from typing import Any
from uuid import UUID

from backend.cleaning.entities import RestaurantNames
from backend.core.budget import BudgetExceededError
from backend.core.rate_limiter import RateLimitExhaustedError
from backend.instagram.client import SUCCEEDED, ApifyClient, ApifyError, ScrapeRequest
from backend.instagram.hashtags import restaurant_hashtag
from backend.instagram.posts import POST_FIELDS, caption_mentions, parse_posts
from backend.mentions import CollectionTarget, MentionRepository
from backend.pipeline import StageContext
from backend.settings import CollectionSettings, InstagramSettings

logger = logging.getLogger(__name__)

FULL = "full"
PARTIAL = "partial"
NONE = "none"

NO_TOKEN_NOTE = "Instagram was skipped: APIFY_TOKEN is not set."
FAILED_NOTE = "Instagram could not be reached, so this search uses Reddit alone."
STOPPED_EARLY_NOTE = (
    "Instagram stopped before it finished, so some restaurants have only "
    "part of their Instagram posts."
)


@dataclass(frozen=True)
class InstagramOutcome:
    """What the pass collected, for the search's counts."""

    posts: int
    mentions: int
    status: str | None
    build: str | None
    # What the run was charged against the Apify caps before it started:
    # its spending limit, so never less than Apify bills. The cost Apify
    # reports as the run finishes is still rising, so it is not used.
    charged_usd: float | None
    note: str | None

    def counts(self, actor_id: str) -> dict[str, Any]:
        """Return the counts recorded on the search."""
        return {
            "instagram_posts": self.posts,
            "instagram_mentions": self.mentions,
            "instagram": {
                "actor": actor_id,
                "build": self.build,
                "status": self.status,
                "charged_usd": self.charged_usd,
                "note": self.note,
            },
        }


def needs_instagram(target: CollectionTarget, search_id: UUID, reused: bool) -> bool:
    """Return whether this search scrapes the restaurant's hashtag.

    A restaurant it collects from Reddit, or a reused one that has no
    Instagram coverage yet. One this search already covered (before a
    restart) stays in, so the scrape request is the same and is cached.
    """
    return (
        not reused
        or target.instagram_coverage == NONE
        or target.instagram_collected_by_search == search_id
    )


def coverage_levels(
    covered: list[UUID], with_posts: set[UUID], run_status: str | None
) -> dict[UUID, str]:
    """Return each covered restaurant's coverage after the scrape.

    A finished run covers each hashtag in full, even one with no posts.
    A run stopped early covers in part those it found posts for. No run
    (failed, skipped or capped) covers none.
    """
    if run_status == SUCCEEDED:
        return dict.fromkeys(covered, FULL)
    if run_status is None:
        return dict.fromkeys(covered, NONE)
    return {
        restaurant_id: PARTIAL if restaurant_id in with_posts else NONE
        for restaurant_id in covered
    }


def run_instagram_pass(
    context: StageContext,
    client: ApifyClient,
    settings: InstagramSettings,
    collection: CollectionSettings,
    salt: str,
    mentions: MentionRepository,
    to_collect: list[CollectionTarget],
) -> InstagramOutcome:
    """Scrape the hashtags of the first restaurants in `to_collect`.

    `to_collect` is the restaurants that need Instagram, in frozen-list
    order. Each gets a coverage level; those past the first
    `restaurants_per_search` get `none`.
    """
    search_id = context.search.id
    hashtags = _hashtags(to_collect[: settings.restaurants_per_search], settings)
    coverage = {target.restaurant_id: NONE for target in to_collect}
    if not hashtags:
        mentions.save_instagram(search_id, {}, coverage, context.clock.now())
        return InstagramOutcome(0, 0, None, None, None, None)
    if not settings.apify_token:
        logger.info("search=%s stage=collect instagram skipped: no token", search_id)
        mentions.save_instagram(search_id, {}, coverage, context.clock.now())
        return InstagramOutcome(0, 0, None, None, None, NO_TOKEN_NOTE)

    estimate = settings.run_start_usd + (
        len(hashtags) * settings.posts_per_hashtag * settings.price_per_result_usd
    )
    request = ScrapeRequest(
        tuple(hashtags.values()), settings.posts_per_hashtag, estimate, POST_FIELDS
    )
    try:
        result = context.services["apify"].call(
            search_id,
            {
                "actor": settings.actor_id,
                "build": settings.actor_build,
                "hashtags": sorted(hashtags.values()),
                "posts_per_hashtag": settings.posts_per_hashtag,
                "results_type": settings.results_type,
                "fields": list(POST_FIELDS),
            },
            lambda: client.scrape(request),
            cost=estimate,
            max_age=timedelta(days=collection.reuse_days),
        )
    except BudgetExceededError as exceeded:
        logger.info("search=%s stage=collect instagram capped", search_id)
        return _skipped(
            mentions, coverage, context, f"Instagram was skipped. {exceeded.note}"
        )
    except (ApifyError, RateLimitExhaustedError) as error:
        logger.warning("search=%s stage=collect instagram failed: %s", search_id, error)
        return _skipped(mentions, coverage, context, FAILED_NOTE)

    targets = {target.restaurant_id: target for target in to_collect}
    found = caption_mentions(
        parse_posts(result.get("items") or []),
        hashtags,
        {
            restaurant_id: RestaurantNames(
                restaurant_id,
                targets[restaurant_id].name,
                targets[restaurant_id].aliases,
            )
            for restaurant_id in hashtags
        },
        salt,
        collection,
    )
    status = str(result.get("status"))
    with_posts = {
        restaurant_id
        for restaurant_id, found_mentions in found.items()
        if found_mentions
    }
    coverage.update(coverage_levels(list(hashtags), with_posts, status))
    mentions.save_instagram(search_id, found, coverage, context.clock.now())
    mention_count = sum(len(found_mentions) for found_mentions in found.values())
    logger.info(
        "search=%s stage=collect instagram status=%s hashtags=%d mentions=%d",
        search_id,
        status,
        len(hashtags),
        mention_count,
    )
    return InstagramOutcome(
        posts=len(result.get("items") or []),
        mentions=mention_count,
        status=status,
        build=None
        if result.get("build_number") is None
        else str(result["build_number"]),
        charged_usd=estimate,
        note=None if status == SUCCEEDED else STOPPED_EARLY_NOTE,
    )


def _hashtags(
    targets: list[CollectionTarget], settings: InstagramSettings
) -> dict[UUID, str]:
    """Return one hashtag per restaurant; a hashtag already taken is skipped."""
    hashtags: dict[UUID, str] = {}
    for target in targets:
        hashtag = restaurant_hashtag(target.name, settings.city_hashtag_suffix)
        if hashtag and hashtag not in hashtags.values():
            hashtags[target.restaurant_id] = hashtag
    return hashtags


def _skipped(
    mentions: MentionRepository,
    coverage: dict[UUID, str],
    context: StageContext,
    note: str,
) -> InstagramOutcome:
    mentions.save_instagram(context.search.id, {}, coverage, context.clock.now())
    return InstagramOutcome(0, 0, None, None, None, note)
