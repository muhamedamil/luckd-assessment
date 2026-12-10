"""Stage S3: find the restaurants named in the broad pass's threads."""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from backend.ai.checked_calls import ask_checked
from backend.ai.gemini import AiClient, AiResponseError
from backend.ai.prompts import load_prompt
from backend.discovery.mentions import add_text_matches
from backend.discovery.merge import NamePair, NameSighting, merge_names
from backend.discovery.names import appears_in, clean_name, is_dish_description
from backend.discovery.ranking import rank_candidates, to_candidate
from backend.discovery.threads import ThreadItem, batch_items, thread_items
from backend.pipeline import StageContext, StageFunction, StageResult
from backend.reddit.client import RedditClient
from backend.reddit.reader import RedditReader
from backend.restaurants import RestaurantRepository
from backend.search_candidates import SearchCandidateRepository
from backend.search_threads import SearchThreadRepository
from backend.settings import DiscoverySettings, RedditSettings

logger = logging.getLogger(__name__)

EXTRACT_PROMPT_NAME = "extract_names"
DISAMBIGUATE_PROMPT_NAME = "disambiguate_names"
MAX_NAME_LENGTH = 100


class _ExtractedName(BaseModel):
    model_config = ConfigDict(strict=True, str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=MAX_NAME_LENGTH)
    branch: str | None = Field(default=None, max_length=MAX_NAME_LENGTH)
    # Short batch ids ("1", "2"); a model may write them as numbers.
    item_ids: list[str | int]


class _ExtractionAnswer(BaseModel):
    model_config = ConfigDict(strict=True)

    restaurants: list[_ExtractedName]


class _PairJudgement(BaseModel):
    model_config = ConfigDict(strict=True)

    first: str
    second: str
    same: bool


class _DisambiguationAnswer(BaseModel):
    model_config = ConfigDict(strict=True)

    pairs: list[_PairJudgement]


@dataclass(frozen=True)
class Extraction:
    """A checked extraction answer.

    `dropped_ids` counts item ids that were not sent or whose text does
    not contain the name; a name left with no items is dropped too.
    """

    sightings: tuple[NameSighting, ...]
    dropped_ids: int


def extraction_payload(items: list[ThreadItem]) -> dict[str, Any]:
    """Return the AI input for one batch.

    Items are numbered from 1 within the batch: a model copies short ids
    reliably, where it garbled Reddit ids ("i47br2" for "t3_1i47br2").
    """
    return {
        "items": [
            {"id": str(number), "text": item.text}
            for number, item in enumerate(items, start=1)
        ]
    }


def check_extraction(answer: Any, items: list[ThreadItem]) -> Extraction:
    """Validate an extraction answer against the batch that was sent.

    The batch ids ("1", "2", ...) are mapped back to Reddit ids. A
    description the AI appended to a name is cut off first. Ids the AI
    invented, or that point at a text not containing the name, are
    dropped rather than trusted, so every count S4 ranks by traces to a
    post or comment that names the restaurant.

    Raises:
        AiResponseError: if the answer is not of the expected shape.
    """
    try:
        parsed = _ExtractionAnswer.model_validate(_wrapped(answer, "restaurants"))
    except ValidationError as error:
        raise AiResponseError(
            f"extract_names answer rejected: {_describe(error)}"
        ) from error
    by_batch_id = {str(number): item for number, item in enumerate(items, start=1)}
    sightings: list[NameSighting] = []
    dropped = 0
    for entry in parsed.restaurants:
        name = clean_name(entry.name)
        cited = {str(batch_id).strip() for batch_id in entry.item_ids}
        kept = tuple(
            dict.fromkeys(
                item.item_id
                for batch_id in sorted(cited, key=_numeric_order)
                if (item := by_batch_id.get(batch_id)) is not None
                and name
                and appears_in(name, item.text)
            )
        )
        dropped += len(cited) - len(kept)
        if kept:
            branch = entry.branch or None
            if branch is not None and is_dish_description(branch):
                branch = None
            sightings.append(NameSighting(name, branch, kept))
    return Extraction(tuple(sightings), dropped)


def check_disambiguation(answer: Any, asked: list[NamePair]) -> set[NamePair]:
    """Return the asked pairs the AI judged to be one restaurant.

    A pair left unanswered counts as two restaurants, the safe choice;
    judgements on pairs that were not asked are ignored.

    Raises:
        AiResponseError: if the answer is not of the expected shape.
    """
    try:
        parsed = _DisambiguationAnswer.model_validate(_wrapped(answer, "pairs"))
    except ValidationError as error:
        raise AiResponseError(
            f"disambiguate_names answer rejected: {_describe(error)}"
        ) from error
    asked_set = set(asked)
    return {
        pair
        for judgement in parsed.pairs
        if judgement.same
        and (pair := NamePair(judgement.first, judgement.second)) in asked_set
    }


