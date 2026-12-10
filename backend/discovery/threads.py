"""Turn broad-pass threads into items the AI reads, in batches it can take."""

from dataclasses import dataclass

from backend.reddit.listings import DELETED_AUTHOR, Thread

# Bodies Reddit shows for content that is gone; they name nothing.
_GONE_BODIES = frozenset({"[deleted]", "[removed]"})

# Tokens one item costs beyond its text: its id and the JSON around it.
_ITEM_OVERHEAD_TOKENS = 12


@dataclass(frozen=True)
class ThreadItem:
    """One post or top-level comment of a broad-pass thread.

    `item_id` is the Reddit fullname ("t3_..." for the post, "t1_..." for
    a comment). `author` is the raw handle, None when deleted: it is only
    counted in memory and never stored or logged.
    """

    item_id: str
    thread_id: str
    author: str | None
    upvotes: int
    text: str


def thread_items(thread: Thread, max_chars: int) -> list[ThreadItem]:
    """Return the thread's post (title and body) then its comments.

    Deleted or removed comments are left out; each text is cut to
    `max_chars`.
    """
    post_text = f"{thread['title']}\n\n{thread['body']}".strip()
    items = [
        ThreadItem(
            item_id=f"t3_{thread['id']}",
            thread_id=thread["id"],
            author=_author(thread["author"]),
            upvotes=thread["score"],
            text=post_text[:max_chars],
        )
    ]
    for comment in thread["comments"]:
        body = comment["body"].strip()
        if not body or body in _GONE_BODIES:
            continue
        items.append(
            ThreadItem(
                item_id=f"t1_{comment['id']}",
                thread_id=thread["id"],
                author=_author(comment["author"]),
                upvotes=comment["score"],
                text=body[:max_chars],
            )
        )
    return items


def batch_items(
    items: list[ThreadItem], max_tokens: int, chars_per_token: int
) -> list[list[ThreadItem]]:
    """Split items into batches of about `max_tokens` estimated input tokens.

    Items keep their order, so a thread stays together unless it alone is
    bigger than a batch. Every batch holds at least one item.
    """
    batches: list[list[ThreadItem]] = []
    current: list[ThreadItem] = []
    current_tokens = 0
    for item in items:
        tokens = len(item.text) // chars_per_token + _ITEM_OVERHEAD_TOKENS
        if current and current_tokens + tokens > max_tokens:
            batches.append(current)
            current, current_tokens = [], 0
        current.append(item)
        current_tokens += tokens
    if current:
        batches.append(current)
    return batches


def _author(handle: str) -> str | None:
    return None if handle == DELETED_AUTHOR else handle
