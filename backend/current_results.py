"""Rank a search's scored restaurants from what is stored right now.

S8 stores this as the result snapshot; until then the API shows it as
partial results, so a paused or cancelled search shows the restaurants
scored so far.
"""

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from backend.frozen_lists import FrozenListRepository
from backend.mentions import MentionRepository
from backend.restaurant_scores import RestaurantScoreRepository
from backend.scoring.results import RestaurantToRank, ranked_results
from backend.settings import ScoringSettings

# Instagram collection (ticket 11) is not built, so no restaurant has any.
NO_INSTAGRAM = "none"


@dataclass(frozen=True)
class CurrentResults:
    """Ranked rows for the scored restaurants of a frozen list."""

    restaurants: list[dict[str, Any]]
    # Frozen restaurants not scored yet, by name, in frozen-list order.
    unscored: list[str]


def current_results(
    search_id: UUID,
    frozen_lists: FrozenListRepository,
    mentions: MentionRepository,
    scores: RestaurantScoreRepository,
    settings: ScoringSettings,
) -> CurrentResults:
    """Rank the search's frozen restaurants that have up-to-date totals."""
    frozen = frozen_lists.frozen_list(search_id)
    ids = [entry.restaurant_id for entry in frozen]
    totals = scores.current(ids)
    summaries = scores.current_summaries(ids)
    explanations = scores.current_explanations(ids)
    kept = mentions.kept_counts(ids)
    to_rank = [
        RestaurantToRank(
            restaurant_id=entry.restaurant_id,
            frozen_rank=entry.rank,
            name=entry.name,
            area=entry.area,
            mention_count=kept.get(entry.restaurant_id, 0),
            instagram_coverage=NO_INSTAGRAM,
            stats=totals[entry.restaurant_id],
            summary=summaries.get(entry.restaurant_id),
            explanation=explanations.get(entry.restaurant_id),
        )
        for entry in frozen
        if entry.restaurant_id in totals
    ]
    return CurrentResults(
        restaurants=ranked_results(to_rank, settings),
        unscored=[entry.name for entry in frozen if entry.restaurant_id not in totals],
    )
