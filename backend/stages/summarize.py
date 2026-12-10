"""The end of stage S7: evidence summaries and notes where evidence is thin."""

import logging
from collections.abc import Mapping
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
    opinion_authors,
    score_restaurant,
)
from backend.scoring.signals import READINGS
from backend.scoring.summaries import (
    ReadingEvidence,
    RestaurantSummary,
    RestaurantToSummarize,
    check_summaries,
    summary_payload,
    summary_to_json,
)
from backend.settings import ScoringSettings

logger = logging.getLogger(__name__)

SUMMARY_PROMPT_NAME = "summarize_evidence"


def write_evidence_summaries(
    context: StageContext,
    ai_client: AiClient,
    prompt: Prompt,
    settings: ScoringSettings,
    mentions: MentionRepository,
    scores: RestaurantScoreRepository,
    names: dict[UUID, str],
) -> int:
    """Summarize thin evidence for every restaurant of `names`.

    A restaurant without a headline gets an evidence summary; every
    reading without a score that some mention gives gets an evidence
    note. Only restaurants with stored totals take part,
    `summary_batch_size` per AI call; asking again about unchanged
    evidence is answered from the cache. Returns how many restaurants
    got a summary or notes stored.
    """
    scored = mentions.scored(list(names))
    to_summarize = _restaurants_to_summarize(settings, mentions, scores, names, scored)
    stored = 0
    size = settings.summary_batch_size
    for start in range(0, len(to_summarize), size):
        context.stop_if_cancelled()
        batch = to_summarize[start : start + size]
        summaries = _ask(context, ai_client, prompt, batch)
        for restaurant_id, summary in summaries.items():
            scores.save_summary(
                restaurant_id,
                summary_to_json(
                    summary,
                    opinion_authors(scored.get(restaurant_id, [])),
                    ai_client.model,
                    prompt.version,
                ),
                context.clock.now(),
            )
        stored += len(summaries)
        logger.info(
            "search=%s stage=score summaries asked=%d stored=%d notes=%d",
            context.search.id,
            len(batch),
            len(summaries),
            sum(len(summary.notes) for summary in summaries.values()),
        )
    return stored


def _restaurants_to_summarize(
    settings: ScoringSettings,
    mentions: MentionRepository,
    scores: RestaurantScoreRepository,
    names: dict[UUID, str],
    scored: Mapping[UUID, list[ScoredMention]],
) -> list[RestaurantToSummarize]:
    """Return the restaurants with stored totals and thin evidence to describe."""
    totals = scores.current(list(names))
    wanted: list[tuple[UUID, bool, dict[str, list[ReadingEvidence]]]] = []
    for restaurant_id in names:
        if restaurant_id not in totals:
            continue
        restaurant_score = score_restaurant(totals[restaurant_id], settings)
        thin = _thin_readings(restaurant_score, scored.get(restaurant_id, []), settings)
        no_headline = restaurant_score.headline is None
        if no_headline or thin:
            wanted.append((restaurant_id, no_headline, thin))

    top = mentions.for_summary(
        [rid for rid, no_headline, _ in wanted if no_headline],
        settings.summary_mentions,
        settings.summary_mention_chars,
    )
    givers = [
        item.mention_id
        for _, _, thin in wanted
        for items in thin.values()
        for item in items
    ]
    texts = mentions.texts(givers, settings.summary_mention_chars)
    restaurants = []
    for restaurant_id, no_headline, thin in wanted:
        sent = dict(top.get(restaurant_id, []))
        for items in thin.values():
            for item in items:
                sent.setdefault(
                    item.mention_id, texts.get(item.mention_id, item.evidence)
                )
        if sent:
            restaurants.append(
                RestaurantToSummarize(
                    restaurant_id,
                    names[restaurant_id],
                    list(sent.items()),
                    wants_summary=no_headline,
                    thin_readings=thin,
                )
            )
    return restaurants


def _thin_readings(
    restaurant_score: RestaurantScore,
    scored: list[ScoredMention],
    settings: ScoringSettings,
) -> dict[str, list[ReadingEvidence]]:
    """Return each reading without a score that some mention gives.

    With its most upvoted mentions giving it, at most
    `summary_note_mentions` of them.
    """
    results = {**restaurant_score.aspects, "overall": restaurant_score.overall}
    by_upvotes = sorted(scored, key=lambda mention: -mention.upvotes)
    thin: dict[str, list[ReadingEvidence]] = {}
    for reading in READINGS:
        if results[reading].score is not None:
            continue
        items = [
            ReadingEvidence(
                mention.id,
                mention.signal.aspects[reading].sentiment,
                mention.signal.aspects[reading].evidence,
            )
            for mention in by_upvotes
            if reading in mention.signal.aspects
        ][: settings.summary_note_mentions]
        if items:
            thin[reading] = items
    return thin


def _ask(
    context: StageContext,
    ai_client: AiClient,
    prompt: Prompt,
    batch: list[RestaurantToSummarize],
) -> dict[UUID, RestaurantSummary]:
    """Return the checked summaries and notes; an unreadable answer gives none."""
    try:
        return ask_checked(
            context.services["gemini"],
            ai_client,
            context.search.id,
            prompt,
            summary_payload(batch),
            lambda answer: check_summaries(answer, batch),
        ).value
    except AiResponseError as error:
        logger.warning(
            "search=%s stage=score unreadable summary answer: %s",
            context.search.id,
            error.reason,
        )
        return {}
