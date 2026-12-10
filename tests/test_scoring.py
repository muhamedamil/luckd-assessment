"""Seam 2: scored mentions to aspect scores, confidence labels and ranking."""

import math
from uuid import UUID, uuid4

import pytest

from backend.scoring.aggregate import (
    HIGH,
    INSUFFICIENT,
    LOW,
    MEDIUM,
    AspectStats,
    ScoredMention,
    confidence_label,
    mention_weights,
    restaurant_stats,
)
from backend.scoring.results import RestaurantToRank, ranked_results
from backend.scoring.signals import AspectReading, Signal
from backend.settings import load_settings

SETTINGS = load_settings(database_url="postgresql://unused@localhost/x").scoring
NO_FLAGS: dict[str, bool] = {}


def mention(
    author: str,
    sentiment: float,
    aspects: tuple[str, ...] = ("quality", "taste", "value"),
    platform: str = "reddit",
    upvotes: int = 0,
    flags: dict[str, bool] = NO_FLAGS,
    confidence: float = 1.0,
) -> ScoredMention:
    reading = AspectReading(sentiment, confidence, "span")
    return ScoredMention(
        id=f"m-{uuid4()}",
        platform=platform,
        author=author,
        upvotes=upvotes,
        signal=Signal(
            restaurant_match=1.0,
            language="en",
            aspects={aspect: reading for aspect in aspects},
            flags=flags,
        ),
    )


def restaurant(
    mentions: list[ScoredMention], frozen_rank: int, name: str
) -> RestaurantToRank:
    return RestaurantToRank(
        restaurant_id=UUID(int=frozen_rank),
        frozen_rank=frozen_rank,
        name=name,
        area=None,
        mention_count=len(mentions),
        instagram_coverage="none",
        stats=restaurant_stats(mentions, SETTINGS),
    )


def rows_by_name(restaurants: list[RestaurantToRank]) -> dict[str, dict]:
    return {row["name"]: row for row in ranked_results(restaurants, SETTINGS)}


def rank_names(restaurants: list[RestaurantToRank]) -> list[str]:
    return [row["name"] for row in ranked_results(restaurants, SETTINGS)]


def test_two_glowing_mentions_do_not_outrank_a_well_evidenced_restaurant() -> None:
    glowing = restaurant([mention("a", 1.0), mention("b", 1.0)], 1, "Two glowing")
    # Three glowing authors is just enough evidence to get a score...
    few = restaurant([mention(a, 1.0) for a in "abc"], 2, "Three glowing")
    # ...but twenty solid reviews from distinct authors still win.
    many = restaurant(
        [mention(f"author{n}", 0.8) for n in range(20)], 3, "Well evidenced"
    )
    mediocre = restaurant([mention(f"x{n}", -0.5) for n in range(20)], 4, "Mediocre")

    assert rank_names([glowing, few, many, mediocre]) == [
        "Well evidenced",
        "Three glowing",
        "Mediocre",
        "Two glowing",
    ]


def test_shrinkage_pulls_a_thin_score_toward_neutral() -> None:
    thin = restaurant([mention(a, 1.0) for a in "abc"], 1, "Thin")
    row = ranked_results([thin], SETTINGS)[0]
    # (5 * 0 + 3 * 1) / (5 + 3) = 0.375, shown as (0.375 + 1) * 5.
    assert row["aspects"]["taste"]["score"] == pytest.approx(6.88, abs=0.01)


def test_one_heavily_discussed_restaurant_does_not_move_anothers_score() -> None:
    liked = restaurant([mention(a, 0.8, ("quality",)) for a in "abcde"], 1, "Liked")
    scandal = restaurant(
        [mention(f"sick{n}", -1.0, ("quality",)) for n in range(40)], 2, "Scandal"
    )

    alone = rows_by_name([liked])["Liked"]["aspects"]["quality"]["score"]
    beside_scandal = rows_by_name([liked, scandal])["Liked"]["aspects"]["quality"]
    assert beside_scandal["score"] == alone


