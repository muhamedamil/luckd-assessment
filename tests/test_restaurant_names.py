"""Seam 2: restaurant names are merged, rejected and ranked without any AI."""

from uuid import UUID

from backend.discovery.mentions import add_text_matches
from backend.discovery.merge import (
    KnownRestaurant,
    NamePair,
    NameSighting,
    merge_names,
)
from backend.discovery.names import appears_in, clean_name, is_generic_name
from backend.discovery.ranking import Candidate, qualifies, rank_candidates
from backend.discovery.threads import ThreadItem

MEGHANA_ID = UUID("00000000-0000-0000-0000-00000000000a")


def _sighting(name: str, *item_ids: str, area: str | None = None) -> NameSighting:
    return NameSighting(name=name, area=area, item_ids=item_ids)


def _never_same(pairs: list[NamePair]) -> set[NamePair]:
    return set()


def _always_same(pairs: list[NamePair]) -> set[NamePair]:
    return set(pairs)


def test_meghana_spellings_merge_into_one_restaurant() -> None:
    merged = merge_names(
        [
            _sighting("Meghana", "t1_a"),
            _sighting("Meghana's", "t1_b", area="100ft road"),
            _sighting("Meghana Foods", "t1_c"),
        ],
        known=[],
        decide_same=_never_same,
        max_questions=10,
    )

    assert len(merged) == 1
    assert merged[0].name == "Meghana Foods"
    assert set(merged[0].aliases) == {"Meghana", "Meghana's", "Meghana Foods"}
    assert merged[0].item_ids == {"t1_a", "t1_b", "t1_c"}
    assert merged[0].area == "100ft road"


def test_a_dish_name_is_not_a_restaurant() -> None:
    assert is_generic_name("Biryani")
    assert is_generic_name("masala dosa")
    assert is_generic_name("Indiranagar")
    assert not is_generic_name("Meghana Foods")
    assert not is_generic_name("The Filter Coffee")
    assert not is_generic_name("Bangalore Bao")

    merged = merge_names(
        [_sighting("Biryani", "t1_a"), _sighting("Empire", "t1_b")],
        known=[],
        decide_same=_always_same,
        max_questions=10,
    )

    assert [entry.name for entry in merged] == ["Empire"]


def test_long_typos_merge_but_different_restaurants_stay_apart() -> None:
    merged = merge_names(
        [
            _sighting("Bhartiya Jalpan", "t1_a"),
            _sighting("Bharatiya Jalpaan", "t1_b"),
            _sighting("Toit", "t1_c"),
            _sighting("Truffles", "t1_d"),
        ],
        known=[],
        decide_same=_never_same,
        max_questions=10,
    )

    assert sorted(entry.name for entry in merged) == [
        "Bharatiya Jalpaan",
        "Toit",
        "Truffles",
    ]


def test_similar_short_names_are_asked_about_not_merged() -> None:
    asked: list[NamePair] = []

    def record(pairs: list[NamePair]) -> set[NamePair]:
        asked.extend(pairs)
        return set()

    merged = merge_names(
        [_sighting("Champaca", "t1_a"), _sighting("Champak", "t1_b")],
        known=[],
        decide_same=record,
        max_questions=10,
    )

    assert asked == [NamePair("Champaca", "Champak")]
    assert sorted(entry.name for entry in merged) == ["Champaca", "Champak"]


def test_a_short_name_cannot_chain_two_different_restaurants() -> None:
    merged = merge_names(
        [
            _sighting("Umesh Refreshments", "t1_a", "t1_b", "t1_c"),
            _sighting("umesh", "t1_d"),
            _sighting("Umesh Dosa Point", "t1_e"),
        ],
        known=[],
        # Says yes to both "umesh" pairs; only the more discussed one joins.
        decide_same=_always_same,
        max_questions=10,
    )

    assert sorted((entry.name, len(entry.item_ids)) for entry in merged) == [
        ("Umesh Dosa Point", 1),
        ("Umesh Refreshments", 4),
    ]


def test_a_wrong_stored_alias_cannot_pull_in_another_restaurant() -> None:
    known = KnownRestaurant(MEGHANA_ID, "Umesh Refreshments", ("Umesh Dosa Point",))

    merged = merge_names(
        [_sighting("Umesh Dosa Point", "t1_a")],
        known=[known],
        decide_same=_never_same,
        max_questions=10,
    )

    assert [(entry.name, entry.restaurant_id) for entry in merged] == [
        ("Umesh Dosa Point", None)
    ]


def test_the_display_name_ignores_case_and_prefers_capitals() -> None:
    merged = merge_names(
        [
            _sighting("toit", "t1_a", "t1_b"),
            _sighting("Toit", "t1_c"),
            _sighting("TOIT", "t1_d"),
        ],
        known=[],
        decide_same=_never_same,
        max_questions=10,
    )

    assert [entry.name for entry in merged] == ["Toit"]


def test_a_name_only_seen_in_lowercase_is_shown_capitalized() -> None:
    merged = merge_names(
        [_sighting("tandoori taal", "t1_a")],
        known=[],
        decide_same=_never_same,
        max_questions=10,
    )

    assert merged[0].name == "Tandoori Taal"
    assert merged[0].aliases == ("tandoori taal",)


def test_a_description_after_a_name_is_cut_off() -> None:
    assert clean_name("Nagarjuna - meals or biryani") == "Nagarjuna"
    assert clean_name("Pecos - the chilli pork/chicken") == "Pecos"
    assert clean_name("Chinita (near the RTO)") == "Chinita"
    assert clean_name("Yogi-sthaan") == "Yogi-sthaan"
    assert clean_name("Copper & Cloves") == "Copper & Cloves"


