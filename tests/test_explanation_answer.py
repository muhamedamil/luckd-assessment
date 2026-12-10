"""Seam 2: explanations are checked whole and built from balanced evidence."""

from typing import Any
from uuid import UUID

import pytest

from backend.ai.gemini import AiResponseError
from backend.scoring.aggregate import AspectStats, score_restaurant
from backend.scoring.explanations import (
    FOREIGN_CITATION,
    NOT_RETURNED,
    TOO_SHORT,
    UNCITED,
    UNKNOWN_CITATION,
    GivenReading,
    MentionToCite,
    RestaurantToExplain,
    balanced_top,
    check_explanations,
    explanation_payload,
)
from backend.settings import load_settings

SETTINGS = load_settings(database_url="postgresql://unused").scoring
TOIT = UUID(int=1)
TRUFFLES = UUID(int=2)


def _score(positive: int, negative: int) -> Any:
    stats = AspectStats(
        sum_w=positive + negative,
        sum_ws=0.8 * positive - 0.6 * negative,
        sum_w2=positive + negative,
        authors=positive + negative,
        platforms=("reddit",),
        positive=positive,
        negative=negative,
    )
    return score_restaurant({"quality": stats, "taste": stats}, SETTINGS)


def _mention(mention_id: str, sentiment: float) -> MentionToCite:
    reading = GivenReading(sentiment, f"evidence {mention_id}", 1.0)
    return MentionToCite(
        mention_id, f"text {mention_id}", {"quality": reading, "taste": reading}
    )


RESTAURANTS = [
    RestaurantToExplain(
        TOIT,
        "Toit",
        _score(4, 1),
        [_mention("t-1", 0.8), _mention("t-2", 0.7), _mention("t-3", -0.6)],
    ),
    RestaurantToExplain(TRUFFLES, "Truffles", _score(3, 0), [_mention("f-1", 0.9)]),
]


def sentence(text: str, *mention_ids: str | int) -> dict[str, Any]:
    return {"text": text, "mention_ids": list(mention_ids)}


def toit_answer(*sentences: dict[str, Any]) -> dict[str, Any]:
    return {"restaurants": [{"id": "1", "sentences": list(sentences)}]}


GOOD_TOIT = [
    sentence("Most people praise the food.", "1", "2"),
    sentence("One person found the quality slipping.", "3"),
    sentence("Taste scores well from the same reviews.", 1),
]


def test_the_payload_numbers_mentions_across_the_batch_and_sends_scores() -> None:
    payload = explanation_payload(RESTAURANTS)
    toit, truffles = payload["restaurants"]

    assert [m["id"] for m in toit["mentions"]] == ["1", "2", "3"]
    assert [m["id"] for m in truffles["mentions"]] == ["4"]
    assert toit["headline"]["built_from"] == ["quality", "taste"]
    assert set(toit["readings"]) == {"quality", "taste"}
    assert toit["readings"]["quality"]["positive"] == 4
    assert toit["mentions"][2]["readings"]["quality"] == {
        "sentiment": -0.6,
        "evidence": "evidence t-3",
    }


def test_a_valid_explanation_maps_citations_back_to_mention_ids() -> None:
    check = check_explanations(toit_answer(*GOOD_TOIT), RESTAURANTS)

    sentences = check.explained[TOIT]
    assert [s.mention_ids for s in sentences] == [("t-1", "t-2"), ("t-3",), ("t-1",)]
    # Truffles was not answered for, so it is rejected and can be asked again.
    assert check.rejected == {TRUFFLES: NOT_RETURNED}


def test_an_unknown_citation_rejects_the_explanation() -> None:
    answer = toit_answer(*GOOD_TOIT, sentence("It has great biryani.", "42"))

    check = check_explanations(answer, RESTAURANTS)

    assert TOIT not in check.explained
    assert check.rejected[TOIT] == UNKNOWN_CITATION


def test_a_citation_of_another_restaurants_mention_rejects_the_explanation() -> None:
    # Mention 4 belongs to Truffles.
    answer = toit_answer(*GOOD_TOIT, sentence("It is a good coffee place.", "4"))

    check = check_explanations(answer, RESTAURANTS)

    assert check.rejected[TOIT] == FOREIGN_CITATION


def test_an_uncited_sentence_rejects_the_explanation() -> None:
    answer = toit_answer(*GOOD_TOIT[:2], sentence("Everyone loves it."))

    check = check_explanations(answer, RESTAURANTS)

    assert check.rejected[TOIT] == UNCITED


def test_fewer_than_three_sentences_are_rejected_and_more_than_six_cut() -> None:
    short = check_explanations(toit_answer(*GOOD_TOIT[:2]), RESTAURANTS)
    long = check_explanations(
        toit_answer(*[sentence(f"Point {n}.", "1") for n in range(8)]), RESTAURANTS
    )

    assert short.rejected[TOIT] == TOO_SHORT
    assert [s.text for s in long.explained[TOIT]] == [f"Point {n}." for n in range(6)]


def test_mention_ids_written_into_the_text_are_removed() -> None:
    answer = toit_answer(
        sentence("Most people praise the food [mentions 1, 2].", "1", "2"),
        *GOOD_TOIT[1:],
    )

    check = check_explanations(answer, RESTAURANTS)

    assert check.explained[TOIT][0].text == "Most people praise the food."


@pytest.mark.parametrize("answer", [None, "text", {"explanations": []}])
def test_a_malformed_answer_is_rejected_with_a_reason(answer: Any) -> None:
    with pytest.raises(AiResponseError) as rejected:
        check_explanations(answer, RESTAURANTS)
    assert "no list of restaurants" in rejected.value.reason


def test_an_entry_of_the_wrong_shape_counts_as_not_returned() -> None:
    answer = {"restaurants": [{"id": "1", "sentences": "Great place."}]}

    assert check_explanations(answer, RESTAURANTS).rejected[TOIT] == NOT_RETURNED


def test_the_top_mentions_balance_positive_and_negative_where_available() -> None:
    givers = {
        f"pos-{n}": GivenReading(0.8, "loved it", weight=10 - n) for n in range(10)
    }
    givers |= {"neg-weak": GivenReading(-0.7, "bland", 0.1)}
    givers |= {"neg-strong": GivenReading(-0.9, "awful", 5.5)}

    chosen = balanced_top(givers, 8, SETTINGS)

    # Both negatives make it in despite their weight; positives fill the rest.
    assert len(chosen) == 8
    assert {"neg-weak", "neg-strong"} <= set(chosen)
    assert [m for m in chosen if m.startswith("pos")] == [f"pos-{n}" for n in range(6)]
    # Weightiest first.
    assert chosen.index("neg-strong") < chosen.index("pos-5")
