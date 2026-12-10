# 02: Guarded external calls: limiter, budget, cache, and pause instead of crash

**What to build:** Every external call goes through a per-service token-bucket limiter, a persistent budget counter and a cache. When a cap is reached the search is marked paused with a plain-language note, its partial results stay visible, and it resumes automatically once the reset time passes, including after a backend restart. The sidebar footer shows today's usage against each cap. See [SPEC.md](../SPEC.md) "External limits" and "Search and run lifecycle" (pause).

**Blocked by:** 01

**Status:** done

- [x] Token-bucket limiter per service honoring configured rates; 429 backoff sequence 30s, 60s, 120s
- [x] Usage counters persist in the database per service and day; Gemini day resets at midnight Pacific, others at UTC
- [x] Cache keyed by service, model, prompt version and input (AI) or request signature (Reddit, Apify); failed calls never cached; an identical request makes zero new calls
- [x] Exceeding a cap raises a budget error; the worker sets `paused` with a plain note and resume time; no stack trace reaches the API
- [x] Worker checks paused searches every minute and at startup and resumes those past their resume time; the queue waits behind a paused search
- [x] Status endpoint returns today's usage against caps, model and prompt versions; sidebar footer shows it
- [x] All caps live in the settings file
- [x] Unit tests with a fake clock: throttling, backoff sequence, daily reset at midnight Pacific, spend cap
- [x] Seam 1 test: a stub stage using a fake service hits the cap, the search pauses with partial results, and completes after the fake clock passes the reset

## Comments

- Done. Every external call goes through `GuardedService.call` in `backend/core/guarded_calls.py`: cache lookup first (a hit makes no call and charges nothing), then a budget charge per attempt, the token bucket, the shared concurrency cap of 3, and the 429 backoff. Stages reach services only through `StageContext.services`; tickets 04, 05 and 11 wrap their real clients around these.
- The budget is a ledger (`budget_usage`, one row per charged call) rather than a counter per day, so today's, per-search and total usage all come from one table. AI cache signatures come from `ai_signature(model, prompt_version, input)`.
- A daily cap (Gemini) pauses until the reset. A spend cap with no reset (Apify) is meant to be caught inside the Instagram stage; if one reaches the worker the search fails with the cap's plain note rather than pausing forever.
- After the whole 30s/60s/120s backoff a still-429 service raises `RateLimitExhaustedError`, which the worker treats as an unexpected failure (failed, plain note, Retry from ticket 03). The spec does not say whether this should pause instead.
- "Partial results" for now means the completed stages and the live counts a stage saves with `record_progress` before the pause. Partial restaurant scores join the search response with `restaurant_scores` in ticket 09.
- Reddit has no daily cap in the spec, so the footer shows its count for today with no cap; Apify shows total spend against the $3.50 total cap.
- The "waiting for rate limit" message from user story 15 is not built yet; the limiter waits quietly inside the run.
