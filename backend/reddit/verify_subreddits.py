"""Check the configured subreddits against the live Reddit API.

Run `uv run python -m backend.reddit.verify_subreddits`. Each lookup goes
through the usual Reddit limits. Remove any subreddit reported as missing
or private from `settings.yaml`: one bad name can fail every search.
"""

import logging
import sys

from backend.core.clock import SystemClock
from backend.core.db import apply_migrations, open_pool
from backend.core.guarded_calls import GuardedService, build_guarded_services
from backend.reddit.client import (
    PrawRedditClient,
    RedditClient,
    RedditRequestRejectedError,
    RedditResponseError,
    RedditUnavailableError,
)
from backend.settings import SettingsError, load_settings

# Reddit answers a missing subreddit with 404 or a redirect to search,
# and a private or banned one with 403 or 404.
_MISSING_STATUSES = {302, 403, 404}

# Anyone can read and search these; "restricted" only limits who posts.
_READABLE_TYPES = {"public", "restricted"}


def subreddit_status(service: GuardedService, client: RedditClient, name: str) -> str:
    """Describe whether `name` exists and is public."""
    try:
        about = service.call(
            None,
            {"path": f"r/{name}/about", "params": {"raw_json": 1}},
            lambda: client.get(f"r/{name}/about", {"raw_json": 1}),
        )
    except RedditRequestRejectedError as rejected:
        if rejected.status in _MISSING_STATUSES:
            return f"missing or private (HTTP {rejected.status})"
        raise
    data = about.get("data", {}) if isinstance(about, dict) else {}
    subreddit_type = data.get("subreddit_type", "unknown")
    if about.get("kind") != "t5" or subreddit_type not in _READABLE_TYPES:
        return f"not readable ({subreddit_type})"
    return f"ok ({subreddit_type}), {data.get('subscribers', 0):,} members"


def main() -> int:
    """Print one line per configured subreddit; return 1 if any is unusable."""
    logging.basicConfig(level=logging.WARNING)
    try:
        settings = load_settings()
    except SettingsError as error:
        print(error, file=sys.stderr)
        return 2
    pool = open_pool(settings)
    try:
        apply_migrations(pool)
        service = build_guarded_services(settings, pool, SystemClock())["reddit"]
        client = PrawRedditClient(settings.reddit)
        all_ok = True
        for name in settings.reddit.subreddits:
            try:
                status = subreddit_status(service, client, name)
            except RedditUnavailableError as unavailable:
                print(unavailable.note, file=sys.stderr)
                return 2
            except (RedditRequestRejectedError, RedditResponseError) as error:
                status = f"could not check: {error.detail}"
            all_ok &= status.startswith("ok")
            print(f"r/{name}: {status}")
        return 0 if all_ok else 1
    finally:
        pool.close()


if __name__ == "__main__":
    sys.exit(main())
