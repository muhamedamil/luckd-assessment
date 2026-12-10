"""The evaluation's two checks that need no AI: split-half and perturbation.

Both work on every scored restaurant's kept, scored mentions, keyed by
restaurant id, and use the same scoring math as the results table.
"""

import random
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field

from backend.evaluation.stats import kendall_tau, spearman, top_overlap
from backend.scoring.aggregate import (
    AspectStats,
    ScoredMention,
    display_score,
    rank,
    restaurant_stats,
    score_restaurant,
)
from backend.scoring.signals import OVERALL
from backend.settings import EvaluationSettings, ScoringSettings

MentionsByRestaurant = Mapping[str, list[ScoredMention]]


@dataclass(frozen=True)
class Agreement:
    """How often the two halves of a group's restaurants agreed."""

    label: str
    restaurants: int
    # Splits where both halves had a score; agreement is over these.
    pairs: int
    agreeing: int

    @property
    def share(self) -> float | None:
        """The share of pairs that agreed; None with no pairs."""
        return self.agreeing / self.pairs if self.pairs else None


@dataclass(frozen=True)
class SplitHalfResult:
    """Split-half reliability over all repeats."""

    repeats: int
    restaurants: int
    # Spearman correlation across restaurants, per repeat where defined.
    correlations: list[float]
    by_mention_count: list[Agreement]
    # Pairs where both halves pass the insufficient-evidence threshold,
    # and pairs where at least one does not.
    above_threshold: Agreement
    below_threshold: Agreement


@dataclass(frozen=True)
class PerturbationResult:
    """How one change to the evidence moved the ranking."""

    name: str
    restaurants: int
    mentions_removed: int
    kendall_tau: float | None
    top_overlap: float
    # Restaurants whose position changed.
    moved: int


@dataclass
class _Tally:
    restaurants: set[str] = field(default_factory=set)
    pairs: int = 0
    agreeing: int = 0

    def add(self, restaurant_id: str, agree: bool) -> None:
        self.restaurants.add(restaurant_id)
        self.pairs += 1
        self.agreeing += int(agree)

    def agreement(self, label: str) -> Agreement:
        return Agreement(label, len(self.restaurants), self.pairs, self.agreeing)


def unthresholded_score(
    mentions: list[ScoredMention], settings: ScoringSettings
) -> float | None:
    """Score mentions as the headline does, but with no evidence threshold.

    The headline blend over every aspect with any weight, else the
    overall reading, each shrunk toward neutral as usual. None when no
    mention gives a reading. Halves are often too thin for a headline,
    and split-half needs a number for each.
    """
    stats = restaurant_stats(mentions, settings)

    def shrunk(aspect: AspectStats) -> float:
        return display_score(aspect.sum_ws / (settings.prior_strength + aspect.sum_w))

    blended = {
        aspect: weight
        for aspect, weight in settings.headline_weights.items()
        if stats[aspect].sum_w > 0
    }
    if blended:
        return sum(
            weight * shrunk(stats[aspect]) for aspect, weight in blended.items()
        ) / sum(blended.values())
    if stats[OVERALL].sum_w > 0:
        return shrunk(stats[OVERALL])
    return None


def has_headline(mentions: list[ScoredMention], settings: ScoringSettings) -> bool:
    """Return whether the mentions are enough for a headline score."""
    return (
        score_restaurant(restaurant_stats(mentions, settings), settings).headline
        is not None
    )


def mention_count_label(count: int, bounds: tuple[int, ...]) -> str:
    """Name the mention-count group `count` falls in ("6-11", "30 or more")."""
    lower = 0
    for bound in bounds:
        if count < bound:
            return f"under {bound}" if lower == 0 else f"{lower}-{bound - 1}"
        lower = bound
    return f"{lower} or more"


