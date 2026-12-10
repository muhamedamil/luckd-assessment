# 10: Explanations with clickable citations

**What to build:** Each scored restaurant gets a 3-6 sentence explanation of why it scored as it did, where every sentence cites specific mentions. In the evidence panel, clicking a citation scrolls to and highlights the cited mention. Explanations are part of the result snapshot. See [SPEC.md](../SPEC.md) "Stages" (S7, explanations).

**Blocked by:** 09

**Status:** ready-for-agent

- [x] Explanations requested for 3 restaurants per call, built only from aspect scores and the top 8 mentions per aspect (positive and negative balanced where available)
- [x] Validator rejects citations that do not exist or do not belong to that restaurant; every sentence carries at least one citation; a rejected explanation is retried once, then omitted with a note
- [x] Explanations stored with model and prompt version and included in the result snapshot
- [x] Panel shows the explanation; citations are clickable and scroll to the mention
- [x] Seam 2 unit tests: unknown citation rejected; citation belonging to another restaurant rejected; uncited sentence rejected
- [x] Seam 1 test: every citation in a finished snapshot resolves to a mention of that restaurant

## Comments

**Implementation notes (2026-12-11):**

- `backend/stages/explain.py` runs at the end of S7, after the evidence summaries, for every frozen restaurant with a headline; prompt `explain_scores.v1`. The pure parts (mention choice, payload, check) are in `backend/scoring/explanations.py`; batch numbering and the stripping of ids written into the text moved to `backend/scoring/citations.py`, shared with the summaries.
- "Top 8 mentions per aspect" covers the overall reading too, since a headline can be built from it alone. "Top" is by the mention's weight on that reading; half the places go to positive and half to negative mentions where both exist. Each chosen mention is sent once, with every reading it gives.
- The check judges an explanation whole, unlike a summary, where a bad sentence is dropped: an uncited sentence, an unknown or foreign citation, fewer than 3 sentences or a missing entry rejects it with a reason. More than 6 sentences are cut to 6. The rejected ones of a batch are asked for again in one call (`attempt: 2`), then stored as omitted with the reason; the panel says the explanation was left out and why that does not affect the scores.
- Stored in `restaurant_scores.explanation` (migration 010), not a separate `explanations` table as the spec's schema listed; the spec now says so. Each explanation carries the headline it explains (rounded to 2 places), and a row shows it only while that headline stands, so a rescored restaurant never shows a stale explanation. A restaurant whose stored explanation matches its headline, model and prompt version is skipped, so running a question again makes no explanation calls.
- Rows carry `explanation` (`sentences`, `omitted_reason`, `headline`, `model`, `prompt_version`); the run summary adds `restaurants_with_explanation` and `explanations_omitted`, and the stage counts `explanations` and `explanations_omitted`.
- A cited mention now shows a highlight while focused, for explanation and summary citations alike.
- The daily-cap test in `tests/test_scoring_api.py` now moves the clock through as many resets as the run needs: with explanations, the rest of S7 no longer fits in one day's cap of 6 calls. A normal test search makes 4 explanation calls.
- Checked on a live search (2026-12-11): explanations appear in the panel and their citations scroll to the cited mention.
