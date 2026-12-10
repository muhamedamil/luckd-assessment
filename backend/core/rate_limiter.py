"""Per-service request throttling and the 429 backoff sequence."""

import logging
import threading
from collections.abc import Callable, Sequence
from typing import TypeVar

from backend.core.clock import Clock

logger = logging.getLogger(__name__)

T = TypeVar("T")


class RateLimitedError(Exception):
    """Raised by a client when the service answers 429 Too Many Requests."""


class ServerBusyError(Exception):
    """Raised by a client when the service is briefly unavailable.

    For example HTTP 503 "model overloaded" or a dropped connection: worth
    retrying after a wait. Clients raise a subclass that also says what to
    tell the user, which propagates once every retry has failed.
    """


class RateLimitExhaustedError(Exception):
    """Raised when a service still answers 429 after the whole backoff."""

    def __init__(self, service: str, attempts: int) -> None:
        super().__init__(f"{service} still rate limited after {attempts} attempts")
        self.service = service
        self.attempts = attempts


class TokenBucket:
    """Allows `requests_per_minute` requests, refilled continuously.

    The bucket starts full, so a burst of up to one minute's allowance
    goes through at once; after that each request waits for its token.
    Thread-safe: concurrent requests within a run share one bucket.
    """

    def __init__(self, requests_per_minute: float, clock: Clock) -> None:
        if requests_per_minute <= 0:
            raise ValueError("requests_per_minute must be positive")
        self._capacity = requests_per_minute
        self._tokens_per_second = requests_per_minute / 60.0
        self._clock = clock
        self._tokens = requests_per_minute
        self._last_refill = clock.now()
        self._lock = threading.Lock()

    def acquire(self) -> float:
        """Take one token, waiting as long as needed; return seconds waited."""
        waited = 0.0
        while True:
            with self._lock:
                self._refill()
                if self._tokens >= 1:
                    self._tokens -= 1
                    return waited
                wait = (1 - self._tokens) / self._tokens_per_second
            # Sleep outside the lock so other threads can still refill/check.
            self._clock.sleep(wait)
            waited += wait

    def _refill(self) -> None:
        now = self._clock.now()
        elapsed = (now - self._last_refill).total_seconds()
        if elapsed > 0:
            self._tokens = min(
                self._capacity, self._tokens + elapsed * self._tokens_per_second
            )
            self._last_refill = now


def call_with_backoff(
    service: str,
    perform: Callable[[], T],
    backoff_seconds: Sequence[float],
    clock: Clock,
    busy_backoff_seconds: Sequence[float] = (),
) -> T:
    """Run `perform`, waiting through `backoff_seconds` on each 429.

    A `ServerBusyError` is retried separately, waiting through
    `busy_backoff_seconds`; the two sequences do not use each other's
    waits.

    Raises:
        RateLimitExhaustedError: if the last attempt is still rate limited.
        ServerBusyError: the last one, if the service stays unavailable.
    """
    rate_limit_waits = list(backoff_seconds)
    busy_waits = list(busy_backoff_seconds)
    attempts = 0
    while True:
        attempts += 1
        try:
            return perform()
        except RateLimitedError:
            if not rate_limit_waits:
                raise RateLimitExhaustedError(service, attempts) from None
            delay = rate_limit_waits.pop(0)
            reason = "rate limited"
        except ServerBusyError as busy:
            if not busy_waits:
                raise
            delay = busy_waits.pop(0)
            reason = f"unavailable ({busy})"
        logger.warning(
            "service=%s %s; backing off %.0fs (attempt %d)",
            service,
            reason,
            delay,
            attempts,
        )
        clock.sleep(delay)
