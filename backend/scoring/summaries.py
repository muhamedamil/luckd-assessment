"""Evidence summaries and notes: what S7 sends the AI, and checking it.

Where the evidence is too thin for a score, the results still say what
the few opinions are, in words, each claim citing its mentions:

- a restaurant without a headline gets an evidence summary: 1-3
  sentences on what its mentions say;
- every aspect or overall reading without a score that some mention
  gives gets an evidence note: one short phrase that states how many
  people gave those opinions ("2 people found it overpriced").

The check never trusts the answer. Mentions are numbered across the
whole batch, so a citation of another restaurant's mention is caught.
A summary sentence must cite only its restaurant's mentions; a note
must cite only the mentions that gave its reading, state the number
of people as a digit and stay short. Anything else is dropped.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from backend.ai.gemini import AiResponseError

# A summary is 1 to 3 sentences; later checked sentences are dropped.
MAX_SENTENCES = 3
# A note fits a table cell.
MAX_NOTE_CHARS = 120
# Batch numbers a model sometimes writes into the text ("[mentions 5, 6]");
# the citations already carry them, and they mean nothing to a reader.
_WRITTEN_IDS = re.compile(
    r"\s*[\[(]\s*mentions?\s+[\d,\s]*(?:and\s+\d+)?\s*[\])]", re.I
)


@dataclass(frozen=True)
class ReadingEvidence:
    """One mention's reading of an aspect (or overall), as the AI is shown it."""

    mention_id: str
    sentiment: float
    evidence: str


@dataclass(frozen=True)
class RestaurantToSummarize:
    """A restaurant with thin evidence and the mentions sent about it."""

    restaurant_id: UUID
    name: str
    # (mention id, cleaned text) of every mention sent, most upvoted first.
    mentions: list[tuple[str, str]]
    # Whether it has no headline, so it needs an evidence summary.
    wants_summary: bool = True
    # Each reading without a score that some mention gives, with the
    # mentions giving it; each gets an evidence note.
    thin_readings: Mapping[str, list[ReadingEvidence]] = field(default_factory=dict)


@dataclass(frozen=True)
class CitedText:
    """A checked sentence or note and the mention ids it cites."""

    text: str
    mention_ids: tuple[str, ...]


@dataclass(frozen=True)
class RestaurantSummary:
    """A restaurant's checked evidence summary and notes."""

    sentences: list[CitedText]
    # Reading name ("value", "overall") to its note.
    notes: dict[str, CitedText]


class _Cited(BaseModel):
    model_config = ConfigDict(strict=True)

    text: str = Field(min_length=1)
    # Batch numbers ("3"); a model may write them as numbers.
    mention_ids: list[str | int] = Field(default_factory=list)


class _Entry(BaseModel):
    model_config = ConfigDict(strict=True)

    id: str | int
    sentences: list[_Cited] = Field(default_factory=list)
    readings: dict[str, _Cited | None] = Field(default_factory=dict)


def summary_payload(restaurants: list[RestaurantToSummarize]) -> dict[str, Any]:
    """Return the AI input for one batch.

    Restaurants are numbered from 1, and mentions from 1 across the
    whole batch, so no two mentions share a number.
    """
    numbered = _mention_numbers(restaurants)
    return {
        "restaurants": [
            {
                "id": str(n),
                "name": restaurant.name,
                "summarize": restaurant.wants_summary,
                "mentions": [
                    {"id": numbered[(n, mention_id)], "text": text}
                    for mention_id, text in restaurant.mentions
                ],
                "readings": {
                    reading: [
                        {
                            "mention_id": numbered[(n, item.mention_id)],
                            "sentiment": item.sentiment,
                            "evidence": item.evidence,
                        }
                        for item in items
                    ]
                    for reading, items in restaurant.thin_readings.items()
                },
            }
            for n, restaurant in enumerate(restaurants, start=1)
        ]
    }


