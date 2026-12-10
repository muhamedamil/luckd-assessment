# 03: Queue controls: position, Cancel, Retry, restart resume, identical searches

**What to build:** Users see how many searches are ahead of theirs, can cancel a queued or running search (keeping partial results), and get a plain failure message with a Retry button that continues from the last completed stage. A worker restart mid-run resumes where it left off. Submitting the same question as a completed search from the last 7 days opens that search with a "Results from N days ago" note and a "Run again" action. See [SPEC.md](../SPEC.md) "Search and run lifecycle".

**Blocked by:** 01

**Status:** done

- [x] Get-search returns queue position for queued searches; progress card shows "N searches ahead of yours"
- [x] Input is disabled for a search that is queued or running
- [x] Cancel endpoint and button; worker checks cancellation between stages (and later between AI batches); cancelled searches stay in the sidebar marked cancelled with partial results kept
- [x] Unexpected errors set `failed` with a plain note; technical detail only in the backend log
- [x] Retry endpoint and button requeue the search and continue from its last completed stage
- [x] Normalized question (lowercase, trimmed, whitespace collapsed) matching a completed search within 7 days returns the existing search and a reused flag
- [x] "Run again" creates a new search for the same question
- [x] Seam 1 tests: FIFO order with queue position; cancel keeps partial results; failure then Retry completes without repeating cached calls; restart mid-run resumes from the last completed stage; identical question reuses; Run again creates a new search

## Comments

- Done. New endpoints: `POST /api/searches/{id}/cancel`, `/retry` and `/run-again`; `POST /api/searches` returns 200 with `reused: true` for a match and 201 otherwise. Get-search carries `queue_position` (searches ahead; null unless queued).
- Migration 003 adds `queue_seq`, a database sequence. FIFO follows it instead of `created_at`: searches created in the same instant keep their submission order (a timestamp tie fell back to the random uuid and made tests flaky), and Retry draws a new number so a retried search joins the back of the queue.
- `worker.stub_stage_seconds` in `settings.yaml` (default 5) makes each placeholder stage wait, so queue position and Cancel can be watched by hand. Tests set it to 0. Remove it once tickets 04-10 replace the placeholders.
- Cancel is allowed for `paused` too, not only queued or running: otherwise a search paused until midnight Pacific would hold the queue with no way out.
- Every worker status change (`completed`, `failed`, `paused`) applies only to a `running` search, so a stage that finishes after a cancel cannot overwrite it. Progress counts it records are kept as partial results.
- Stages can call `StageContext.stop_if_cancelled()` between AI batches (tickets 07, 09, 10 should); the worker treats the raised `SearchCancelledError` as a quiet stop.
- "Input is disabled for a search that is queued or running": the app has no per-search input (follow-ups are out of scope), so this is read as the new-search box refusing a question identical to one still queued, running or paused, with an "Open it" link instead.
- Reuse only matches `completed` searches (any outcome, including `out_of_scope`) that finished within 7 days. The "Results from N days ago" note shows when the search was opened through reuse, together with "Run again".
