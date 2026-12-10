# 05: S2 broad pass with the real Reddit client

**What to build:** The question and its two variations are searched across the configured subreddits, and the top 60 threads with their top-level comments are collected. The progress card shows threads found live, and the search records which query found which thread. This introduces the Reddit client used by deep collection. See [SPEC.md](../SPEC.md) "Stages" (S2) and "External limits".

**Blocked by:** 04

**Status:** done

- [x] Reddit client via PRAW with OAuth credentials from the environment; 60 requests per minute; honors rate-limit headers; 5 retries with exponential backoff and jitter on 5xx; responses cached
- [x] Subreddit list lives in settings and is verified against the live API (nonexistent subreddits removed and noted)
- [x] One multi-subreddit search per query, relevance over all time; threads merged and deduplicated by id; top 60 kept and fetched with top-level comments (limited "load more" expansion)
- [x] Query-to-thread mapping stored per search
- [x] Progress card shows threads and comments collected
- [x] Repeating the stage makes zero new Reddit calls
- [x] Recorded Reddit fixtures captured for the Seam 1 fakes

## Comments

- Built; two items wait on Reddit credentials (`REDDIT_CLIENT_ID` and `REDDIT_CLIENT_SECRET` are empty in `.env`), hence `ready-for-human`:
  1. Run `uv run python -m backend.reddit.verify_subreddits`, remove any subreddit it reports as missing from `backend/config/settings.yaml`, and note the result here. The current list (`bangalore`, `bengaluru`, `BangaloreFood`, `bangalorefoodies`) has not been checked live.
  2. Run `uv run python -m tests.record_reddit_fixtures "best food spots in Indiranagar" "best restaurants in Indiranagar Bangalore" "where to eat in Indiranagar"` to replace the hand-written fixtures in `tests/fixtures/reddit/` with real ones (authors pseudonymized, text cut to 500 characters). `tests/test_broad_pass.py` asserts exact counts from the hand-written set, so update those numbers after recording.
- `backend/reddit/client.py` uses PRAW for app-only OAuth and Reddit's rate-limit headers, but calls `Reddit.request`, which returns raw JSON. `backend/reddit/listings.py` validates that JSON with pydantic before anything is cached, so the fake replays raw bodies through the real parser, as the Gemini fake does.
- `backend/reddit/reader.py` (`RedditReader`) is the path S5 should reuse. Each request goes through the `reddit` guarded service (cache, budget, 60/min bucket, 429 backoff). A 5xx or network error is retried 5 times with exponential backoff (base 2s) plus jitter, each retry a new counted request. prawcore also retries a 5xx twice on its own inside each attempt, so the worst case is 18 HTTP tries per request.
- Thread choice: merged by id, ranked by the number of queries that found it, then best position in any query, then upvotes, then id; top 60 kept. Each thread is fetched with `depth=1`, sorted by top, up to 100 comments, plus one "load more" request of up to 100 ids. Replies to comments are dropped.
- `search_threads` (migration 005) has one row per (kept thread, query that found it) with the thread's rank in that query. Thread content is not stored: S3 should read it back through `RedditReader.fetch_thread`, which hits the cache. The search API returns `threads_per_query`, which the progress card shows next to each query.
- Comment authors are raw handles in the API cache; hash them with `AUTHOR_HASH_SALT` before they reach `mentions` (ticket 07).
- Subreddits checked live on 2026-12-10: r/bangalore (public, 1.12M members), r/bengaluru (public, 117K), r/bangalorefoodies (public, 20.7K) and r/BangaloreFood (restricted, 8 members). "Restricted" only limits who can post, so the check now accepts it, but r/BangaloreFood was removed from the list because it has no discussion. None were missing.
- Recorded fixtures: 3 searches and 6 threads for the Indiranagar question and its variations, authors pseudonymized, text cut to 500 characters. None of them had a "load more" link, so the hand-written fixtures stay for parser edge cases and for a Seam 1 test of "load more" (through `search_default`).
- Live S2 check (real Reddit, fake Gemini, local test database): "best food spots in Indiranagar" kept 60 threads with 914 top-level comments in 48 s and 64 Reddit requests (3 searches, 60 threads, 1 "load more"). Running it again made 0 new Reddit requests. The full search in the UI still waits on Gemini, which failed stage 1 of the user's last search with an HTTP error.
