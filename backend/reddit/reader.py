"""Reddit reads that pass through the limits and survive brief outages."""

import logging
import random
from collections.abc import Callable
from datetime import timedelta
from typing import Any, TypeVar
from uuid import UUID

from backend.core.clock import Clock
from backend.core.guarded_calls import GuardedService
from backend.reddit.client import (
    REDDIT_UNAVAILABLE_NOTE,
    RedditClient,
    RedditServerError,
    RedditUnavailableError,
)
from backend.reddit.listings import (
    Comment,
    Thread,
    ThreadSummary,
    parse_more_comments,
    parse_search_results,
    parse_thread,
)
from backend.settings import RedditSettings

logger = logging.getLogger(__name__)

T = TypeVar("T")


class RedditReader:
    """Searches Reddit and fetches threads for one run.

    Every request is cached, budgeted and throttled by the `reddit`
    guarded service, so asking again costs nothing. A 5xx or network
    failure is retried with exponential backoff and jitter; each retry is
    a new guarded request, so it is counted and throttled too. With
    `max_age`, a cached response older than that is fetched again.
    """

    def __init__(
        self,
        service: GuardedService,
        client: RedditClient,
        settings: RedditSettings,
        clock: Clock,
        jitter: Callable[[], float] = random.random,
        max_age: timedelta | None = None,
    ) -> None:
        self._service = service
        self._client = client
        self._settings = settings
        self._clock = clock
        self._jitter = jitter
        self._max_age = max_age

    def search(
        self, search_id: UUID, query: str, limit: int | None = None
    ) -> list[ThreadSummary]:
        """Search the configured subreddits at once, by relevance, all time.

        Asks for `limit` results, or `search_results_per_query` if unset.
        """
        subreddits = "+".join(self._settings.subreddits)
        return self._get(
            search_id,
            f"r/{subreddits}/search",
            {
                "q": query,
                "restrict_sr": "on",
                "sort": "relevance",
                "t": "all",
                "type": "link",
                "limit": limit or self._settings.search_results_per_query,
                "raw_json": 1,
            },
            parse_search_results,
        )

    def fetch_thread(self, search_id: UUID, thread_id: str) -> Thread:
        """Fetch a thread with its top-level comments, sorted by top.

        Comments behind "load more" are fetched for at most
        `more_comments_requests_per_thread` requests; the ids still left
        stay in `more_comment_ids`.
        """
        thread = self._get(
            search_id,
            f"comments/{thread_id}",
            {
                "sort": "top",
                "depth": 1,
                "limit": self._settings.comments_per_thread,
                "raw_json": 1,
            },
            parse_thread,
        )
        comments = list(thread["comments"])
        pending = list(thread["more_comment_ids"])
        batch_size = self._settings.more_comments_batch_size
        for _ in range(self._settings.more_comments_requests_per_thread):
            if not pending:
                break
            batch, pending = pending[:batch_size], pending[batch_size:]
            comments.extend(self._fetch_more(search_id, thread_id, batch))
        return {**thread, "comments": comments, "more_comment_ids": pending}

    def _fetch_more(
        self, search_id: UUID, thread_id: str, comment_ids: list[str]
    ) -> list[Comment]:
        return self._get(
            search_id,
            "api/morechildren",
            {
                "api_type": "json",
                "link_id": f"t3_{thread_id}",
                "children": ",".join(comment_ids),
                "sort": "top",
                "limit_children": "false",
                "raw_json": 1,
            },
            lambda body: parse_more_comments(body, thread_id),
        )

    def _get(
        self,
        search_id: UUID,
        path: str,
        params: dict[str, str | int],
        parse: Callable[[Any], T],
    ) -> T:
        """Return the parsed response, retrying 5xx and network failures.

        Raises:
            RedditUnavailableError: once every retry has failed.
        """
        retries = self._settings.server_error_retries
        base = self._settings.server_error_backoff_base_seconds
        signature = {"path": path, "params": params}
        for attempt in range(retries + 1):
            try:
                return self._service.call(
                    search_id,
                    signature,
                    lambda: parse(self._client.get(path, params)),
                    max_age=self._max_age,
                )
            except RedditServerError as error:
                if attempt == retries:
                    raise RedditUnavailableError(
                        REDDIT_UNAVAILABLE_NOTE,
                        f"{error} after {retries + 1} attempts",
                    ) from error
                delay = base * 2**attempt + base * self._jitter()
                logger.warning(
                    "search=%s service=reddit %s; retrying in %.1fs (attempt %d)",
                    search_id,
                    error,
                    delay,
                    attempt + 1,
                )
                self._clock.sleep(delay)
        raise AssertionError("unreachable: the loop returns or raises")
