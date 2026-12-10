# 03: Queue controls: position, Cancel, Retry, restart resume, identical searches

**What to build:** Users see how many searches are ahead of theirs, can cancel a queued or running search (keeping partial results), and get a plain failure message with a Retry button that continues from the last completed stage. A worker restart mid-run resumes where it left off. Submitting the same question as a completed search from the last 7 days opens that search with a "Results from N days ago" note and a "Run again" action. See [SPEC.md](../SPEC.md) "Search and run lifecycle".

**Blocked by:** 01

**Status:** ready-for-agent

- [ ] Get-search returns queue position for queued searches; progress card shows "N searches ahead of yours"
- [ ] Input is disabled for a search that is queued or running
- [ ] Cancel endpoint and button; worker checks cancellation between stages (and later between AI batches); cancelled searches stay in the sidebar marked cancelled with partial results kept
- [ ] Unexpected errors set `failed` with a plain note; technical detail only in the backend log
- [ ] Retry endpoint and button requeue the search and continue from its last completed stage
- [ ] Normalized question (lowercase, trimmed, whitespace collapsed) matching a completed search within 7 days returns the existing search and a reused flag
- [ ] "Run again" creates a new search for the same question
- [ ] Seam 1 tests: FIFO order with queue position; cancel keeps partial results; failure then Retry completes without repeating cached calls; restart mid-run resumes from the last completed stage; identical question reuses; Run again creates a new search
