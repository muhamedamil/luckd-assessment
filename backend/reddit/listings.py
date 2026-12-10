"""Turn raw Reddit JSON into the plain dicts the pipeline caches and reads.

Only the fields later stages need are kept. Parsing runs before a
response is cached, so a body of the wrong shape is never reused.
"""

from typing import Any, TypedDict, TypeVar

from pydantic import BaseModel, ConfigDict, ValidationError

from backend.reddit.client import RedditResponseError

DELETED_AUTHOR = "[deleted]"

ModelT = TypeVar("ModelT", bound=BaseModel)


class ThreadSummary(TypedDict):
    """One thread as a search result lists it."""

    id: str
    subreddit: str
    title: str
    score: int
    num_comments: int
    created_utc: float
    permalink: str


class Comment(TypedDict):
    """One top-level comment. `author` is the raw handle; hash before storing."""

    id: str
    author: str
    body: str
    score: int
    created_utc: float
    permalink: str


class Thread(TypedDict):
    """A thread with its top-level comments.

    `more_comment_ids` are top-level comments Reddit left behind a
    "load more" link.
    """

    id: str
    subreddit: str
    title: str
    body: str
    author: str
    score: int
    num_comments: int
    created_utc: float
    permalink: str
    comments: list[Comment]
    more_comment_ids: list[str]


class _Item(BaseModel):
    model_config = ConfigDict(extra="ignore")


class _PostData(_Item):
    id: str
    subreddit: str
    title: str
    selftext: str = ""
    author: str | None = None
    score: int = 0
    num_comments: int = 0
    created_utc: float
    permalink: str


class _CommentData(_Item):
    id: str
    parent_id: str
    author: str | None = None
    body: str = ""
    score: int = 0
    created_utc: float
    permalink: str = ""


class _MoreData(_Item):
    parent_id: str
    children: list[str] = []


class _Thing(_Item):
    kind: str
    data: dict[str, Any]


class _ListingData(_Item):
    children: list[_Thing]


class _Listing(_Item):
    kind: str
    data: _ListingData


def parse_search_results(body: Any) -> list[ThreadSummary]:
    """Return the threads of a search listing, in Reddit's order."""
    listing = _validate(_Listing, body, "search listing")
    return [
        _summary(_validate(_PostData, thing.data, "search result"))
        for thing in listing.data.children
        if thing.kind == "t3"
    ]


def parse_thread(body: Any) -> Thread:
    """Return a thread and its top-level comments from a `comments/<id>` body."""
    if not isinstance(body, list) or len(body) != 2:
        raise RedditResponseError("thread body is not a [post, comments] pair")
    post_listing = _validate(_Listing, body[0], "thread post listing")
    posts = [thing for thing in post_listing.data.children if thing.kind == "t3"]
    if not posts:
        raise RedditResponseError("thread body has no post")
    post = _validate(_PostData, posts[0].data, "thread post")
    link_id = f"t3_{post.id}"
    comment_things = _validate(_Listing, body[1], "comment listing").data.children
    comments, more_ids = _top_level(comment_things, link_id)
    return {
        **_summary(post),
        "body": post.selftext,
        "author": post.author or DELETED_AUTHOR,
        "comments": comments,
        "more_comment_ids": more_ids,
    }


def parse_more_comments(body: Any, thread_id: str) -> list[Comment]:
    """Return the top-level comments of an `api/morechildren` body.

    Replies to other comments can come back too; they are dropped.
    """
    try:
        things = body["json"]["data"]["things"]
    except (KeyError, TypeError) as error:
        raise RedditResponseError("morechildren body has no things") from error
    parsed = [_validate(_Thing, thing, "morechildren item") for thing in things]
    comments, _ = _top_level(parsed, f"t3_{thread_id}")
    return comments


def _top_level(things: list[_Thing], link_id: str) -> tuple[list[Comment], list[str]]:
    """Split items into top-level comments and top-level "load more" ids."""
    comments: list[Comment] = []
    more_ids: list[str] = []
    for thing in things:
        if thing.kind == "t1":
            data = _validate(_CommentData, thing.data, "comment")
            if data.parent_id == link_id:
                comments.append(_comment(data))
        elif thing.kind == "more":
            more = _validate(_MoreData, thing.data, "load more")
            if more.parent_id == link_id:
                more_ids.extend(more.children)
    return comments, more_ids


def _summary(post: _PostData) -> ThreadSummary:
    return {
        "id": post.id,
        "subreddit": post.subreddit,
        "title": post.title,
        "score": post.score,
        "num_comments": post.num_comments,
        "created_utc": post.created_utc,
        "permalink": post.permalink,
    }


def _comment(data: _CommentData) -> Comment:
    return {
        "id": data.id,
        "author": data.author or DELETED_AUTHOR,
        "body": data.body,
        "score": data.score,
        "created_utc": data.created_utc,
        "permalink": data.permalink,
    }


def _validate(model: type[ModelT], value: Any, what: str) -> ModelT:
    """Validate `value`, naming the bad fields but never the content."""
    try:
        return model.model_validate(value)
    except ValidationError as error:
        fields = ", ".join(
            ".".join(str(part) for part in issue["loc"]) or what
            for issue in error.errors(include_input=False, include_url=False)
        )
        raise RedditResponseError(f"{what} rejected: {fields}") from error