def check_summaries(
    answer: Any, restaurants: list[RestaurantToSummarize]
) -> dict[UUID, RestaurantSummary]:
    """Check the AI's answer for one batch and return what is usable.

    A restaurant appears only if a summary sentence or a note survived.

    Raises:
        AiResponseError: if the answer is not an object with a list of
            restaurants, so nothing in it can be read.
    """
    entries = answer.get("restaurants") if isinstance(answer, dict) else None
    if not isinstance(entries, list):
        raise AiResponseError("summarize_evidence answer has no list of restaurants")

    numbered = _mention_numbers(restaurants)
    summaries: dict[UUID, RestaurantSummary] = {}
    for raw in entries:
        try:
            entry = _Entry.model_validate(raw)
        except ValidationError:
            continue
        number = str(entry.id).strip()
        if not number.isdigit() or not 1 <= int(number) <= len(restaurants):
            continue
        restaurant = restaurants[int(number) - 1]
        if restaurant.restaurant_id in summaries:
            continue
        summary = _checked_entry(entry, restaurant, int(number), numbered)
        if summary.sentences or summary.notes:
            summaries[restaurant.restaurant_id] = summary
    return summaries


def summary_to_json(
    summary: RestaurantSummary,
    opinion_authors: int,
    model: str,
    prompt_version: str,
) -> dict[str, Any]:
    """Return a restaurant's summary and notes as stored."""
    return {
        "sentences": [_cited_json(s) for s in summary.sentences],
        "notes": {reading: _cited_json(n) for reading, n in summary.notes.items()},
        "opinion_authors": opinion_authors,
        "model": model,
        "prompt_version": prompt_version,
    }


def _checked_entry(
    entry: _Entry,
    restaurant: RestaurantToSummarize,
    number: int,
    numbered: Mapping[tuple[int, str], str],
) -> RestaurantSummary:
    """Keep the sentences and notes whose citations hold."""
    own = {
        numbered[(number, mention_id)]: mention_id
        for mention_id, _ in restaurant.mentions
    }
    sentences = (
        [cited for raw in entry.sentences if (cited := _cited(raw, own)) is not None][
            :MAX_SENTENCES
        ]
        if restaurant.wants_summary
        else []
    )
    notes: dict[str, CitedText] = {}
    for reading, items in restaurant.thin_readings.items():
        raw = entry.readings.get(reading)
        givers = {
            numbered[(number, item.mention_id)]: item.mention_id for item in items
        }
        note = _cited(raw, givers) if raw is not None else None
        if note is not None and _is_short_and_counted(note.text):
            notes[reading] = note
    return RestaurantSummary(sentences, notes)


def _cited(raw: _Cited, allowed: Mapping[str, str]) -> CitedText | None:
    """Return the text with real mention ids, or None if it cites badly."""
    cited = [str(number).strip() for number in raw.mention_ids]
    text = _WRITTEN_IDS.sub("", raw.text).strip()
    if not text or not cited or any(number not in allowed for number in cited):
        return None
    return CitedText(text, tuple(dict.fromkeys(allowed[n] for n in cited)))


def _is_short_and_counted(note: str) -> bool:
    """A note fits a cell and says how many people, as a digit."""
    return len(note) <= MAX_NOTE_CHARS and any(char.isdigit() for char in note)


def _cited_json(cited: CitedText) -> dict[str, Any]:
    return {"text": cited.text, "mention_ids": list(cited.mention_ids)}


def _mention_numbers(
    restaurants: list[RestaurantToSummarize],
) -> dict[tuple[int, str], str]:
    """Number every (restaurant number, mention id) from 1 across the batch."""
    numbers: dict[tuple[int, str], str] = {}
    for n, restaurant in enumerate(restaurants, start=1):
        for mention_id, _ in restaurant.mentions:
            numbers[(n, mention_id)] = str(len(numbers) + 1)
    return numbers
