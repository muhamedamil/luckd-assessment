"""Stage S7: have the AI read every kept mention, then total each restaurant.

Restaurants left without a headline then get an evidence summary, and
those with one a cited explanation.
"""

import logging
from collections import Counter
from uuid import UUID

from backend.ai.checked_calls import ask_checked
from backend.ai.gemini import AiClient, AiResponseError
from backend.ai.prompts import Prompt, load_prompt
from backend.mentions import MentionRepository, PendingMention
from backend.pipeline import StageContext, StageFunction, StageResult
from backend.restaurant_scores import RestaurantScoreRepository
from backend.scoring.aggregate import restaurant_stats
from backend.scoring.signals import (
    MentionToScore,
    SignalCheck,
    check_signals,
    signal_payload,
)
from backend.settings import ScoringSettings
from backend.stages.explain import (
    EXPLANATION_PROMPT_NAME,
    ExplanationCounts,
    write_explanations,
)
from backend.stages.summarize import SUMMARY_PROMPT_NAME, write_evidence_summaries

logger = logging.getLogger(__name__)

SCORE_PROMPT_NAME = "score_mentions"


def score_stage(
    ai_client: AiClient,
    settings: ScoringSettings,
    mentions: MentionRepository,
    scores: RestaurantScoreRepository,
) -> StageFunction:
    """Build stage S7 around `ai_client`.

    Every kept mention of the frozen list without a signal from the
    current prompt version is read, in batches of `signal_batch_size`,
    restaurants in frozen-list order. A restaurant scored by an earlier
    search with this prompt has signals already and costs nothing. As
    soon as a restaurant's last mention is read its totals are stored,
    so a pause leaves the restaurants scored so far.
    """
    prompt = load_prompt(SCORE_PROMPT_NAME)
    summary_prompt = load_prompt(SUMMARY_PROMPT_NAME)
    explanation_prompt = load_prompt(EXPLANATION_PROMPT_NAME)

    def score(context: StageContext) -> StageResult:
        search = context.search
        targets = mentions.collection_targets(search.id)
        ids = [target.restaurant_id for target in targets]
        frozen_order = {restaurant_id: n for n, restaurant_id in enumerate(ids)}
        pending = sorted(
            mentions.to_score(ids, prompt.version),
            key=lambda p: frozen_order[p.restaurant_id],
        )
        left = Counter(p.restaurant_id for p in pending)
        current = scores.current(ids)
        batches_asked = 0
        summaries_stored = 0
        explanations = ExplanationCounts()

        def finish(restaurant_id: UUID) -> None:
            scored = mentions.scored([restaurant_id]).get(restaurant_id, [])
            scores.save(
                restaurant_id,
                restaurant_stats(scored, settings),
                search.id,
                context.clock.now(),
            )

        def progress() -> dict[str, int]:
            kept, read, failed = mentions.signal_progress(ids, prompt.version)
            return {
                "mentions_to_score": kept,
                "mentions_scored": read,
                "mentions_failed": failed,
                "restaurants_scored": len(scores.current(ids)),
                "signal_batches": batches_asked,
                "evidence_summaries": summaries_stored,
                "explanations": explanations.explained,
                "explanations_omitted": explanations.omitted,
            }

        # Nothing to read (reused, or read before a pause) but no totals yet.
        for restaurant_id in ids:
            if left[restaurant_id] == 0 and restaurant_id not in current:
                finish(restaurant_id)
        context.record_progress(progress())

        size = settings.signal_batch_size
        for start in range(0, len(pending), size):
            context.stop_if_cancelled()
            batch = pending[start : start + size]
            batches_asked += 1
            _read_batch(context, ai_client, prompt, mentions, batch)
            for item in batch:
                left[item.restaurant_id] -= 1
                if left[item.restaurant_id] == 0:
                    finish(item.restaurant_id)
            context.record_progress(progress())

        names = {target.restaurant_id: target.name for target in targets}
        summaries_stored = write_evidence_summaries(
            context, ai_client, summary_prompt, settings, mentions, scores, names
        )
        context.record_progress(progress())
        explanations = write_explanations(
            context, ai_client, explanation_prompt, settings, mentions, scores, names
        )
        counts = progress()
        logger.info(
            "search=%s stage=score restaurants=%d read=%d failed=%d batches=%d"
            " summaries=%d explanations=%d omitted=%d",
            search.id,
            counts["restaurants_scored"],
            counts["mentions_scored"],
            counts["mentions_failed"],
            batches_asked,
            summaries_stored,
            explanations.explained,
            explanations.omitted,
        )
        return StageResult(counts=counts)

    return score


def _read_batch(
    context: StageContext,
    ai_client: AiClient,
    prompt: Prompt,
    mentions: MentionRepository,
    batch: list[PendingMention],
) -> None:
    """Ask about one batch, retry what went unanswered once, store the rest."""
    to_read = [item.mention for item in batch]
    first = _ask(context, ai_client, prompt, to_read, attempt=1)
    retry = [m for m in to_read if m.mention_id in first.unanswered]
    second = (
        _ask(context, ai_client, prompt, retry, attempt=2)
        if retry
        else SignalCheck({}, {})
    )
    signals = {**first.signals, **second.signals}
    failed = list(second.unanswered)
    mentions.save_signals(signals, ai_client.model, prompt.version)
    if failed:
        mentions.mark_signal_failed(failed)
    rejected_aspects = sum(len(signal.rejected) for signal in signals.values())
    logger.info(
        "search=%s stage=score batch=%d read=%d retried=%d failed=%d"
        " rejected_aspects=%d reasons=%s",
        context.search.id,
        len(batch),
        len(signals),
        len(retry),
        len(failed),
        rejected_aspects,
        sorted(Counter(second.unanswered.values()).items()),
    )


def _ask(
    context: StageContext,
    ai_client: AiClient,
    prompt: Prompt,
    batch: list[MentionToScore],
    attempt: int,
) -> SignalCheck:
    """Return the checked answer; an unreadable one leaves all unanswered."""
    try:
        return ask_checked(
            context.services["gemini"],
            ai_client,
            context.search.id,
            prompt,
            signal_payload(batch),
            lambda answer: check_signals(answer, batch),
            attempt=attempt,
        ).value
    except AiResponseError as error:
        logger.warning(
            "search=%s stage=score attempt=%d unreadable answer: %s",
            context.search.id,
            attempt,
            error.reason,
        )
        return SignalCheck({}, {m.mention_id: error.reason for m in batch})
