"""Seam 2: extraction and disambiguation answers are checked before use."""

import pytest

from backend.ai.gemini import AiResponseError
from backend.discovery.merge import NamePair
from backend.discovery.threads import ThreadItem
from backend.stages.extract_names import (
    check_disambiguation,
    check_extraction,
    extraction_payload,
)

ITEMS = [
    ThreadItem("t1_a", "thread1", "user_a", 5, "Toit for the beer and pizza."),
    ThreadItem("t1_b", "thread1", "user_b", 2, "Meghana's on 100ft road."),
]


def test_items_are_sent_with_short_batch_ids() -> None:
    assert extraction_payload(ITEMS) == {
        "items": [
            {"id": "1", "text": "Toit for the beer and pizza."},
            {"id": "2", "text": "Meghana's on 100ft road."},
        ]
    }


def test_names_keep_only_sent_items_that_contain_them() -> None:
    extraction = check_extraction(
        {
            "restaurants": [
                # Item 2 does not mention Toit; item 9 was never sent.
                {"name": "Toit", "branch": None, "item_ids": ["1", "2", "9"]},
                {"name": "Truffles", "branch": None, "item_ids": ["1"]},
                # A number instead of a string is still read.
                {"name": "Meghana Foods", "branch": "100ft road", "item_ids": [2]},
            ]
        },
        ITEMS,
    )

    # Batch ids map back to the Reddit ids.
    assert [(s.name, s.item_ids) for s in extraction.sightings] == [
        ("Toit", ("t1_a",)),
        ("Meghana Foods", ("t1_b",)),
    ]
    assert extraction.dropped_ids == 3


def test_a_description_after_a_name_is_dropped_before_checking() -> None:
    extraction = check_extraction(
        {
            "restaurants": [
                {
                    "name": "Toit - beer and pizza",
                    "branch": "beer and pizza",
                    "item_ids": ["1"],
                }
            ]
        },
        ITEMS,
    )

    assert [(s.name, s.item_ids) for s in extraction.sightings] == [("Toit", ("t1_a",))]


@pytest.mark.parametrize(
    "answer",
    [
        ["Toit"],
        {"restaurants": [{"name": "", "item_ids": ["1"]}]},
        {"restaurants": [{"name": "Toit", "item_ids": "1"}]},
        {"names": []},
    ],
)
def test_a_malformed_extraction_is_rejected(answer: object) -> None:
    with pytest.raises(AiResponseError):
        check_extraction(answer, ITEMS)


def test_only_asked_pairs_judged_same_are_merged() -> None:
    asked = [NamePair("Umesh", "Umesh Refreshments"), NamePair("Toit", "Truffles")]

    same = check_disambiguation(
        {
            "pairs": [
                {"first": "Umesh", "second": "Umesh Refreshments", "same": True},
                {"first": "Bao", "second": "Bangalore Bao", "same": True},
            ]
        },
        asked,
    )

    # Unasked judgements are ignored; an unanswered pair stays two places.
    assert same == {NamePair("Umesh", "Umesh Refreshments")}


def test_a_malformed_disambiguation_is_rejected() -> None:
    with pytest.raises(AiResponseError):
        check_disambiguation({"pairs": [{"first": "A", "same": "yes"}]}, [])


def test_a_bare_list_of_judgements_is_read() -> None:
    asked = [NamePair("Umesh", "Umesh Refreshments")]

    same = check_disambiguation(
        [{"first": "Umesh", "second": "Umesh Refreshments", "same": True}], asked
    )

    assert same == set(asked)
