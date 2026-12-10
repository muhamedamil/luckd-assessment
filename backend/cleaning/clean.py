"""Clean a run's collected mentions, in the spec's order, keeping every one.

Nothing is deleted: a mention that should not count gets an exclusion
reason and stays as evidence. Each step looks only at mentions no
earlier step excluded, and the number counted before and after every
step is reported. Everything here is deterministic except the answers
for uncertain name matches, which come from the `confirm` callback (the
AI in the real stage, a plain function in tests).
"""

import hashlib
import math
import random
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Any
from uuid import UUID

from backend.cleaning import rules
from backend.cleaning.entities import NameMatch, RestaurantNames, match_restaurants
from backend.cleaning.text import (
    language_of,
    normalize,
    script_of,
    similarity,
    tokens,
    words,
)
from backend.collection.mentions import mention_id, relevant_sentence
from backend.settings import CleaningSettings

# Why a mention carries no weight. The evidence panel shows each as text.
DELETED = "deleted"
BOT = "bot"
OWNER = "owner"
DUPLICATE = "duplicate"
PROMO = "promo"
UNCERTAIN_MATCH = "uncertain_match"
NOT_BENGALURU = "not_bengaluru"
TOO_SHORT = "too_short"
CAPPED = "capped"
EXCLUSION_REASONS = (
    DELETED,
    BOT,
    OWNER,
    DUPLICATE,
    PROMO,
    UNCERTAIN_MATCH,
    NOT_BENGALURU,
    TOO_SHORT,
    CAPPED,
)
# A flag about the author, not the text: it does not carry over to the
# mention of another restaurant split from the same text.
_RESTAURANT_SPECIFIC_FLAGS = frozenset({"owner_author"})


@dataclass(frozen=True)
class MentionRecord:
    """A stored mention, with the cleaning fields S6 fills in.

    `flags` holds what S5 noted (`bot_author`, `owner_author`, and on
    Instagram `sponsored` and `location`) plus what S6 adds (`promo`,
    `promo_signals`, `ai_confirmed`).
    """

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
    collected_at: datetime
    flags: Mapping[str, Any] = field(default_factory=dict)
    clean_text: str | None = None
    language: str | None = None
    script: str | None = None
    exclusion_reason: str | None = None


@dataclass(frozen=True)
class UncertainMatch:
    """A mention whose restaurant only the AI can confirm."""

    mention_id: str
    restaurant_name: str
    text: str
    parent_context: str | None
    upvotes: int


# Returns the ids of the uncertain matches that are about their restaurant.
ConfirmMatches = Callable[[list[UncertainMatch]], set[str]]


@dataclass(frozen=True)
class StepCount:
    """How many mentions still counted before and after one step."""

    step: str
    before: int
    after: int


@dataclass(frozen=True)
class CleaningResult:
    """Every mention with its cleaning fields, and the counts per step."""

    mentions: list[MentionRecord]
    steps: list[StepCount]

    @property
    def kept(self) -> int:
        """How many mentions go on to scoring."""
        return sum(1 for mention in self.mentions if mention.exclusion_reason is None)


def clean_mentions(
    mentions: Iterable[MentionRecord],
    to_clean: list[RestaurantNames],
    frozen: list[RestaurantNames],
    confirm: ConfirmMatches,
    settings: CleaningSettings,
    relevant_sentence_chars: int,
) -> CleaningResult:
    """Clean the mentions of the restaurants in `to_clean`.

    `frozen` is the search's whole frozen list: a name inside a longer
    frozen name counts for the longer one even when that restaurant is
    not being cleaned. Texts naming several restaurants of `to_clean`
    yield one mention for each. Earlier cleaning fields are recomputed,
    so cleaning the same mentions again gives the same result.
    """
    names = {r.restaurant_id: r for r in [*frozen, *to_clean]}
    cleaning = _Cleaning(
        {mention.id: _reset(mention) for mention in mentions}, names, settings
    )
    cleaning.step("drop_unusable", cleaning.drop_unusable)
    cleaning.step("normalize", cleaning.normalize)
    cleaning.step("deduplicate", cleaning.deduplicate)
    cleaning.step("tag_language", cleaning.tag_language)
    cleaning.step("flag_promos", cleaning.flag_promos)
    cleaning.step(
        "resolve_restaurants",
        lambda: cleaning.resolve_restaurants(
            to_clean, confirm, relevant_sentence_chars
        ),
    )
    cleaning.step("exclude_outside_bengaluru", cleaning.exclude_outside_bengaluru)
    cleaning.step("drop_short", cleaning.drop_short)
    cleaning.step("cap", cleaning.cap)
    return CleaningResult(list(cleaning.mentions.values()), cleaning.steps)


