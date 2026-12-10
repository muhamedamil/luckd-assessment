"""The Reddit searches that look up one restaurant by its name."""

from backend.discovery.names import has_dish_tail, is_generic_name, name_words

# Everyday English words that restaurant names are often made of. A name
# built only from them ("Third Wave", "The Hole in the Wall") matches
# plenty of text that is not about the restaurant, so its search gets the
# food qualifier, like a one-word name does.
COMMON_WORDS = frozenset(
    {
        "a", "an", "the", "and", "of", "in", "on", "at", "by", "n",
        "art", "bake", "bakery", "bar", "big", "bird", "bistro", "black",
        "blue", "bowl", "brew", "brewery", "brothers", "bros", "cafe", "café",
        "central", "club", "co", "coffee", "company", "corner", "daily",
        "deli", "diner", "empire", "express", "factory", "farm", "fresh",
        "garden", "golden", "good", "grand", "green", "grill", "happy",
        "hole", "home", "house", "hungry", "kitchen", "leaf", "little",
        "local", "moon", "new", "old", "oven", "plate", "plaza", "point",
        "project", "pub", "red", "royal", "social", "spice", "square",
        "star", "street", "sun", "table", "taste", "third", "tree",
        "truffles", "urban", "wall", "wave", "white",
    }
)  # fmt: skip


def is_common_word_name(name: str) -> bool:
    """Return whether every word of `name` is an everyday word."""
    words = name_words(name)
    return bool(words) and all(word in COMMON_WORDS for word in words)


def needs_food_qualifier(spelling: str) -> bool:
    """Return whether a by-name search for `spelling` needs the qualifier.

    One-word names ("Toit") and names made of common words ("Third Wave")
    match a lot of unrelated text when searched alone.
    """
    return len(name_words(spelling)) == 1 or is_common_word_name(spelling)


def search_alias(name: str, aliases: tuple[str, ...]) -> str | None:
    """Pick the one alias searched besides the name, if any is worth it.

    The alias must read differently from the name, and must not be a
    generic word or a spelling with dishes tacked on. The shortest one is
    chosen ("Meghana" for "Meghana Foods"), since it finds the most
    threads; ties go to alphabetical order so the choice is stable.
    """
    name_compact = "".join(name_words(name))
    usable = [
        alias
        for alias in aliases
        if "".join(name_words(alias)) not in ("", name_compact)
        and not is_generic_name(alias)
        and not has_dish_tail(alias)
    ]
    if not usable:
        return None
    return min(usable, key=lambda alias: (len("".join(name_words(alias))), alias))


def name_search_queries(
    name: str, aliases: tuple[str, ...], food_qualifier: str
) -> list[str]:
    """Return the at most two Reddit queries for one restaurant.

    Each is the quoted spelling, followed by `food_qualifier` when the
    spelling is one word or made of common words.
    """
    alias = search_alias(name, aliases)
    spellings = [name] if alias is None else [name, alias]
    return [_quoted_query(spelling, food_qualifier) for spelling in spellings]


def _quoted_query(spelling: str, food_qualifier: str) -> str:
    phrase = " ".join(spelling.replace('"', " ").split())
    query = f'"{phrase}"'
    if needs_food_qualifier(spelling):
        query = f"{query} {food_qualifier}"
    return query
