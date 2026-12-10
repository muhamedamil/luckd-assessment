# 07: S5 Reddit deep collection, restaurant reuse, and the evidence panel

**What to build:** Each frozen restaurant not collected in the last 7 days is searched on Reddit by its quoted name, and its mentions are stored. Clicking a restaurant in the results opens a right-side evidence panel listing its mentions with platform, link, upvotes and text. Restaurants collected recently are reused without new calls. See [SPEC.md](../SPEC.md) "Stages" (S5) and "Interface".

**Blocked by:** 06

**Status:** done

- [x] Restaurants collected within the last 7 days are reused: no Reddit calls, existing mentions used
- [x] Per restaurant: quoted-name search (at most 2 requests including one alias), food qualifier added for one-word or common-word names, up to 10 threads fetched
- [x] Mentions created by alias match with a stable mention id, relevant sentence, truncated parent context and salted author hash (never the raw handle)
- [x] Restaurant evidence endpoint returns mentions for a restaurant within a search
- [x] Evidence panel opens from the results table; keyboard accessible
- [x] Progress card shows mentions collected and restaurants reused
- [x] Seam 1 test: a restaurant collected by an earlier search is reused without new Reddit calls
