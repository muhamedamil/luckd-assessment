"""Throttling and 429 backoff, observed through a fake clock."""

from collections.abc import Callable

import pytest

from backend.core.rate_limiter import (
    RateLimitedError,
    RateLimitExhaustedError,
    ServerBusyError,
    TokenBucket,
    call_with_backoff,
)
from tests.fakes import FakeClock


def test_requests_within_the_rate_go_through_without_waiting() -> None:
    clock = FakeClock()
    bucket = TokenBucket(requests_per_minute=8, clock=clock)

    waits = [bucket.acquire() for _ in range(8)]

    assert waits == [0.0] * 8
    assert clock.sleeps == []


def test_requests_over_the_rate_are_spaced_to_the_configured_rate() -> None:
    clock = FakeClock()
    start = clock.now()
    bucket = TokenBucket(requests_per_minute=8, clock=clock)

    for _ in range(8 + 4):
        bucket.acquire()

    # The 4 extra requests each wait one refill interval of 60/8 seconds.
    assert (clock.now() - start).total_seconds() == pytest.approx(4 * 7.5)


def test_the_bucket_refills_after_idle_time() -> None:
    clock = FakeClock()
    bucket = TokenBucket(requests_per_minute=60, clock=clock)
    for _ in range(60):
        bucket.acquire()

    clock.advance(minutes=1)

    assert [bucket.acquire() for _ in range(60)] == [0.0] * 60


def _fails_with_429(times: int) -> Callable[[], str]:
    """Return a call that answers 429 `times` times, then succeeds."""
    attempts = 0

    def perform() -> str:
        nonlocal attempts
        attempts += 1
        if attempts <= times:
            raise RateLimitedError()
        return "ok"

    return perform


def test_429_backs_off_30_then_60_seconds_before_succeeding() -> None:
    clock = FakeClock()
    perform = _fails_with_429(times=2)

    result = call_with_backoff("gemini", perform, (30, 60, 120), clock)

    assert result == "ok"
    assert clock.sleeps == [30, 60]


def test_persistent_429_waits_30_60_120_then_gives_up() -> None:
    clock = FakeClock()
    perform = _fails_with_429(times=10)

    with pytest.raises(RateLimitExhaustedError) as raised:
        call_with_backoff("gemini", perform, (30, 60, 120), clock)

    assert clock.sleeps == [30, 60, 120]
    assert raised.value.attempts == 4


def _busy_then_ok(times: int) -> Callable[[], str]:
    """Return a call that is unavailable `times` times, then succeeds."""
    attempts = 0

    def perform() -> str:
        nonlocal attempts
        attempts += 1
        if attempts <= times:
            raise ServerBusyError("503")
        return "ok"

    return perform


def test_an_unavailable_service_is_retried_after_its_own_waits() -> None:
    clock = FakeClock()

    result = call_with_backoff(
        "gemini", _busy_then_ok(times=2), (30, 60, 120), clock, (10, 30, 60)
    )

    assert result == "ok"
    assert clock.sleeps == [10, 30]


def test_a_service_still_unavailable_after_every_wait_raises() -> None:
    clock = FakeClock()

    with pytest.raises(ServerBusyError):
        call_with_backoff(
            "gemini", _busy_then_ok(times=10), (30, 60, 120), clock, (10, 30, 60)
        )

    assert clock.sleeps == [10, 30, 60]
