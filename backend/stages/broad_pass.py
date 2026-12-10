"""Stage S2: sweep Reddit for the threads where people discuss the question."""

import logging
from dataclasses import dataclass

from backend.pipeline import StageContext, StageFunction, StageResult
from backend.reddit.client import RedditClient
from backend.reddit.listings import ThreadSummary
from backend.reddit.reader import RedditReader
from backend.search_threads import SearchThreadRepository, ThreadFound
from backend.settings import RedditSettings

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RankedThread:
    """A thread kept by the broad pass and every query that found it."""

    thread_id: str
    found_by: tuple[ThreadFound, ...]


def broad_pass_queries(question: str, variations: list[str]) -> list[str]:
    """Return the question then its variations, each once (case ignored)."""
    queries: list[str] = []
    seen: set[str] = set()
    for query in [question, *variations]:
        key = query.strip().casefold()
        if key and key not in seen:
            seen.add(key)
            queries.append(query.strip())
    return queries


def select_threads(
    results: dict[str, list[ThreadSummary]], keep: int
) -> list[RankedThread]:
    """Merge every query's results by thread id and keep the best `keep`.

    A thread found by more queries ranks higher; then a better position in
    any one query's results; then more upvotes; then id, so the choice is
    stable.
    """
    found: dict[str, list[ThreadFound]] = {}
    scores: dict[str, int] = {}
    for query, threads in results.items():
        for rank, thread in enumerate(threads, start=1):
            hits = found.setdefault(thread["id"], [])
            if all(hit.query != query for hit in hits):
                hits.append(ThreadFound(thread["id"], query, rank))
            scores[thread["id"]] = thread["score"]

    def priority(thread_id: str) -> tuple[int, int, int, str]:
        hits = found[thread_id]
        best_rank = min(hit.query_rank for hit in hits)
        return (-len(hits), best_rank, -scores[thread_id], thread_id)

    return [
        RankedThread(thread_id, tuple(found[thread_id]))
        for thread_id in sorted(found, key=priority)[:keep]
    ]


def broad_pass_stage(
    client: RedditClient,
    settings: RedditSettings,
    search_threads: SearchThreadRepository,
) -> StageFunction:
    """Build stage S2 around `client`."""

    def broad_pass(context: StageContext) -> StageResult:
        search = context.search
        reader = RedditReader(
            context.services["reddit"], client, settings, context.clock
        )
        variations = (search.variations or {}).get("queries", [])
        results: dict[str, list[ThreadSummary]] = {}
        for query in broad_pass_queries(search.query, variations):
            context.stop_if_cancelled()
            results[query] = reader.search(search.id, query)
        kept = select_threads(results, settings.broad_pass_threads)
        search_threads.record(
            search.id, [hit for thread in kept for hit in thread.found_by]
        )
        logger.info(
            "search=%s stage=broad_pass queries=%d threads_matched=%d kept=%d",
            search.id,
            len(results),
            len({t["id"] for threads in results.values() for t in threads}),
            len(kept),
        )

        comments_found = 0
        for fetched, thread in enumerate(kept, start=1):
            context.stop_if_cancelled()
            comments_found += len(
                reader.fetch_thread(search.id, thread.thread_id)["comments"]
            )
            context.record_progress(
                {"threads_found": fetched, "comments_found": comments_found}
            )
        logger.info(
            "search=%s stage=broad_pass threads=%d comments=%d",
            search.id,
            len(kept),
            comments_found,
        )
        return StageResult(
            counts={"threads_found": len(kept), "comments_found": comments_found}
        )

    return broad_pass
