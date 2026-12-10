"""Turn the hashtag scraper's posts into mentions, captions only.

Each post is checked against the fields the app reads; one that does not
fit is skipped. A post becomes a mention of the restaurant whose hashtag
found it, whether or not the caption names it: S6 decides that, and
keeps the ones that do not as excluded evidence. The owner's raw
username is judged by `author_flags` and hashed here, never stored.
"""

import logging
from collections import defaultdict
from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, ValidationError

from backend.cleaning.entities import RestaurantNames, match_restaurants
from backend.cleaning.rules import author_flags
from backend.collection.mentions import (
    CollectedMention,
    hash_author,
    mention_id,
    relevant_sentence,
)
from backend.settings import CollectionSettings

logger = logging.getLogger(__name__)

INSTAGRAM = "instagram"
CAPTION = "caption"
# The dataset fields the app reads; the client asks Apify for only these.
POST_FIELDS = (
    "shortCode",
    "url",
    "caption",
    "likesCount",
    "timestamp",
    "ownerUsername",
    "locationName",
    "paidPartnership",
    "inputUrl",
)


class InstagramPost(BaseModel):
    """One post as the scraper returns it, reduced to what is used."""

    model_config = ConfigDict(extra="ignore")

    shortCode: str  # noqa: N815 (the scraper's field name)
    url: str
    caption: str | None = None
    # -1 when the owner hides the like count.
    likesCount: int | None = None  # noqa: N815
    timestamp: datetime
    ownerUsername: str | None = None  # noqa: N815
    locationName: str | None = None  # noqa: N815
    paidPartnership: bool | None = None  # noqa: N815
    # The hashtag page the post was found on, ending in the hashtag.
    inputUrl: str  # noqa: N815

    @property
    def hashtag(self) -> str:
        """The hashtag that found this post, lowercased, without the "#"."""
        return self.inputUrl.rstrip("/").rsplit("/", 1)[-1].casefold()


def parse_posts(items: list[Any]) -> list[InstagramPost]:
    """Return the items that are posts the app can read; skip the rest."""
    posts: list[InstagramPost] = []
    skipped = 0
    for item in items:
        try:
            posts.append(InstagramPost.model_validate(item))
        except ValidationError:
            skipped += 1
    if skipped:
        logger.warning("service=apify skipped %d unreadable posts", skipped)
    return posts


def posts_by_hashtag(posts: list[InstagramPost]) -> dict[str, list[InstagramPost]]:
    """Group posts by the hashtag that found them, captioned ones only."""
    grouped: dict[str, list[InstagramPost]] = defaultdict(list)
    for post in posts:
        if post.caption and post.caption.strip():
            grouped[post.hashtag].append(post)
    return grouped


def caption_mention(
    post: InstagramPost,
    restaurant: RestaurantNames,
    salt: str,
    settings: CollectionSettings,
) -> CollectedMention:
    """Return the mention of `restaurant` that one post's caption makes.

    The relevant sentence is the one naming the restaurant, or the
    caption's first sentence when it does not name it.
    """
    caption = (post.caption or "").strip()[: settings.max_mention_chars]
    match = match_restaurants(caption, [restaurant]).get(restaurant.restaurant_id)
    offset = match.offset if match is not None else 0
    flags: dict[str, Any] = dict(
        author_flags(post.ownerUsername, restaurant.name, restaurant.aliases)
    )
    if post.locationName:
        flags["location"] = post.locationName
    if post.paidPartnership:
        flags["sponsored"] = True
    return CollectedMention(
        id=mention_id(INSTAGRAM, post.shortCode, restaurant.restaurant_id, offset),
        restaurant_id=restaurant.restaurant_id,
        platform=INSTAGRAM,
        source_type=CAPTION,
        source_id=post.shortCode,
        url=post.url,
        raw_text=caption,
        relevant_sentence=relevant_sentence(
            caption, offset, settings.relevant_sentence_chars
        ),
        parent_context=None,
        upvotes=max(post.likesCount or 0, 0),
        posted_at=post.timestamp,
        author_hash=hash_author(post.ownerUsername, salt),
        flags=flags,
    )


def caption_mentions(
    posts: list[InstagramPost],
    hashtags: dict[UUID, str],
    restaurants: dict[UUID, RestaurantNames],
    salt: str,
    settings: CollectionSettings,
) -> dict[UUID, list[CollectedMention]]:
    """Return each restaurant's caption mentions, by the hashtag it got."""
    grouped = posts_by_hashtag(posts)
    return {
        restaurant_id: [
            caption_mention(post, restaurants[restaurant_id], salt, settings)
            for post in grouped.get(hashtag, [])
        ]
        for restaurant_id, hashtag in hashtags.items()
    }
