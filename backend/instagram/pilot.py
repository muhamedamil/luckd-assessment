"""One-off pilot of the Instagram pass on two restaurants' hashtags.

Run `uv run python -m backend.instagram.pilot "Meghana Foods" "Toit"`
with APIFY_TOKEN in `.env`. The run goes through the usual Apify caps
and cache, so running it again costs nothing. It asks for every field,
then prints what came back (field names, caption lengths, tagged places,
sponsored markers) and the run's cost per post, and writes the
posts to `tests/fixtures/instagram/pilot.json` with owners replaced by
pseudonyms, captions cut to 500 characters and only the fields the app
reads. The cost Apify reports as the run finishes can still be rising:
check the final figure in the Apify console.
"""

import argparse
import hashlib
import json
import logging
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from backend.core.budget import BudgetExceededError
from backend.core.clock import SystemClock
from backend.core.db import apply_migrations, open_pool
from backend.core.guarded_calls import build_guarded_services
from backend.instagram.client import ApifyError, HttpApifyClient, ScrapeRequest
from backend.instagram.hashtags import restaurant_hashtag
from backend.instagram.posts import POST_FIELDS
from backend.settings import load_settings

FIXTURE_PATH = (
    Path(__file__).resolve().parents[2]
    / "tests"
    / "fixtures"
    / "instagram"
    / "pilot.json"
)
MAX_CAPTION_CHARS = 500


def pseudonym(handle: Any) -> Any:
    """Replace an Instagram handle with a stable, meaningless one."""
    if not isinstance(handle, str) or not handle:
        return handle
    return "owner_" + hashlib.sha256(handle.encode("utf-8")).hexdigest()[:8]


def scrubbed(item: dict[str, Any]) -> dict[str, Any]:
    """Keep a post fit to commit: the fields the app reads, owner replaced.

    Everything else (comments, tagged users, child posts, media links)
    can carry other people's handles, so it is left out.
    """
    kept = {key: item.get(key) for key in (*POST_FIELDS, "type", "productType")}
    kept["ownerUsername"] = pseudonym(kept["ownerUsername"])
    if isinstance(kept["caption"], str):
        kept["caption"] = kept["caption"][:MAX_CAPTION_CHARS]
    return kept


def describe(outcome: dict[str, Any], hashtags: list[str], estimate: float) -> str:
    """Summarize the run for a human deciding whether to go ahead."""
    items = [item for item in outcome["items"] if isinstance(item, dict)]
    fields = Counter(key for item in items for key in item)
    captions = [item.get("caption") or "" for item in items]
    places = Counter(str(item.get("locationName")) for item in items)
    sponsored_keys = sorted(
        key for key in fields if "sponsor" in key.lower() or "paid" in key.lower()
    )
    usage = outcome.get("usage_usd")
    per_post = f"${usage / len(items):.5f}" if usage and items else "unknown"
    by_tag = Counter(
        str(item.get("inputUrl", "")).rstrip("/").split("/")[-1] for item in items
    )
    lines = [
        f"hashtags: {', '.join('#' + tag for tag in hashtags)}",
        f"status: {outcome['status']}  build: {outcome['build_number']}",
        f"posts: {len(items)}  by input: {dict(by_tag)}",
        f"cost: real {usage!r} USD, charged estimate ${estimate:.4f}, "
        f"per post {per_post}",
        f"empty captions: {sum(1 for c in captions if not c.strip())}",
        f"caption length: min {min(map(len, captions), default=0)}, "
        f"max {max(map(len, captions), default=0)}",
        f"tagged places: {dict(places.most_common(10))}",
        f"sponsored-like fields: {sponsored_keys or 'none seen'}",
        f"fields (posts carrying each): {dict(sorted(fields.items()))}",
    ]
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    """Run the pilot for the restaurant names given on the command line."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("names", nargs=2, help="two restaurant names")
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.INFO, format="%(levelname)s %(name)s: %(message)s"
    )

    settings = load_settings()
    instagram = settings.instagram
    hashtags = [
        restaurant_hashtag(name, instagram.city_hashtag_suffix) for name in args.names
    ]
    estimate = instagram.run_start_usd + (
        len(hashtags) * instagram.posts_per_hashtag * instagram.price_per_result_usd
    )
    clock = SystemClock()
    pool = open_pool(settings)
    try:
        apply_migrations(pool)
        apify = build_guarded_services(settings, pool, clock)["apify"]
        client = HttpApifyClient(instagram, apify.limits.timeout_seconds or 300, clock)
        request = ScrapeRequest(
            tuple(hashtags), instagram.posts_per_hashtag, estimate, None
        )
        outcome = apify.call(
            None,
            {
                "pilot": True,
                "actor": instagram.actor_id,
                "build": instagram.actor_build,
                "hashtags": hashtags,
                "posts_per_hashtag": instagram.posts_per_hashtag,
            },
            lambda: client.scrape(request),
            cost=estimate,
        )
    except (ApifyError, BudgetExceededError) as error:
        print(f"Pilot did not run: {error}", file=sys.stderr)
        return 1
    finally:
        pool.close()

    print(describe(outcome, hashtags, estimate))
    FIXTURE_PATH.parent.mkdir(parents=True, exist_ok=True)
    fixture = {
        **outcome,
        "hashtags": hashtags,
        "items": [scrubbed(i) for i in outcome["items"] if isinstance(i, dict)],
    }
    FIXTURE_PATH.write_text(
        json.dumps(fixture, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(f"Wrote {len(fixture['items'])} scrubbed posts to {FIXTURE_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
