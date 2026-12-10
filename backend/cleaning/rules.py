"""Rules that judge one text: gone, written by a bot or the owner, a promo.

Author rules need the raw handle, which only S5 holds in memory, so S5
calls `author_flags` and stores the answer as flags; S6 reads the flags
and the text. A rule here never sees a stored handle.
"""

import re

from backend.cleaning.text import words
from backend.discovery.names import name_words

GONE_MARKERS = frozenset({"[deleted]", "[removed]"})

# Bots that post in the food subreddits; handles ending in "Bot", "_bot"
# or "-bot" are caught by pattern.
_KNOWN_BOTS = frozenset(
    {"automoderator", "remindmebot", "sneakpeekbot", "wikisummarizerbot"}
)
_BOT_HANDLE = re.compile(r"(?:Bot|[_-]bot)\d*$")
_BOT_SIGNATURES = (
    "i am a bot",
    "i'm a bot",
    "this action was performed automatically",
)
# A spelling shorter than this is too likely to be part of an unrelated
# handle ("bao" in "baobabtree") to mark its author as the restaurant.
_MIN_OWNER_KEY_LETTERS = 4
_OWNER_PHRASES = re.compile(
    r"\bwe at\b|\bvisit us\b|\bour (?:restaurant|cafe|café|outlet|brewery|menu)\b",
    re.IGNORECASE,
)

_PROMO_HASHTAGS = frozenset(
    {
        "ad", "ads", "sponsored", "paidpartnership", "paidpromotion",
        "collab", "collaboration", "promo", "partner", "gifted", "invite",
        "invited", "barter",
    }
)  # fmt: skip
_HASHTAG = re.compile(r"#(\w+)")
_PROMO_PHRASES = re.compile(
    r"\bpaid partnership\b|\buse (?:my )?code\b|\b(?:discount|promo|coupon) code\b"
    r"|\blink in bio\b|\bdm (?:us |me )?for (?:collab|collaboration|orders)"
    r"|\bin collaboration with\b|\bsponsored\b|\border now\b"
    r"|\bbook (?:your table )?now\b|\bfollow us\b",
    re.IGNORECASE,
)

BENGALURU_WORDS = frozenset({"bengaluru", "bangalore", "blr", "bengalore", "bglr"})
# Other cities a Bengaluru chain often also has branches in.
OTHER_CITIES = frozenset(
    {
        "mumbai", "bombay", "delhi", "gurgaon", "gurugram", "noida",
        "chennai", "madras", "hyderabad", "pune", "kolkata", "calcutta",
        "goa", "kochi", "cochin", "mysore", "mysuru", "mangalore",
        "mangaluru", "ahmedabad", "jaipur", "chandigarh", "lucknow",
        "dubai", "singapore", "london",
    }
)  # fmt: skip


def author_flags(
    handle: str | None, name: str, aliases: tuple[str, ...]
) -> dict[str, bool]:
    """Return the flags S5 stores about who wrote a text.

    `bot_author` for a known bot handle; `owner_author` when the handle
    contains the restaurant's name ("toitbrewpub" for Toit). Only true
    flags are returned, so most mentions store none.
    """
    if handle is None:
        return {}
    flags: dict[str, bool] = {}
    if handle.casefold() in _KNOWN_BOTS or _BOT_HANDLE.search(handle):
        flags["bot_author"] = True
    handle_letters = "".join(char for char in handle.casefold() if char.isalnum())
    for spelling in (name, *aliases):
        key = "".join(name_words(spelling))
        if len(key) >= _MIN_OWNER_KEY_LETTERS and key in handle_letters:
            flags["owner_author"] = True
            break
    return flags


def is_gone(raw_text: str) -> bool:
    """Return whether the text was deleted or removed on its platform.

    A Reddit post is stored as title and body, so a post whose body is
    gone counts as gone even though its title remains.
    """
    text = raw_text.strip()
    return text in GONE_MARKERS or text.rsplit("\n\n", 1)[-1].strip() in GONE_MARKERS


def is_bot_text(text: str) -> bool:
    """Return whether the text carries a bot's signature."""
    folded = text.casefold()
    return any(signature in folded for signature in _BOT_SIGNATURES)


def is_owner_text(text: str) -> bool:
    """Return whether the text speaks for the restaurant ("we at", "visit us")."""
    return _OWNER_PHRASES.search(text) is not None


def promo_signals(text: str, sponsored: bool) -> list[str]:
    """Return why a text reads as a promo; empty when it does not.

    One or more of "hashtag", "phrase" and "sponsored" (the scraper's
    paid-partnership field).
    """
    signals: list[str] = []
    hashtags = {tag.casefold() for tag in _HASHTAG.findall(text)}
    if hashtags & _PROMO_HASHTAGS:
        signals.append("hashtag")
    if _PROMO_PHRASES.search(text):
        signals.append("phrase")
    if sponsored:
        signals.append("sponsored")
    return signals


def names_other_city(text: str) -> bool:
    """Return whether the text places itself in another city, not Bengaluru."""
    text_words = set(words(text))
    return bool(text_words & OTHER_CITIES) and not text_words & BENGALURU_WORDS


def is_outside_bengaluru(location: str) -> bool:
    """Return whether a post's tagged location is in another city."""
    return names_other_city(location)
