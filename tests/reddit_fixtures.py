"""Recorded Reddit API bodies and a fake client that replays them.

Fixture files are named after the request: `search_<query slug>.json`,
`thread_<id>.json` and `more_<thread id>.json`. A search with no file of
its own answers with `search_default.json`, or `search_by_name.json` when
it looks a restaurant up by quoted name (stage S5). Record real ones with
`uv run python -m tests.record_reddit_fixtures "<question>"`.
"""

import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

FIXTURES_DIR = Path(__file__).parent / "fixtures" / "reddit"


def fixture_name(path: str, params: dict[str, Any]) -> str:
    """Return the fixture file stem that answers one Reddit request."""
    if path.endswith("/search"):
        return "search_" + slug(str(params["q"]))
    if path.startswith("comments/"):
        return "thread_" + path.removeprefix("comments/")
    if path == "api/morechildren":
        return "more_" + str(params["link_id"]).removeprefix("t3_")
    raise ValueError(f"No fixture naming rule for Reddit path {path!r}")


def is_name_search(params: dict[str, Any]) -> bool:
    """Return whether a search request looks a restaurant up by quoted name."""
    return str(params.get("q", "")).startswith('"')


def slug(text: str) -> str:
    """Lowercase `text` and join its words with underscores."""
    return "_".join(re.findall(r"[a-z0-9]+", text.lower()))


class FakeRedditClient:
    """Answers Reddit requests from fixture files and counts them.

    `fail_next(stem, times, error)` makes the next `times` requests for
    one fixture raise `error` instead, to simulate an outage.
    """

    def __init__(self, fixtures_dir: Path = FIXTURES_DIR) -> None:
        self._fixtures_dir = fixtures_dir
        self._failures: dict[str, list[Exception]] = {}
        self.requests: list[tuple[str, dict[str, Any]]] = []

    @property
    def calls(self) -> int:
        """How many requests reached the fake."""
        return len(self.requests)

    def calls_by_fixture(self) -> Counter[str]:
        """Count requests per fixture stem."""
        return Counter(fixture_name(path, params) for path, params in self.requests)

    def fail_next(self, stem: str, times: int, error: Exception) -> None:
        """Raise `error` for the next `times` requests answered by `stem`."""
        self._failures[stem] = [error] * times

    def get(self, path: str, params: dict[str, Any]) -> Any:
        """Return the recorded body for this request."""
        self.requests.append((path, dict(params)))
        stem = fixture_name(path, params)
        pending = self._failures.get(stem)
        if pending:
            raise pending.pop()
        fixture = self._fixtures_dir / f"{stem}.json"
        if not fixture.exists() and stem.startswith("search_"):
            fallback = "search_by_name" if is_name_search(params) else "search_default"
            fixture = self._fixtures_dir / f"{fallback}.json"
        return json.loads(fixture.read_text(encoding="utf-8"))
