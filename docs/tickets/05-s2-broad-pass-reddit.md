# 05: S2 broad pass with the real Reddit client

**What to build:** The question and its two variations are searched across the configured subreddits, and the top 60 threads with their top-level comments are collected. The progress card shows threads found live, and the search records which query found which thread. This introduces the Reddit client used by deep collection. See [SPEC.md](../SPEC.md) "Stages" (S2) and "External limits".

**Blocked by:** 04

**Status:** ready-for-agent

- [ ] Reddit client via PRAW with OAuth credentials from the environment; 60 requests per minute; honors rate-limit headers; 5 retries with exponential backoff and jitter on 5xx; responses cached
- [ ] Subreddit list lives in settings and is verified against the live API (nonexistent subreddits removed and noted)
- [ ] One multi-subreddit search per query, relevance over all time; threads merged and deduplicated by id; top 60 kept and fetched with top-level comments (limited "load more" expansion)
- [ ] Query-to-thread mapping stored per search
- [ ] Progress card shows threads and comments collected
- [ ] Repeating the stage makes zero new Reddit calls
- [ ] Recorded Reddit fixtures captured for the Seam 1 fakes
