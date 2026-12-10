"""Test doubles shared across the API-level tests."""

from datetime import UTC, datetime, timedelta


class FakeClock:
    """A clock that only moves when a test tells it to."""

    def __init__(self, start: datetime | None = None) -> None:
        self._now = start or datetime(2026, 12, 10, 6, 0, tzinfo=UTC)

    def now(self) -> datetime:
        """Return the frozen current time."""
        return self._now

    def advance(self, **delta: float) -> None:
        """Move time forward, e.g. `advance(minutes=5)`."""
        self._now += timedelta(**delta)
