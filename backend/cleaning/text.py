"""Text rules for cleaning: normalizing, words, likeness, script and language.

No translation happens here: a mention keeps its original language, and
its script and language are only tagged so the evidence panel and the
scoring prompt can say what they are reading.
"""

import re
import unicodedata

_URL = re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)
_APOSTROPHES = frozenset("'’")

# Unicode blocks of the scripts this app expects to read.
_DEVANAGARI = range(0x0900, 0x0980)
_KANNADA = range(0x0C80, 0x0D00)
_LATIN_END = 0x0250  # Basic Latin to Latin Extended-B

# Small word lists that tell romanized Hindi and Kannada apart from
# English. Words that are also everyday English ("mast", "guru") are
# left out so an English comment is not tagged as something else.
_ROMANIZED_HINDI = frozenset(
    {
        "hai", "hain", "tha", "thi", "nahi", "nahin", "bahut", "bohot",
        "accha", "acha", "achha", "khana", "yaar", "kya", "bhi", "aur",
        "lekin", "bilkul", "ekdum", "zyada", "jyada", "kuch", "mujhe",
        "humne", "wala", "wali", "bhai", "mein", "kaafi", "kafi", "sab",
        "paisa", "bekar", "bakwas", "chahiye", "lagta", "laga",
    }
)  # fmt: skip
_ROMANIZED_KANNADA = frozenset(
    {
        "tumba", "thumba", "chennagide", "chennagi", "chennagilla",
        "chennag", "illa", "ide", "maga", "macha", "oota", "beku", "beda",
        "swalpa", "sakkath", "sakkat", "sakkathagide", "hogi", "banni",
        "namma", "nimma", "enu", "ondu", "sikkapatte", "bombat", "ruchi",
        "rucchi", "kaasu", "kodi", "irutte", "aytu", "agide",
    }
)  # fmt: skip
_ENGLISH = frozenset(
    {
        "the", "a", "an", "is", "was", "are", "were", "and", "but", "or",
        "it", "this", "that", "for", "with", "of", "to", "in", "on", "at",
        "i", "we", "you", "they", "my", "our", "very", "really", "so",
        "good", "great", "best", "bad", "worst", "nice", "food", "place",
        "taste", "price", "worth", "not", "too", "try", "go", "here",
    }
)  # fmt: skip


def normalize(text: str) -> str:
    """Return the text as cleaning and scoring read it.

    Unicode NFKC, links removed, each emoji kept as a separate token (it
    often carries the sentiment), and whitespace collapsed to one space.
    """
    text = _URL.sub(" ", unicodedata.normalize("NFKC", text))
    spaced = "".join(f" {char} " if _is_emoji(char) else char for char in text)
    return " ".join(spaced.split())


def words(text: str) -> list[str]:
    """Return the casefolded words of `text`: letters, marks and digits.

    Combining marks count as part of a word, so a Devanagari or Kannada
    word is not split at its vowel signs. Emoji and punctuation are not
    words.
    """
    found: list[str] = []
    current: list[str] = []
    for char in f"{text} ":
        if char in _APOSTROPHES or unicodedata.category(char)[0] in "LMN":
            current.append(char)
        elif current:
            word = "".join(current).strip("'’").casefold()
            if word:
                found.append(word)
            current = []
    return found


def tokens(text: str) -> set[str]:
    """Return the set of words and emoji in `text`, for likeness checks."""
    return set(words(text)) | {char for char in text if _is_emoji(char)}


def similarity(first: set[str], second: set[str]) -> float:
    """Return how alike two token sets are, from 0 to 100.

    The share of tokens they have in common (Jaccard). Unlike a ratio
    that scores a subset as 100, a short comment is not a duplicate of a
    long one just because the long one contains its words.
    """
    if not first and not second:
        return 100.0
    return 100.0 * len(first & second) / len(first | second)


def script_of(text: str) -> str:
    """Return the scripts the text is written in, joined by "+".

    One or more of "devanagari", "kannada" and "latin" in alphabetical
    order; "none" for text without letters (only emoji or digits).
    """
    scripts: set[str] = set()
    for char in text:
        if not char.isalpha():
            continue
        code = ord(char)
        if code in _DEVANAGARI:
            scripts.add("devanagari")
        elif code in _KANNADA:
            scripts.add("kannada")
        elif code < _LATIN_END:
            scripts.add("latin")
    return "+".join(sorted(scripts)) or "none"


def language_of(text: str) -> str:
    """Return the languages the text is written in, joined by "+".

    One or more of "en", "hi" and "kn" in alphabetical order. Native
    script decides Hindi and Kannada directly; romanized text is tagged
    by small word lists. Latin text with no Hindi or Kannada words is
    English. "und" when there is nothing to read.
    """
    scripts = script_of(text).split("+")
    text_words = set(words(text))
    languages: set[str] = set()
    if "devanagari" in scripts or text_words & _ROMANIZED_HINDI:
        languages.add("hi")
    if "kannada" in scripts or text_words & _ROMANIZED_KANNADA:
        languages.add("kn")
    if "latin" in scripts and (text_words & _ENGLISH or not languages):
        languages.add("en")
    return "+".join(sorted(languages)) or "und"


def _is_emoji(char: str) -> bool:
    return unicodedata.category(char) == "So"
