"""Reddit's official API through PRAW, answering with raw JSON."""

import logging
from typing import Any, Protocol

import praw
import prawcore
from praw.exceptions import RedditAPIException

from backend.core.errors import UserFacingError
from backend.core.rate_limiter import RateLimitedError
from backend.settings import RedditSettings

logger = logging.getLogger(__name__)

REDDIT_UNAVAILABLE_NOTE = (
    "Reddit is not answering right now. Nothing that was already collected "
    "was lost; use Retry to try again."
)
REDDIT_REJECTED_NOTE = (
    "Reddit refused a request from this search. Nothing that was already "
    "collected was lost; use Retry to try again."
)
REDDIT_RESPONSE_NOTE = (
    "Reddit sent an answer the app could not read. Nothing that was already "
    "collected was lost; use Retry to try again."
)
MISSING_CREDENTIALS_NOTE = (
    "REDDIT_CLIENT_ID and REDDIT_CLIENT_SECRET are not set, so the app cannot "
    "search Reddit. Add them to .env, restart the backend and use Retry."
)
CREDENTIALS_REFUSED_NOTE = (
    "Reddit refused the app's credentials. Check REDDIT_CLIENT_ID and "
    "REDDIT_CLIENT_SECRET in .env, restart the backend and use Retry."
)


class RedditServerError(Exception):
    """Reddit answered 5xx or could not be reached; worth retrying."""


class RedditUnavailableError(UserFacingError):
    """Reddit cannot be used: no credentials, refused, or still down."""


class RedditRequestRejectedError(UserFacingError):
    """Reddit refused one request (for example 403 or 404).

    `status` is the HTTP status, or None when Reddit answered with an
    API error instead.
    """

    def __init__(self, status: int | None, detail: str) -> None:
        super().__init__(REDDIT_REJECTED_NOTE, detail)
        self.status = status


class RedditResponseError(UserFacingError):
    """Reddit answered, but not in the shape the app expects."""

    def __init__(self, reason: str) -> None:
        super().__init__(REDDIT_RESPONSE_NOTE, reason)
        self.reason = reason


class RedditClient(Protocol):
    """Anything that answers a Reddit API GET with its parsed JSON body."""

    def get(self, path: str, params: dict[str, str | int]) -> Any:
        """Return the JSON body of `GET /<path>?<params>`.

        Raises:
            RateLimitedError: on a 429, so the caller can back off.
            RedditServerError: on a 5xx or network failure.
            RedditRequestRejectedError: on any other refused request.
            RedditUnavailableError: if credentials are missing or refused.
            RedditResponseError: if the body is not JSON.
        """
        ...


class PrawRedditClient:
    """Read-only, app-only OAuth access through PRAW.

    PRAW's transport honors Reddit's rate-limit headers by waiting, and it
    retries a 5xx twice on its own before raising; the caller's backoff
    sits on top of that. PRAW is created on first use, so the app starts
    without credentials.
    """

    def __init__(self, settings: RedditSettings, timeout_seconds: float = 30) -> None:
        self._settings = settings
        self._timeout_seconds = timeout_seconds
        self._reddit: praw.Reddit | None = None

    def get(self, path: str, params: dict[str, str | int]) -> Any:
        """Send one GET request and return its JSON body."""
        reddit = self._connect()
        try:
            return reddit.request(method="GET", path=path, params=params)
        except prawcore.TooManyRequests as error:
            raise RateLimitedError("reddit answered 429") from error
        except (prawcore.ServerError, prawcore.RequestException) as error:
            raise RedditServerError(_describe(error)) from error
        except (prawcore.OAuthException, prawcore.InvalidToken) as error:
            raise RedditUnavailableError(
                CREDENTIALS_REFUSED_NOTE, _describe(error)
            ) from error
        except prawcore.BadJSON as error:
            raise RedditResponseError("Reddit's HTTP body is not JSON") from error
        except prawcore.ResponseException as error:
            status = error.response.status_code
            if status == 401:
                raise RedditUnavailableError(
                    CREDENTIALS_REFUSED_NOTE, _describe(error)
                ) from error
            raise RedditRequestRejectedError(status, _describe(error)) from error
        except RedditAPIException as error:
            raise RedditRequestRejectedError(
                None, f"Reddit API error: {error.items[0].error_type}"
            ) from error

    def _connect(self) -> praw.Reddit:
        if self._reddit is not None:
            return self._reddit
        if not (self._settings.client_id and self._settings.client_secret):
            raise RedditUnavailableError(
                MISSING_CREDENTIALS_NOTE, "Reddit credentials are not set"
            )
        self._reddit = praw.Reddit(
            client_id=self._settings.client_id,
            client_secret=self._settings.client_secret,
            user_agent=self._settings.user_agent,
            check_for_updates=False,
            # Runs on the worker thread, never inside an event loop.
            check_for_async=False,
            timeout=self._timeout_seconds,
        )
        self._reddit.read_only = True
        return self._reddit


def _describe(error: prawcore.PrawcoreException) -> str:
    """Name the failure without the URL, which carries the user's query."""
    response = getattr(error, "response", None)
    if response is not None:
        return f"Reddit answered HTTP {response.status_code}"
    return f"Reddit request failed: {type(error).__name__}"
