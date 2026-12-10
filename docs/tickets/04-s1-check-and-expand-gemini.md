# 04: S1 check and expand with the real Gemini client

**What to build:** A submitted question is validated, then one Gemini call decides whether it is about restaurants or food in Bengaluru and returns two query variations. Out-of-scope questions complete immediately with a polite explanation and zero Reddit calls; in-scope ones show their variations on the progress card. This introduces the Gemini client used by every later AI stage. See [SPEC.md](../SPEC.md) "Stages" (S1) and "AI usage".

**Blocked by:** 02

**Status:** done

- [x] API rejects empty questions and questions over 200 characters with a clear message, before any run
- [x] Gemini client (model id from settings, temperature 0, JSON output) goes through the limiter, budget and cache
- [x] Prompts load from versioned files; model and prompt version are stored with every AI output and are part of the cache key
- [x] S1 returns in-scope flag, reason and two variations; out of scope completes the search with outcome `out_of_scope` and a polite reply shown in the UI
- [x] Variations are recorded on the search and shown on the progress card
- [x] Unit tests with recorded fixtures: valid response, malformed JSON, missing fields are rejected with a reason
- [x] Seam 1 test: an out-of-scope question completes with zero Reddit calls

## Comments

- Done. `backend/ai/gemini.py` calls `generateContent` over REST with httpx2 (temperature 0, `responseMimeType: application/json`, key in the `x-goog-api-key` header). A 429 raises `RateLimitedError` so the shared 30/60/120s backoff applies. A missing `GEMINI_API_KEY` does not stop the app from starting; a search that needs the AI fails with a note saying what to set.
- `backend/ai/checked_calls.ask_checked` is the path every later AI stage should use: it checks the answer *before* it is cached, so a rejected answer is charged but never reused, and Retry asks again.
- Variations live in `searches.variations` (migration 004) as `{"queries", "model", "prompt_version"}`. An out-of-scope question stores an empty list there, so the decision is still traceable. The polite reply goes in `status_note`; `mark_completed` no longer always clears the note.
- Errors that subclass `backend/core/errors.UserFacingError` fail the search with their own note. Other errors still get the generic note.
- Verified against the live Gemini API with model `gemini-3.5-flash-lite`: "best pizza in Mumbai" completed as `out_of_scope` with the polite reply, and "where to get good dosa in Jayanagar" returned two variations ("best dosa in Jayanagar Bangalore", "top places for dosa Jayanagar"). Each used one Gemini call and no Reddit calls. The test fixtures are hand-written in the same response shape.