def test_not_enough_evidence_sorts_last_whatever_its_sentiment() -> None:
    thin = restaurant([mention("a", 1.0), mention("a", 1.0)], 1, "Thin")
    poor = restaurant([mention(f"p{n}", -0.8) for n in range(10)], 2, "Poor")
    rows = ranked_results([thin, poor], SETTINGS)

    assert [row["name"] for row in rows] == ["Poor", "Thin"]
    assert rows[1]["headline"] == {
        "score": None,
        "confidence": INSUFFICIENT,
        "basis": [],
    }
    assert all(aspect["score"] is None for aspect in rows[1]["aspects"].values())


def test_a_one_aspect_headline_ranks_after_any_multi_aspect_headline() -> None:
    taste_only = restaurant(
        [mention(f"t{n}", 0.9, aspects=("taste",)) for n in range(10)], 1, "Taste"
    )
    two = restaurant(
        [mention(f"q{n}", 0.5, aspects=("quality", "taste")) for n in range(10)],
        2,
        "Two",
    )
    rows = ranked_results([taste_only, two], SETTINGS)
    by_name = {row["name"]: row for row in rows}

    # The taste-only restaurant scores higher, but ranks second.
    assert by_name["Taste"]["headline"]["score"] > by_name["Two"]["headline"]["score"]
    assert [row["name"] for row in rows] == ["Two", "Taste"]
    assert by_name["Taste"]["headline"]["basis"] == ["taste"]
    assert (
        by_name["Taste"]["headline"]["score"]
        == by_name["Taste"]["aspects"]["taste"]["score"]
    )
    # Quality and taste at 0.4 each, renormalized: the headline is their mean.
    two_aspects = by_name["Two"]["aspects"]
    assert by_name["Two"]["headline"]["basis"] == ["quality", "taste"]
    assert by_name["Two"]["headline"]["score"] == pytest.approx(
        (two_aspects["quality"]["score"] + two_aspects["taste"]["score"]) / 2, abs=0.01
    )


def test_the_overall_reading_is_the_headline_only_without_a_sufficient_aspect() -> None:
    verdicts = restaurant(
        [mention(f"v{n}", 0.9, aspects=("overall",)) for n in range(6)], 1, "Verdicts"
    )
    taste_only = restaurant(
        [mention(f"t{n}", 0.2, aspects=("taste",)) for n in range(4)], 2, "Taste"
    )
    both = restaurant(
        [mention(f"b{n}", 0.4, aspects=("taste", "overall")) for n in range(4)]
        + [mention(f"o{n}", -0.9, aspects=("overall",)) for n in range(4)],
        3,
        "Both",
    )
    rows = ranked_results([verdicts, taste_only, both], SETTINGS)
    by_name = {row["name"]: row for row in rows}

    assert by_name["Verdicts"]["headline"]["basis"] == ["overall"]
    assert (
        by_name["Verdicts"]["headline"]["score"]
        == by_name["Verdicts"]["overall"]["score"]
    )
    # With a sufficient aspect, the overall reading is shown but not blended.
    assert by_name["Both"]["headline"]["basis"] == ["taste"]
    assert by_name["Both"]["overall"]["score"] is not None
    assert (
        by_name["Both"]["headline"]["score"]
        == by_name["Both"]["aspects"]["taste"]["score"]
    )
    # Overall-only ranks after one-aspect headlines, whatever the scores.
    assert [row["name"] for row in rows] == ["Both", "Taste", "Verdicts"]


def test_a_single_platform_needs_n_eff_25_for_high_confidence() -> None:
    reddit_only = AspectStats(
        sum_w=20, sum_ws=10, sum_w2=20, authors=20, platforms=("reddit",)
    )
    both = AspectStats(
        sum_w=20, sum_ws=10, sum_w2=20, authors=20, platforms=("instagram", "reddit")
    )
    plenty = AspectStats(
        sum_w=30, sum_ws=10, sum_w2=30, authors=30, platforms=("reddit",)
    )

    assert reddit_only.n_eff == both.n_eff == 20
    assert confidence_label(reddit_only, SETTINGS) == MEDIUM
    assert confidence_label(both, SETTINGS) == HIGH
    assert confidence_label(plenty, SETTINGS) == HIGH


