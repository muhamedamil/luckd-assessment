"""Find a restaurant's mentions in the Reddit threads fetched for it.

A post or comment becomes a mention when its text names the restaurant
by one of its spellings, as a run of whole words. The mention keeps the
sentence naming it and, for a comment, a short note of what it replies
to. Author handles are hashed with a secret salt before anything leaves
this module, so the raw handle is never stored.
"""

import hashlib
import hmac
import re
import unicodedata
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from backend.cleaning.rules import author_flags
from backend.discovery.names import (
    has_dish_tail,
    is_generic_name,
    name_key,
    name_words,
)
from backend.reddit.listings import DELETED_AUTHOR, Thread
from backend.settings import CollectionSettings

REDDIT_URL = "https://www.reddit.com"
_GONE_BODIES = frozenset({"[deleted]", "[removed]"})
# A sentence ends after . ! or ? followed by space, or at a line break.
_SENTENCE_BREAK = re.compile(r"(?<=[.!?])\s+|\n+")
_APOSTROPHES = frozenset("'’")


@dataclass(frozen=True)
class SourceText:
    """One post or top-level comment, before it is matched to a restaurant.

    `author` is the raw handle (None when deleted) and stays in memory.
    """

    source_id: str
    source_type: str
    author: str | None
    upvotes: int
    created_utc: float
    url: str
    text: str
    parent_context: str | None


@dataclass(frozen=True)
class CollectedMention:
    """A mention ready to store, with no raw author handle in it."""

    id: str
    restaurant_id: UUID
    platform: str
    source_type: str
    source_id: str
    url: str
    raw_text: str
    relevant_sentence: str
    parent_context: str | None
    upvotes: int
    posted_at: datetime
    author_hash: str | None
    # What the raw handle said about the author (`bot_author`,
    # `owner_author`); S6 reads these, since only the hash is stored.
    flags: dict[str, bool]


def source_texts(thread: Thread, settings: CollectionSettings) -> list[SourceText]:
    """Return the thread's post then its comments; gone comments left out.

    A comment's parent context is the thread's title and post, cut to
    `parent_context_chars`.
    """
    post_text = f"{thread['title']}\n\n{thread['body']}".strip()
    thread_url = REDDIT_URL + thread["permalink"]
    texts = [
        SourceText(
            source_id=f"t3_{thread['id']}",
            source_type="post",
            author=_author(thread["author"]),
            upvotes=thread["score"],
            created_utc=thread["created_utc"],
            url=thread_url,
            text=post_text[: settings.max_mention_chars],
            parent_context=None,
        )
    ]
    context = _shortened(post_text, settings.parent_context_chars)
    for comment in thread["comments"]:
        body = comment["body"].strip()
        if not body or body in _GONE_BODIES:
            continue
        texts.append(
            SourceText(
                source_id=f"t1_{comment['id']}",
                source_type="comment",
                author=_author(comment["author"]),
                upvotes=comment["score"],
                created_utc=comment["created_utc"],
                url=REDDIT_URL + comment["permalink"]
                if comment["permalink"]
                else f"{thread_url.rstrip('/')}/{comment['id']}/",
                text=body[: settings.max_mention_chars],
                parent_context=context,
            )
        )
    return texts


def name_word_runs(name: str, aliases: tuple[str, ...]) -> list[tuple[str, ...]]:
    """Return the word runs that name a restaurant, longest first.

    Each spelling counts in full and by its key ("meghana" for "Meghana
    Foods"). Generic runs and spellings ending in a dish list are left out.
    """
    runs: set[tuple[str, ...]] = set()
    for spelling in (name, *aliases):
        if has_dish_tail(spelling):
            continue
        for words in (tuple(name_words(spelling)), tuple(name_key(spelling).split())):
            if words and not is_generic_name(" ".join(words)):
                runs.add(words)
    return sorted(runs, key=lambda run: (-len(run), run))


