# 12: Evaluation report

**What to build:** A "Run evaluation" entry in the sidebar runs three automated checks across every restaurant scored so far and opens a report page with a table of results, each with one sentence explaining what it means. See [SPEC.md](../SPEC.md) "Evaluation" stories and the Further Notes.

**Blocked by:** 09

**Status:** ready-for-agent

- [ ] Split-half reliability: seeded random halves, 20 repeats, Spearman correlation across restaurants, plus agreement by mention count; no AI calls
- [ ] Rerun stability: 30 mentions re-scored with the cache bypassed (about 2 AI calls, still through limiter and budget); agreement on sentiment sign and aspect set
- [ ] Perturbation: remove promos, remove the top-upvoted mention, one mention per author; Kendall tau and top-10 overlap; no AI calls
- [ ] Evaluation runs through the same queue rules (one at a time) and respects pause on caps
- [ ] Report stored in the database; latest report endpoint; report page in the UI with one plain sentence per metric
- [ ] Seam 2 unit tests for the split-half and perturbation math on a small fixed dataset
