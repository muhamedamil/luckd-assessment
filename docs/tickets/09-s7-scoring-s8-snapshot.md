# 09: S7 scoring and S8 result snapshot

**What to build:** Every kept mention is read by Gemini for sentiment on quality, taste and value with an exact evidence span, and the evidence is combined into shrunk scores with confidence labels, a headline and a ranking. The results table shows scores and "not enough evidence" where appropriate; the evidence panel shows per-aspect scores, n_eff, distribution bars, highlighted evidence spans and "How is this calculated?" tooltips. A finished run stores its result snapshot, and a paused run shows the restaurants scored so far. See [SPEC.md](../SPEC.md) "Stages" (S7, S8) and "Scoring".

**Blocked by:** 08

**Status:** done

- [x] Mention signals requested in batches of 25; returned ids validated, missing ones retried once then marked failed; evidence spans that are not substrings of the mention rejected
- [x] Signals carry restaurant match confidence, language, per-aspect sentiment with confidence and evidence span, and flags; undiscussed aspects omitted
- [x] Weighting, shrinkage (k = 5), n_eff, distinct authors, confidence labels (including the single-platform rule), headline blend and ranking exactly as in the spec
- [x] Scores written per restaurant as soon as each is done; a paused search shows them as partial results
- [x] Cancellation checked between AI batches
- [x] S8 recomputes aggregation for the frozen list and stores the result snapshot and run summary; a search always shows its own snapshot
- [x] UI: score columns, "not enough evidence" sorting last, run summary line; panel aspect scores, distribution bars, highlighted evidence spans, weights, tooltips, mentions grouped by aspect and sentiment
- [x] Seam 2 unit tests: two glowing mentions do not outrank a well-evidenced restaurant; single-platform rule; insufficient sorts last; headline needs two sufficient aspects; AI response checks reject malformed, missing-id and hallucinated-span responses
- [x] Seam 1 test: a normal search produces a snapshot with ranked restaurants whose evidence spans are substrings of their mentions
- [x] Seam 1 test: hitting the daily AI cap mid-scoring pauses with partial results and completes after the reset

## Comments

**From ticket 07 (2026-12-11):** "Reused" means collected by an earlier search within 7 days, not scored. If that earlier search was cancelled or failed after S5, the restaurant has mentions but no signals, and a later search that reuses it would never score it. Decide reuse for scoring by whether the restaurant's mentions already have signals, not by the S5 reuse flag. The frozen restaurants a search collected itself are those whose `restaurants.last_collected_by_search` is that search.

**From ticket 08 (2026-12-11):** Score only mentions with `exclusion_reason is null` (and `clean_text` set); send `clean_text`, which has links removed and emoji kept, and check evidence spans against it. `language` holds "en", "hi" and "kn" joined by "+". `flags.promo` marks promos, which are already excluded; `flags.ai_confirmed` marks a restaurant match the AI settled, a candidate for a lower `c_entity`. S6 already writes 0 to 3 AI calls per search; the spec's call estimate does not include them.

**Implementation notes (2026-12-11):**

- Signals are stored in `mentions.signal` with `model` and `prompt_version` (`score_mentions.v1`). Batch ids are short numbers ("1".."25") mapped back to mention ids; restaurants are read in frozen-list order, most upvoted mention first.
- An unreadable answer, a missing id or an entry of the wrong shape counts as unanswered. Those mentions are asked once more in one call, then marked `signal_failed` (migration 008) and count for nothing. The retry adds `attempt: 2` to the cache key, since the first answer was cached and would otherwise come back unchanged. An evidence span that is not a substring of `clean_text` drops that aspect only; the rest of the signal is kept and the dropped aspect is listed under `signal.rejected`.
- Reuse for scoring follows ticket 07's comment: any kept mention of the frozen list without a signal is read, whoever collected it. A run again of the same question makes no scoring calls.
- `restaurant_scores` holds each restaurant's totals per aspect (sums of w, w*s, w^2, authors, platforms, sentiment counts), written as soon as its last mention is read and again by S8. Totals older than the restaurant's last collection are ignored until it is scored again.
- The headline's confidence label is the lowest label among the aspects it blends (the spec gives labels per aspect only). Ties on the headline go to the larger sum of n_eff over those aspects, then to the frozen-list rank.
- `c_entity` is the AI's `restaurant_match`; `flags.ai_confirmed` from S6 does not lower it.
- Positive, neutral and negative counts use a neutral band of 0.25 around 0. All numbers are in `settings.yaml` under `scoring`.
- `GET /api/searches/{id}` carries `partial_results` (the frozen restaurants scored so far, ranked the same way) until the snapshot exists, so a paused, cancelled or failed search shows them. The evidence endpoint returns the restaurant's row of the snapshot (or of the partial results) as `scores`, and per mention its `clean_text`, aspect readings with weights, flags and `signal_failed`.
- Cuisine is not collected, so it is null; Instagram coverage is `none` until ticket 11.
- The placeholder stages are gone, and so is `worker.stub_stage_seconds` (ticket 03).
- The test fake answers `score_mentions` with a keyword rule (`synthetic_signals` in `tests/gemini_fixtures.py`), because a recorded answer only fits the exact texts of one batch. Summaries are answered by `synthetic_summaries`, one sentence citing every mention sent.

