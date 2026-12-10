# 08: S6 cleaning with excluded mentions

**What to build:** Collected text is cleaned deterministically before any scoring: junk is dropped, duplicates collapsed, language tagged, promos flagged, entities resolved, and each restaurant capped at 40 mentions. Excluded mentions stay as evidence with a reason, and the evidence panel has a toggle to show them. See [SPEC.md](../SPEC.md) "Stages" (S6) and "Noisy data" stories.

**Blocked by:** 07

**Status:** ready-for-agent

- [ ] Steps run in the spec's order: drop deleted, removed, bot and restaurant-owner content; normalize (NFKC, URLs stripped, sentiment emoji kept, whitespace collapsed) keeping raw text; exact and near-duplicate (token-set similarity at least 90) dedupe within a restaurant; script and language tagging without translation; promo flags; entity resolution with AI only for ambiguous cases; texts under 4 words dropped; cap of 40 per restaurant (top by weight plus seeded sample, seed 42)
- [ ] One text about several restaurants yields one mention per restaurant, each with its relevant sentence
- [ ] Every excluded mention keeps its reason (promo, duplicate, low-confidence match, no opinion, capped, not Bengaluru)
- [ ] Counts before and after each step recorded on the search
- [ ] Evidence panel toggle shows excluded mentions with their reasons
- [ ] Seam 2 unit tests with fixtures: sarcasm text kept for scoring, mixed Hindi-Kannada-English comment tagged correctly, promo post flagged, duplicate reposts collapsed, deleted content and a bot dropped, cap enforced

## Comments

**From ticket 07 (2026-12-11):** S5 matches each collected text only against the restaurant being collected, so some mentions are attached to the wrong restaurant until entity resolution here sorts them out. Two cases seen with the recorded fixtures:

- A short one-word name matches everyday text: "IDC" turns any "idc" ("I don't care") comment in a fetched thread into a mention.
- A name inside another restaurant's longer name: "Subko" picks up text about "Ajji House by Subko". S3 already handles this with a longest-match rule (`backend/discovery/mentions.py`); S6 should apply the same rule across the frozen list.
