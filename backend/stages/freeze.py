"""Stage S4: freeze the most discussed restaurants, or stop if too few."""

import logging
from typing import Any

from backend.discovery.ranking import Candidate, qualifies
from backend.frozen_lists import FrozenEntry, FrozenListRepository
from backend.pipeline import StageContext, StageFunction, StageResult
from backend.restaurants import RestaurantRepository
from backend.search_candidates import SearchCandidateRepository
from backend.settings import DiscoverySettings

logger = logging.getLogger(__name__)


def not_enough_discussion_note(qualifying: int, needed: int) -> str:
    """Return the message shown when too few restaurants are discussed."""
    found = (
        "No restaurant was"
        if qualifying == 0
        else f"Only {qualifying} restaurant{'s were' if qualifying > 1 else ' was'}"
    )
    return (
        f"{found} discussed in enough Reddit threads by enough different people "
        f"to compare fairly; at least {needed} are needed. The restaurants that "
        "came up are listed below, unscored. Try a broader area or cuisine, for "
        'example "best food spots in Indiranagar" instead of a single street.'
    )


def unscored_candidates(
    ranked: list[Candidate], limit: int, min_threads: int, min_authors: int
) -> list[dict[str, Any]]:
    """Describe the top candidates for a search that stopped before scoring."""
    return [
        {
            "rank": rank,
            "name": candidate.name,
            "area": candidate.area,
            "threads": candidate.threads,
            "authors": candidate.authors,
            "upvotes": candidate.upvotes,
            "qualifies": qualifies(candidate, min_threads, min_authors),
        }
        for rank, candidate in enumerate(ranked[:limit], start=1)
    ]


def freeze_stage(
    settings: DiscoverySettings,
    candidates: SearchCandidateRepository,
    restaurants: RestaurantRepository,
    frozen_lists: FrozenListRepository,
) -> StageFunction:
    """Build stage S4."""

    def freeze(context: StageContext) -> StageResult:
        search = context.search
        ranked = candidates.ranked(search.id)
        qualifying = [
            c
            for c in ranked
            if qualifies(c, settings.min_threads, settings.min_authors)
        ]
        logger.info(
            "search=%s stage=freeze candidates=%d qualifying=%d",
            search.id,
            len(ranked),
            len(qualifying),
        )
        if len(qualifying) < settings.min_qualifying_restaurants:
            return StageResult(
                counts={"restaurants_qualifying": len(qualifying)},
                outcome="not_enough_discussion",
                note=not_enough_discussion_note(
                    len(qualifying), settings.min_qualifying_restaurants
                ),
                result_snapshot={
                    "restaurants": [],
                    "candidates": unscored_candidates(
                        ranked,
                        settings.frozen_list_size,
                        settings.min_threads,
                        settings.min_authors,
                    ),
                },
            )

        now = context.clock.now()
        chosen = qualifying[: settings.frozen_list_size]
        entries = [
            FrozenEntry(
                rank=rank,
                restaurant_id=restaurants.save(candidate, now),
                threads=candidate.threads,
                authors=candidate.authors,
                upvotes=candidate.upvotes,
            )
            for rank, candidate in enumerate(chosen, start=1)
        ]
        frozen_lists.freeze(search.id, entries, now)
        logger.info("search=%s stage=freeze frozen=%d", search.id, len(entries))
        return StageResult(
            counts={
                "restaurants_qualifying": len(qualifying),
                "restaurants_frozen": len(entries),
            }
        )

    return freeze
