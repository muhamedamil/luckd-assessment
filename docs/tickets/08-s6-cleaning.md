# 08: S6 cleaning with excluded mentions

**What to build:** Collected text is cleaned deterministically before any scoring: junk is dropped, duplicates collapsed, language tagged, promos flagged, entities resolved, and each restaurant capped at 40 mentions. Excluded mentions stay as evidence with a reason, and the evidence panel has a toggle to show them. See [SPEC.md](../SPEC.md) "Stages" (S6) and "Noisy data" stories.

**Blocked by:** 07

**Status:** ready-for-agent

- [x] Steps run in the spec's order: drop deleted, removed, bot and restaurant-owner content; normalize (NFKC, URLs stripped, sentiment emoji kept, whitespace collapsed) keeping raw text; exact and near-duplicate (token-set similarity at least 90) dedupe within a restaurant; script and language tagging without translation; promo flags; entity resolution with AI only for ambiguous cases; texts under 4 words dropped; cap of 40 per restaurant (top by weight plus seeded sample, seed 42)
- [x] One text about several restaurants yields one mention per restaurant, each with its relevant sentence
- [x] Every excluded mention keeps its reason (promo, duplicate, low-confidence match, no opinion, capped, not Bengaluru)
- [x] Counts before and after each step recorded on the search
- [x] Evidence panel toggle shows excluded mentions with their reasons
- [x] Seam 2 unit tests with fixtures: sarcasm text kept for scoring, mixed Hindi-Kannada-English comment tagged correctly, promo post flagged, duplicate reposts collapsed, deleted content and a bot dropped, cap enforced

## Comments

**From ticket 07 (2026-12-11):** S5 matches each collected text only against the restaurant being collected, so some mentions are attached to the wrong restaurant until entity resolution here sorts them out. Two cases seen with the recorded fixtures:

- A short one-word name matches everyday text: "IDC" turns any "idc" ("I don't care") comment in a fetched thread into a mention.
- A name inside another restaurant's longer name: "Subko" picks up text about "Ajji House by Subko". S3 already handles this with a longest-match rule (`backend/discovery/mentions.py`); S6 should apply the same rule across the frozen list.

**Implementation notes (2026-12-11):**

- Exclusion reasons are stored as codes: `deleted`, `bot`, `owner`, `duplicate`, `promo`, `uncertain_match`, `not_bengaluru`, `too_short` (the "no opinion" case: under 4 words), `capped`. Nothing is deleted; the first step to exclude a mention sets its reason.
- "Token-set similarity of at least 90" is read as Jaccard overlap of word-and-emoji sets (x100). A ratio that scores a subset as 100 would mark a long comment as a duplicate of any short one it contains.
- Bot and owner detection need the raw handle, so S5 stores `bot_author` / `owner_author` flags at collection; S6 adds text signals ("I am a bot", "we at", "visit us").
- Entity resolution matches each text against the whole frozen list with the longest-match rule ("Subko" in "Ajji House by Subko" counts for Ajji House) and adds a mention for each other restaurant being cleaned that the text names. A one-word match that is short (under 7 letters) or an everyday word, written in lower case ("idc", "toit"), goes to the AI (`resolve_mentions.v1`): 40 per call, at most 3 calls per search, most upvoted first. Unconfirmed matches stay excluded as `uncertain_match`, and so do Reddit sentences that place the restaurant in another city.
- The cap keeps the top 30 by pre-score weight (upvote factor / sqrt(author's mentions)) plus 10 sampled from the rest with seed 42. All numbers are in `settings.yaml` under `cleaning`.
- A search cleans the frozen restaurants it collected, plus any reused restaurant whose mentions were never cleaned. A restaurant cleaned by an earlier search keeps that cleaning.
