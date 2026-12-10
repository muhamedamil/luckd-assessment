"""Mention signals: what S7 sends the AI, and checking what it answers.

A signal is the AI's reading of one mention: how sure it is the text is
about the restaurant, the language, a sentiment per aspect discussed
and for the overall reading (each with its confidence and the exact
evidence span), and flags. Readings the text does not give are left
out. The overall reading travels in `aspects` under "overall".

The check never trusts the answer. Ids must be ones that were sent;
an entry of the wrong shape counts as unanswered; an aspect whose
evidence span is not a substring of the mention text is rejected and
the rest of the signal kept. A mention left unanswered is retried once
by the stage, then marked failed.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from backend.ai.gemini import AiResponseError

ASPECTS = ("quality", "taste", "value")
# The writer's verdict on the restaurant as a whole, read like an aspect.
OVERALL = "overall"
READINGS = (*ASPECTS, OVERALL)
FLAG_NAMES = ("sarcasm", "hedging", "second_hand", "comparison", "promo_suspected")


@dataclass(frozen=True)
class MentionToScore:
    """A kept mention as the AI reads it."""

    mention_id: str
    restaurant_name: str
    # The cleaned text: links removed, emoji kept. Evidence spans must be
    # substrings of it.
    text: str
    parent_context: str | None


@dataclass(frozen=True)
class AspectReading:
    """The sentiment of one mention on one aspect."""

    # -1 (very negative) to 1 (very positive).
    sentiment: float
    # 0 to 1: how sure the reading is.
    confidence: float
    # The exact phrase of the mention that justifies the sentiment.
    evidence: str


@dataclass(frozen=True)
class Signal:
    """The AI's checked reading of one mention."""

    restaurant_match: float
    language: str
    aspects: Mapping[str, AspectReading]
    flags: Mapping[str, bool]
    # Aspects dropped by the check, with why ("evidence span not in text").
    rejected: Mapping[str, str] = field(default_factory=dict)

    def flagged(self, name: str) -> bool:
        """Return whether the AI raised flag `name`."""
        return bool(self.flags.get(name, False))

    def to_json(self) -> dict[str, Any]:
        """Return the signal as stored in `mentions.signal`."""
        return {
            "restaurant_match": self.restaurant_match,
            "language": self.language,
            "aspects": {
                aspect: {
                    "sentiment": reading.sentiment,
                    "confidence": reading.confidence,
                    "evidence": reading.evidence,
                }
                for aspect, reading in self.aspects.items()
            },
            "flags": dict(self.flags),
            "rejected": dict(self.rejected),
        }

    @classmethod
    def from_json(cls, stored: Mapping[str, Any]) -> "Signal":
        """Rebuild a signal stored by `to_json`."""
        return cls(
            restaurant_match=float(stored["restaurant_match"]),
            language=str(stored["language"]),
            aspects={
                aspect: AspectReading(
                    float(reading["sentiment"]),
                    float(reading["confidence"]),
                    str(reading["evidence"]),
                )
                for aspect, reading in stored["aspects"].items()
            },
            flags={name: bool(value) for name, value in stored["flags"].items()},
            rejected=dict(stored.get("rejected", {})),
        )


@dataclass(frozen=True)
class SignalCheck:
    """The checked answer to one batch.

    `signals` maps mention ids to their checked signal; `unanswered` maps
    every other sent mention id to why it has none.
    """

    signals: Mapping[str, Signal]
    unanswered: Mapping[str, str]


class _Reading(BaseModel):
    model_config = ConfigDict(strict=True)

    sentiment: float = Field(ge=-1, le=1)
    confidence: float = Field(ge=0, le=1)
    evidence: str = Field(min_length=1)


class _Entry(BaseModel):
    model_config = ConfigDict(strict=True)

    # Short batch ids ("1", "2"); a model may write them as numbers.
    id: str | int
    restaurant_match: float = Field(ge=0, le=1)
    language: str
    # Other keys (a "service" aspect, say) are ignored, not an error.
    aspects: dict[str, _Reading | None] = Field(default_factory=dict)
    flags: dict[str, bool] = Field(default_factory=dict)


def signal_payload(batch: list[MentionToScore]) -> dict[str, Any]:
    """Return the AI input for one batch, numbered from 1 within it."""
    return {
        "mentions": [
            {
                "id": str(number),
                "restaurant": mention.restaurant_name,
                "text": mention.text,
                "context": mention.parent_context,
            }
            for number, mention in enumerate(batch, start=1)
        ]
    }


def check_signals(answer: Any, batch: list[MentionToScore]) -> SignalCheck:
    """Check the AI's answer for `batch` and return the usable signals.

    Raises:
        AiResponseError: if the answer is not an object with a list of
            mentions, so nothing in it can be read.
    """
    if isinstance(answer, list):
        answer = {"mentions": answer}
    entries = answer.get("mentions") if isinstance(answer, dict) else None
    if not isinstance(entries, list):
        raise AiResponseError("score_mentions answer has no list of mentions")

    by_batch_id = {str(n): mention for n, mention in enumerate(batch, start=1)}
    signals: dict[str, Signal] = {}
    invalid: dict[str, str] = {}
    for raw in entries:
        batch_id = str(raw.get("id", "")).strip() if isinstance(raw, dict) else ""
        mention = by_batch_id.get(batch_id)
        if mention is None or mention.mention_id in signals:
            # An id that was not sent, or a second answer for one: ignored.
            continue
        try:
            entry = _Entry.model_validate(raw)
        except ValidationError as error:
            invalid[mention.mention_id] = _describe(error)
            continue
        signals[mention.mention_id] = _signal(entry, mention.text)

    unanswered = {
        mention.mention_id: invalid.get(mention.mention_id, "missing from the answer")
        for mention in batch
        if mention.mention_id not in signals
    }
    return SignalCheck(signals=signals, unanswered=unanswered)


def _signal(entry: _Entry, text: str) -> Signal:
    aspects: dict[str, AspectReading] = {}
    rejected: dict[str, str] = {}
    for aspect in READINGS:
        reading = entry.aspects.get(aspect)
        if reading is None:
            continue
        evidence = reading.evidence.strip()
        if not evidence or evidence not in text:
            rejected[aspect] = "evidence span not in text"
            continue
        aspects[aspect] = AspectReading(reading.sentiment, reading.confidence, evidence)
    return Signal(
        restaurant_match=entry.restaurant_match,
        language=entry.language.strip() or "unknown",
        aspects=aspects,
        flags={name: entry.flags.get(name, False) for name in FLAG_NAMES},
        rejected=rejected,
    )


def _describe(error: ValidationError) -> str:
    fields = "; ".join(
        ".".join(str(part) for part in issue["loc"]) or "entry"
        for issue in error.errors(include_input=False, include_url=False)
    )
    return f"invalid fields: {fields}"
