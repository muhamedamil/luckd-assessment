"""The single path every external call takes: cache, budget, limiter, backoff."""

import logging
import threading
from collections.abc import Callable, Mapping
from datetime import timedelta
from typing import Any
from uuid import UUID

from psycopg_pool import ConnectionPool

from backend.core.budget import BudgetLedger
from backend.core.cache import ResponseCache, cache_key
from backend.core.clock import Clock
from backend.core.rate_limiter import TokenBucket, call_with_backoff
from backend.settings import ServiceLimits, Settings

logger = logging.getLogger(__name__)


class GuardedService:
    """Wraps calls to one external service in its limits.

    A cached response is returned with no call and no charge. Otherwise
    every attempt is charged to the budget (raising `BudgetExceededError`
    at a cap before any waiting), throttled by the token bucket, run under
    the shared concurrency cap, and retried through the 429 backoff. Only
    successful responses are cached.
    """

    def __init__(
        self,
        limits: ServiceLimits,
        ledger: BudgetLedger,
        cache: ResponseCache,
        clock: Clock,
        concurrency: threading.BoundedSemaphore,
    ) -> None:
        self._limits = limits
        self._ledger = ledger
        self._cache = cache
        self._clock = clock
        self._concurrency = concurrency
        self._bucket = (
            TokenBucket(limits.requests_per_minute, clock)
            if limits.requests_per_minute
            else None
        )

    @property
    def limits(self) -> ServiceLimits:
        """The caps this service is held to."""
        return self._limits

    def call(
        self,
        search_id: UUID | None,
        signature: Mapping[str, Any],
        perform: Callable[[], Any],
        cost: float = 1.0,
        max_age: timedelta | None = None,
    ) -> Any:
        """Return the response for `signature`, calling `perform` only on a miss.

        With `max_age`, a cached response older than that is a miss, and
        the fresh response replaces it; without, a cached response is
        reused forever.

        `perform` must return JSON-serializable data and raise
        `RateLimitedError` on a 429; a `ServerBusyError` is retried after
        the service's server-error waits. Any other error propagates
        uncached.
        """
        key = cache_key(self._limits.name, signature)
        stored_since = None if max_age is None else self._clock.now() - max_age
        cached = self._cache.get(key, stored_since)
        if cached is not None:
            logger.debug("service=%s search=%s cache hit", self._limits.name, search_id)
            return cached

        def attempt() -> Any:
            self._ledger.charge(self._limits, search_id, cost)
            if self._bucket is not None:
                self._bucket.acquire()
            with self._concurrency:
                return perform()

        response = call_with_backoff(
            self._limits.name,
            attempt,
            self._limits.backoff_seconds_on_429,
            self._clock,
            self._limits.backoff_seconds_on_server_error,
        )
        self._cache.put(key, self._limits.name, response, self._clock.now())
        logger.info("service=%s search=%s call made", self._limits.name, search_id)
        return response


def build_guarded_services(
    settings: Settings, pool: ConnectionPool, clock: Clock
) -> dict[str, GuardedService]:
    """Create one guarded service per configured external service."""
    ledger = BudgetLedger(pool, clock)
    cache = ResponseCache(pool)
    concurrency = threading.BoundedSemaphore(settings.max_concurrent_requests)
    return {
        name: GuardedService(limits, ledger, cache, clock, concurrency)
        for name, limits in settings.services.items()
    }