def extract_names_stage(
    ai_client: AiClient,
    reddit_client: RedditClient,
    reddit_settings: RedditSettings,
    settings: DiscoverySettings,
    search_threads: SearchThreadRepository,
    restaurants: RestaurantRepository,
    candidates: SearchCandidateRepository,
) -> StageFunction:
    """Build stage S3 around `ai_client`, using the newest prompt versions."""
    extract_prompt = load_prompt(EXTRACT_PROMPT_NAME)
    disambiguate_prompt = load_prompt(DISAMBIGUATE_PROMPT_NAME)

    def extract_names(context: StageContext) -> StageResult:
        search = context.search
        gemini = context.services["gemini"]
        reader = RedditReader(
            context.services["reddit"], reddit_client, reddit_settings, context.clock
        )
        items = _read_thread_items(
            context,
            reader,
            search_threads.thread_ids(search.id),
            settings.max_item_chars,
        )
        batches = batch_items(
            items, settings.extraction_batch_input_tokens, settings.chars_per_token
        )

        sightings: list[NameSighting] = []
        dropped_ids = 0
        for done, batch in enumerate(batches, start=1):
            context.stop_if_cancelled()
            output = ask_checked(
                gemini,
                ai_client,
                search.id,
                extract_prompt,
                extraction_payload(batch),
                lambda answer, batch=batch: check_extraction(answer, batch),
            )
            sightings.extend(output.value.sightings)
            dropped_ids += output.value.dropped_ids
            context.record_progress({"extraction_batches": done})

        prompts_used = [extract_prompt.version]

        def decide_same(pairs: list[NamePair]) -> set[NamePair]:
            prompts_used.append(disambiguate_prompt.version)
            same: set[NamePair] = set()
            size = settings.disambiguation_pairs_per_call
            for start in range(0, len(pairs), size):
                context.stop_if_cancelled()
                asked = pairs[start : start + size]
                same |= ask_checked(
                    gemini,
                    ai_client,
                    search.id,
                    disambiguate_prompt,
                    {"pairs": [{"first": p.first, "second": p.second} for p in asked]},
                    _checker(asked),
                ).value
            logger.info(
                "search=%s stage=extract pairs_asked=%d judged_same=%d",
                search.id,
                len(pairs),
                len(same),
            )
            return same

        merged = merge_names(
            sightings,
            restaurants.all_known(),
            decide_same,
            settings.max_disambiguation_pairs,
        )
        cited = sum(len(entry.item_ids) for entry in merged)
        merged = add_text_matches(merged, items)
        logger.info(
            "search=%s stage=extract mentions_cited=%d mentions_after_text_match=%d",
            search.id,
            cited,
            sum(len(entry.item_ids) for entry in merged),
        )
        items_by_id = {item.item_id: item for item in items}
        ranked = rank_candidates(to_candidate(m, items_by_id) for m in merged)
        candidates.replace(search.id, ranked, ai_client.model, prompts_used)
        logger.info(
            "search=%s stage=extract items=%d batches=%d sightings=%d"
            " dropped_ids=%d names=%d",
            search.id,
            len(items),
            len(batches),
            len(sightings),
            dropped_ids,
            len(ranked),
        )
        return StageResult(
            counts={"extraction_batches": len(batches), "names_found": len(ranked)}
        )

    return extract_names


def _read_thread_items(
    context: StageContext,
    reader: RedditReader,
    thread_ids: list[str],
    max_item_chars: int,
) -> list[ThreadItem]:
    """Read the broad pass's threads again; they come from the cache.

    The broad pass fetched these exact requests, so reading them costs no
    Reddit call unless the cache was cleared in between.
    """
    items: list[ThreadItem] = []
    for thread_id in thread_ids:
        context.stop_if_cancelled()
        thread = reader.fetch_thread(context.search.id, thread_id)
        items.extend(thread_items(thread, max_item_chars))
    return items


def _wrapped(answer: Any, field: str) -> Any:
    """Read a bare list as the answer's one list field.

    The model sometimes answers `[...]` instead of `{"pairs": [...]}`;
    the entries are still validated in full.
    """
    return {field: answer} if isinstance(answer, list) else answer


def _numeric_order(batch_id: str) -> tuple[int, str]:
    return (int(batch_id), "") if batch_id.isdigit() else (0, batch_id)


def _checker(asked: list[NamePair]) -> Callable[[Any], set[NamePair]]:
    return lambda answer: check_disambiguation(answer, asked)


def _describe(error: ValidationError) -> str:
    """Summarize validation errors by field, leaving out the AI's text."""
    return "; ".join(
        f"{'.'.join(str(part) for part in issue['loc']) or 'answer'}: {issue['msg']}"
        for issue in error.errors(include_input=False, include_url=False)
    )
