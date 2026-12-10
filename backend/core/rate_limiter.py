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
) -> T:
    """Run `perform`, waiting through `backoff_seconds` on each 429.

    Raises:
        RateLimitExhaustedError: if the last attempt is still rate limited.
    """
    attempts = 0
    for delay in [*backoff_seconds, None]:
        attempts += 1
        try:
            return perform()
        except RateLimitedError:
            if delay is None:
                break
            logger.warning(
                "service=%s rate limited; backing off %.0fs (attempt %d)",
                service,
                delay,
                attempts,
            )
            clock.sleep(delay)
    raise RateLimitExhaustedError(service, attempts)
