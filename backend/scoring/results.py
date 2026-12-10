"""Build the ranked result rows a snapshot (or partial results) holds."""

from collections.abc import Mapping
from dataclasses import asdict, dataclass
from typing import Any
from uuid import UUID

from backend.scoring.aggregate import (
    AspectScore,
    AspectStats,
    RestaurantScore,
    rank,
    score_restaurant,
)
from backend.scoring.signals import OVERALL
from backend.settings import ScoringSettings


@dataclass(frozen=True)
class RestaurantToRank:
    """A frozen restaurant whose mentions are all scored."""

    restaurant_id: UUID
    frozen_rank: int
    name: str
    area: str | None
    # Kept mentions (not excluded) behind its scores.
    mention_count: int
    instagram_coverage: str
    stats: Mapping[str, AspectStats]
    # The stored evidence summary and notes: the summary is shown only
    # without a headline, a note only on a reading without a score.
    summary: Mapping[str, Any] | None = None
    # The stored explanation (or why it was omitted): shown only while it
    # explains the headline the row carries.
    explanation: Mapping[str, Any] | None = None


def ranked_results(
    restaurants: list[RestaurantToRank],
    settings: ScoringSettings,
) -> list[dict[str, Any]]:
    """Score and rank the restaurants into result rows, best first.

    Rows go by ranking tier, "not enough evidence" last. Each row's `rank` is its place
    in this order; `frozen_rank` is its place by discussion volume.
    """
    by_id = {restaurant.restaurant_id: restaurant for restaurant in restaurants}
    scores = {
        restaurant.restaurant_id: score_restaurant(restaurant.stats, settings)
        for restaurant in restaurants
    }
    order = rank(scores, {rid: by_id[rid].frozen_rank for rid in by_id})
    return [
        result_row(by_id[rid], scores[rid], position)
        for position, rid in enumerate(order, start=1)
    ]


def result_row(
    restaurant: RestaurantToRank, score: RestaurantScore, position: int
) -> dict[str, Any]:
    """Return one restaurant's row in the shape the UI reads."""
    notes = (restaurant.summary or {}).get("notes", {})
    return {
        "id": str(restaurant.restaurant_id),
        "rank": position,
        "frozen_rank": restaurant.frozen_rank,
        "name": restaurant.name,
        "area": restaurant.area,
        # Cuisine is not collected yet; the filter and table allow none.
        "cuisine": None,
        "headline": {
            "score": _rounded(score.headline),
            "confidence": score.headline_confidence,
            "basis": list(score.basis),
        },
        "aspects": {
            aspect: _aspect_cell(aspect_score, notes.get(aspect))
            for aspect, aspect_score in score.aspects.items()
        },
        "overall": _aspect_cell(score.overall, notes.get(OVERALL)),
        "mention_count": restaurant.mention_count,
        "instagram_coverage": restaurant.instagram_coverage,
        "summary": _shown_summary(restaurant.summary, score.headline),
        "explanation": _shown_explanation(restaurant.explanation, score.headline),
    }


def _aspect_cell(
    aspect_score: AspectScore, note: Mapping[str, Any] | None
) -> dict[str, Any]:
    """One reading's cell; its evidence note only when it has no score."""
    return {
        **asdict(aspect_score),
        "score": _rounded(aspect_score.score),
        "n_eff": round(aspect_score.n_eff, 2),
        "note": note if aspect_score.score is None else None,
    }


def _shown_summary(
    summary: Mapping[str, Any] | None, headline: float | None
) -> dict[str, Any] | None:
    """The evidence summary, only for a restaurant without a headline."""
    if summary is None or headline is not None or not summary.get("sentences"):
        return None
    return {key: value for key, value in summary.items() if key != "notes"}


def _shown_explanation(
    explanation: Mapping[str, Any] | None, headline: float | None
) -> dict[str, Any] | None:
    """The explanation, only if it was written for this very headline."""
    if (
        explanation is None
        or headline is None
        or explanation.get("headline") != _rounded(headline)
    ):
        return None
    return dict(explanation)


def _rounded(score: float | None) -> float | None:
    return None if score is None else round(score, 2)
