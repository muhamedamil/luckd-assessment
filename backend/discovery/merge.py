"""Merge the names found in threads into one entry per restaurant."""

from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from uuid import UUID

from backend.discovery.names import (
    NameMatch,
    compare_names,
    display_preference,
    has_dish_tail,
    is_generic_name,
    name_key,
)


@dataclass(frozen=True)
class NameSighting:
    """A restaurant name as the AI found it, with the items that name it.

    `area` is the branch or area the text gives, if any.
    """

    name: str
    area: str | None
    item_ids: tuple[str, ...]


@dataclass(frozen=True)
class KnownRestaurant:
    """A restaurant already stored by an earlier search."""

    id: UUID
    name: str
    aliases: tuple[str, ...]


@dataclass(frozen=True)
class NamePair:
    """Two names that might be one restaurant; only the AI can tell."""

    first: str
    second: str


@dataclass(frozen=True)
class MergedName:
    """Every spelling found for one restaurant in this search.

    `restaurant_id` is set when it is a restaurant stored earlier, whose
    name then becomes `name`. `aliases` are the spellings seen here.
    """

    name: str
    aliases: tuple[str, ...]
    area: str | None
    restaurant_id: UUID | None
    item_ids: frozenset[str]


# Given the pairs worth asking about, returns those that are one restaurant.
DecideSame = Callable[[list[NamePair]], set[NamePair]]


def merge_names(
    sightings: Iterable[NameSighting],
    known: Iterable[KnownRestaurant],
    decide_same: DecideSame,
    max_questions: int,
) -> list[MergedName]:
    """Merge sightings into restaurants, reusing known ones where they match.

    Dishes and generic words are dropped first. Spellings that are clearly
    one restaurant merge directly; at most `max_questions` ambiguous pairs,
    the most discussed first, go to `decide_same` in one list. Two known
    restaurants are never merged into each other, and no merge may put two
    clearly different names in one restaurant: "umesh" judged the same as
    both "Umesh Refreshments" and "Umesh Dosa Point" joins only the first.
    """
    spellings = _spellings_by_key(sightings)
    restaurants = sorted(known, key=lambda restaurant: restaurant.name)
    groups = _Groups(
        [spelling.shown for spelling in spellings]
        + [restaurant.name for restaurant in restaurants],
        len(spellings),
    )

    questions: dict[NamePair, tuple[int, int]] = {}
    for first, second in _pairs(spellings, restaurants):
        match = _best_match(first, second)
        if match is NameMatch.SAME:
            groups.join(first.node, second.node)
        elif match is NameMatch.AMBIGUOUS:
            questions[NamePair(first.shown, second.shown)] = (first.node, second.node)

    open_questions = [
        pair
        for pair, (first, second) in questions.items()
        if groups.can_join(first, second)
    ]
    sizes = [spelling.size for spelling in spellings]
    open_questions.sort(
        key=lambda pair: (
            -sum(sizes[node] for node in questions[pair] if node < len(spellings))
        )
    )
    asked = open_questions[:max_questions]
    if asked:
        judged_same = [pair for pair in decide_same(asked) if pair in questions]
        groups.allow({frozenset((pair.first, pair.second)) for pair in judged_same})
        # Most discussed first, so a conflicting later merge is the one refused.
        for pair in sorted(judged_same, key=asked.index):
            groups.join(*questions[pair])

    return _merged(spellings, restaurants, groups)


@dataclass
class _Spelling:
    """All sightings whose names share one key."""

    node: int
    shown: str
    names: Counter[str]
    areas: Counter[str]
    item_ids: set[str]

    @property
    def size(self) -> int:
        return len(self.item_ids)


@dataclass(frozen=True)
class _Known:
    node: int
    shown: str
    aliases: tuple[str, ...]
    restaurant: KnownRestaurant


def _spellings_by_key(sightings: Iterable[NameSighting]) -> list[_Spelling]:
    by_key: dict[str, _Spelling] = {}
    for sighting in sightings:
        name = sighting.name.strip()
        if is_generic_name(name) or not sighting.item_ids:
            continue
        key = name_key(name)
        spelling = by_key.setdefault(
            key, _Spelling(0, name, Counter(), Counter(), set())
        )
        spelling.names[name] += len(sighting.item_ids)
        spelling.item_ids.update(sighting.item_ids)
        if sighting.area and sighting.area.strip():
            spelling.areas[sighting.area.strip()] += 1
    spellings = [by_key[key] for key in sorted(by_key)]
    for node, spelling in enumerate(spellings):
        spelling.node = node
        spelling.shown = _display_name(spelling.names)
    return spellings


def _pairs(
    spellings: list[_Spelling], restaurants: list[KnownRestaurant]
) -> Iterable[tuple[_Spelling, _Spelling | _Known]]:
    known = [
        _Known(len(spellings) + index, restaurant.name, restaurant.aliases, restaurant)
        for index, restaurant in enumerate(restaurants)
    ]
    for index, first in enumerate(spellings):
        for second in spellings[index + 1 :]:
            yield first, second
        for restaurant in known:
            yield first, restaurant


