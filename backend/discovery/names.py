"""Rules for reading restaurant names: their key, rejection and likeness."""

import re
import unicodedata
from difflib import SequenceMatcher
from enum import Enum

# Similarity (0-100) of two name keys at or above which they are one
# restaurant: a typo or a spelling variant ("Bhartiya Jalpan" and
# "Bharatiya Jalpaan").
SAME_NAME_SIMILARITY = 90
# Below this many letters a one-letter difference can be another place
# ("Champaca" and "Champak"), so similar short names go to the AI.
MIN_LETTERS_FOR_FUZZY_SAME = 10
# Letters one word of a longer name may differ by and still be a typo
# ("Tandoori task" for "Tandoori Taal").
_MAX_TYPO_LETTERS = 2
# At or above this, or when one name's words are all in the other
# ("Umesh" and "Umesh Refreshments"), only the AI can tell.
AMBIGUOUS_NAME_SIMILARITY = 80

# Words that say what kind of business a place is rather than which one,
# left out of the key so "Meghana Foods" and "Meghana" compare equal.
_BUSINESS_WORDS = frozenset(
    {
        "the",
        "and",
        "food",
        "foods",
        "restaurant",
        "restaurants",
        "hotel",
        "cafe",
        "café",
        "kitchen",
        "eatery",
        "bar",
    }
)

# A name made only of these words names a dish, a cuisine or a kind of
# place, not a restaurant ("biryani", "masala dosa", "udupi hotel").
# "the" is deliberately absent: "The Filter Coffee" is a restaurant.
_GENERIC_WORDS = frozenset(
    {
        # kinds of place and filler
        "a",
        "an",
        "and",
        "of",
        "in",
        "at",
        "food",
        "foods",
        "restaurant",
        "restaurants",
        "hotel",
        "hotels",
        "cafe",
        "cafes",
        "café",
        "place",
        "places",
        "spot",
        "spots",
        "eatery",
        "eateries",
        "joint",
        "stall",
        "shop",
        "bakery",
        "bar",
        "bars",
        "pub",
        "pubs",
        "brewery",
        "kitchen",
        "mess",
        "darshini",
        "dhaba",
        "canteen",
        "buffet",
        "street",
        "local",
        "budget",
        "best",
        "good",
        "new",
        "old",
        "small",
        "cloud",
        # cuisines
        "south",
        "north",
        "indian",
        "chinese",
        "italian",
        "continental",
        "kerala",
        "andhra",
        "coastal",
        "udupi",
        "thai",
        "korean",
        "japanese",
        "asian",
        "mughlai",
        "fast",
        # dishes and drinks
        "biryani",
        "biriyani",
        "briyani",
        "dosa",
        "dosas",
        "dose",
        "masala",
        "idli",
        "vada",
        "vade",
        "pav",
        "bhaji",
        "chaat",
        "chat",
        "momos",
        "momo",
        "pizza",
        "pizzas",
        "burger",
        "burgers",
        "shawarma",
        "roll",
        "rolls",
        "kebab",
        "kebabs",
        "chole",
        "bhature",
        "bhatura",
        "poori",
        "puri",
        "thali",
        "meals",
        "coffee",
        "filter",
        "tea",
        "chai",
        "beer",
        "cocktails",
        "dessert",
        "desserts",
        "ice",
        "cream",
        "cake",
        "cakes",
        "taco",
        "tacos",
        "noodles",
        "sushi",
        "ramen",
        "dimsum",
        "dumplings",
        "curry",
        "paratha",
        "parotta",
        "naan",
        "tandoori",
        "chicken",
        "mutton",
        "fish",
        "seafood",
        "pasta",
        "sandwich",
        "waffles",
        "bao",
        "baos",
        "gelato",
        "nachos",
        "fries",
        "wings",
        # delivery apps
        "swiggy",
        "zomato",
    }
)

# A name made only of these words is a place, not a restaurant.
_PLACE_WORDS = frozenset(
    {
        "bangalore",
        "bengaluru",
        "blr",
        "indiranagar",
        "koramangala",
        "jayanagar",
        "hsr",
        "layout",
        "whitefield",
        "malleshwaram",
        "basavanagudi",
        "mg",
        "road",
        "church",
        "street",
        "brigade",
        "main",
        "cross",
        "12th",
        "13th",
        "80",
        "100",
        "ft",
        "feet",
    }
)


# Words that join dishes in a description ("pav bhaji and vada pav").
_JOINING_WORDS = frozenset({"and", "or", "with", "n"})
# This many dish words ending a name are a description, not the name.
_MIN_DESCRIPTION_WORDS = 3

# Where a description starts after a name: " - ", " – ", "/", "(", ":".
_DESCRIPTION_START = re.compile(r"\s+[-–—]\s+|\s*[/(:]")


class NameMatch(Enum):
    """How likely two written names are to be one restaurant."""

    SAME = "same"
    AMBIGUOUS = "ambiguous"
    DIFFERENT = "different"


def name_words(name: str) -> list[str]:
    """Split a name into lowercase words, dropping punctuation.

    A possessive "'s" is dropped ("Meghana's" becomes "meghana") and
    other apostrophes join their word ("4P's" becomes "4p"). Letters,
    combining marks and digits of any script are kept, so Kannada and
    Devanagari names survive.
    """
    text = unicodedata.normalize("NFKC", name).casefold().replace("’", "'")
    text = re.sub(r"'s\b", "", text).replace("'", "")
    kept = "".join(
        char if unicodedata.category(char)[0] in "LMN" else " " for char in text
    )
    return kept.split()


