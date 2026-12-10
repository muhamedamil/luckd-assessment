"""A fake Apify client that replays the recorded pilot, never the network."""

import json
from pathlib import Path
from typing import Any

from backend.instagram.client import ApifyError, ScrapeRequest

FIXTURES_DIR = Path(__file__).parent / "fixtures" / "instagram"


def pilot_items() -> list[dict[str, Any]]:
    """Return the posts recorded by the pilot (owners already pseudonymous)."""
    with (FIXTURES_DIR / "pilot.json").open(encoding="utf-8") as fixture:
        return json.load(fixture)["items"]


class FakeApifyClient:
    """Answers each scrape from `items` (posts with any `inputUrl`).

    Posts are re-addressed to the requested hashtags in turn, so any
    restaurant list gets posts. While `fail` is set every scrape raises.
    `requests` records what was asked.
    """

    def __init__(
        self,
        items: list[dict[str, Any]] | None = None,
        status: str = "SUCCEEDED",
        fail: bool = False,
    ) -> None:
        self._items = items if items is not None else []
        self._status = status
        self.fail = fail
        self.requests: list[ScrapeRequest] = []

    def scrape(self, request: ScrapeRequest) -> dict[str, Any]:
        """Return the recorded posts, spread over the requested hashtags."""
        self.requests.append(request)
        if self.fail:
            raise ApifyError("Apify answered HTTP 503")
        items = [
            {
                **item,
                "inputUrl": "https://www.instagram.com/explore/tags/"
                + request.hashtags[index % len(request.hashtags)],
            }
            for index, item in enumerate(self._items)
        ]
        return {
            "status": self._status,
            "build_number": "0.0.776",
            "usage_usd": 0.01,
            "items": items,
        }
