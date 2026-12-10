"""Seam 2: the evaluation's math on a small fixed dataset, no AI or database."""

from dataclasses import replace
from itertools import count

import pytest

from backend.evaluation.checks import (
    mention_count_label,
    perturbations,
    split_half,
    unthresholded_score,
)
from backend.evaluation.report import split_half_rows
from backend.evaluation.rerun import ScoredText, compare_readings, rerun_sample
from backend.evaluation.stats import kendall_tau, spearman, top_overlap
from backend.scoring.aggregate import ScoredMention
from backend.scoring.signals import AspectReading, MentionToScore, Signal
from backend.settings import load_settings

_LOADED = load_settings(database_url="postgresql://unused@localhost/x")
SCORING = _LOADED.scoring
EVALUATION = _LOADED.evaluation
_ids = count(1)


def signal(
    sentiment: float,
    aspects: tuple[str, ...] = ("quality", "taste", "value"),
    flags: dict[str, bool] | None = None,
) -> Signal:
    reading = AspectReading(sentiment, 1.0, "span")
    return Signal(1.0, "en", {aspect: reading for aspect in aspects}, flags or {})


def mention(
    author: str,
    sentiment: float,
    upvotes: int = 0,
    flags: dict[str, bool] | None = None,
) -> ScoredMention:
    return ScoredMention(
        id=f"m{next(_ids):04d}",
        platform="reddit",
        author=author,
        upvotes=upvotes,
        signal=signal(sentiment, flags=flags),
    )


def consistent(prefix: str, sentiment: float, size: int) -> list[ScoredMention]:
    """Mentions from different authors that all say the same."""
    return [mention(f"{prefix}{n}", sentiment) for n in range(size)]


def test_spearman_is_one_for_the_same_order_and_minus_one_reversed() -> None:
    assert spearman([1, 2, 3, 4], [10, 20, 30, 40]) == pytest.approx(1.0)
    assert spearman([1, 2, 3, 4], [4, 3, 2, 1]) == pytest.approx(-1.0)
    # Ties share their mean rank.
    assert spearman([1, 1, 2], [5, 5, 9]) == pytest.approx(1.0)
    assert spearman([1, 2], [1, 2]) is None
    assert spearman([3, 3, 3], [1, 2, 3]) is None


def test_kendall_tau_counts_swapped_pairs() -> None:
    assert kendall_tau(["a", "b", "c", "d"], ["a", "b", "c", "d"]) == 1.0
    assert kendall_tau(["a", "b", "c", "d"], ["d", "c", "b", "a"]) == -1.0
    # One swapped pair of six: (5 - 1) / 6.
    assert kendall_tau(["a", "b", "c", "d"], ["b", "a", "c", "d"]) == pytest.approx(
        4 / 6
    )
    assert kendall_tau(["a"], ["a"]) is None


def test_top_overlap_is_the_share_of_the_top_kept() -> None:
    assert top_overlap(["a", "b", "c", "d"], ["b", "a", "d", "c"], 2) == 1.0
    assert top_overlap(["a", "b", "c", "d"], ["c", "d", "a", "b"], 2) == 0.0
    assert top_overlap(["a", "b"], ["b", "a"], 10) == 1.0


def test_mention_count_groups_are_named_by_their_bounds() -> None:
    bounds = (6, 12, 30)
    assert mention_count_label(2, bounds) == "under 6"
    assert mention_count_label(6, bounds) == "6-11"
    assert mention_count_label(29, bounds) == "12-29"
    assert mention_count_label(30, bounds) == "30 or more"


def test_halves_of_consistent_restaurants_agree_and_rank_alike() -> None:
    mentions = {
        "loved": consistent("a", 0.9, 12),
        "liked": consistent("b", 0.4, 12),
        "disliked": consistent("c", -0.5, 12),
    }

    result = split_half(mentions, SCORING, EVALUATION)

    assert result.restaurants == 3
    assert len(result.correlations) == EVALUATION.split_half_repeats
    assert all(value == pytest.approx(1.0) for value in result.correlations)
    group = {a.label: a for a in result.by_mention_count}["12-29"]
    assert group.restaurants == 3
    assert group.pairs == 3 * EVALUATION.split_half_repeats
    assert group.share == 1.0