def clean_name(name: str) -> str:
    """Cut a description the AI appended to a name.

    "Nagarjuna - meals or biryani" becomes "Nagarjuna" and "Pecos - the
    chilli pork/chicken" becomes "Pecos": the name ends at a spaced dash,
    a slash, an opening bracket or a colon.
    """
    return _DESCRIPTION_START.split(name, maxsplit=1)[0].strip(" -–—,.;")


def is_dish_description(text: str) -> bool:
    """Return whether `text` only names dishes ("meals or biryani").

    Used to drop such text when the AI gives it as a branch or area.
    """
    words = name_words(text)
    return bool(words) and all(
        word in _GENERIC_WORDS or word in _JOINING_WORDS for word in words
    )


def has_dish_tail(name: str) -> bool:
    """Return whether a name ends in a list of dishes.

    "Lokesh pav bhaji and vada pav" does: three or more dish or joining
    words after the name itself. Such a spelling still counts as evidence
    but is not kept as an alias, since where the name ends is unknown
    (the place is "Lokesh Vada Pav"). Two dish words are often part of
    the name ("Natraj Chole Bhature") and do not count.
    """
    words = name_words(name)
    trailing = 0
    while trailing < len(words) and (
        words[-1 - trailing] in _GENERIC_WORDS or words[-1 - trailing] in _JOINING_WORDS
    ):
        trailing += 1
    return _MIN_DESCRIPTION_WORDS <= trailing < len(words)


def display_preference(name: str) -> tuple[int, int]:
    """Rank spellings of one name for display; lower sorts first.

    Prefers words written with a capital first letter ("Rameshwaram Cafe"
    over "rameshwaram cafe"), and mixed case over all capitals.
    """
    words = [word for word in name.split() if word[:1].isalpha()]
    capitalized = sum(word[0].isupper() for word in words)
    shouting = sum(len(word) > 3 and word.isupper() for word in words)
    return (-capitalized + shouting, shouting)


def name_key(name: str) -> str:
    """Return the key two spellings of one restaurant share.

    Business words ("Foods", "Restaurant", "The") are left out unless
    nothing else is left.
    """
    words = name_words(name)
    distinctive = [word for word in words if word not in _BUSINESS_WORDS]
    return " ".join(distinctive or words)


def is_generic_name(name: str) -> bool:
    """Return whether `name` is a dish, cuisine, place or generic word.

    Such a name is not a restaurant: "Biryani", "Masala Dosa",
    "Indiranagar". A name mixing kinds of words ("Bangalore Bao") is kept.
    """
    words = name_words(name)
    if not words or not any(char.isalpha() for char in "".join(words)):
        return True
    return all(word in _GENERIC_WORDS for word in words) or all(
        word in _PLACE_WORDS for word in words
    )


def compare_names(first: str, second: str) -> NameMatch:
    """Decide whether two written names are one restaurant, or might be."""
    first_words, second_words = name_key(first).split(), name_key(second).split()
    if "".join(first_words) == "".join(second_words):
        return NameMatch.SAME
    similarity = max(
        _similarity("".join(first_words), "".join(second_words)),
        _similarity("".join(sorted(first_words)), "".join(sorted(second_words))),
    )
    shorter = min(len("".join(first_words)), len("".join(second_words)))
    if shorter >= MIN_LETTERS_FOR_FUZZY_SAME and (
        similarity >= SAME_NAME_SIMILARITY or _is_small_typo(first_words, second_words)
    ):
        return NameMatch.SAME
    first_set, second_set = set(first_words), set(second_words)
    if first_set <= second_set or second_set <= first_set:
        return NameMatch.AMBIGUOUS
    if similarity >= AMBIGUOUS_NAME_SIMILARITY:
        return NameMatch.AMBIGUOUS
    return NameMatch.DIFFERENT


def appears_in(name: str, text: str) -> bool:
    """Return whether `name` is written in `text`, ignoring case and spacing.

    The extraction check uses this so a name the AI reports for a post
    or comment really is in it. The name counts as written when either
    its full form or its key is ("Meghana Foods" in "Meghana's").
    """
    compact_text = "".join(name_words(text))
    return any(
        compact and compact in compact_text
        for compact in ("".join(name_words(name)), "".join(name_key(name).split()))
    )


def _is_small_typo(first_words: list[str], second_words: list[str]) -> bool:
    """Return whether two keys differ only by a small typo in one word.

    Same number of words, one word differing by at most two letters and
    starting with the same two letters: "tandoori task" and "tandoori
    taal". Callers only ask this of keys of ten letters or more.
    """
    if len(first_words) != len(second_words):
        return False
    differing = [
        (one, other)
        for one, other in zip(first_words, second_words, strict=True)
        if one != other
    ]
    if len(differing) != 1:
        return False
    one, other = differing[0]
    return one[:2] == other[:2] and _edit_distance(one, other) <= _MAX_TYPO_LETTERS


def _edit_distance(first: str, second: str) -> int:
    """Levenshtein distance: letters inserted, deleted or replaced."""
    previous = list(range(len(second) + 1))
    for row, first_char in enumerate(first, start=1):
        current = [row]
        for column, second_char in enumerate(second, start=1):
            current.append(
                min(
                    previous[column] + 1,
                    current[column - 1] + 1,
                    previous[column - 1] + (first_char != second_char),
                )
            )
        previous = current
    return previous[-1]


def _similarity(first: str, second: str) -> float:
    return 100 * SequenceMatcher(None, first, second).ratio()
