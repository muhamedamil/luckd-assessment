"""Explanations: what S7 sends the AI about a scored restaurant, and checking it.

A restaurant with a headline gets an explanation: 3 to 6 sentences on
why it scored as it did, every sentence citing the mentions it rests
on. The AI sees only the restaurant's scores and, for each reading,
its most weighty mentions (positive and negative balanced where both
exist), so an explanation can say nothing the evidence does not.

The check never trusts the answer, and judges each explanation whole:
one sentence that cites nothing, a mention that does not exist or a
mention of another restaurant rejects it, with a reason. Mentions are
numbered across the whole batch, so the last two can be told apart.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from backend.ai.gemini import AiResponseError
from backend.scoring.aggregate import AspectScore, RestaurantScore, sentiment_bucket
from backend.scoring.citations import CitedText, number_mentions, without_written_ids
from backend.settings import ScoringSettings

MIN_SENTENCES = 3
# Later sentences are dropped; the first six already carry the reasoning.
MAX_SENTENCES = 6

NOT_RETURNED = "no explanation returned"
TOO_SHORT = f"fewer than {MIN_SENTENCES} sentences"
UNCITED = "a sentence cites no mention"
UNKNOWN_CITATION = "cites a mention that does not exist"
FOREIGN_CITATION = "cites another restaurant's mention"


@dataclass(frozen=True)
class GivenReading:
    """One mention's reading of an aspect (or overall) and its weight."""

    sentiment: float
    evidence: str
    weight: float


@dataclass(frozen=True)
class MentionToCite:
    """A mention sent with an explanation request, with every reading it gives."""

    mention_id: str
    text: str
    readings: Mapping[str, GivenReading]


@dataclass(frozen=True)
class RestaurantToExplain:
    """A ranked restaurant, its scores and the mentions sent about it."""

    restaurant_id: UUID
    name: str
    score: RestaurantScore
    mentions: list[MentionToCite] = field(default_factory=list)


@dataclass(frozen=True)
class ExplanationCheck:
    """The explanations that passed, and why each other restaurant got none."""

    explained: dict[UUID, list[CitedText]]
    rejected: dict[UUID, str]


class _Cited(BaseModel):
    model_config = ConfigDict(strict=True)

    text: str
    # Batch numbers ("3"); a model may write them as numbers.
    mention_ids: list[str | int] = Field(default_factory=list)


class _Entry(BaseModel):
    model_config = ConfigDict(strict=True)

    id: str | int
    sentences: list[_Cited]


def balanced_top(
    givers: Mapping[str, GivenReading], limit: int, settings: ScoringSettings
) -> list[str]:
    """Pick at most `limit` mentions giving one reading, weightiest first.

    Positive and negative mentions get half the places each; places one
    side cannot fill go to the weightiest of the rest, neutral included.
    """
    by_weight = sorted(givers, key=lambda mention_id: -givers[mention_id].weight)
    half = limit // 2
    sides = {
        side: [
            m
            for m in by_weight
            if sentiment_bucket(givers[m].sentiment, settings) == side
        ][:half]
        for side in ("positive", "negative")
    }
    chosen = set(sides["positive"]) | set(sides["negative"])
    rest = [m for m in by_weight if m not in chosen][: limit - len(chosen)]
    chosen |= set(rest)
    return [m for m in by_weight if m in chosen]


def explanation_payload(restaurants: list[RestaurantToExplain]) -> dict[str, Any]:
    """Return the AI input for one batch.

    Restaurants are numbered from 1, and mentions from 1 across the
    whole batch. Only the readings some mention gives are sent.
    """
    numbered = _mention_numbers(restaurants)
    return {
        "restaurants": [
            {
                "id": str(n),
                "name": restaurant.name,
                "headline": {
                    "score": _rounded(restaurant.score.headline),
                    "confidence": restaurant.score.headline_confidence,
                    "built_from": list(restaurant.score.basis),
                },
                "readings": {
                    reading: _reading_json(result)
                    for reading, result in _results(restaurant.score).items()
                    if result.positive + result.neutral + result.negative > 0
                },
                "mentions": [
                    {
                        "id": numbered[(n, mention.mention_id)],
                        "text": mention.text,
                        "readings": {
                            reading: {
                                "sentiment": given.sentiment,
                                "evidence": given.evidence,
                            }
                            for reading, given in mention.readings.items()
                        },
                    }
                    for mention in restaurant.mentions
                ],
            }
            for n, restaurant in enumerate(restaurants, start=1)
        ]
    }


