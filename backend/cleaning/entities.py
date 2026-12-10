"""Which frozen restaurants a text names, and how sure the match is.

S5 matched each text only against the restaurant it was collected for.
Here a text is matched against the whole frozen list at once, so a name
inside another restaurant's longer name ("Subko" in "Ajji House by
Subko") counts only for the longer one, and a text naming several
restaurants is seen to name each of them.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from uuid import UUID

from backend.collection.mentions import name_word_runs, words_with_offsets
from backend.collection.queries import COMMON_WORDS
from backend.discovery.mentions import MIN_LETTERS_TO_MATCH_ANYWHERE

_SURFACE_WORD = re.compile(r"[\w'’]+")


@dataclass(frozen=True)
class RestaurantNames:
    """A frozen restaurant's spellings."""

    restaurant_id: UUID
    name: str
    aliases: tuple[str, ...]


@dataclass(frozen=True)
class NameMatch:
    """Where a text first names a restaurant, and whether that is certain.

    A match is uncertain when the only spelling found is one short or
    everyday word written in a way the restaurant does not write it
    ("idc" for "IDC", "toit" for "Toit"); only the AI can tell those.
    """

    restaurant_id: UUID
    offset: int
    confident: bool


@dataclass(frozen=True)
class _Pattern:
    restaurant_id: UUID
    words: tuple[str, ...]
    # The spelling's single word is all capitals ("IDC").
    acronym: bool


def match_restaurants(
    text: str, restaurants: Iterable[RestaurantNames]
) -> dict[UUID, NameMatch]:
    """Return each restaurant `text` names, the longest match winning."""
    words, starts = words_with_offsets(text)
    by_first_word: dict[str, list[_Pattern]] = {}
    for pattern in _patterns(restaurants):
        by_first_word.setdefault(pattern.words[0], []).append(pattern)

    found: list[tuple[_Pattern, int, int]] = []  # (pattern, start, end)
    for start, word in enumerate(words):
        for pattern in by_first_word.get(word, ()):
            end = start + len(pattern.words)
            if tuple(words[start:end]) == pattern.words:
                found.append((pattern, start, end))

    matches: dict[UUID, NameMatch] = {}
    for pattern, start, end in found:
        if _inside_longer_match(pattern.restaurant_id, start, end, found):
            continue
        offset = starts[start]
        confident = _is_certain(pattern, text, offset)
        previous = matches.get(pattern.restaurant_id)
        matches[pattern.restaurant_id] = NameMatch(
            pattern.restaurant_id,
            offset if previous is None else min(previous.offset, offset),
            confident or (previous is not None and previous.confident),
        )
    return matches


def _patterns(restaurants: Iterable[RestaurantNames]) -> Iterable[_Pattern]:
    for restaurant in restaurants:
        acronyms = {
            "".join(spelling.split()).casefold()
            for spelling in (restaurant.name, *restaurant.aliases)
            if len(spelling.split()) == 1 and spelling.isupper()
        }
        for run in name_word_runs(restaurant.name, restaurant.aliases):
            yield _Pattern(
                restaurant.restaurant_id,
                run,
                acronym=len(run) == 1 and run[0] in acronyms,
            )


def _inside_longer_match(
    restaurant_id: UUID,
    start: int,
    end: int,
    found: list[tuple[_Pattern, int, int]],
) -> bool:
    return any(
        other.restaurant_id != restaurant_id
        and other_start <= start
        and end <= other_end
        and other_end - other_start > end - start
        for other, other_start, other_end in found
    )


def _is_certain(pattern: _Pattern, text: str, offset: int) -> bool:
    """Return whether this match names the restaurant beyond doubt.

    Several words, or one long word that is not an everyday word, are
    certain. A short or everyday word is certain only when written as a
    name: in capitals for an acronym, capitalized otherwise.
    """
    if len(pattern.words) > 1:
        return True
    word = pattern.words[0]
    if len(word) >= MIN_LETTERS_TO_MATCH_ANYWHERE and word not in COMMON_WORDS:
        return True
    surface = _SURFACE_WORD.match(text, offset)
    written = surface.group() if surface else ""
    return written.isupper() if pattern.acronym else written[:1].isupper()
