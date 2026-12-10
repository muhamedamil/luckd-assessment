"""Seam 2: the evidence summary and notes answer is checked before use."""

from typing import Any
from uuid import UUID

import pytest

from backend.ai.gemini import AiResponseError
from backend.scoring.summaries import (
    ReadingEvidence,
    RestaurantToSummarize,
    check_summaries,
    summary_payload,
)

CHAMPACA = UUID(int=1)
MATTEO = UUID(int=2)
RESTAURANTS = [
    RestaurantToSummarize(
        CHAMPACA,
        "Champaca",
        [
            ("m-loved", "I recently visited Champaca and loved it"),
            ("m-open", "Is it open?"),
            ("m-pricey", "Champaca is pricey for a cafe"),
        ],
        wants_summary=True,
        thin_readings={
            "value": [ReadingEvidence("m-pricey", -0.6, "pricey for a cafe")],
            "overall": [ReadingEvidence("m-loved", 0.9, "loved it")],
        },
    ),
    RestaurantToSummarize(
        MATTEO,
        "Matteo",
        [("m-good", "Matteo is a good coffee place")],
        wants_summary=False,
        thin_readings={"taste": [ReadingEvidence("m-good", 0.8, "good coffee")]},
    ),
]


def sentence(text: str, *mention_ids: str | int) -> dict[str, Any]:
    return {"text": text, "mention_ids": list(mention_ids)}


def test_the_payload_numbers_mentions_across_the_whole_batch() -> None:
    payload = summary_payload(RESTAURANTS)
    champaca, matteo = payload["restaurants"]

    assert [r["id"] for r in payload["restaurants"]] == ["1", "2"]
    assert [m["id"] for m in champaca["mentions"]] == ["1", "2", "3"]
    assert [m["id"] for m in matteo["mentions"]] == ["4"]
    assert (champaca["summarize"], matteo["summarize"]) == (True, False)
    assert champaca["readings"]["value"] == [
        {"mention_id": "3", "sentiment": -0.6, "evidence": "pricey for a cafe"}
    ]
    assert matteo["readings"]["taste"][0]["mention_id"] == "4"


def test_a_valid_answer_maps_citations_back_to_mention_ids() -> None:
    answer = {
        "restaurants": [
            {
                "id": "1",
                "sentences": [sentence("One visitor loved it.", "1")],
                "readings": {
                    "value": sentence("1 person found it pricey for a cafe", "3"),
                    "overall": sentence("1 visitor loved it", 1),
                },
            },
            {
                "id": "2",
                "readings": {"taste": sentence("1 person called the coffee good", "4")},
            },
        ]
    }
    summaries = check_summaries(answer, RESTAURANTS)

    champaca = summaries[CHAMPACA]
    assert champaca.sentences[0].text == "One visitor loved it."
    assert champaca.sentences[0].mention_ids == ("m-loved",)
    assert champaca.notes["value"].mention_ids == ("m-pricey",)
    assert champaca.notes["overall"].text == "1 visitor loved it"
    assert summaries[MATTEO].notes["taste"].mention_ids == ("m-good",)
    assert summaries[MATTEO].sentences == []


def test_a_sentence_citing_another_restaurants_or_an_unknown_mention_is_dropped() -> (
    None
):
    answer = {
        "restaurants": [
            {
                "id": "1",
                "sentences": [
                    sentence("Loved by one visitor.", "1"),
                    # Mention 4 belongs to Matteo.
                    sentence("Called a good coffee place.", "4"),
                    sentence("Has great biryani.", "42"),
                    sentence("Popular with everyone."),
                ],
            },
        ]
    }
    summaries = check_summaries(answer, RESTAURANTS)

    assert [s.text for s in summaries[CHAMPACA].sentences] == ["Loved by one visitor."]
    assert MATTEO not in summaries


def test_a_note_must_cite_its_own_readings_state_a_count_and_be_short() -> None:
    answer = {
        "restaurants": [
            {
                "id": "1",
                "readings": {
                    # Mention 1 gave the overall reading, not the value one.
                    "value": sentence("1 person found it pricey", "1"),
                    # No number of people.
                    "overall": sentence("Visitors loved it", "1"),
                    # Not a thin reading of this restaurant.
                    "taste": sentence("1 person liked the food", "1"),
                },
            },
            {
                "id": "2",
                "readings": {"taste": sentence("1 person " + "liked it " * 20, "4")},
            },
        ]
    }
    assert check_summaries(answer, RESTAURANTS) == {}


def test_sentences_are_kept_only_when_a_summary_was_asked_for() -> None:
    answer = {"restaurants": [{"id": "2", "sentences": [sentence("Good.", "4")]}]}

    assert check_summaries(answer, RESTAURANTS) == {}


def test_entries_of_the_wrong_shape_and_unknown_restaurants_are_ignored() -> None:
    answer = {
        "restaurants": [
            {"id": "1", "sentences": "loved it"},
            {"id": "9", "sentences": [sentence("Ghost.", "1")]},
            {"id": "1", "readings": {"value": "1 person found it pricey"}},
        ]
    }
    assert check_summaries(answer, RESTAURANTS) == {}


@pytest.mark.parametrize("answer", [None, "text", {"summaries": []}])
def test_a_malformed_answer_is_rejected_with_a_reason(answer: Any) -> None:
    with pytest.raises(AiResponseError) as rejected:
        check_summaries(answer, RESTAURANTS)
    assert "no list of restaurants" in rejected.value.reason


def test_a_summary_keeps_at_most_three_sentences() -> None:
    answer = {
        "restaurants": [
            {"id": "1", "sentences": [sentence(f"Point {n}.", "1") for n in range(5)]}
        ]
    }
    summaries = check_summaries(answer, RESTAURANTS)

    assert [s.text for s in summaries[CHAMPACA].sentences] == [
        "Point 0.",
        "Point 1.",
        "Point 2.",
    ]


def test_mention_ids_written_into_the_text_are_removed() -> None:
    answer = {
        "restaurants": [
            {
                "id": "1",
                "sentences": [sentence("One visitor loved it (mention 1).", "1")],
                "readings": {
                    "value": sentence("1 person found it pricey [mention 3]", "3")
                },
            },
            {
                "id": "2",
                "readings": {
                    "taste": sentence("1 person liked it [mentions 4, 5]", "4")
                },
            },
        ]
    }
    summaries = check_summaries(answer, RESTAURANTS)

    assert summaries[CHAMPACA].sentences[0].text == "One visitor loved it."
    assert summaries[CHAMPACA].notes["value"].text == "1 person found it pricey"
    assert summaries[MATTEO].notes["taste"].text == "1 person liked it"
