"""Test doubles shared across the tests."""

from datetime import UTC, datetime, timedelta


class FakeClock:
    """A clock that only moves when a test (or a wait) tells it to.

    `sleep` advances time instantly and records the wait, so throttling
    and backoff can be observed without real waiting.
    """

    def __init__(self, start: datetime | None = None) -> None:
        self._now = start or datetime(2026, 12, 10, 6, 0, tzinfo=UTC)
        self.sleeps: list[float] = []

    def now(self) -> datetime:
        """Return the frozen current time."""
        return self._now

    def sleep(self, seconds: float) -> None:
        """Advance time by `seconds` and record the wait."""
        self.sleeps.append(seconds)
        self._now += timedelta(seconds=seconds)

    def advance(self, **delta: float) -> None:
        """Move time forward, e.g. `advance(minutes=5)`."""
        self._now += timedelta(**delta)


class FakeAiService:
    """Stands in for the Gemini API: answers every request and counts calls."""

    def __init__(self) -> None:
        self.calls = 0

    def score(self, item: str) -> dict[str, object]:
        """Return a canned score for `item`, counting the call."""
        self.calls += 1
        return {"item": item, "score": 0.5}