**After the first live run (2026-12-11):** "best cafes in bangalore" with `score_mentions.v1` ranked 2 of 18 restaurants; the other 16 showed "not enough evidence". Diagnosed on the stored signals with no AI calls: (1) the mention-weighted global mean let one restaurant set every prior (Truffles' food-poisoning threads were 56% of all quality evidence, pulling Rameshwaram's quality from 6.8 to 5.3); (2) the two-aspect headline rule hid 5 restaurants with a sufficient aspect; (3) 59% of mentions had no aspect, many of them verdicts ("overhyped", "go to X"); the evidence thresholds were not the cause (24 of 26 insufficient aspects failed both n_eff and authors). Changes, recorded in the spec:

- Shrinkage is toward neutral (`sum(w*s) / (k + sum(w))`); `global_means` and `min_headline_aspects` are gone, and the snapshot no longer carries `means`.
- `score_mentions.v2` adds an `overall` reading (in `aspects` under "overall", same checks). S7 reads again any kept mention whose signal is from an older prompt version; `signal_progress` counts only the current version as read.
- The headline blends the sufficient aspects (one is enough), else is the overall reading's score; `headline.basis` names what it is built from. Ranking tiers: two or more aspects, one aspect, overall only, none (`ranking_tier`).
- Restaurants left without a headline get an evidence summary at the end of S7 (`backend/stages/summarize.py`, prompt `summarize_evidence.v1`, 3 restaurants per call, at most 3 sentences, citations checked against the batch-wide numbering), stored in `restaurant_scores.summary` (migration 009). Rows carry `overall` and `summary`; the UI lists them under "Also mentioned" and the panel's citations jump to the cited mention.
- Result on the same search (11 signal calls + 4 summary calls): 8 of 18 ranked (Toit, Rameshwaram Cafe, Truffles from 2+ aspects; Blue Tokai, Amintiri from taste; Yogisthaan, Champaca, Hole in the Wall from the overall verdict), the other 10 with cited summaries. 221 evidence spans all substrings; 59 summary citations all the restaurant's own. Running S7 and S8 again made no AI calls.
- Evidence notes (prompt `summarize_evidence.v2`, same calls as the summaries): every reading without a score that some mention gives, on ranked and unranked restaurants alike, gets one phrase of at most 120 characters that states the number of people as a digit and cites only the mentions giving that reading (at most 8, sent with their sentiment and evidence span). The check drops a note that breaks any of these, and strips batch numbers the model writes into the text ("[mentions 5, 6]"). Notes travel on each result cell as `note` (only when its score is null) and are stored with the summary in `restaurant_scores.summary.notes`. Without a note, the UI falls back to the lean ("Leans positive", 2 people). On the cafes search: 6 calls, 34 of 34 thin readings noted, no bad citation; running again made no calls.
- Open: v2 moved some opinions from aspects into the overall reading (Rameshwaram taste readings 16 to 9; Third Wave and DYU fell from 4 to 3 taste readings, under the line), and a few overall readings are not verdicts on the restaurant ("It couldn't be a coincidence" at -0.8, "Many places are overhyped"), or a taste reading about another place ("tastes a lot like Rameshwaram"). A `score_mentions.v3` could say that an overall verdict never replaces an aspect the text discusses, and that remarks about places in general are no verdict; ticket 12's rerun stability should measure this.

**For ticket 10:** explanations are built from the snapshot row's aspect scores and the evidence endpoint's mention readings. The "All" view of the evidence panel is the only one that renders the `mention-<id>` anchors; `showCitedMention` in `EvidencePanel.tsx` already switches to it and scrolls, so explanation citations can reuse it. Evidence summaries cover only restaurants without a headline; explanations cover the ranked ones.

**For ticket 12:** split-half and perturbation can rebuild totals from `MentionRepository.scored` with `restaurant_stats` and `ranked_results` in `backend/scoring/`, with no AI calls. Rerun stability can call `ask_checked` with `attempt` above 1 to bypass the cached answer.

