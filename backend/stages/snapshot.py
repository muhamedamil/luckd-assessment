"""Stage S8: recompute the frozen list's scores and store the snapshot."""

import logging

from backend.current_results import current_results
from backend.frozen_lists import FrozenListRepository
from backend.mentions import MentionRepository
from backend.pipeline import StageContext, StageFunction, StageResult
from backend.restaurant_scores import RestaurantScoreRepository
from backend.scoring.aggregate import restaurant_stats
from backend.settings import ScoringSettings

logger = logging.getLogger(__name__)


def snapshot_stage(
    settings: ScoringSettings,
    model: str,
    prompt_version: str,
    mentions: MentionRepository,
    scores: RestaurantScoreRepository,
    frozen_lists: FrozenListRepository,
) -> StageFunction:
    """Build stage S8.

    Totals are recomputed from the stored signals for every frozen
    restaurant with nothing left to read, then ranked. The snapshot is
    what the search shows from then on, whatever later searches score.
    """

    def snapshot(context: StageContext) -> StageResult:
        search = context.search
        ids = [entry.restaurant_id for entry in frozen_lists.frozen_list(search.id)]
        unread = {
            pending.restaurant_id for pending in mentions.to_score(ids, prompt_version)
        }
        scored = mentions.scored(ids)
        now = context.clock.now()
        for restaurant_id in ids:
            if restaurant_id not in unread:
                stats = restaurant_stats(scored.get(restaurant_id, []), settings)
                scores.save(restaurant_id, stats, search.id, now)

        results = current_results(search.id, frozen_lists, mentions, scores, settings)
        kept, read, failed = mentions.signal_progress(ids, prompt_version)
        ranked = results.restaurants
        with_headline = sum(1 for row in ranked if row["headline"]["score"] is not None)
        with_summary = sum(1 for row in ranked if row["summary"] is not None)
        with_explanation = sum(
            1
            for row in ranked
            if row["explanation"] and row["explanation"]["sentences"]
        )
        explanations_omitted = sum(
            1
            for row in ranked
            if row["explanation"] and row["explanation"]["omitted_reason"]
        )
        run_summary = {
            "restaurants_ranked": len(ranked),
            "restaurants_with_score": with_headline,
            "restaurants_not_enough_evidence": len(ranked) - with_headline,
            "restaurants_with_summary": with_summary,
            "restaurants_with_explanation": with_explanation,
            "explanations_omitted": explanations_omitted,
            "restaurants_unscored": results.unscored,
            "mentions_kept": kept,
            "mentions_scored": read,
            "mentions_failed": failed,
            "prior_strength": settings.prior_strength,
            "model": model,
            "prompt_version": prompt_version,
        }
        logger.info(
            "search=%s stage=snapshot ranked=%d with_score=%d with_summary=%d"
            " explained=%d omitted=%d unscored=%d",
            search.id,
            len(ranked),
            with_headline,
            with_summary,
            with_explanation,
            explanations_omitted,
            len(results.unscored),
        )
        return StageResult(
            outcome="results",
            result_snapshot={"restaurants": ranked},
            run_summary=run_summary,
        )

    return snapshot