def test_only_ambiguous_names_are_asked_about() -> None:
    asked: list[NamePair] = []

    def record(pairs: list[NamePair]) -> set[NamePair]:
        asked.extend(pairs)
        return set(pairs)

    merged = merge_names(
        [
            _sighting("Umesh", "t1_a"),
            _sighting("Umesh Refreshments", "t1_b", "t1_c"),
            _sighting("Meghana", "t1_d"),
            _sighting("Meghana's", "t1_e"),
        ],
        known=[],
        decide_same=record,
        max_questions=10,
    )

    assert asked == [NamePair("Umesh", "Umesh Refreshments")]
    assert sorted(entry.name for entry in merged) == [
        "Meghana's",
        "Umesh Refreshments",
    ]


def test_a_known_restaurant_is_reused_with_its_name() -> None:
    known = KnownRestaurant(MEGHANA_ID, "Meghana Foods", ("Meghanas",))

    merged = merge_names(
        [_sighting("meghana's", "t1_a")],
        known=[known],
        decide_same=_never_same,
        max_questions=10,
    )

    assert len(merged) == 1
    assert merged[0].restaurant_id == MEGHANA_ID
    assert merged[0].name == "Meghana Foods"
    assert merged[0].aliases == ("meghana's",)


def test_a_name_must_be_written_in_the_text_it_came_from() -> None:
    assert appears_in("Meghana Foods", "Meghana's on 100ft road, solid biryani")
    assert appears_in("Bangalore Thindi", "Bangalore Thindies has shut down.")
    assert not appears_in("Toit", "Truffles for burgers.")


def _candidate(name: str, threads: int, authors: int, upvotes: int) -> Candidate:
    return Candidate(
        name=name,
        aliases=(name,),
        area=None,
        restaurant_id=None,
        thread_ids=tuple(f"thread{index}" for index in range(threads)),
        authors=authors,
        upvotes=upvotes,
    )


def test_candidates_rank_by_threads_then_authors_then_upvotes() -> None:
    ranked = rank_candidates(
        [
            _candidate("Upvoted", threads=2, authors=2, upvotes=900),
            _candidate("Widely discussed", threads=3, authors=2, upvotes=1),
            _candidate("Many authors", threads=2, authors=5, upvotes=1),
        ]
    )

    assert [c.name for c in ranked] == ["Widely discussed", "Many authors", "Upvoted"]


def test_qualifying_needs_two_threads_and_two_authors() -> None:
    assert qualifies(_candidate("A", threads=2, authors=2, upvotes=0), 2, 2)
    assert not qualifies(_candidate("B", threads=1, authors=9, upvotes=99), 2, 2)
    assert not qualifies(_candidate("C", threads=4, authors=1, upvotes=99), 2, 2)


def test_a_spelling_ending_in_dishes_is_evidence_but_not_an_alias() -> None:
    merged = merge_names(
        [
            _sighting("Lokesh Vada Pav", "t1_a", "t1_b"),
            _sighting("Lokesh pav bhaji and vada pav", "t1_c"),
        ],
        known=[],
        decide_same=_always_same,
        max_questions=10,
    )

    assert len(merged) == 1
    assert merged[0].name == "Lokesh Vada Pav"
    assert merged[0].aliases == ("Lokesh Vada Pav",)
    assert merged[0].item_ids == {"t1_a", "t1_b", "t1_c"}


def test_a_small_typo_in_a_long_name_merges_without_asking() -> None:
    merged = merge_names(
        [_sighting("Tandoori Taal", "t1_a"), _sighting("Tandoori task", "t1_b")],
        known=[],
        decide_same=_never_same,
        max_questions=10,
    )

    assert [entry.name for entry in merged] == ["Tandoori Taal"]


def _item(item_id: str, thread_id: str, text: str) -> ThreadItem:
    return ThreadItem(item_id, thread_id, f"author_{item_id}", 1, text)


def _merged_from(*sightings: NameSighting) -> list:
    return merge_names(sightings, [], _never_same, max_questions=10)


def test_mentions_the_ai_missed_are_found_by_their_text() -> None:
    items = [
        _item("t1_a", "thread1", "Rameshwaram Cafe is overhyped"),
        _item("t1_b", "thread2", "skip rameshwaram's queue, go to Umesh"),
        _item("t1_c", "thread3", "nothing about it here"),
    ]

    found = add_text_matches(_merged_from(_sighting("Rameshwaram Cafe", "t1_a")), items)

    assert found[0].item_ids == {"t1_a", "t1_b"}


def test_a_short_name_only_counts_in_threads_where_it_was_cited() -> None:
    items = [
        _item("t1_a", "thread1", "Toit for beer"),
        _item("t1_b", "thread1", "toit again, love it"),
        _item("t1_c", "thread2", "toit"),
    ]

    found = add_text_matches(_merged_from(_sighting("Toit", "t1_a")), items)

    assert found[0].item_ids == {"t1_a", "t1_b"}


def test_a_name_inside_a_longer_restaurant_name_counts_for_the_longer() -> None:
    items = [
        _item("t1_a", "thread1", "Subko for coffee"),
        _item("t1_b", "thread1", "Ajji House by Subko is lovely"),
    ]
    merged = _merged_from(
        _sighting("Subko", "t1_a"), _sighting("Ajji House by Subko", "t1_b")
    )

    found = {entry.name: entry.item_ids for entry in add_text_matches(merged, items)}

    assert found == {"Subko": {"t1_a"}, "Ajji House by Subko": {"t1_b"}}
