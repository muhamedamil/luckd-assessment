"""Find every post and comment that names a restaurant, not only those cited.

The AI misses mentions: in one live run it reported "Rameshwaram Cafe" in
3 threads when the threads held it in 6. Ranking counts threads, so a
miss can drop a much-discussed restaurant from the frozen list. After the
names are merged, every item is scanned for each restaurant's spellings
as whole words, which needs no AI and keeps the evidence trail exact: an
item only counts if its text contains the name.
"""

from collections.abc import Iterable
from dataclasses import dataclass, replace

from backend.discovery.merge import MergedName
from backend.discovery.names import (
    has_dish_tail,
    is_generic_name,
    name_key,
    name_words,
)
from backend.discovery.threads import ThreadItem

# A one-word spelling shorter than this may be an everyday word ("Toit",
# "Empire", "IDC"), so it only counts in threads where the AI already
# found the restaurant.
MIN_LETTERS_TO_MATCH_ANYWHERE = 7


@dataclass(frozen=True)
class _Pattern:
    restaurant: int
    words: tuple[str, ...]
    anywhere: bool


def add_text_matches(
    merged: list[MergedName], items: Iterable[ThreadItem]
) -> list[MergedName]:
    """Add every item whose text names a restaurant to that restaurant.

    A spelling matches as a run of whole words ("Rameshwaram's" matches
    "Rameshwaram Cafe" through its key). When a match lies inside another
    restaurant's longer match ("Subko" inside "Ajji House by Subko"), only
    the longer one counts.
    """
    items = list(items)
    thread_of = {item.item_id: item.thread_id for item in items}
    cited_threads = [
        {thread_of[item_id] for item_id in entry.item_ids if item_id in thread_of}
        for entry in merged
    ]
    by_first_word: dict[str, list[_Pattern]] = {}
    for pattern in _patterns(merged):
        by_first_word.setdefault(pattern.words[0], []).append(pattern)

    found: list[set[str]] = [set(entry.item_ids) for entry in merged]
    for item in items:
        for restaurant in _restaurants_named(item, by_first_word, cited_threads):
            found[restaurant].add(item.item_id)
    return [
        replace(entry, item_ids=frozenset(item_ids))
        for entry, item_ids in zip(merged, found, strict=True)
    ]


def _patterns(merged: list[MergedName]) -> Iterable[_Pattern]:
    """Yield the word runs that name each restaurant."""
    for index, entry in enumerate(merged):
        seen: set[tuple[str, ...]] = set()
        for spelling in (entry.name, *entry.aliases):
            if has_dish_tail(spelling):
                continue
            for words in (
                tuple(name_words(spelling)),
                tuple(name_key(spelling).split()),
            ):
                if not words or words in seen or is_generic_name(" ".join(words)):
                    continue
                seen.add(words)
                anywhere = (
                    len(words) > 1 or len(words[0]) >= MIN_LETTERS_TO_MATCH_ANYWHERE
                )
                yield _Pattern(index, words, anywhere)


def _restaurants_named(
    item: ThreadItem,
    by_first_word: dict[str, list[_Pattern]],
    cited_threads: list[set[str]],
) -> set[int]:
    """Return the restaurants this item names, longest match winning."""
    words = name_words(item.text)
    matches: list[tuple[int, int, int]] = []  # (restaurant, start, end)
    for start, word in enumerate(words):
        for pattern in by_first_word.get(word, ()):
            end = start + len(pattern.words)
            if tuple(words[start:end]) != pattern.words:
                continue
            if pattern.anywhere or item.thread_id in cited_threads[pattern.restaurant]:
                matches.append((pattern.restaurant, start, end))
    return {
        restaurant
        for restaurant, start, end in matches
        if not any(
            other != restaurant
            and other_start <= start
            and end <= other_end
            and other_end - other_start > end - start
            for other, other_start, other_end in matches
        )
    }
