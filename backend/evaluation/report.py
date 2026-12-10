"""Assemble the evaluation report: each number with one plain sentence."""

from statistics import mean
from typing import Any

from backend.evaluation.checks import Agreement, PerturbationResult, SplitHalfResult
from backend.evaluation.rerun import RerunResult
from backend.settings import EvaluationSettings

SPLIT_HALF = "Split-half reliability"
BY_MENTION_COUNT = "Agreement by mention count"
BY_THRESHOLD = "Agreement by evidence threshold"
RERUN = "Rerun stability"
PERTURBATION = "Perturbation"

_PERTURBATION_TEXT = {
    "without_promos": "Removing the mentions the AI suspected of being promotions",
    "without_top_upvoted": "Removing each restaurant's most upvoted mention",
    "one_per_author": "Keeping only one mention per author",
}
_PERTURBATION_LABELS = {
    "without_promos": "Without suspected promotions",
    "without_top_upvoted": "Without the top-upvoted mention",
    "one_per_author": "One mention per author",
}


def row(
    group: str,
    label: str,
    value: float | None,
    unit: str,
    detail: str,
    sentence: str,
) -> dict[str, Any]:
    """Return one report row; `unit` is "correlation", "share" or "tau"."""
    return {
        "group": group,
        "label": label,
        "value": value,
        "unit": unit,
        "detail": detail,
        "sentence": sentence,
    }


def split_half_rows(
    result: SplitHalfResult, settings: EvaluationSettings
) -> list[dict[str, Any]]:
    """The correlation, then agreement by mention count and by threshold."""
    points = f"{settings.agreement_points:g}"
    rows = [_correlation_row(result)]
    rows += [
        _agreement_row(
            BY_MENTION_COUNT,
            agreement,
            f"For restaurants with {agreement.label} scored mentions, two random "
            f"halves gave scores within {points} point of each other in "
            f"{{share}} of splits.",
            "No restaurant has this many scored mentions yet.",
        )
        for agreement in result.by_mention_count
    ]
    rows.append(
        _agreement_row(
            BY_THRESHOLD,
            result.above_threshold,
            "When both halves have enough evidence for a score, they agree within "
            f"{points} point in {{share}} of splits.",
            "No split left both halves with enough evidence for a score.",
        )
    )
    rows.append(
        _agreement_row(
            BY_THRESHOLD,
            result.below_threshold,
            f"When a half has too little evidence, they agree within {points} point "
            f"in {{share}} of splits. {_threshold_verdict(result)}",
            "Every split left both halves with enough evidence for a score.",
        )
    )
    return rows


def rerun_rows(result: RerunResult) -> list[dict[str, Any]]:
    """Agreement on the sign of each reading and on the set of aspects."""
    detail = f"{result.answered} of {result.sampled} mentions re-read"
    if result.answered == 0:
        missing = "No mention could be read again, so this was not measured."
        return [
            row(RERUN, "Same sentiment direction", None, "share", detail, missing),
            row(RERUN, "Same aspects found", None, "share", detail, missing),
        ]
    sign = (
        result.same_sign / result.readings_compared
        if result.readings_compared
        else None
    )
    aspects = result.same_aspects / result.answered
    return [
        row(
            RERUN,
            "Same sentiment direction",
            sign,
            "share",
            f"{_count(result.readings_compared, 'reading')} compared; {detail}",
            "Read a second time with the cache bypassed, "
            + (
                f"{sign:.0%} of readings kept the same direction (positive, neutral "
                "or negative)."
                if sign is not None
                else "no aspect was read both times, so direction was not compared."
            ),
        ),
        row(
            RERUN,
            "Same aspects found",
            aspects,
            "share",
            detail,
            f"{aspects:.0%} of re-read mentions were found to discuss exactly the "
            "same aspects (quality, taste, value, overall) as the first time.",
        ),
    ]


def perturbation_rows(
    results: list[PerturbationResult], top_n: int
) -> list[dict[str, Any]]:
    """One row per change: Kendall tau, with the top-N overlap in the text."""
    rows = []
    for result in results:
        what = _PERTURBATION_TEXT[result.name]
        detail = (
            f"{_count(result.mentions_removed, 'mention')} removed; {result.moved} of "
            f"{_count(result.restaurants, 'restaurant')} moved; top-{top_n} overlap "
            f"{result.top_overlap:.0%}"
        )
        if result.kendall_tau is None:
            sentence = (
                "Fewer than 2 restaurants have a score, so rank changes were not "
                "measured."
            )
        elif result.mentions_removed == 0:
            sentence = f"{what} removed nothing, so the ranking did not change."
        else:
            sentence = (
                f"{what} left the ranking {_likeness(result.kendall_tau)} the "
                f"original (Kendall tau: 1 means unchanged), and "
                f"{result.top_overlap:.0%} of the top {top_n} stayed in the top "
                f"{top_n}."
            )
        rows.append(
            row(
                PERTURBATION,
                _PERTURBATION_LABELS[result.name],
                result.kendall_tau,
                "tau",
                detail,
                sentence,
            )
        )
    return rows


def _correlation_row(result: SplitHalfResult) -> dict[str, Any]:
    detail = (
        f"{_count(result.restaurants, 'restaurant')}, "
        f"{_count(result.repeats, 'random split')}"
    )
    if not result.correlations:
        return row(
            SPLIT_HALF,
            "Halves rank restaurants alike",
            None,
            "correlation",
            detail,
            "Too few restaurants have a score from both halves to measure this yet.",
        )
    average = mean(result.correlations)
    low, high = min(result.correlations), max(result.correlations)
    return row(
        SPLIT_HALF,
        "Halves rank restaurants alike",
        average,
        "correlation",
        f"{detail}; range {low:.2f} to {high:.2f}",
        "Splitting each restaurant's mentions into two random halves, the halves "
        f"put restaurants in {_closeness(average)} the same order (Spearman "
        "correlation: 1 means the same order, 0 no relation).",
    )


def _agreement_row(
    group: str, agreement: Agreement, sentence: str, when_empty: str
) -> dict[str, Any]:
    share = agreement.share
    return row(
        group,
        agreement.label,
        share,
        "share",
        f"{_count(agreement.restaurants, 'restaurant')}, "
        f"{_count(agreement.pairs, 'split')}",
        when_empty if share is None else sentence.format(share=f"{share:.0%}"),
    )


def _threshold_verdict(result: SplitHalfResult) -> str:
    above, below = result.above_threshold.share, result.below_threshold.share
    if above is None or below is None:
        return ""
    if below < above:
        return (
            'Thin evidence agrees less, which supports showing "not enough '
            'evidence" instead of a score below the threshold.'
        )
    return (
        "Thin evidence agrees as well as the rest here, so the threshold may be "
        "stricter than this data needs."
    )


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}" + ("" if number == 1 else "s")


def _likeness(tau: float) -> str:
    if tau >= 0.8:
        return "very close to"
    if tau >= 0.6:
        return "close to"
    if tau >= 0.4:
        return "only partly like"
    return "unlike"


def _closeness(value: float) -> str:
    if value >= 0.8:
        return "very nearly"
    if value >= 0.6:
        return "largely"
    if value >= 0.4:
        return "partly"
    return "barely"
