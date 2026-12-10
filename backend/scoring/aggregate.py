"""Turn scored mentions into aspect scores, confidence labels and a ranking.

The spec's "Scoring" section, as pure functions. A mention's weight on
an aspect is

    c_entity * c_sentiment * promo_f * upvote_f * author_f * second_hand_f

A restaurant's evidence on an aspect (or on its overall reading) is
kept as totals (`AspectStats`). The score shrinks the weighted mean
toward neutral, as if every restaurant also had `k` mentions of weight
1 and sentiment 0:

    sum(w * s) / (k + sum(w))

Neutral rather than a global mean, so one heavily discussed restaurant
cannot set every other restaurant's prior, and a score does not drift
as more restaurants are scored.
"""

import math
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass
from typing import Any, TypeVar

from backend.scoring.signals import ASPECTS, OVERALL, READINGS, Signal
from backend.settings import ScoringSettings

INSUFFICIENT = "insufficient"
LOW = "low"
MEDIUM = "medium"
HIGH = "high"
_LABEL_ORDER = (INSUFFICIENT, LOW, MEDIUM, HIGH)

K = TypeVar("K")


@dataclass(frozen=True)
class ScoredMention:
    """A kept mention with its checked signal."""

    id: str
    platform: str
    # Salted author hash; None when unknown, and then the mention counts
    # as its own author.
    author: str | None
    upvotes: int
    signal: Signal


@dataclass(frozen=True)
class AspectStats:
    """A restaurant's weighted evidence on one aspect."""

    sum_w: float = 0.0
    sum_ws: float = 0.0
    sum_w2: float = 0.0
    # Distinct authors and platforms among mentions with non-zero weight.
    authors: int = 0
    platforms: tuple[str, ...] = ()
    positive: int = 0
    neutral: int = 0
    negative: int = 0

    @property
    def n_eff(self) -> float:
        """The effective number of independent mentions."""
        return self.sum_w**2 / self.sum_w2 if self.sum_w2 > 0 else 0.0

    def to_json(self) -> dict[str, Any]:
        """Return the totals as stored in `restaurant_scores.stats`."""
        return {**asdict(self), "platforms": list(self.platforms)}

    @classmethod
    def from_json(cls, stored: Mapping[str, Any]) -> "AspectStats":
        """Rebuild totals stored by `to_json`."""
        return cls(**{**stored, "platforms": tuple(stored.get("platforms", ()))})


@dataclass(frozen=True)
class AspectScore:
    """One aspect of one restaurant, as the results and panel show it."""

    # 0-10 display score; None means "not enough evidence".
    score: float | None
    confidence: str
    n_eff: float
    n_authors: int
    positive: int
    neutral: int
    negative: int


@dataclass(frozen=True)
class RestaurantScore:
    """A restaurant's aspect scores, overall reading and headline."""

    aspects: Mapping[str, AspectScore]
    overall: AspectScore
    # 0-10; None means "not enough evidence".
    headline: float | None
    headline_confidence: str
    # Ties on the headline go to the restaurant with more evidence behind it.
    headline_n_eff: float
    # The aspects the headline blends, or ("overall",); empty without one.
    basis: tuple[str, ...] = ()


def display_score(sentiment: float) -> float:
    """Map a sentiment in [-1, 1] to the 0-10 display scale."""
    return (sentiment + 1) * 5


def upvote_factor(upvotes: int, settings: ScoringSettings) -> float:
    """Return the capped bonus for a well-upvoted mention."""
    bonus = settings.upvote_factor_per_doubling * math.log2(1 + max(upvotes, 0))
    return min(1 + bonus, settings.upvote_factor_cap)


def mention_weights(
    mentions: Iterable[ScoredMention], settings: ScoringSettings
) -> dict[str, dict[str, float]]:
    """Return each mention's weight on every aspect it discusses.

    `mentions` are one restaurant's scored mentions: an author's n of
    them each count 1/sqrt(n).
    """
    mentions = list(mentions)
    per_author = Counter(_author(mention) for mention in mentions)
    weights: dict[str, dict[str, float]] = {}
    for mention in mentions:
        signal = mention.signal
        shared = (
            signal.restaurant_match
            * (0.0 if signal.flagged("promo_suspected") else 1.0)
            * upvote_factor(mention.upvotes, settings)
            / math.sqrt(per_author[_author(mention)])
            * (settings.second_hand_factor if signal.flagged("second_hand") else 1.0)
        )
        doubt = (
            settings.sarcasm_or_hedging_factor
            if signal.flagged("sarcasm") or signal.flagged("hedging")
            else 1.0
        )
        weights[mention.id] = {
            aspect: shared * reading.confidence * doubt
            for aspect, reading in signal.aspects.items()
        }
    return weights


def restaurant_stats(
    mentions: Iterable[ScoredMention], settings: ScoringSettings
) -> dict[str, AspectStats]:
    """Return one restaurant's evidence totals per aspect and overall."""
    mentions = list(mentions)
    weights = mention_weights(mentions, settings)
    return {
        aspect: _aspect_stats(
            [
                (mention, weights[mention.id][aspect])
                for mention in mentions
                if weights[mention.id].get(aspect, 0.0) > 0
            ],
            aspect,
            settings,
        )
        for aspect in READINGS
    }


