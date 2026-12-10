# 11: Instagram captions through Apify, capped

**What to build:** Each search adds a small Instagram pass: one Apify Instagram Hashtag Scraper call covering the top 10 non-reused frozen restaurants, captions only. Instagram mentions flow through cleaning and scoring like Reddit ones. Each restaurant shows an Instagram coverage chip, the evidence panel has a platform filter, and any Instagram failure or spent budget leaves the search finishing on Reddit alone. Starts with a 2-hashtag pilot to confirm cost and data quality. See [SPEC.md](../SPEC.md) "Stages" (S5, Instagram) and "External limits".

**Blocked by:** 08

**Status:** needs-info (HITL: needs the Apify token and a human review of the pilot output and cost)

- [ ] Pilot on 2 hashtags; real cost per result and caption quality recorded in the ticket comments before the full integration
- [ ] One hashtag per restaurant: name with spaces removed, plus "bangalore" for one-word or common-word names; 15 posts per hashtag; captions only
- [ ] Apify client goes through budget and cache; 5-minute timeout; $0.50 per search and $3.50 total caps; actor id and version recorded
- [ ] Captions normalized to mentions (likes, timestamp, hashed owner, location, sponsored flag); posts located outside Bengaluru excluded as `not_bengaluru`
- [ ] Coverage set to full, partial or none per restaurant; chip shown in results; platform filter in the panel
- [ ] Seam 1 test: Instagram failure finishes the search with coverage `none`
- [ ] Seam 2 unit test: out-of-city Instagram post excluded

## Comments

**From ticket 08 (2026-12-11):** S6 already has the Instagram rules, but they read fields only this ticket can supply. Store them in each Instagram mention's `flags`: `location` (the post's tagged place, as text) for the `not_bengaluru` exclusion, and `sponsored: true` when the scraper marks a paid partnership, for the promo flag. Without them both rules silently never fire. Also run the post owner's raw username through `author_flags` (`backend/cleaning/rules.py`) before hashing it, so a restaurant's own account and bots are caught the same way as on Reddit.