def split_half(
    mentions: MentionsByRestaurant,
    scoring: ScoringSettings,
    settings: EvaluationSettings,
) -> SplitHalfResult:
    """Split each restaurant's mentions in two at random, repeatedly.

    Each repeat shuffles every restaurant's mentions (seeded), scores
    both halves and correlates the halves across restaurants. Two halves
    agree when their scores are within `agreement_points`.
    """
    rng = random.Random(settings.seed)
    restaurant_ids = sorted(rid for rid, found in mentions.items() if len(found) >= 2)
    by_count = {
        mention_count_label(bound - 1, settings.mention_count_bounds): _Tally()
        for bound in (*settings.mention_count_bounds, 10**9)
    }
    above, below = _Tally(), _Tally()
    correlations: list[float] = []
    for _ in range(settings.split_half_repeats):
        first_scores: list[float] = []
        second_scores: list[float] = []
        for restaurant_id in restaurant_ids:
            ordered = sorted(mentions[restaurant_id], key=lambda m: m.id)
            shuffled = rng.sample(ordered, len(ordered))
            half = len(shuffled) // 2
            first, second = shuffled[:half], shuffled[half:]
            first_score = unthresholded_score(first, scoring)
            second_score = unthresholded_score(second, scoring)
            if first_score is None or second_score is None:
                continue
            first_scores.append(first_score)
            second_scores.append(second_score)
            agree = abs(first_score - second_score) <= settings.agreement_points
            label = mention_count_label(len(ordered), settings.mention_count_bounds)
            by_count[label].add(restaurant_id, agree)
            both_enough = has_headline(first, scoring) and has_headline(second, scoring)
            (above if both_enough else below).add(restaurant_id, agree)
        correlation = spearman(first_scores, second_scores)
        if correlation is not None:
            correlations.append(correlation)
    return SplitHalfResult(
        repeats=settings.split_half_repeats,
        restaurants=len(restaurant_ids),
        correlations=correlations,
        by_mention_count=[tally.agreement(label) for label, tally in by_count.items()],
        above_threshold=above.agreement("both halves have enough evidence"),
        below_threshold=below.agreement("a half has too little evidence"),
    )


def ranking(
    mentions: MentionsByRestaurant,
    restaurant_ids: list[str],
    names: Mapping[str, str],
    scoring: ScoringSettings,
) -> list[str]:
    """Rank restaurants as the results table does; ties by name."""
    scores = {
        rid: score_restaurant(restaurant_stats(mentions.get(rid, []), scoring), scoring)
        for rid in restaurant_ids
    }
    by_name = sorted(restaurant_ids, key=lambda rid: (names.get(rid, ""), rid))
    return rank(scores, {rid: place for place, rid in enumerate(by_name)})


def without_promos(found: list[ScoredMention]) -> list[ScoredMention]:
    """Drop the mentions the AI suspected of being promotions."""
    return [m for m in found if not m.signal.flagged("promo_suspected")]


def without_top_upvoted(found: list[ScoredMention]) -> list[ScoredMention]:
    """Drop the restaurant's single most upvoted mention."""
    if not found:
        return []
    top = max(found, key=lambda m: (m.upvotes, m.id))
    return [m for m in found if m.id != top.id]


def one_per_author(found: list[ScoredMention]) -> list[ScoredMention]:
    """Keep each author's most upvoted mention only."""
    best: dict[str, ScoredMention] = {}
    for mention in sorted(found, key=lambda m: (-m.upvotes, m.id)):
        best.setdefault(mention.author or f"mention:{mention.id}", mention)
    return sorted(best.values(), key=lambda m: m.id)


PERTURBATIONS: dict[str, Callable[[list[ScoredMention]], list[ScoredMention]]] = {
    "without_promos": without_promos,
    "without_top_upvoted": without_top_upvoted,
    "one_per_author": one_per_author,
}


def perturbations(
    mentions: MentionsByRestaurant,
    names: Mapping[str, str],
    scoring: ScoringSettings,
    top_n: int,
) -> list[PerturbationResult]:
    """Rerank after each change to the evidence and compare with the original.

    Over the restaurants with a headline score; one a change leaves with
    too little evidence drops to the bottom tier, which counts as moving.
    """
    ranked_ids = [
        rid for rid in sorted(mentions) if has_headline(mentions[rid], scoring)
    ]
    original = ranking(mentions, ranked_ids, names, scoring)
    results: list[PerturbationResult] = []
    for name, change in PERTURBATIONS.items():
        changed = {rid: change(mentions[rid]) for rid in ranked_ids}
        reranked = ranking(changed, ranked_ids, names, scoring)
        results.append(
            PerturbationResult(
                name=name,
                restaurants=len(ranked_ids),
                mentions_removed=sum(
                    len(mentions[rid]) - len(changed[rid]) for rid in ranked_ids
                ),
                kendall_tau=kendall_tau(original, reranked),
                top_overlap=top_overlap(original, reranked, top_n),
                moved=sum(
                    1 for place, rid in enumerate(original) if reranked[place] != rid
                ),
            )
        )
    return results