def test_split_half_separates_halves_above_and_below_the_threshold() -> None:
    mixed = [mention(f"m{n}", 0.9 if n % 2 else -0.9) for n in range(4)]
    mentions = {
        "well_evidenced": consistent("a", 0.6, 20),
        "thin_and_mixed": mixed,
    }

    result = split_half(mentions, SCORING, EVALUATION)

    # Halves of 2 mentions are below the 3-author threshold; halves of 10
    # are above it.
    assert result.above_threshold.restaurants == 1
    assert result.above_threshold.share == 1.0
    assert result.below_threshold.restaurants == 1
    assert result.below_threshold.share is not None
    assert result.below_threshold.share < 1.0
    verdict = split_half_rows(result, EVALUATION)[-1]["sentence"]
    assert "supports showing" in verdict


def test_split_half_is_repeatable_with_the_same_seed() -> None:
    mentions = {
        name: [mention(f"{name}{n}", (n % 5) / 5 - 0.4) for n in range(9)]
        for name in ("r1", "r2", "r3", "r4")
    }

    first = split_half(mentions, SCORING, EVALUATION)
    second = split_half(mentions, SCORING, EVALUATION)
    other_seed = split_half(mentions, SCORING, replace(EVALUATION, seed=7))

    assert first == second
    assert first.correlations != other_seed.correlations


def test_an_unthresholded_score_needs_only_one_reading() -> None:
    assert unthresholded_score([mention("a", 0.5)], SCORING) == pytest.approx(
        (0.5 / (SCORING.prior_strength + 1) + 1) * 5
    )
    no_reading = ScoredMention("m-x", "reddit", "a", 0, signal(0.5, aspects=()))
    assert unthresholded_score([no_reading], SCORING) is None


def test_removing_the_top_upvoted_mention_can_reorder_restaurants() -> None:
    # "steady" ranks second, a little below "carried", whose lead rests on
    # one heavily upvoted mention.
    carried = [*consistent("c", 0.2, 5), mention("star", 1.0, upvotes=5000)]
    mentions = {"carried": carried, "steady": consistent("s", 0.3, 6)}
    names = {"carried": "Carried", "steady": "Steady"}

    results = {r.name: r for r in perturbations(mentions, names, SCORING, 10)}

    top = results["without_top_upvoted"]
    assert top.mentions_removed == 2
    assert top.kendall_tau == -1.0
    assert top.moved == 2
    assert top.top_overlap == 1.0


def test_one_mention_per_author_removes_an_authors_repeats() -> None:
    spammer = [mention("same", 1.0) for _ in range(6)]
    mentions = {
        "spammed": [*consistent("x", 0.1, 3), *spammer],
        "honest": consistent("h", 0.5, 6),
    }
    names = {"spammed": "Spammed", "honest": "Honest"}

    results = {r.name: r for r in perturbations(mentions, names, SCORING, 10)}

    per_author = results["one_per_author"]
    assert per_author.mentions_removed == 5
    assert per_author.restaurants == 2


def test_removing_promos_drops_only_flagged_mentions() -> None:
    flagged = mention("p", 1.0, flags={"promo_suspected": True})
    mentions = {
        "one": [*consistent("a", 0.5, 4), flagged],
        "two": consistent("b", 0.2, 4),
    }

    results = {r.name: r for r in perturbations(mentions, {}, SCORING, 10)}

    promos = results["without_promos"]
    assert promos.mentions_removed == 1
    # A suspected promotion already weighs nothing, so nothing moves.
    assert promos.kendall_tau == 1.0


def test_rerun_compares_direction_and_aspects_of_answered_mentions() -> None:
    def text(mention_id: str) -> MentionToScore:
        return MentionToScore(mention_id, "Toit", "Great beer", None)

    sample = [
        ScoredText(text("m1"), signal(0.8, ("taste",))),
        ScoredText(text("m2"), signal(0.8, ("taste", "value"))),
        ScoredText(text("m3"), signal(0.8, ("taste",))),
    ]
    fresh = {
        "m1": signal(0.6, ("taste",)),  # same direction, same aspects
        "m2": signal(-0.6, ("taste",)),  # flipped, lost "value"
        # m3 went unanswered and is left out.
    }

    result = compare_readings(sample, fresh, SCORING)

    assert (result.sampled, result.answered) == (3, 2)
    assert result.same_aspects == 1
    assert (result.readings_compared, result.same_sign) == (2, 1)


def test_rerun_sample_is_seeded_and_capped() -> None:
    candidates = [
        ScoredText(MentionToScore(f"m{n:02d}", "Toit", "text", None), signal(0.5))
        for n in range(50)
    ]

    first = rerun_sample(candidates, 30, seed=42)

    assert len(first) == 30
    assert first == rerun_sample(list(reversed(candidates)), 30, seed=42)
    assert len(rerun_sample(candidates[:5], 30, seed=42)) == 5