def check_explanations(
    answer: Any, restaurants: list[RestaurantToExplain]
) -> ExplanationCheck:
    """Check the AI's answer for one batch.

    Every restaurant of the batch ends up either explained or rejected
    with a reason.

    Raises:
        AiResponseError: if the answer is not an object with a list of
            restaurants, so nothing in it can be read.
    """
    entries = answer.get("restaurants") if isinstance(answer, dict) else None
    if not isinstance(entries, list):
        raise AiResponseError("explain_scores answer has no list of restaurants")

    numbered = _mention_numbers(restaurants)
    in_batch = set(numbered.values())
    explained: dict[UUID, list[CitedText]] = {}
    rejected: dict[UUID, str] = {}
    for raw in entries:
        try:
            entry = _Entry.model_validate(raw)
        except ValidationError:
            continue
        number = str(entry.id).strip()
        if not number.isdigit() or not 1 <= int(number) <= len(restaurants):
            continue
        restaurant = restaurants[int(number) - 1]
        rid = restaurant.restaurant_id
        if rid in explained or rid in rejected:
            continue
        own = {
            numbered[(int(number), m.mention_id)]: m.mention_id
            for m in restaurant.mentions
        }
        sentences, problem = _checked_sentences(entry.sentences, own, in_batch)
        if problem is None:
            explained[rid] = sentences
        else:
            rejected[rid] = problem
    for restaurant in restaurants:
        rid = restaurant.restaurant_id
        if rid not in explained and rid not in rejected:
            rejected[rid] = NOT_RETURNED
    return ExplanationCheck(explained, rejected)


def explanation_to_json(
    sentences: list[CitedText],
    headline: float | None,
    model: str,
    prompt_version: str,
) -> dict[str, Any]:
    """Return a restaurant's explanation as stored.

    With the headline it explains, so it is not shown once the score
    has changed.
    """
    return {
        "sentences": [
            {"text": s.text, "mention_ids": list(s.mention_ids)} for s in sentences
        ],
        "omitted_reason": None,
        "headline": _rounded(headline),
        "model": model,
        "prompt_version": prompt_version,
    }


def omission_to_json(
    reason: str, headline: float | None, model: str, prompt_version: str
) -> dict[str, Any]:
    """Return the note stored when a restaurant's explanation was rejected twice."""
    return {
        "sentences": [],
        "omitted_reason": reason,
        "headline": _rounded(headline),
        "model": model,
        "prompt_version": prompt_version,
    }


def _checked_sentences(
    raw_sentences: list[_Cited], own: Mapping[str, str], in_batch: set[str]
) -> tuple[list[CitedText], str | None]:
    """Return the cited sentences, or the first reason to reject them all."""
    sentences: list[CitedText] = []
    for raw in raw_sentences[:MAX_SENTENCES]:
        text = without_written_ids(raw.text)
        if not text:
            continue
        cited = [str(number).strip() for number in raw.mention_ids]
        if not cited:
            return [], UNCITED
        for number in cited:
            if number not in own:
                return [], FOREIGN_CITATION if number in in_batch else UNKNOWN_CITATION
        sentences.append(
            CitedText(text, tuple(dict.fromkeys(own[number] for number in cited)))
        )
    if len(sentences) < MIN_SENTENCES:
        return [], TOO_SHORT
    return sentences, None


def _results(score: RestaurantScore) -> dict[str, AspectScore]:
    return {**score.aspects, "overall": score.overall}


def _reading_json(result: AspectScore) -> dict[str, Any]:
    return {
        "score": _rounded(result.score),
        "confidence": result.confidence,
        "n_eff": round(result.n_eff, 1),
        "authors": result.n_authors,
        "positive": result.positive,
        "neutral": result.neutral,
        "negative": result.negative,
    }


def _rounded(score: float | None) -> float | None:
    return None if score is None else round(score, 2)


def _mention_numbers(
    restaurants: list[RestaurantToExplain],
) -> dict[tuple[int, str], str]:
    return number_mentions([[m.mention_id for m in r.mentions] for r in restaurants])