def find_name(text: str, runs: list[tuple[str, ...]]) -> int | None:
    """Return the character offset of the first run of words naming it.

    None when the text does not name the restaurant.
    """
    words, starts = words_with_offsets(text)
    first: int | None = None
    for run in runs:
        for index in range(len(words) - len(run) + 1):
            if tuple(words[index : index + len(run)]) == run:
                if first is None or starts[index] < first:
                    first = starts[index]
                break
    return first


def relevant_sentence(text: str, offset: int, max_chars: int) -> str:
    """Return the sentence of `text` that contains `offset`.

    A sentence longer than `max_chars` is cut to a window around the
    offset. The result is always a substring of `text`.
    """
    start, end = 0, len(text)
    for found in _SENTENCE_BREAK.finditer(text):
        if found.end() <= offset:
            start = found.end()
        elif found.start() > offset:
            end = found.start()
            break
    if end - start > max_chars:
        start = max(start, min(offset - max_chars // 2, end - max_chars))
        end = start + max_chars
    return text[start:end].strip()


def mention_id(platform: str, source_id: str, restaurant_id: UUID, offset: int) -> str:
    """Return the stable id of a mention: the same text gives the same id."""
    key = f"{platform}|{source_id}|{restaurant_id}|{offset}"
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:32]


def hash_author(handle: str | None, salt: str) -> str | None:
    """Return a salted hash of an author handle; None for a deleted author."""
    if handle is None:
        return None
    digest = hmac.new(salt.encode("utf-8"), handle.encode("utf-8"), hashlib.sha256)
    return digest.hexdigest()[:16]


def collect_mentions(
    threads: list[Thread],
    restaurant_id: UUID,
    name: str,
    aliases: tuple[str, ...],
    salt: str,
    settings: CollectionSettings,
) -> list[CollectedMention]:
    """Return one mention per post or comment that names the restaurant."""
    runs = name_word_runs(name, aliases)
    mentions: dict[str, CollectedMention] = {}
    for thread in threads:
        for source in source_texts(thread, settings):
            offset = find_name(source.text, runs)
            if offset is None:
                continue
            mention = _mention(
                source, restaurant_id, offset, salt, settings, name, aliases
            )
            mentions.setdefault(mention.id, mention)
    return list(mentions.values())


def _mention(
    source: SourceText,
    restaurant_id: UUID,
    offset: int,
    salt: str,
    settings: CollectionSettings,
    name: str,
    aliases: tuple[str, ...],
) -> CollectedMention:
    return CollectedMention(
        id=mention_id("reddit", source.source_id, restaurant_id, offset),
        restaurant_id=restaurant_id,
        platform="reddit",
        source_type=source.source_type,
        source_id=source.source_id,
        url=source.url,
        raw_text=source.text,
        relevant_sentence=relevant_sentence(
            source.text, offset, settings.relevant_sentence_chars
        ),
        parent_context=source.parent_context,
        upvotes=source.upvotes,
        posted_at=datetime.fromtimestamp(source.created_utc, UTC),
        author_hash=hash_author(source.author, salt),
        flags=author_flags(source.author, name, aliases),
    )


def words_with_offsets(text: str) -> tuple[list[str], list[int]]:
    """Split text into the words `name_words` makes, each with its offset.

    A token is a run of letters, marks, digits and apostrophes; it is
    normalized exactly as names are, so the two compare equal.
    """
    words: list[str] = []
    starts: list[int] = []
    token_start: int | None = None
    for index, char in enumerate(f"{text} "):
        in_token = char in _APOSTROPHES or unicodedata.category(char)[0] in "LMN"
        if in_token and token_start is None:
            token_start = index
        elif not in_token and token_start is not None:
            for word in name_words(text[token_start:index]):
                words.append(word)
                starts.append(token_start)
            token_start = None
    return words, starts


def _shortened(text: str, max_chars: int) -> str:
    return text if len(text) <= max_chars else text[: max_chars - 1].rstrip() + "…"


def _author(handle: str) -> str | None:
    return None if handle == DELETED_AUTHOR else handle
