# 11: Instagram captions through Apify, capped

**What to build:** Each search adds a small Instagram pass: one Apify Instagram Hashtag Scraper call covering the top 10 frozen restaurants that are not reused or have no Instagram coverage yet, captions only. Instagram mentions flow through cleaning and scoring like Reddit ones. Each restaurant shows an Instagram coverage chip, the evidence panel has a platform filter, and any Instagram failure or spent budget leaves the search finishing on Reddit alone. Starts with a 2-hashtag pilot to confirm cost and data quality. See [SPEC.md](../SPEC.md) "Stages" (S5, Instagram) and "External limits".

**Blocked by:** 08

**Status:** ready-for-human (built and tested; needs the owner's review of the pilot below and a check on a live search)

- [x] Pilot on 2 hashtags; real cost per result and caption quality recorded in the ticket comments before the full integration
- [x] One hashtag per restaurant: name with spaces removed, plus "bangalore" for one-word or common-word names; 15 posts per hashtag; captions only
- [x] Apify client goes through budget and cache; 5-minute timeout; $0.50 per search and $3.50 total caps; actor id and version recorded
- [x] Captions normalized to mentions (likes, timestamp, hashed owner, location, sponsored flag); posts located outside Bengaluru excluded as `not_bengaluru`
- [x] Coverage set to full, partial or none per restaurant; chip shown in results; platform filter in the panel
- [x] Seam 1 test: Instagram failure finishes the search with coverage `none`
- [x] Seam 2 unit test: out-of-city Instagram post excluded

## Comments

**From ticket 08 (2026-12-11):** S6 already has the Instagram rules, but they read fields only this ticket can supply. Store them in each Instagram mention's `flags`: `location` (the post's tagged place, as text) for the `not_bengaluru` exclusion, and `sponsored: true` when the scraper marks a paid partnership, for the promo flag. Without them both rules silently never fire. Also run the post owner's raw username through `author_flags` (`backend/cleaning/rules.py`) before hashing it, so a restaurant's own account and bots are caught the same way as on Reddit.

**Pilot (2026-12-11):** `uv run python -m backend.instagram.pilot "Rameshwaram Cafe" "Third Wave Coffee"`, hashtags #rameshwaramcafe and #thirdwavecoffeebangalore, 15 posts each.

- Run SUCCEEDED on actor build 0.0.776; 30 posts, 15 per hashtag.
- Cost: $0.078 final for 30 posts, so **$0.0026 per post**, the listed free-plan price. The run reported $0.039 as it finished; that figure was still rising, so the pilot's printed per-post cost of $0.0013 was wrong. A full search (10 hashtags x 15 posts) costs about $0.39, under the $0.50 per-search cap; the $3.50 total allows about 8 searches.
- Caption quality: no empty captions (36-1,301 characters). Roughly a quarter read as personal opinions ("Dining at Rameshwaram Cafe is a lively and flavorful experience..."); the rest are news stories about the restaurant, business-story reels, hashtag-only posts and announcements, which S7 should read as having no verdict. Many name the restaurant only as a hashtag or @handle, so S6 now counts "#thirdwavecoffee" as naming Third Wave Coffee.
- 14 of 30 posts carry a tagged place (`locationName`), mostly the restaurant itself or "Bengaluru, India". One Rameshwaram post is a Jaipur franchise announcement with no tagged place; its text names Jaipur, so S6 marks it an uncertain match.
- The sponsored field is `paidPartnership` (false on all 30). `likesCount` is -1 when hidden (5 of 30), stored as 0 upvotes. 29 distinct owners in 30 posts.
- The scrubbed posts are the fixture `tests/fixtures/instagram/pilot.json` (only the fields the app reads, owners as pseudonyms, captions cut to 500 characters).

**Incident (2026-12-11):** while S5 was being wired, one test run built the real Apify client with the token from `.env` and paid for 5 full scrapes ($0.387 each, $1.94). Together with the pilot, $2.02 of the $5 monthly free credit is spent. The app's own Apify ledger (Supabase) only knows the pilot, so it undercounts by $1.94. Fixed in `tests/conftest.py`: tests force `APIFY_TOKEN` empty and the harness uses `FakeApifyClient` by default.

**Implementation notes (2026-12-11):**

- `backend/instagram/`: `client.py` (start the run with `maxTotalChargeUsd` and `maxItems`, long-poll up to the 5-minute timeout then abort, read the dataset with only the fields used), `hashtags.py`, `posts.py` (pydantic check per post, caption to mention), `pilot.py`. The pass itself is `backend/stages/instagram_pass.py`, called at the end of S5 after Reddit.
- The run is charged its most it can cost before it starts (posts asked for x `price_per_result_usd`, set from the actor's page) and Apify gets that as its spending limit, so the ledger never undercounts a run. Actor id, build, status, real cost and any skip note go in the search's counts under `instagram`; the UI shows them under the run summary.
- Every post found by a restaurant's hashtag becomes a mention of it, so a caption that does not name it stays visible as an excluded `uncertain_match` rather than vanishing.
- Coverage lives on `restaurants.instagram_coverage` (migration 011): `full` for every hashtag of a finished run, `partial` for a restaurant with posts when the run stopped early, `none` past the top 10 or when Instagram failed, had no token or hit a cap. Reused restaurants keep theirs. The spec and glossary now say so.
- UI: coverage chip in the results table, platform filter in the evidence panel (a citation click resets it so the cited mention is on the page).

**Decision (2026-12-11), reused restaurants:** the ticket first covered only non-reused restaurants, so restaurants collected before Instagram existed (all of "best cafes in bangalore") could never get Instagram: "Run again" reuses them. The owner chose to cover the top 10 frozen restaurants that are not reused *or* have no Instagram coverage yet, so a new search, not a backfill of a finished one, adds Instagram to restaurants Reddit already found. `restaurants.instagram_collected_by_search` keeps a restaurant on the list for the search that covered it, so a restart sends the same request and hits the cache instead of paying again. New mentions of a reused restaurant are cleaned and scored by S6 and S7 as before (both already handle a reused restaurant with uncleaned or unscored mentions). Seam 1 test: `test_a_reused_restaurant_without_instagram_gets_it_on_the_next_search`.

**Checked on a live search (2026-12-11):** "Run again" on "best cafes in bangalore" froze the same 18 cafes, reused all 18 for Reddit (no Reddit requests) and made one Apify run for the top 10 hashtags: 149 posts, $0.387 billed. Cleaning kept 99 Instagram mentions and excluded 30 `uncertain_match`, 7 `owner`, 6 `promo`, 6 `not_bengaluru` and 2 `too_short`; 47 kept ones gave a reading, every evidence span a substring of its mention. Restaurants with a score went from 8 to 11. Champaca kept only 1 of 16: its hashtag is `champacabangalore` (a one-word name), and a one-word name is matched only as a whole word, so captions naming it as `#champaca...` are uncertain matches. The run reported $0.117 as it finished, so the search now records `charged_usd` (the spending limit charged up front) instead.
