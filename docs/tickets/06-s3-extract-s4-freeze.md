# 06: S3 name extraction and S4 frozen list

**What to build:** Restaurant names are extracted from the broad-pass threads, spelling variants are merged, and the most-discussed restaurants are frozen for this search. The finished search shows the frozen list (unscored for now) and a "How were these chosen?" section with the variations, thread count, names discovered and each restaurant's thread, author and upvote counts. A search with too little discussion stops here with a helpful message. See [SPEC.md](../SPEC.md) "Stages" (S3, S4).

**Blocked by:** 05

**Status:** ready-for-agent

- [ ] Thread text sent to Gemini in batches of about 35K input tokens; names returned with optional branch or area
- [ ] Variants fuzzy-merged against this search's candidates and existing restaurants; AI disambiguation only for ambiguous merges; dishes and generic words rejected
- [ ] Ranking by distinct threads, then distinct authors, then total upvotes; qualifying needs 2 threads and 2 authors; top 18 frozen
- [ ] Frozen list written once and never changed afterwards
- [ ] Restaurants are shared across searches (created once, aliases kept)
- [ ] Fewer than 5 qualifying restaurants completes with outcome `not_enough_discussion`, showing unscored candidates and the "try a broader area or cuisine" message
- [ ] UI "How were these chosen?" section; results described as "restaurants discussed for this search"
- [ ] Unit tests: "Meghana", "Meghana's", "Meghana Foods" merge to one restaurant; a dish name is not a restaurant
- [ ] Seam 1 test: too little discussion completes as `not_enough_discussion`
