# 12: Evaluation report

**What to build:** A "Run evaluation" entry in the sidebar runs three automated checks across every restaurant scored so far and opens a report page with a table of results, each with one sentence explaining what it means. See [SPEC.md](../SPEC.md) "Evaluation" stories and the Further Notes.

**Blocked by:** 09

**Status:** ready-for-human (built, tested and checked live; the owner decides whether the split-half result calls for revisiting the scoring parameters)

- [x] Split-half reliability: seeded random halves, 20 repeats, Spearman correlation across restaurants, plus agreement by mention count; no AI calls
- [x] Rerun stability: 30 mentions re-scored with the cache bypassed (about 2 AI calls, still through limiter and budget); agreement on sentiment sign and aspect set
- [x] Perturbation: remove promos, remove the top-upvoted mention, one mention per author; Kendall tau and top-10 overlap; no AI calls
- [x] Evaluation runs through the same queue rules (one at a time) and respects pause on caps
- [x] Report stored in the database; latest report endpoint; report page in the UI with one plain sentence per metric
- [x] Seam 2 unit tests for the split-half and perturbation math on a small fixed dataset

## Comments

**Implementation notes (2026-12-11):**

- `backend/evaluation/`: `stats.py` (Spearman with average ranks for ties, Kendall tau, top-N overlap; plain Python, no new dependency), `checks.py` (split-half and perturbation, pure), `rerun.py` (sample, compare, read again), `report.py` (rows with one sentence each), `run.py` (`EvaluationRunner`). Parameters are in the `evaluation` section of `settings.yaml`.
- Queue: `evaluations` table (migration 012) takes its `queue_seq` from the searches' sequence, and the worker picks the earlier of the next search and the next evaluation; a running item always finishes first. An evaluation is one worker step. At the AI cap it pauses and holds the queue like a search; the rerun answers are cached under the evaluation's id (`ask_checked(..., fresh_for=...)`), so resuming asks nothing twice, and the checks without AI are simply redone.
- Split-half scores each half with no evidence threshold (halves are often too thin for a headline); "agreement" is two half scores within 1 point. Besides agreement by mention count, it reports agreement when both halves pass the insufficient-evidence threshold against when one does not, which answers story 54 directly.
- "Remove promos" drops mentions the AI flagged `promo_suspected`. Cleaning has already excluded the promos it caught, and a suspected one weighs 0, so this perturbation can barely move anything; it is kept because the spec asks for it, and its sentence says what was removed.
- API: `POST /api/evaluations` (201, or 200 with the one already waiting) and `GET /api/evaluations/latest` (null before the first). UI: "Run evaluation" in the sidebar above the usage footer opens `#/evaluation`.

**Checked live (2026-12-11):** 18 restaurants scored so far (all from the cafes searches), 348 scored mentions, 2 Gemini calls.

- Split-half: mean Spearman 0.18 (range -0.06 to 0.53). The halves of a restaurant agree within 1 point in 37% of splits at 6-11 mentions, 69% at 12-29 and 70% at 30 or more; 73% when both halves pass the threshold against 56% when one does not. Agreement rises with evidence, which supports the threshold, but the order of restaurants is not reproducible between halves: most of the 11 cafes with a headline score between 5.7 and 7.5 (one at 3.8), a spread smaller than the noise in half the evidence. The spec says parameters are revisited only if split-half reliability is poor; this is the number to look at.
- Rerun stability: all 30 mentions answered; 100% of the 14 readings given both times kept their direction, but only 60% of mentions got exactly the same set of aspects, so the AI is consistent on sentiment and less so on which aspects a mention discusses.
- Perturbation: without suspected promotions tau 1.00 (5 mentions removed); without the top-upvoted mention tau 0.89 (4 of 11 moved, top 10 unchanged); one mention per author tau 1.00.
