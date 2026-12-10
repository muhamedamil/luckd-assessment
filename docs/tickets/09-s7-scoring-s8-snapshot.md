# 09: S7 scoring and S8 result snapshot

**What to build:** Every kept mention is read by Gemini for sentiment on quality, taste and value with an exact evidence span, and the evidence is combined into shrunk scores with confidence labels, a headline and a ranking. The results table shows scores and "not enough evidence" where appropriate; the evidence panel shows per-aspect scores, n_eff, distribution bars, highlighted evidence spans and "How is this calculated?" tooltips. A finished run stores its result snapshot, and a paused run shows the restaurants scored so far. See [SPEC.md](../SPEC.md) "Stages" (S7, S8) and "Scoring".

**Blocked by:** 08

**Status:** ready-for-agent

- [ ] Mention signals requested in batches of 25; returned ids validated, missing ones retried once then marked failed; evidence spans that are not substrings of the mention rejected
- [ ] Signals carry restaurant match confidence, language, per-aspect sentiment with confidence and evidence span, and flags; undiscussed aspects omitted
- [ ] Weighting, shrinkage (k = 5), n_eff, distinct authors, confidence labels (including the single-platform rule), headline blend and ranking exactly as in the spec
- [ ] Scores written per restaurant as soon as each is done; a paused search shows them as partial results
- [ ] Cancellation checked between AI batches
- [ ] S8 recomputes aggregation for the frozen list and stores the result snapshot and run summary; a search always shows its own snapshot
- [ ] UI: score columns, "not enough evidence" sorting last, run summary line; panel aspect scores, distribution bars, highlighted evidence spans, weights, tooltips, mentions grouped by aspect and sentiment
- [ ] Seam 2 unit tests: two glowing mentions do not outrank a well-evidenced restaurant; single-platform rule; insufficient sorts last; headline needs two sufficient aspects; AI response checks reject malformed, missing-id and hallucinated-span responses
- [ ] Seam 1 test: a normal search produces a snapshot with ranked restaurants whose evidence spans are substrings of their mentions
- [ ] Seam 1 test: hitting the daily AI cap mid-scoring pauses with partial results and completes after the reset

## Comments

**From ticket 07 (2026-12-11):** "Reused" means collected by an earlier search within 7 days, not scored. If that earlier search was cancelled or failed after S5, the restaurant has mentions but no signals, and a later search that reuses it would never score it. Decide reuse for scoring by whether the restaurant's mentions already have signals, not by the S5 reuse flag. The frozen restaurants a search collected itself are those whose `restaurants.last_collected_by_search` is that search.

**From ticket 08 (2026-12-11):** Score only mentions with `exclusion_reason is null` (and `clean_text` set); send `clean_text`, which has links removed and emoji kept, and check evidence spans against it. `language` holds "en", "hi" and "kn" joined by "+". `flags.promo` marks promos, which are already excluded; `flags.ai_confirmed` marks a restaurant match the AI settled, a candidate for a lower `c_entity`. S6 already writes 0 to 3 AI calls per search; the spec's call estimate does not include them.