def pre_score_weight(upvotes: int, author_mentions: int) -> float:
    """Return a mention's weight before it is scored.

    The spec's upvote and author factors; the entity, sentiment and
    promo factors only exist once the mention is scored.
    """
    upvote_factor = min(1 + 0.25 * math.log2(1 + max(upvotes, 0)), 2.0)
    return upvote_factor / math.sqrt(author_mentions)


class _Cleaning:
    """The mentions being cleaned, changed step by step."""

    def __init__(
        self,
        mentions: dict[str, MentionRecord],
        names: dict[UUID, RestaurantNames],
        settings: CleaningSettings,
    ) -> None:
        self.mentions = mentions
        self.names = names
        self.settings = settings
        self.steps: list[StepCount] = []

    def step(self, name: str, run: Callable[[], None]) -> None:
        before = len(self._counted())
        run()
        self.steps.append(StepCount(name, before, len(self._counted())))

    def drop_unusable(self) -> None:
        """Exclude deleted texts and those by bots or the restaurant itself."""
        for mention in self._counted():
            if rules.is_gone(mention.raw_text):
                self._exclude(mention, DELETED)
            elif mention.flags.get("bot_author") or rules.is_bot_text(mention.raw_text):
                self._exclude(mention, BOT)
            elif mention.flags.get("owner_author") or rules.is_owner_text(
                mention.raw_text
            ):
                self._exclude(mention, OWNER)

    def normalize(self) -> None:
        for mention in self.mentions.values():
            self._update(mention, clean_text=normalize(mention.raw_text))

    def deduplicate(self) -> None:
        """Keep the first posting of a text per restaurant; exclude reposts.

        Exact copies match by hash of the casefolded clean text; near
        copies by token-set similarity.
        """
        for mentions in self._counted_by_restaurant().values():
            kept: list[tuple[str, set[str]]] = []
            for mention in sorted(mentions, key=lambda m: (m.posted_at, m.id)):
                digest = _text_hash(mention)
                mention_tokens = tokens(mention.clean_text or "")
                if any(
                    digest == kept_digest
                    or similarity(mention_tokens, kept_tokens)
                    >= self.settings.near_duplicate_similarity
                    for kept_digest, kept_tokens in kept
                ):
                    self._exclude(mention, DUPLICATE)
                else:
                    kept.append((digest, mention_tokens))

    def tag_language(self) -> None:
        for mention in self.mentions.values():
            text = mention.clean_text or ""
            self._update(mention, language=language_of(text), script=script_of(text))

    def flag_promos(self) -> None:
        """Exclude promos: hashtags, phrases, sponsored, or one author's copies.

        An author posting near-identical text (in separate posts or
        comments) about different restaurants reads as paid placement.
        """
        repeated = self._repeated_across_restaurants()
        for mention in self._counted():
            signals = rules.promo_signals(
                mention.clean_text or "", bool(mention.flags.get("sponsored"))
            )
            if mention.id in repeated:
                signals.append("repeated_across_restaurants")
            if signals:
                flags = {**mention.flags, "promo": True, "promo_signals": signals}
                self._update(mention, flags=flags)
                self._exclude(self.mentions[mention.id], PROMO)

    def resolve_restaurants(
        self,
        to_clean: list[RestaurantNames],
        confirm: ConfirmMatches,
        relevant_sentence_chars: int,
    ) -> None:
        """Match each text against the frozen list and settle its mentions.

        A mention whose name only appears inside another restaurant's
        longer name, or whose sentence places it in another city, is an
        uncertain match. A text naming another restaurant being cleaned
        gains a mention for it. Uncertain one-word matches go to
        `confirm`, and those it does not confirm stay excluded.
        """
        names = {restaurant.restaurant_id: restaurant for restaurant in to_clean}
        all_names = list(self.names.values())
        uncertain: list[UncertainMatch] = []
        for source in self._sources():
            matches = match_restaurants(source[0].raw_text, all_names)
            for mention in source:
                if mention.exclusion_reason is not None:
                    continue
                match = matches.get(mention.restaurant_id)
                if match is None or _placed_elsewhere(mention):
                    self._exclude(mention, UNCERTAIN_MATCH)
                elif not match.confident:
                    uncertain.append(_uncertain(mention, names, mention.restaurant_id))
            for split in self._split(source, matches, names, relevant_sentence_chars):
                if not matches[split.restaurant_id].confident:
                    uncertain.append(_uncertain(split, names, split.restaurant_id))

        confirmed = confirm(uncertain) if uncertain else set()
        for match in uncertain:
            mention = self.mentions[match.mention_id]
            if match.mention_id in confirmed:
                self._update(mention, flags={**mention.flags, "ai_confirmed": True})
            else:
                self._exclude(mention, UNCERTAIN_MATCH)

    def exclude_outside_bengaluru(self) -> None:
        for mention in self._counted():
            location = mention.flags.get("location")
            if isinstance(location, str) and rules.is_outside_bengaluru(location):
                self._exclude(mention, NOT_BENGALURU)

    def drop_short(self) -> None:
        for mention in self._counted():
            if len(words(mention.clean_text or "")) < self.settings.min_words:
                self._exclude(mention, TOO_SHORT)

    def cap(self) -> None:
        """Keep the heaviest mentions per restaurant plus a seeded sample."""
        limit = self.settings.mentions_per_restaurant
        for mentions in self._counted_by_restaurant().values():
            if len(mentions) <= limit:
                continue
            per_author = defaultdict(int)
            for mention in mentions:
                per_author[mention.author_hash or mention.id] += 1
            by_weight = sorted(
                mentions,
                key=lambda m: (
                    -pre_score_weight(m.upvotes, per_author[m.author_hash or m.id]),
                    -m.upvotes,
                    m.id,
                ),
            )
            top = by_weight[: self.settings.top_by_weight]
            rest = sorted(by_weight[self.settings.top_by_weight :], key=lambda m: m.id)
            sample = random.Random(self.settings.sample_seed).sample(
                rest, limit - len(top)
            )
            kept_ids = {m.id for m in top} | {m.id for m in sample}
            for mention in mentions:
                if mention.id not in kept_ids:
                    self._exclude(mention, CAPPED)

    def _split(
        self,
        source: list[MentionRecord],
        matches: dict[UUID, NameMatch],
        names: dict[UUID, RestaurantNames],
        relevant_sentence_chars: int,
    ) -> list[MentionRecord]:
        """Add a mention for each restaurant being cleaned that the text names.

        Only for a text still counted, and only for restaurants that do
        not already have a mention of it.
        """
        template = next((m for m in source if m.exclusion_reason is None), None)
        if template is None:
            return []
        has_mention = {mention.restaurant_id for mention in source}
        added: list[MentionRecord] = []
        for restaurant_id, match in matches.items():
            if restaurant_id in has_mention or restaurant_id not in names:
                continue
            sentence = relevant_sentence(
                template.raw_text, match.offset, relevant_sentence_chars
            )
            split = replace(
                template,
                id=mention_id(
                    template.platform, template.source_id, restaurant_id, match.offset
                ),
                restaurant_id=restaurant_id,
                relevant_sentence=sentence,
                flags={
                    key: value
                    for key, value in template.flags.items()
                    if key not in _RESTAURANT_SPECIFIC_FLAGS
                },
            )
            self.mentions[split.id] = split
            if self._repeats_counted_text(split):
                self._exclude(split, DUPLICATE)
            elif _placed_elsewhere(split):
                self._exclude(split, UNCERTAIN_MATCH)
            else:
                added.append(split)
        return added

    def _repeats_counted_text(self, split: MentionRecord) -> bool:
        split_tokens = tokens(split.clean_text or "")
        return any(
            other.id != split.id
            and other.restaurant_id == split.restaurant_id
            and other.exclusion_reason is None
            and similarity(split_tokens, tokens(other.clean_text or ""))
            >= self.settings.near_duplicate_similarity
            for other in self.mentions.values()
        )

    def _repeated_across_restaurants(self) -> set[str]:
        """Return the mentions one author wrote near-identically elsewhere.

        Each text is compared without its restaurant's name, since a
        copied blurb differs in nothing else.
        """
        by_author: dict[str, list[MentionRecord]] = defaultdict(list)
        for mention in self._counted():
            if mention.author_hash is not None:
                by_author[mention.author_hash].append(mention)
        repeated: set[str] = set()
        for mentions in by_author.values():
            for index, first in enumerate(mentions):
                for second in mentions[index + 1 :]:
                    if (
                        first.restaurant_id != second.restaurant_id
                        and first.source_id != second.source_id
                        and similarity(
                            self._tokens_without_name(first),
                            self._tokens_without_name(second),
                        )
                        >= self.settings.near_duplicate_similarity
                    ):
                        repeated.update({first.id, second.id})
        return repeated

    def _tokens_without_name(self, mention: MentionRecord) -> set[str]:
        restaurant = self.names.get(mention.restaurant_id)
        name_tokens: set[str] = set()
        if restaurant is not None:
            for spelling in (restaurant.name, *restaurant.aliases):
                name_tokens |= tokens(spelling)
        return tokens(mention.clean_text or "") - name_tokens

    def _sources(self) -> list[list[MentionRecord]]:
        """Group the mentions by the post or comment they come from."""
        groups: dict[tuple[str, str], list[MentionRecord]] = defaultdict(list)
        for mention in self.mentions.values():
            groups[(mention.platform, mention.source_id)].append(mention)
        return list(groups.values())

    def _counted(self) -> list[MentionRecord]:
        return [m for m in self.mentions.values() if m.exclusion_reason is None]

    def _counted_by_restaurant(self) -> dict[UUID, list[MentionRecord]]:
        grouped: dict[UUID, list[MentionRecord]] = defaultdict(list)
        for mention in self._counted():
            grouped[mention.restaurant_id].append(mention)
        return grouped

    def _exclude(self, mention: MentionRecord, reason: str) -> None:
        self._update(mention, exclusion_reason=reason)

    def _update(self, mention: MentionRecord, **changes: Any) -> None:
        self.mentions[mention.id] = replace(self.mentions[mention.id], **changes)


def _reset(mention: MentionRecord) -> MentionRecord:
    """Drop what an earlier cleaning added, keeping what S5 noted."""
    flags = {
        key: value
        for key, value in mention.flags.items()
        if key not in ("promo", "promo_signals", "ai_confirmed")
    }
    return replace(
        mention,
        flags=flags,
        clean_text=None,
        language=None,
        script=None,
        exclusion_reason=None,
    )


def _placed_elsewhere(mention: MentionRecord) -> bool:
    """Return whether the sentence places the restaurant in another city.

    A post with a tagged location is judged by that location instead, in
    its own step.
    """
    return "location" not in mention.flags and rules.names_other_city(
        mention.relevant_sentence
    )


def _text_hash(mention: MentionRecord) -> str:
    text = (mention.clean_text or "").casefold()
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _uncertain(
    mention: MentionRecord, names: dict[UUID, RestaurantNames], restaurant_id: UUID
) -> UncertainMatch:
    return UncertainMatch(
        mention_id=mention.id,
        restaurant_name=names[restaurant_id].name,
        text=mention.relevant_sentence,
        parent_context=mention.parent_context,
        upvotes=mention.upvotes,
    )