def _best_match(spelling: _Spelling, other: "_Spelling | _Known") -> NameMatch:
    """Compare a spelling with another, or with a known restaurant's names."""
    names = (
        [other.shown] if isinstance(other, _Spelling) else [other.shown, *other.aliases]
    )
    matches = {compare_names(spelling.shown, name) for name in names}
    for match in (NameMatch.SAME, NameMatch.AMBIGUOUS):
        if match in matches:
            return match
    return NameMatch.DIFFERENT


class _Groups:
    """Union-find over spellings and known restaurants.

    `names[node]` is each node's name (a known restaurant's own name, not
    its aliases). Nodes from `first_known` on are known restaurants; a
    group holds at most one of them, and never two names that compare as
    different unless the AI judged that very pair the same.
    """

    def __init__(self, names: list[str], first_known: int) -> None:
        self._parent = list(range(len(names)))
        self._names: dict[int, list[str]] = {
            node: [name] for node, name in enumerate(names)
        }
        self._known_in: dict[int, int] = {
            node: node for node in range(first_known, len(names))
        }
        self._judged_same: set[frozenset[str]] = set()

    def allow(self, judged_same: set[frozenset[str]]) -> None:
        """Record name pairs the AI judged to be one restaurant."""
        self._judged_same |= judged_same

    def root(self, node: int) -> int:
        while self._parent[node] != node:
            self._parent[node] = self._parent[self._parent[node]]
            node = self._parent[node]
        return node

    def can_join(self, first: int, second: int) -> bool:
        first_root, second_root = self.root(first), self.root(second)
        if first_root == second_root or (
            first_root in self._known_in and second_root in self._known_in
        ):
            return False
        return not any(
            compare_names(one, other) is NameMatch.DIFFERENT
            and frozenset((one, other)) not in self._judged_same
            for one in self._names[first_root]
            for other in self._names[second_root]
        )

    def join(self, first: int, second: int) -> None:
        if not self.can_join(first, second):
            return
        first_root, second_root = self.root(first), self.root(second)
        self._parent[second_root] = first_root
        self._names[first_root] += self._names.pop(second_root)
        if second_root in self._known_in:
            self._known_in[first_root] = self._known_in.pop(second_root)

    def known_node(self, node: int) -> int | None:
        return self._known_in.get(self.root(node))


def _merged(
    spellings: list[_Spelling],
    restaurants: list[KnownRestaurant],
    groups: _Groups,
) -> list[MergedName]:
    members: dict[int, list[_Spelling]] = {}
    for spelling in spellings:
        members.setdefault(groups.root(spelling.node), []).append(spelling)

    merged: list[MergedName] = []
    for group in members.values():
        names: Counter[str] = Counter()
        areas: Counter[str] = Counter()
        item_ids: set[str] = set()
        for spelling in group:
            names.update(spelling.names)
            areas.update(spelling.areas)
            item_ids.update(spelling.item_ids)
        # A spelling ending in a list of dishes is evidence, not a name.
        clean = Counter({n: c for n, c in names.items() if not has_dish_tail(n)})
        names = clean or names
        known_node = groups.known_node(group[0].node)
        restaurant = (
            restaurants[known_node - len(spellings)] if known_node is not None else None
        )
        merged.append(
            MergedName(
                name=(
                    restaurant.name
                    if restaurant
                    else _capitalized(_display_name(names))
                ),
                aliases=tuple(sorted(names)),
                area=_most_used(areas) if areas else None,
                restaurant_id=restaurant.id if restaurant else None,
                item_ids=frozenset(item_ids),
            )
        )
    return sorted(merged, key=lambda entry: entry.name.casefold())


def _display_name(counts: Counter[str]) -> str:
    """Choose the spelling to show.

    Case is ignored when counting ("Toit" and "toit" count together); the
    most used wins, ties going to the longer. Of its case variants, the
    one written with capitals wins ("Toit" over "toit").
    """
    by_casefold: Counter[str] = Counter()
    for name, count in counts.items():
        by_casefold[name.casefold()] += count
    chosen = min(by_casefold, key=lambda key: (-by_casefold[key], -len(key), key))
    variants = [name for name in counts if name.casefold() == chosen]
    return min(variants, key=lambda name: (display_preference(name), name))


def _capitalized(name: str) -> str:
    """Capitalize the words of a name only ever written in lowercase.

    Only first letters change ("pizza 4ps" becomes "Pizza 4ps").
    """
    if name != name.lower():
        return name
    return " ".join(word[:1].upper() + word[1:] for word in name.split(" "))


def _most_used(counts: Counter[str]) -> str:
    """The most used value; ties go to the longer, then alphabetical."""
    return min(counts, key=lambda name: (-counts[name], -len(name), name))
