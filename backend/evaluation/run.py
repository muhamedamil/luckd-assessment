"""Run one evaluation over every restaurant scored so far."""

import logging
from collections import defaultdict
from typing import Any
from uuid import UUID

from backend.ai.gemini import AiClient
from backend.ai.prompts import load_prompt
from backend.core.guarded_calls import GuardedService
from backend.evaluation.checks import perturbations, split_half
from backend.evaluation.report import perturbation_rows, rerun_rows, split_half_rows
from backend.evaluation.rerun import (
    ScoredText,
    compare_readings,
    read_again,
    rerun_sample,
)
from backend.mentions import MentionRepository
from backend.restaurant_scores import RestaurantScoreRepository
from backend.scoring.aggregate import ScoredMention
from backend.settings import EvaluationSettings, ScoringSettings
from backend.stages.score import SCORE_PROMPT_NAME

logger = logging.getLogger(__name__)


class EvaluationRunner:
    """Computes the report: split-half, rerun stability, perturbation.

    Only rerun stability asks the AI. Its answers are cached under the
    evaluation's id, so an evaluation paused at the AI cap and run again
    makes no call twice; the checks without AI are simply redone.
    """

    def __init__(
        self,
        ai_client: AiClient,
        mentions: MentionRepository,
        scores: RestaurantScoreRepository,
        scoring: ScoringSettings,
        settings: EvaluationSettings,
    ) -> None:
        self._ai_client = ai_client
        self._mentions = mentions
        self._scores = scores
        self._scoring = scoring
        self._settings = settings

    def run(self, evaluation_id: UUID, gemini: GuardedService) -> dict[str, Any]:
        """Return the report.

        Raises:
            BudgetExceededError: if the AI cap is reached while re-reading.
        """
        names = {
            str(rid): name for rid, name in self._scores.scored_restaurants().items()
        }
        ids = [UUID(rid) for rid in names]
        scored = self._scored_mentions(ids)
        prompt = load_prompt(SCORE_PROMPT_NAME)

        halves = split_half(scored, self._scoring, self._settings)
        changes = perturbations(scored, names, self._scoring, self._settings.top_n)
        sample = rerun_sample(
            [
                ScoredText(text, signal)
                for text, signal in self._mentions.scored_texts(ids, prompt.version)
            ],
            self._settings.rerun_sample,
            self._settings.seed,
        )
        fresh = read_again(
            gemini,
            self._ai_client,
            prompt,
            evaluation_id,
            sample,
            self._scoring.signal_batch_size,
        )
        rerun = compare_readings(sample, fresh, self._scoring)
        logger.info(
            "evaluation=%s restaurants=%d mentions=%d sampled=%d answered=%d",
            evaluation_id,
            len(names),
            sum(len(found) for found in scored.values()),
            rerun.sampled,
            rerun.answered,
        )
        return {
            "model": self._ai_client.model,
            "prompt_version": prompt.version,
            "restaurants": len(names),
            "mentions": sum(len(found) for found in scored.values()),
            "seed": self._settings.seed,
            "rows": [
                *split_half_rows(halves, self._settings),
                *rerun_rows(rerun),
                *perturbation_rows(changes, self._settings.top_n),
            ],
        }

    def _scored_mentions(self, ids: list[UUID]) -> dict[str, list[ScoredMention]]:
        by_restaurant: dict[str, list[ScoredMention]] = defaultdict(list)
        for restaurant_id, found in self._mentions.scored(ids).items():
            by_restaurant[str(restaurant_id)] = found
        return dict(by_restaurant)
