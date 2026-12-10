"""Seam 2: the mention-signal answer is checked before anything uses it."""

from typing import Any

import pytest

from backend.ai.gemini import AiResponseError
from backend.scoring.signals import MentionToScore, check_signals

BATCH = [
    MentionToScore("m-biryani", "Meghana Foods", "The biryani was amazing 🔥", None),
    MentionToScore("m-dosa", "CTR", "dosa thoda oily tha but worth it", "Best dosa?"),
]


def entry(number: str, **overrides: Any) -> dict[str, Any]:
    signal: dict[str, Any] = {
        "id": number,
        "restaurant_match": 0.9,
        "language": "en",
        "aspects": {},
        "flags": {"sarcasm": False},
    }
    return {**signal, **overrides}


def reading(evidence: str, sentiment: float = 0.8) -> dict[str, Any]:
    return {"sentiment": sentiment, "confidence": 0.9, "evidence": evidence}


def test_a_valid_answer_gives_one_signal_per_mention() -> None:
    answer = {
        "mentions": [
            entry("1", aspects={"taste": reading("biryani was amazing 🔥")}),
            entry(
                "2",
                language="hi+en",
                aspects={
                    "quality": reading("thoda oily tha", -0.3),
                    "value": reading("worth it", 0.6),
                },
            ),
        ]
    }
    checked = check_signals(answer, BATCH)

    assert checked.unanswered == {}
    dosa = checked.signals["m-dosa"]
    assert set(dosa.aspects) == {"quality", "value"}
    assert dosa.aspects["quality"].evidence == "thoda oily tha"
    assert dosa.language == "hi+en"
    assert dosa.flagged("sarcasm") is False


@pytest.mark.parametrize(
    "answer",
    [None, "not json", {"answer": []}, {"mentions": "1"}],
)
def test_a_malformed_answer_is_rejected_with_a_reason(answer: Any) -> None:
    with pytest.raises(AiResponseError) as rejected:
        check_signals(answer, BATCH)
    assert "no list of mentions" in rejected.value.reason


def test_a_missing_id_is_left_unanswered_and_a_foreign_id_ignored() -> None:
    answer = {"mentions": [entry("1"), entry("99")]}
    checked = check_signals(answer, BATCH)

    assert set(checked.signals) == {"m-biryani"}
    assert checked.unanswered == {"m-dosa": "missing from the answer"}


def test_an_entry_of_the_wrong_shape_counts_as_unanswered() -> None:
    answer = {
        "mentions": [
            entry("1", restaurant_match=7),
            entry("2", aspects={"taste": {"sentiment": "good"}}),
        ]
    }
    checked = check_signals(answer, BATCH)

    assert checked.signals == {}
    assert "restaurant_match" in checked.unanswered["m-biryani"]
    assert "aspects.taste" in checked.unanswered["m-dosa"]


def test_a_hallucinated_evidence_span_is_rejected_and_the_rest_kept() -> None:
    answer = {
        "mentions": [
            entry(
                "1",
                aspects={
                    # Translated, so not a substring of the mention.
                    "taste": reading("the biryani was wonderful"),
                    "quality": reading("biryani was amazing"),
                },
            ),
            # Taken from the context, not the mention's own text.
            entry("2", aspects={"taste": reading("Best dosa?")}),
        ]
    }
    checked = check_signals(answer, BATCH)

    biryani = checked.signals["m-biryani"]
    assert set(biryani.aspects) == {"quality"}
    assert biryani.rejected == {"taste": "evidence span not in text"}
    assert checked.signals["m-dosa"].aspects == {}


def test_undiscussed_and_unknown_aspects_are_left_out() -> None:
    answer = [entry("1", aspects={"service": reading("amazing"), "value": None})]
    checked = check_signals(answer, BATCH[:1])

    assert checked.signals["m-biryani"].aspects == {}


def test_an_overall_reading_is_kept_and_checked_like_an_aspect() -> None:
    answer = {
        "mentions": [
            entry("1", aspects={"overall": reading("biryani was amazing", 0.9)}),
            # A verdict whose span is invented is dropped like an aspect's.
            entry("2", aspects={"overall": reading("must visit", 0.7)}),
        ]
    }
    checked = check_signals(answer, BATCH)

    assert checked.signals["m-biryani"].aspects["overall"].sentiment == 0.9
    assert checked.signals["m-dosa"].aspects == {}
    assert checked.signals["m-dosa"].rejected == {
        "overall": "evidence span not in text"
    }
