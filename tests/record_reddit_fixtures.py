"""Record real Reddit responses as fixtures for the fake Reddit client.

Run `uv run python -m tests.record_reddit_fixtures "<question>" "<variation>"...`
with Reddit credentials in `.env`. Every request goes through the usual
Reddit limits. Each search listing is cut to its first few threads, and
only those threads (and their "load more" comments) are recorded, so the
set stays small and self-consistent. Authors are replaced by stable
pseudonyms, text is cut to 500 characters, and only the fields the
parser reads are kept.
"""

import argparse
import hashlib
import json
import logging
import sys
from pathlib import Path
from typing import Any

from backend.core.clock import SystemClock
from backend.core.db import apply_migrations, open_pool
from backend.core.guarded_calls import GuardedService, build_guarded_services
from backend.reddit.client import PrawRedditClient, RedditClient
from backend.reddit.listings import parse_thread
from backend.settings import RedditSettings, load_settings
from tests.reddit_fixtures import FIXTURES_DIR, fixture_name

MAX_TEXT_LENGTH = 500
_KEPT_FIELDS = {
    "t3": {
        "id", "subreddit", "title", "selftext", "author", "score",
        "num_comments", "created_utc", "permalink",
    },
    "t1": {"id", "parent_id", "author", "body", "score", "created_utc", "permalink"},
    "more": {"id", "parent_id", "children", "count"},
}  # fmt: skip


def pseudonym(author: str | None) -> str | None:
    """Replace a Reddit handle with a stable, meaningless one."""
    if author is None or author == "[deleted]":
        return author
    return "user_" + hashlib.sha256(author.encode("utf-8")).hexdigest()[:8]


def scrub(value: Any) -> Any:
    """Keep the parser's fields of every Reddit item, anonymized and cut."""
    if isinstance(value, list):
        return [scrub(item) for item in value]
    if not isinstance(value, dict):
        return value
    kind = value.get("kind")
    if kind in _KEPT_FIELDS and isinstance(value.get("data"), dict):
        data = {k: v for k, v in value["data"].items() if k in _KEPT_FIELDS[kind]}
        if "author" in data:
            data["author"] = pseudonym(data["author"])
        for field in ("selftext", "body"):
            if isinstance(data.get(field), str):
                data[field] = data[field][:MAX_TEXT_LENGTH]
        return {"kind": kind, "data": data}
    return {key: scrub(item) for key, item in value.items()}


class FixtureRecorder:
    """Makes guarded requests and writes each scrubbed body to a fixture."""

    def __init__(
        self, service: GuardedService, client: RedditClient, out_dir: Path
    ) -> None:
        self._service = service
        self._client = client
        self._out_dir = out_dir

    def get(self, path: str, params: dict[str, Any]) -> Any:
        """Fetch, scrub and save one response; return the scrubbed body."""
        body = self._service.call(
            None,
            # Separate from the pipeline's cache entries, which hold parsed data.
            {"recording": True, "path": path, "params": params},
            lambda: self._client.get(path, params),
        )
        scrubbed = scrub(body)
        target = self._out_dir / f"{fixture_name(path, params)}.json"
        target.write_text(
            json.dumps(scrubbed, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        return scrubbed


def record(
    recorder: FixtureRecorder,
    settings: RedditSettings,
    queries: list[str],
    threads_per_query: int,
) -> None:
    """Record each query's first threads with their comments."""
    subreddits = "+".join(settings.subreddits)
    thread_ids: list[str] = []
    for query in queries:
        params = {
            "q": query,
            "restrict_sr": "on",
            "sort": "relevance",
            "t": "all",
            "type": "link",
            "limit": threads_per_query,
            "raw_json": 1,
        }
        listing = recorder.get(f"r/{subreddits}/search", params)
        for child in listing["data"]["children"]:
            if child["data"]["id"] not in thread_ids:
                thread_ids.append(child["data"]["id"])
    for thread_id in thread_ids:
        body = recorder.get(
            f"comments/{thread_id}",
            {
                "sort": "top",
                "depth": 1,
                "limit": settings.comments_per_thread,
                "raw_json": 1,
            },
        )
        more_ids = parse_thread(body)["more_comment_ids"]
        if more_ids:
            recorder.get(
                "api/morechildren",
                {
                    "api_type": "json",
                    "link_id": f"t3_{thread_id}",
                    "children": ",".join(more_ids[: settings.more_comments_batch_size]),
                    "sort": "top",
                    "limit_children": "false",
                    "raw_json": 1,
                },
            )
    print(f"Recorded {len(queries)} searches and {len(thread_ids)} threads.")


def main() -> int:
    """Record fixtures for the question and variations given on the command line."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("queries", nargs="+", help="the question, then variations")
    parser.add_argument("--threads-per-query", type=int, default=4)
    parser.add_argument("--out", type=Path, default=FIXTURES_DIR)
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING)

    settings = load_settings()
    pool = open_pool(settings)
    try:
        apply_migrations(pool)
        service = build_guarded_services(settings, pool, SystemClock())["reddit"]
        recorder = FixtureRecorder(service, PrawRedditClient(settings.reddit), args.out)
        record(recorder, settings.reddit, args.queries, args.threads_per_query)
    finally:
        pool.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
