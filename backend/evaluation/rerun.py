"""Rerun stability: read a sample of mentions again and compare readings.

Choosing the sample and comparing two readings are pure; reading again
goes through the usual AI limits, with the evaluation's id in the cache
key so the stored answers are not simply reused.
"""

import logging
import random
from collections.abc import Mapping
from dataclasses import dataclass
from uuid import UUID

from backend.ai.checked_calls import ask_checked
from backend.ai.gemini import AiClient, AiResponseError
from backend.ai.prompts import Prompt
from backend.core.guarded_calls import GuardedService
from backend.scoring.aggregate import sentiment_bucket
from backend.scoring.signals import (
    MentionToScore,
    Signal,
    SignalCheck,
    check_signals,
    signal_payload,
)
from backend.settings import ScoringSettings

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ScoredText:
    """A kept mention with the signal the current prompt gave it."""

    mention: MentionToScore
    signal: Signal


@dataclass(frozen=True)
class RerunResult:
    """How a second reading of the sample compared with the stored one."""

    sampled: int
    # Mentions the second reading answered; the rest are left out.
    answered: int
    # Answered mentions whose second reading gave the same set of
    # aspects (and overall reading).
    same_aspects: int
    # Aspects read both times, and those with the same sign (positive,
    # neutral or negative) both times.
    readings_compared: int
    same_sign: int


def rerun_sample(
    candidates: list[ScoredText], size: int, seed: int
) -> list[ScoredText]:
    """Pick `size` mentions at random (seeded), in a stable order."""
    ordered = sorted(candidates, key=lambda item: item.mention.mention_id)
    return random.Random(seed).sample(ordered, min(size, len(ordered)))


def compare_readings(
    sample: list[ScoredText],
    fresh: Mapping[str, Signal],
    settings: ScoringSettings,
) -> RerunResult:
    """Compare each sampled mention's stored reading with its fresh one."""
    answered = same_aspects = compared = same_sign = 0
    for item in sample:
        again = fresh.get(item.mention.mention_id)
        if again is None:
            continue
        answered += 1
        stored = item.signal.aspects
        if set(stored) == set(again.aspects):
            same_aspects += 1
        for aspect in set(stored) & set(again.aspects):
            compared += 1
            same_sign += sentiment_bucket(
                stored[aspect].sentiment, settings
            ) == sentiment_bucket(again.aspects[aspect].sentiment, settings)
    return RerunResult(len(sample), answered, same_aspects, compared, same_sign)


def read_again(
    gemini: GuardedService,
    client: AiClient,
    prompt: Prompt,
    evaluation_id: UUID,
    sample: list[ScoredText],
    batch_size: int,
) -> dict[str, Signal]:
    """Ask the AI to read the sampled mentions again, in S7's batches.

    Raises `BudgetExceededError` at a cap, like any AI call; an
    unreadable answer leaves its batch unanswered.
    """
    fresh: dict[str, Signal] = {}
    for start in range(0, len(sample), batch_size):
        batch = [item.mention for item in sample[start : start + batch_size]]
        try:
            checked: SignalCheck = ask_checked(
                gemini,
                client,
                evaluation_id,
                prompt,
                signal_payload(batch),
                lambda answer, batch=batch: check_signals(answer, batch),
                fresh_for=evaluation_id,
            ).value
        except AiResponseError as error:
            logger.warning(
                "evaluation=%s rerun batch unreadable: %s", evaluation_id, error.reason
            )
            continue
        fresh.update(checked.signals)
    return fresh