@pytest.mark.parametrize(
    ("n_eff", "authors", "label"),
    [(2.9, 10, INSUFFICIENT), (5, 2, INSUFFICIENT), (5, 5, LOW), (14, 14, MEDIUM)],
)
def test_confidence_labels_follow_n_eff_and_authors(
    n_eff: float, authors: int, label: str
) -> None:
    stats = AspectStats(
        sum_w=n_eff, sum_ws=0, sum_w2=n_eff, authors=authors, platforms=("reddit",)
    )
    assert confidence_label(stats, SETTINGS) == label


def test_one_author_counts_less_than_as_many_independent_authors() -> None:
    one_author = restaurant_stats([mention("same", 0.8) for _ in range(4)], SETTINGS)
    four_authors = restaurant_stats([mention(a, 0.8) for a in "abcd"], SETTINGS)

    # Each of one author's 4 mentions weighs 1/sqrt(4).
    assert one_author["taste"].sum_w == pytest.approx(2.0)
    assert one_author["taste"].authors == 1
    assert four_authors["taste"].sum_w == pytest.approx(4.0)


def test_weight_factors_for_sarcasm_hearsay_promo_and_upvotes() -> None:
    plain = mention("a", 0.5)
    sarcastic = mention("b", -0.5, flags={"sarcasm": True})
    hearsay = mention("c", 0.5, flags={"second_hand": True})
    promo = mention("d", 1.0, flags={"promo_suspected": True})
    viral = mention("e", 0.5, upvotes=100_000)
    upvoted = mention("f", 0.5, upvotes=3)
    weights = mention_weights(
        [plain, sarcastic, hearsay, promo, viral, upvoted], SETTINGS
    )

    assert weights[plain.id]["taste"] == pytest.approx(1.0)
    assert weights[sarcastic.id]["taste"] == pytest.approx(0.7)
    assert weights[hearsay.id]["taste"] == pytest.approx(0.5)
    assert weights[promo.id]["taste"] == 0
    # The upvote bonus is capped at 2.
    assert weights[viral.id]["taste"] == pytest.approx(2.0)
    assert weights[upvoted.id]["taste"] == pytest.approx(1 + 0.25 * math.log2(4))


def test_sentiment_counts_and_n_eff_are_reported_per_reading() -> None:
    mentions = [
        mention("a", 0.9, ("quality", "overall")),
        mention("b", 0.1, ("quality", "overall")),
        mention("c", -0.9, ("quality", "overall")),
    ]
    stats = restaurant_stats(mentions, SETTINGS)

    for reading in ("quality", "overall"):
        totals = stats[reading]
        assert (totals.positive, totals.neutral, totals.negative) == (1, 1, 1)
        assert totals.n_eff == pytest.approx(3.0)
        assert totals.authors == 3


def test_aspects_a_mention_does_not_discuss_get_no_evidence() -> None:
    stats = restaurant_stats([mention("a", 0.9, aspects=("taste",))], SETTINGS)

    assert stats["taste"].sum_w > 0
    assert stats["value"] == AspectStats()
    assert stats["overall"] == AspectStats()


def test_ties_on_the_headline_go_to_more_evidence() -> None:
    # Equal total weight and sentiment, so equal scores; the bigger one has
    # more independent mentions (two of the smaller one's weigh double).
    viral = 100_000
    smaller = restaurant(
        [mention(f"s{n}", 0.5, upvotes=viral) for n in range(2)]
        + [mention(f"s{n + 2}", 0.5) for n in range(4)],
        1,
        "Smaller",
    )
    bigger = restaurant([mention(f"b{n}", 0.5) for n in range(8)], 2, "Bigger")
    rows = ranked_results([smaller, bigger], SETTINGS)

    assert rows[0]["headline"]["score"] == rows[1]["headline"]["score"]
    assert [row["name"] for row in rows] == ["Bigger", "Smaller"]
