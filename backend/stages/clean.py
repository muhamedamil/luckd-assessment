"""Stage S6: clean the mentions of the restaurants this search collected."""

import logging
from collections.abc import Callable
from dataclasses import asdict
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, ValidationError

from backend.ai.checked_calls import ask_checked
from backend.ai.gemini import AiClient, AiResponseError
from backend.ai.prompts import load_prompt
from backend.cleaning.clean import UncertainMatch, clean_mentions
from backend.cleaning.entities import RestaurantNames
from backend.mentions import CollectionTarget, MentionRepository
from backend.pipeline import StageContext, StageFunction, StageResult
from backend.settings import CleaningSettings, CollectionSettings

logger = logging.getLogger(__name__)

RESOLVE_PROMPT_NAME = "resolve_mentions"


class _Judgement(BaseModel):
    model_config = ConfigDict(strict=True)

    # Short batch ids ("1", "2"); a model may write them as numbers.
    id: str | int
    about_restaurant: bool


class _ResolutionAnswer(BaseModel):
    model_config = ConfigDict(strict=True)

    mentions: list[_Judgement]


def resolution_payload(batch: list[UncertainMatch]) -> dict[str, Any]:
    """Return the AI input for one batch, numbered from 1 within it."""
    return {
        "mentions": [
            {
                "id": str(number),
                "restaurant": match.restaurant_name,
                "text": match.text,
                "context": match.parent_context,
            }
            for number, match in enumerate(batch, start=1)
        ]
    }


def check_resolution(answer: Any, batch: list[UncertainMatch]) -> set[str]:
    """Return the mention ids the AI judged to be about their restaurant.

    A mention left unanswered stays unconfirmed, the safe choice; ids
    that were not sent are ignored.

    Raises:
        AiResponseError: if the answer is not of the expected shape.
    """
    if isinstance(answer, list):
        answer = {"mentions": answer}
    try:
        parsed = _ResolutionAnswer.model_validate(answer)
    except ValidationError as error:
        fields = "; ".join(
            ".".join(str(part) for part in issue["loc"]) or "answer"
            for issue in error.errors(include_input=False, include_url=False)
        )
        raise AiResponseError(
            f"resolve_mentions answer rejected at: {fields}"
        ) from error
    by_batch_id = {
        str(number): match.mention_id for number, match in enumerate(batch, start=1)
    }
    return {
        mention_id
        for judgement in parsed.mentions
        if judgement.about_restaurant
        and (mention_id := by_batch_id.get(str(judgement.id).strip())) is not None
    }


def restaurants_to_clean(
    targets: list[CollectionTarget], search_id: UUID, uncleaned: set[UUID]
) -> list[CollectionTarget]:
    """Return the frozen restaurants this search cleans.

    Those it collected itself, plus any reused one whose mentions were
    never cleaned (its search stopped before S6). A restaurant cleaned by
    an earlier search keeps that search's cleaning.
    """
    return [
        target
        for target in targets
        if target.last_collected_by_search == search_id
        or target.restaurant_id in uncleaned
    ]


def clean_stage(
    ai_client: AiClient,
    settings: CleaningSettings,
    collection_settings: CollectionSettings,
    mentions: MentionRepository,
) -> StageFunction:
    """Build stage S6 around `ai_client`, used only for uncertain matches."""
    resolve_prompt = load_prompt(RESOLVE_PROMPT_NAME)

    def clean(context: StageContext) -> StageResult:
        search = context.search
        targets = mentions.collection_targets(search.id)
        frozen = [_names(target) for target in targets]
        uncleaned = mentions.restaurants_with_uncleaned_mentions(
            [target.restaurant_id for target in targets]
        )
        to_clean = [
            _names(target)
            for target in restaurants_to_clean(targets, search.id, uncleaned)
        ]
        if not to_clean:
            logger.info("search=%s stage=clean nothing to clean", search.id)
            return StageResult(counts=_counts(mentions, targets, 0, [], 0))

        records = mentions.for_cleaning([r.restaurant_id for r in to_clean])
        calls = 0

        def confirm(uncertain: list[UncertainMatch]) -> set[str]:
            nonlocal calls
            # Most upvoted first, so the calls allowed go where it matters;
            # the order does not depend on ids, so a rerun asks the same.
            ordered = sorted(
                uncertain,
                key=lambda m: (-m.upvotes, m.restaurant_name, m.text, m.mention_id),
            )
            size = settings.resolution_batch_size
            batches = [
                ordered[start : start + size] for start in range(0, len(ordered), size)
            ][: settings.max_resolution_calls]
            confirmed: set[str] = set()
            for batch in batches:
                context.stop_if_cancelled()
                confirmed |= ask_checked(
                    context.services["gemini"],
                    ai_client,
                    search.id,
                    resolve_prompt,
                    resolution_payload(batch),
                    _checker(batch),
                ).value
                calls += 1
                context.record_progress({"resolution_calls": calls})
            logger.info(
                "search=%s stage=clean uncertain=%d asked=%d confirmed=%d calls=%d",
                search.id,
                len(uncertain),
                sum(len(batch) for batch in batches),
                len(confirmed),
                calls,
            )
            return confirmed

        result = clean_mentions(
            records,
            to_clean,
            frozen,
            confirm,
            settings,
            collection_settings.relevant_sentence_chars,
        )
        context.stop_if_cancelled()
        mentions.save_cleaned(result.mentions)
        logger.info(
            "search=%s stage=clean restaurants=%d mentions=%d kept=%d",
            search.id,
            len(to_clean),
            len(result.mentions),
            result.kept,
        )
        steps = [asdict(step) for step in result.steps]
        return StageResult(
            counts=_counts(mentions, targets, len(to_clean), steps, calls)
        )

    return clean


def _counts(
    mentions: MentionRepository,
    targets: list[CollectionTarget],
    cleaned: int,
    steps: list[dict[str, Any]],
    calls: int,
) -> dict[str, Any]:
    kept, excluded = mentions.kept_and_excluded(
        [target.restaurant_id for target in targets]
    )
    return {
        "restaurants_cleaned": cleaned,
        "mentions_kept": kept,
        "mentions_excluded": excluded,
        "resolution_calls": calls,
        "cleaning_steps": steps,
    }


def _names(target: CollectionTarget) -> RestaurantNames:
    return RestaurantNames(target.restaurant_id, target.name, target.aliases)


def _checker(batch: list[UncertainMatch]) -> Callable[[Any], set[str]]:
    return lambda answer: check_resolution(answer, batch)
