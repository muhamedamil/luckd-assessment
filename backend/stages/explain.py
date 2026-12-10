"""The end of stage S7: cited explanations for the restaurants with a score."""

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from backend.ai.checked_calls import ask_checked
from backend.ai.gemini import AiClient, AiResponseError
from backend.ai.prompts import Prompt
from backend.mentions import MentionRepository
from backend.pipeline import StageContext
from backend.restaurant_scores import RestaurantScoreRepository
from backend.scoring.aggregate import (
    RestaurantScore,
    ScoredMention,
    mention_weights,
    score_restaurant,
)
from backend.scoring.explanations import (
    ExplanationCheck,
    GivenReading,
    MentionToCite,
    RestaurantToExplain,
    balanced_top,
    check_explanations,
    explanation_payload,
    explanation_to_json,
    omission_to_json,
)
from backend.scoring.signals import READINGS
from backend.settings import ScoringSettings

logger = logging.getLogger(__name__)

EXPLANATION_PROMPT_NAME = "explain_scores"


@dataclass(frozen=True)
class ExplanationCounts:
    """What one run of the explanation step stored."""

    explained: int = 0
    omitted: int = 0


def write_explanations(
    context: StageContext,
    ai_client: AiClient,
    prompt: Prompt,
    settings: ScoringSettings,
    mentions: MentionRepository,
    scores: RestaurantScoreRepository,
    names: dict[UUID, str],
) -> ExplanationCounts:
    """Explain the score of every restaurant of `names` with a headline.

    `explanation_batch_size` restaurants per AI call. A rejected
    explanation is asked for once more (those of one batch in one
    call), then stored as omitted with the reason. A restaurant whose
    stored explanation is of the same headline, model and prompt
    version is not asked about again.
    """
    to_explain = _restaurants_to_explain(
        ai_client.model, prompt, settings, mentions, scores, names
    )
    explained = omitted = 0
    size = settings.explanation_batch_size
    for start in range(0, len(to_explain), size):
        context.stop_if_cancelled()
        batch = to_explain[start : start + size]
        first = _ask(context, ai_client, prompt, batch, attempt=1)
        retry = [r for r in batch if r.restaurant_id in first.rejected]
        second = (
            _ask(context, ai_client, prompt, retry, attempt=2)
            if retry
            else ExplanationCheck({}, {})
        )
        now = context.clock.now()
        for restaurant in batch:
            rid = restaurant.restaurant_id
            headline = restaurant.score.headline
            sentences = first.explained.get(rid) or second.explained.get(rid)
            if sentences:
                stored = explanation_to_json(
                    sentences, headline, ai_client.model, prompt.version
                )
                explained += 1
            else:
                reason = second.rejected.get(rid) or first.rejected[rid]
                stored = omission_to_json(
                    reason, headline, ai_client.model, prompt.version
                )
                omitted += 1
            scores.save_explanation(rid, stored, now)
        logger.info(
            "search=%s stage=score explanations asked=%d retried=%d omitted=%d"
            " reasons=%s",
            context.search.id,
            len(batch),
            len(retry),
            len(second.rejected),
            sorted(set(second.rejected.values())),
        )
    return ExplanationCounts(explained, omitted)


def _restaurants_to_explain(
    model: str,
    prompt: Prompt,
    settings: ScoringSettings,
    mentions: MentionRepository,
    scores: RestaurantScoreRepository,
    names: dict[UUID, str],
) -> list[RestaurantToExplain]:
    """Return the restaurants with a headline and no up-to-date explanation."""
    ids = list(names)
    totals = scores.current(ids)
    stored = scores.current_explanations(ids)
    wanted: dict[UUID, RestaurantScore] = {}
    for restaurant_id in ids:
        if restaurant_id not in totals:
            continue
        score = score_restaurant(totals[restaurant_id], settings)
        if score.headline is None:
            continue
        if _still_explains(stored.get(restaurant_id), score, model, prompt):
            continue
        wanted[restaurant_id] = score
    if not wanted:
        return []

    scored = mentions.scored(list(wanted))
    chosen = {rid: _mentions_to_cite(scored.get(rid, []), settings) for rid in wanted}
    texts = mentions.texts(
        [m for picked in chosen.values() for m in picked],
        settings.explanation_mention_chars,
    )
    return [
        RestaurantToExplain(
            rid,
            names[rid],
            score,
            [
                MentionToCite(mention_id, texts.get(mention_id, ""), readings)
                for mention_id, readings in chosen[rid].items()
            ],
        )
        for rid, score in wanted.items()
    ]


def _still_explains(
    stored: Mapping[str, Any] | None,
    score: RestaurantScore,
    model: str,
    prompt: Prompt,
) -> bool:
    """Whether a stored explanation was written for this very score."""
    return (
        stored is not None
        and bool(stored.get("sentences"))
        and stored.get("model") == model
        and stored.get("prompt_version") == prompt.version
        and stored.get("headline") == round(score.headline or 0.0, 2)
    )


def _mentions_to_cite(
    scored: list[ScoredMention], settings: ScoringSettings
) -> dict[str, dict[str, GivenReading]]:
    """Pick each reading's top mentions; return every reading each one gives.

    Mentions in the order they were first picked, quality first.
    """
    weights = mention_weights(scored, settings)
    given: dict[str, dict[str, GivenReading]] = {
        mention.id: {
            reading: GivenReading(
                result.sentiment, result.evidence, weights[mention.id][reading]
            )
            for reading, result in mention.signal.aspects.items()
            if weights[mention.id].get(reading, 0.0) > 0
        }
        for mention in scored
    }
    picked: dict[str, dict[str, GivenReading]] = {}
    for reading in READINGS:
        givers = {
            m: readings[reading] for m, readings in given.items() if reading in readings
        }
        for mention_id in balanced_top(
            givers, settings.explanation_mentions_per_reading, settings
        ):
            picked.setdefault(mention_id, given[mention_id])
    return picked


def _ask(
    context: StageContext,
    ai_client: AiClient,
    prompt: Prompt,
    batch: list[RestaurantToExplain],
    attempt: int,
) -> ExplanationCheck:
    """Return the checked answer; an unreadable one rejects the whole batch."""
    try:
        return ask_checked(
            context.services["gemini"],
            ai_client,
            context.search.id,
            prompt,
            explanation_payload(batch),
            lambda answer: check_explanations(answer, batch),
            attempt=attempt,
        ).value
    except AiResponseError as error:
        logger.warning(
            "search=%s stage=score attempt=%d unreadable explanation answer: %s",
            context.search.id,
            attempt,
            error.reason,
        )
        return ExplanationCheck(
            {}, {r.restaurant_id: "unreadable answer" for r in batch}
        )
