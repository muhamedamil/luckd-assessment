# 10: Explanations with clickable citations

**What to build:** Each scored restaurant gets a 3-6 sentence explanation of why it scored as it did, where every sentence cites specific mentions. In the evidence panel, clicking a citation scrolls to and highlights the cited mention. Explanations are part of the result snapshot. See [SPEC.md](../SPEC.md) "Stages" (S7, explanations).

**Blocked by:** 09

**Status:** ready-for-agent

- [ ] Explanations requested for 3 restaurants per call, built only from aspect scores and the top 8 mentions per aspect (positive and negative balanced where available)
- [ ] Validator rejects citations that do not exist or do not belong to that restaurant; every sentence carries at least one citation; a rejected explanation is retried once, then omitted with a note
- [ ] Explanations stored with model and prompt version and included in the result snapshot
- [ ] Panel shows the explanation; citations are clickable and scroll to the mention
- [ ] Seam 2 unit tests: unknown citation rejected; citation belonging to another restaurant rejected; uncited sentence rejected
- [ ] Seam 1 test: every citation in a finished snapshot resolves to a mention of that restaurant