def opinion_authors(mentions: Iterable[ScoredMention]) -> int:
    """Return how many distinct authors gave any reading of a restaurant."""
    return len({_author(m) for m in mentions if m.signal.aspects})


def sentiment_bucket(sentiment: float, settings: ScoringSettings) -> str:
    """Return "positive", "neutral" or "negative" for a sentiment."""
    if sentiment > settings.neutral_band:
        return "positive"
    if sentiment < -settings.neutral_band:
        return "negative"
    return "neutral"


def confidence_label(stats: AspectStats, settings: ScoringSettings) -> str:
    """Return how far an aspect's score can be trusted."""
    n_eff = stats.n_eff
    if (
        n_eff < settings.insufficient_below_n_eff
        or stats.authors < settings.insufficient_below_authors
    ):
        return INSUFFICIENT
    if n_eff < settings.low_below_n_eff:
        return LOW
    if n_eff < settings.medium_below_n_eff:
        return MEDIUM
    if len(stats.platforms) <= 1 and n_eff < settings.single_platform_high_n_eff:
        return MEDIUM
    return HIGH


def aspect_score(stats: AspectStats, settings: ScoringSettings) -> AspectScore:
    """Score one aspect (or the overall reading), shrunk toward neutral."""
    label = confidence_label(stats, settings)
    shrunk = stats.sum_ws / (settings.prior_strength + stats.sum_w)
    return AspectScore(
        score=None if label == INSUFFICIENT else display_score(shrunk),
        confidence=label,
        n_eff=stats.n_eff,
        n_authors=stats.authors,
        positive=stats.positive,
        neutral=stats.neutral,
        negative=stats.negative,
    )


def score_restaurant(
    stats: Mapping[str, AspectStats], settings: ScoringSettings
) -> RestaurantScore:
    """Score every aspect and the overall reading, and pick the headline.

    The headline renormalizes the aspect weights over the aspects with
    sufficient evidence. With none, it is the overall reading's score
    when that has sufficient evidence, and otherwise "not enough
    evidence". Its confidence is the lowest label in its basis.
    """
    aspects = {
        aspect: aspect_score(stats.get(aspect, AspectStats()), settings)
        for aspect in ASPECTS
    }
    overall = aspect_score(stats.get(OVERALL, AspectStats()), settings)
    blended = {
        aspect: weight
        for aspect, weight in settings.headline_weights.items()
        if aspects[aspect].score is not None
    }
    if blended:
        total = sum(blended.values())
        headline = (
            sum(weight * (aspects[a].score or 0.0) for a, weight in blended.items())
            / total
        )
        basis = {aspect: aspects[aspect] for aspect in blended}
    elif overall.score is not None:
        headline = overall.score
        basis = {OVERALL: overall}
    else:
        return RestaurantScore(aspects, overall, None, INSUFFICIENT, 0.0)
    return RestaurantScore(
        aspects=aspects,
        overall=overall,
        headline=headline,
        headline_confidence=min(
            (score.confidence for score in basis.values()), key=_LABEL_ORDER.index
        ),
        headline_n_eff=sum(score.n_eff for score in basis.values()),
        basis=tuple(basis),
    )


def ranking_tier(basis: tuple[str, ...]) -> int:
    """Return the tier a headline basis ranks in; lower ranks first.

    Two or more aspects, then one aspect, then overall only, then "not
    enough evidence": a score built from less never outranks one built
    from more, as they measure different things.
    """
    if not basis:
        return 3
    if basis == (OVERALL,):
        return 2
    return 0 if len(basis) >= 2 else 1


def rank(scores: Mapping[K, RestaurantScore], tiebreak: Mapping[K, int]) -> list[K]:
    """Order restaurants for the results table.

    By ranking tier, then headline descending, then more evidence
    (`headline_n_eff`), then `tiebreak` ascending (the frozen-list rank).
    """

    def order(key: K) -> tuple[int, float, float, int]:
        score = scores[key]
        return (
            ranking_tier(score.basis),
            -(score.headline or 0.0),
            -score.headline_n_eff,
            tiebreak[key],
        )

    return sorted(scores, key=order)


def _author(mention: ScoredMention) -> str:
    return mention.author or f"mention:{mention.id}"


def _aspect_stats(
    weighted: list[tuple[ScoredMention, float]],
    aspect: str,
    settings: ScoringSettings,
) -> AspectStats:
    buckets = Counter(
        sentiment_bucket(mention.signal.aspects[aspect].sentiment, settings)
        for mention, _ in weighted
    )
    return AspectStats(
        sum_w=sum(weight for _, weight in weighted),
        sum_ws=sum(
            weight * mention.signal.aspects[aspect].sentiment
            for mention, weight in weighted
        ),
        sum_w2=sum(weight**2 for _, weight in weighted),
        authors=len({_author(mention) for mention, _ in weighted}),
        platforms=tuple(sorted({mention.platform for mention, _ in weighted})),
        positive=buckets["positive"],
        neutral=buckets["neutral"],
        negative=buckets["negative"],
    )
