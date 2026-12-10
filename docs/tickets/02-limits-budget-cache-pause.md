# 02: Guarded external calls: limiter, budget, cache, and pause instead of crash

**What to build:** Every external call goes through a per-service token-bucket limiter, a persistent budget counter and a cache. When a cap is reached the search is marked paused with a plain-language note, its partial results stay visible, and it resumes automatically once the reset time passes, including after a backend restart. The sidebar footer shows today's usage against each cap. See [SPEC.md](../SPEC.md) "External limits" and "Search and run lifecycle" (pause).

**Blocked by:** 01

**Status:** ready-for-agent

- [ ] Token-bucket limiter per service honoring configured rates; 429 backoff sequence 30s, 60s, 120s
- [ ] Usage counters persist in the database per service and day; Gemini day resets at midnight Pacific, others at UTC
- [ ] Cache keyed by service, model, prompt version and input (AI) or request signature (Reddit, Apify); failed calls never cached; an identical request makes zero new calls
- [ ] Exceeding a cap raises a budget error; the worker sets `paused` with a plain note and resume time; no stack trace reaches the API
- [ ] Worker checks paused searches every minute and at startup and resumes those past their resume time; the queue waits behind a paused search
- [ ] Status endpoint returns today's usage against caps, model and prompt versions; sidebar footer shows it
- [ ] All caps live in the settings file
- [ ] Unit tests with a fake clock: throttling, backoff sequence, daily reset at midnight Pacific, spend cap
- [ ] Seam 1 test: a stub stage using a fake service hits the cap, the search pauses with partial results, and completes after the fake clock passes the reset
