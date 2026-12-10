# Spec: Bengaluru Restaurant Search

Status: ready-for-agent

> Source of truth for building. Synthesizes [PRD v2](PRD.md) and the grilling session decisions (Q1-Q23). Where this spec and the PRD disagree, this spec wins. Vocabulary follows [GLOSSARY.md](../GLOSSARY.md); the architectural shape is recorded in [ADR 0001](adr/0001-searches-run-the-pipeline-on-demand.md).

## Problem Statement

I want to know which Bengaluru restaurants people genuinely like for a given need ("best food spots in Indiranagar", "best biryani in Bengaluru"), and why. The opinions exist, but they are scattered across Reddit threads and Instagram posts, written in English, Hindi, Kannada and mixes of them, and full of sarcasm, duplicates and paid promotion. Reading them by hand does not scale, and a naive average is misleading: two glowing comments should not outrank three hundred good ones. I need to ask a plain question and get a ranked answer where every number traces back to the actual comments behind it, thin evidence is labeled as thin, and nothing breaks or silently degrades when free API limits are reached.

## Solution

A local web app with a Claude-style layout. I type a question into a "New search" box. The app checks that the question is about restaurants or food in Bengaluru, then starts a run in the background that:

1. rewords my question two ways,
2. sweeps Reddit for the threads where people discuss it,
3. extracts the restaurants named there and freezes the most-discussed ones,
4. digs into each frozen restaurant individually on Reddit, plus a small capped Instagram pass,
5. cleans the evidence (duplicates, promos, bots, other cities),
6. reads every mention for sentiment on quality, taste and value with an exact evidence span,
7. combines the evidence into scores with confidence labels and short cited explanations,
8. stores a result snapshot.

While it runs, a progress card shows the stage, live counts and an honest notice that free API tiers make a new search take 10-15 minutes. I can leave and come back. When it finishes, the search shows a ranked table I can sort and filter (no AI, no new run), and clicking a restaurant opens its evidence: scores, confidence, explanation with clickable citations, and the source mentions with links and highlighted evidence spans. Past searches stay in the sidebar and always show their own snapshot.

## User Stories

### Starting a search

1. As a user, I want a "New search" box with example questions, so that I know what kind of question to ask.
2. As a user, I want to type a free-text question like "best food spots in Indiranagar", so that I don't have to learn a filter syntax.
3. As a user, I want empty or overly long (over 200 characters) questions rejected immediately with a clear message, so that I don't wait for a run that cannot work.
4. As a user, I want questions that are not about restaurants or food in Bengaluru ("hello", "best pizza in Mumbai") answered with a polite explanation instead of a run, so that I understand the app's scope and no quota is wasted.
5. As a user, I want each submitted question to become a new entry in the sidebar titled by my question, so that I can find it later.
6. As a user, I want submitting the same question (ignoring case and surrounding spaces) as a finished search from the last 7 days to open that existing search, with a note saying when it ran, so that I get an instant answer and quota is saved.
7. As a user, I want a "Run again" action on a reused search, so that I can force fresh results when I want them.

### Watching a run

8. As a user, I want a progress card showing the eight stages with the current one highlighted, so that I can see where the run is.
9. As a user, I want live counts on the progress card (variations searched, threads found, names discovered, restaurants frozen, mentions collected, mentions scored out of total), so that I can see real work happening.
10. As a user, I want a fixed notice that the app runs on free API tiers and a new search can take 10-15 minutes, so that the wait is expected rather than alarming.
11. As a user, I want to see the elapsed time of the run, so that I can judge how long is left.
12. As a user, I want to see how many searches are ahead of mine when my search is queued, so that I know why it has not started.
13. As a user, I want the input to be disabled for a search that is queued or running, so that I cannot accidentally pile up duplicate work.
14. As a user, I want to close the tab and later reopen the search to find the run still progressing or finished, so that I don't have to babysit it.
15. As a user, I want a short "waiting for rate limit" message when the app is briefly throttled, so that a pause of a minute or two is explained.
16. As a user, I want to cancel a queued or running search, so that a mistaken search does not block the queue.
17. As a user, I want a cancelled search to stay in the sidebar marked cancelled, with any partial results kept, so that nothing disappears unexpectedly.

### Limits, pauses and failures

18. As a user, when the daily AI quota runs out mid-run, I want the search marked paused with the restaurants scored so far shown as partial results, so that I get value immediately.
19. As a user, I want a paused search to state in plain words why it paused and when it will resume (after midnight Pacific time), so that I know what to expect.
20. As a user, I want a paused search to resume automatically after the quota resets, including after the app restarts, so that I don't need to do anything.
21. As a user, when a run fails unexpectedly (for example Reddit unavailable after retries), I want a plain message that nothing was lost and a Retry button, so that I can continue without starting over.
22. As a user, I want Retry to continue from the last completed stage without repeating calls already made, so that retrying is fast and saves quota.
23. As a user, I never want to see a stack trace or raw API error, so that the app feels trustworthy.
24. As a user, when Instagram collection fails or its budget is spent, I want the search to finish on Reddit alone with Instagram coverage shown as partial or none, so that one source failing never ruins a search.
25. As a user, when there is too little discussion for my question (fewer than 5 qualifying restaurants), I want the run to stop early, show what it found unscored, and suggest a broader area or cuisine, so that I am not shown meaningless scores.

### Reading results

26. As a user, I want the finished search to show a ranked table with name, area, cuisine, headline score, quality, taste, value, confidence label, mention count and Instagram coverage, so that I can compare restaurants at a glance.
27. As a user, I want to sort the table by any score column, so that I can rank by what I care about.
28. As a user, I want a results filter that matches restaurant name, area or cuisine as I type, so that I can find a restaurant in a long list without another search.
29. As a user, I want restaurants with too little evidence to show "not enough evidence" instead of a number and sort below scored ones, so that thin evidence is never presented as a verdict.
30. As a user, I want a "How were these chosen?" section showing the query variations, threads found, names discovered and the frozen list with each restaurant's thread, author and upvote counts, so that I can trust the selection is by discussion volume rather than positivity.
31. As a user, I want results described as "restaurants discussed for this search" rather than "restaurants located in" an area, so that I am not misled by brand-level scores.
32. As a user, I want a past search to always show the snapshot it produced, even after later searches score more restaurants, so that results never shift under me.

### Restaurant evidence

33. As a user, I want to open a restaurant and see each aspect's score, confidence label, effective number of independent mentions and a positive/neutral/negative bar, so that I can see how strong and how polarized the evidence is.
34. As a user, I want a "How is this calculated?" tooltip on every score, so that I understand weighting and shrinkage in one sentence.
35. As a user, I want a short explanation of why the restaurant scored as it did, where every claim cites specific mentions, so that the reasoning is checkable.
36. As a user, I want clicking a citation to scroll to the cited mention, so that I can verify the claim instantly.
37. As a user, I want the mentions behind each aspect grouped into positive and negative, each with platform, link to the original, upvotes or likes, language, highlighted evidence span and weight, so that I can audit the score.
38. As a user, I want to filter mentions by platform, so that I can compare Reddit and Instagram opinion.
39. As a user, I want to toggle on excluded mentions and see the reason each was excluded (promo, duplicate, uncertain match, capped, not Bengaluru), so that I can see what was left out and why.
40. As a user, I want evidence spans shown in their original language (Hindi, Kannada, mixed), so that nothing is lost in translation.

### Noisy data

41. As a reviewer, I want sarcastic comments detected and down-weighted, so that "great, waited 2 hours for cold food" does not count as praise.
42. As a reviewer, I want mixed English, Hindi and Kannada text (native and romanized) scored in its original language, so that local opinion is not discarded.
43. As a reviewer, I want promotional and paid posts flagged and given zero weight, so that marketing does not inflate scores.
44. As a reviewer, I want exact and near-duplicate texts collapsed to one, so that reposts do not count twice.
45. As a reviewer, I want deleted or removed content, bot accounts and a restaurant's own account excluded, so that the evidence reflects real customers.
46. As a reviewer, I want Instagram posts located outside Bengaluru excluded and other-city references marked as uncertain matches, so that chains with branches elsewhere are scored on local opinion.
47. As a reviewer, I want one author's many comments about the same restaurant to count less than the same number of independent authors, so that one enthusiast cannot dominate.
48. As a reviewer, I want hearsay ("my friend said") weighted at half, so that first-hand experience counts more.
49. As a reviewer, I want a highly upvoted comment to count more but with a cap, so that one viral comment cannot dominate.

### Trust with few mentions

50. As a reviewer, I want scores pulled toward the overall average when evidence is thin, so that two glowing mentions cannot outrank a well-evidenced restaurant.
51. As a reviewer, I want a confidence label derived from independent evidence and distinct authors, so that trust is explicit.
52. As a reviewer, I want restaurants evidenced on only one platform to need much more evidence before being labeled high confidence, so that single-source bias is visible.

### Evaluation

53. As a reviewer, I want a "Run evaluation" action that checks every restaurant scored so far, so that I can see how reliable the scores are.
54. As a reviewer, I want split-half reliability reported, including agreement by mention count, so that I can see whether the insufficient-evidence threshold is justified.
55. As a reviewer, I want rerun stability reported on a sample of mentions re-scored without the cache, so that I can see whether the AI reading is consistent.
56. As a reviewer, I want perturbation results (remove promos, remove the top-upvoted mention, one mention per author) reported as rank changes, so that I can see whether rankings are robust.
57. As a reviewer, I want each evaluation number accompanied by one sentence explaining what it means, so that the report is readable without statistics expertise.

### Status and transparency

58. As a user, I want a small status area showing today's usage against each service's cap (Gemini calls, Reddit requests, Apify spend) and the model and prompt versions, so that I can see how much capacity remains.
59. As a user, I want a one-line run summary on a finished search (time taken, AI calls, Reddit requests, restaurants reused), so that the cost of the search is visible.

### Running it as a reviewer

60. As a reviewer, I want to set up the database by creating a free Supabase project and pasting its session pooler URL, so that setup works on IPv4-only networks.
61. As a reviewer, I want the backend to create its database tables automatically at startup, so that there is no manual migration step.
62. As a reviewer, I want a one-off command that loads the demo searches, so that I can browse real results without Reddit, Gemini or Apify keys.
63. As a reviewer, I want the app started with two documented commands (backend and UI), so that setup is quick.
64. As a reviewer, I want at least 20 distinct restaurants across the demo searches, so that the coverage requirement is met.
65. As a reviewer, I want the README to explain why a new search takes 10-15 minutes, with the free-tier limits and call counts, so that slowness is understood as a design constraint.
66. As a reviewer, I want the README to state the limitations honestly (brand-level scores, popularity bias in discovery, Instagram scraping terms, free-tier data use by Google, no hand-labeled ground truth), so that I can judge the work fairly.

### Operator safety

67. As an operator, I want every call to Reddit, Gemini and Apify to pass through a rate limiter, a budget counter and a cache, so that no published limit is ever exceeded.
68. As an operator, I want repeating an identical external request to make zero new calls, so that retries, reruns and restarts are free.
69. As an operator, I want hitting a daily or spend cap to pause the run cleanly rather than crash it, so that the app stays usable.
70. As an operator, I want credentials read only from environment variables and never committed, so that secrets stay private.
71. As an operator, I want the backend reachable only from my own machine, so that nobody else can spend my quotas.
72. As an operator, I want logs to carry search id, stage, service and counts but never secrets, raw author handles or full user text, so that I can debug safely.

## Implementation Decisions

### Architecture

- Local-only app: a Python FastAPI backend bound to the loopback address, and a React + Vite + TypeScript + Tailwind UI whose dev server forwards API requests to the backend (no CORS configuration). Started with two commands. No authentication and no user accounts; all searches are shared within one install.
- Storage is Supabase Postgres used as plain Postgres through `psycopg` 3 with a small connection pool and hand-written SQL; no ORM and no Supabase client library. The connection uses the Supavisor session pooler URL (port 5432) from `DATABASE_URL`, because the direct host is IPv6-only on the free plan and transaction mode does not support prepared statements.
- Schema migrations are ordered, idempotent SQL files applied automatically at backend startup and tracked in a migrations table. A separate one-off command loads the committed demo data.
- Python tooling is `uv` (environment, lock file) and `ruff` (format and lint at 88 columns).

### Search and run lifecycle

- A search and its run are one-to-one. "Run again" creates a new search.
- Search status is one of `queued`, `running`, `paused`, `completed`, `failed`, `cancelled`. A completed search has an outcome: `results`, `out_of_scope`, or `not_enough_discussion`.
- One global FIFO queue; one search runs at a time. A single background worker thread in the backend process picks the oldest queued search. The worker exposes a "process one step" operation so tests can drive it synchronously.
- The run records its current stage and counts after every stage, so a restart resumes from the last completed stage. Re-running a stage is safe because every external call is cached.
- Cancellation is checked between stages and between AI batches. A cancelled search keeps any partial results.
- Pause: a cap breach raises a budget error; the worker sets the search to `paused`, records a plain-language note and a resume time (next midnight Pacific for the daily AI quota), and moves on only once the cap is clear. The worker checks paused searches every minute and at startup and resumes them when their resume time has passed. While a search is paused, the queue behind it waits.
- Failure: any other unexpected error sets `failed` with a plain-language note; technical detail goes only to the backend log. Retry sets the search back to `queued` and the run continues from its last completed stage.
- Identical search: on submit, the normalized question (lowercased, trimmed, inner whitespace collapsed) is matched against completed searches from the last 7 days; a match returns the existing search instead of creating one.

### Stages

All numeric limits live in one settings file.

- **S1 Check and expand.** One AI call returns whether the question is in scope, a short reason, and two query variations. Input over 200 characters or empty is rejected by the API before any run. Out of scope completes the search with outcome `out_of_scope` and zero Reddit calls.
- **S2 Broad pass.** The question and both variations are each searched once across the configured subreddits in a single multi-subreddit request, sorted by relevance over all time. Threads are merged and deduplicated by id, the top 60 kept, and each fetched with its top-level comments (limited "load more" expansion). Which query found which thread is recorded. The subreddit list is verified against the live API during implementation.
- **S3 Extract names.** Thread text is sent in batches of about 35K input tokens (about 5 calls) to extract restaurant names with optional branch or area. Variants are fuzzy-merged against this run's candidates and existing restaurants; an AI disambiguation call happens only for ambiguous merges. Dishes and generic words are rejected.
- **S4 Rank and freeze.** Candidates are ranked by distinct threads, then distinct authors, then total upvotes; qualifying needs at least 2 threads and 2 authors; the top 18 form the frozen list, written once and never changed. Fewer than 5 qualifying restaurants completes the search with outcome `not_enough_discussion`, showing the unscored candidates.
- **S5 Deep collection.** Restaurants collected within the last 7 days are reused (no collection, no AI scoring). For the rest, Reddit is searched by quoted name (at most 2 requests per restaurant including one alias), adding a food qualifier for one-word or common-word names, and up to 10 threads per restaurant are fetched. Instagram is one call to the official Apify Instagram Hashtag Scraper per search, covering the top 10 frozen restaurants that are not reused or have no Instagram coverage yet (so a reused restaurant gets Instagram once; the search that covered a restaurant keeps it after a restart, so its request stays cached) with one hashtag each (name with spaces removed, plus "bangalore" for one-word or common-word names), captions only, 15 posts per hashtag. A 5-minute timeout, a per-search cap of $0.50 and a total cap of $3.50 apply: the run is charged its most it can cost (posts asked for times the per-post price) before it starts, and Apify is given that as the run's spending limit. Every post found by a restaurant's hashtag becomes a mention of it, with likes, timestamp, hashed owner, tagged place and the scraper's paid-partnership field; S6 decides whether the caption is about it. Coverage is `full` for each hashtag of a finished run, `partial` for a restaurant with posts when the run stopped early, and `none` otherwise (past the top 10, or when Instagram failed, had no token or hit a cap, in which case the run continues on Reddit alone with a note). Actor, build, status and cost are recorded on the run's counts.
- **S6 Clean.** Deterministic and in this order: drop deleted, removed, bot and restaurant-owner content; normalize text (Unicode NFKC, URLs stripped, sentiment emoji kept as tokens, whitespace collapsed) keeping the raw text alongside; deduplicate exact matches by hash and near-duplicates by token-set similarity of at least 90 within a restaurant (shared words and emoji over all of them, so a short comment is not a duplicate of a longer one containing it); tag script and language by Unicode range and small romanized word lists (no translation); flag promos by hashtags, phrases, the scraper's sponsored field, and one account posting near-identical text about several restaurants; resolve entities by alias fuzzy match against the whole frozen list (the longest name wins; a name of several words also matches written as one hashtag or handle, such as #thirdwavecoffee, when it has at least 8 letters), with AI only for ambiguous cases (a short or everyday one-word name written in lower case; 40 per call, at most 3 calls per search, unconfirmed matches excluded as uncertain), splitting a text about several restaurants into several mentions with their relevant sentence and truncated parent context; exclude Instagram posts located outside Bengaluru; drop texts under 4 words; cap at 40 mentions per restaurant using the top by weight plus a seeded random sample (seed 42). Excluded mentions are kept with their reason. Counts before and after each step are recorded on the run.
- **S7 Score.** Mention signals are requested in batches of 25 mentions. Each signal carries the matched restaurant with confidence, language, per-aspect sentiment in [-1, 1] with confidence and evidence span, an overall reading of the same shape (the writer's verdict on the restaurant as a whole: recommending it, calling it the best, overhyped, never again; a bare name in a list, a question, news or an event notice is no verdict), and flags (sarcasm, hedging, second-hand, comparison, promo suspected). Aspects and an overall reading the text does not give are omitted. A mention whose signal came from an older prompt version is read again. Returned ids must match those sent; missing or malformed ones are retried once and then marked failed; an evidence span that is not a substring of the mention's cleaned text is rejected, dropping that reading and keeping the rest of the signal. Every restaurant left with "not enough evidence" for a headline and at least one kept mention gets an evidence summary: 1-3 sentences on what its mentions say (or that none gives an opinion), built only from its 12 most upvoted kept mentions, with every sentence citing mention ids that must exist and belong to that restaurant; a sentence with a bad citation is dropped. In the same calls, every aspect or overall reading with "not enough evidence" that at least one mention gives (of any frozen restaurant, ranked or not) gets an evidence note: one phrase of at most 120 characters on what those opinions say, stating how many people gave them as a digit ("2 people found it overpriced"), built only from that reading's own mentions (at most 8, with their sentiment and evidence span), citing only those mentions; a note with a bad citation, no digit or over the length is dropped. Restaurants are requested 3 per call. Every restaurant with a headline gets an explanation, requested for 3 restaurants per call, 3-6 sentences each (later sentences are dropped), built only from the aspect and overall scores and, for each reading, its 8 weightiest mentions (half positive and half negative where both exist, places one side cannot fill going to the weightiest of the rest), with every sentence citing mention ids that must exist and belong to that restaurant. An explanation is checked whole: an uncited sentence, an unknown or foreign citation, fewer than 3 sentences or no entry rejects it; the rejected ones of a batch are asked for once more in one call, then stored as omitted with the reason, and the panel shows a plain note instead. An explanation is stored with the headline it explains and is shown only while that headline stands; a restaurant whose stored explanation matches its headline, model and prompt version is not asked about again. Scores are written per restaurant as soon as each is done, so a paused run can show partial results.
- **S8 Snapshot.** Aggregation is recomputed for the frozen list and stored on the search as its result snapshot, together with the run summary. The snapshot is what the search shows forever after.

### Scoring

- Display score is `(s + 1) * 5` on a 0-10 scale.
- Aspect score with shrinkage toward neutral: `sum(w_i * s_i) / (k + sum(w_i))` over non-excluded mentions discussing the aspect, with `k = 5`: as if every restaurant also had 5 mentions of neutral weight 1 (5.0 on screen). The overall reading is scored the same way. Neutral rather than a global mean, because a global mean weighted by mentions lets one heavily discussed restaurant set every other restaurant's prior (in the first live run, one restaurant's food-poisoning threads were 56% of all quality evidence and pulled another's quality from 6.8 to 5.3), and a neutral prior does not drift as more restaurants are scored.
- Weight: `w = c_entity * c_sentiment * promo_f * upvote_f * author_f * second_hand_f`, where `c_sentiment` is multiplied by 0.7 when sarcasm or hedging is flagged, `promo_f` is 0 for promos, `upvote_f = min(1 + 0.25 * log2(1 + max(upvotes, 0)), 2.0)`, `author_f = 1 / sqrt(n)` for an author's n mentions of the restaurant, and `second_hand_f = 0.5` for hearsay.
- `n_eff = (sum w)^2 / sum(w^2)`; `n_authors` counts distinct authors with non-zero weight.
- Confidence label: insufficient if `n_eff < 3` or `n_authors < 3`; low if `n_eff < 6`; medium if `n_eff < 15`; high otherwise; a single-platform restaurant needs `n_eff >= 25` for high.
- Headline: quality 0.4, taste 0.4, value 0.2, renormalized over the aspects with sufficient evidence, when at least one has it; otherwise the overall reading's score when that has sufficient evidence; otherwise "not enough evidence". The aspects (or "overall") it is built from are its basis, shown beside it ("taste only", "overall only"). The headline's confidence label is the lowest label in its basis.
- Ranking in tiers: two or more aspects in the basis, then one aspect, then overall only, then "not enough evidence"; within a tier headline descending, tiebreak by `n_eff` summed over the basis, then frozen-list rank. A one-aspect or overall-only score never outranks one built from two or more aspects, because they measure different things. Positive, neutral and negative counts are reported per aspect and for the overall reading.
- Restaurants with "not enough evidence" are shown below the ranked ones with their evidence summary, the number of kept mentions and how many distinct authors gave any reading, never a score.
- An aspect or overall reading with "not enough evidence" shows its evidence note when it has one; otherwise which way its opinions lean (more positive than negative readings: "leans positive"; more negative: "leans negative"; equal and non-zero: "mixed"; otherwise "neutral") and how many distinct authors gave them, or "not discussed" when none did, never a score.
- Parameters are fixed up front and revisited only if split-half reliability is poor.

### AI usage

- Gemini only (model id in settings, default `gemini-3.5-flash-lite`, to be confirmed in AI Studio), temperature 0, JSON output. No fallback model.
- About 44 calls for a new search: 1 check-and-expand, about 5 extraction, 0-5 disambiguation, 0-3 uncertain-match checks in cleaning, about 29 signal batches, about 6 evidence-summary and note batches, about 6 explanation batches. Roughly 9 new searches per day under the daily cap.
- Prompts are versioned files; changing a prompt means adding a new version. Model and prompt version are stored on every AI output and are part of its cache key.
- Prompts state that text may mix English, Hindi and Kannada (native and romanized), ask for sentiment in the original language, sarcasm flags, and untranslated evidence spans.

### Evaluation report

- "Run evaluation" queues one evaluation in the same first-in, first-out queue as searches (its queue place comes from the searches' sequence); a paused evaluation holds the queue and resumes after the cap resets, and asking again while one waits returns that one. It covers every restaurant scored so far, using its kept, scored mentions.
- Split-half reliability: each repeat (20, seeded) shuffles each restaurant's mentions into two halves and scores each half like the headline but with no evidence threshold (the shrunk blend over aspects with any weight, else the overall reading). Reported: the mean Spearman correlation of half scores across restaurants (with its range), and how often two halves agree within 1 point, by mention count (under 6, 6-11, 12-29, 30 or more) and by whether both halves pass the insufficient-evidence threshold.
- Rerun stability: 30 seeded mentions read by the current prompt are read again in signal batches, with the evaluation's id in the cache key, so the AI is asked afresh once (about 2 calls, through the limiter and budget) and not again if the evaluation resumes. Reported: agreement on sentiment direction (positive, neutral, negative) for readings given both times, and on the exact set of aspects.
- Perturbation: without the mentions the AI flagged as suspected promotions, without each restaurant's most upvoted mention, and with one mention per author (the most upvoted). Over the restaurants with a headline, ranked as in the results table with ties broken by name; reported as Kendall tau and top-10 overlap.
- Each report row has its number, a short detail and one plain sentence written from the numbers. The report is stored on the evaluation with the model, prompt version, seed and the restaurant and mention counts.

### External limits

| Service | Internal cap | At cap |
|---|---|---|
| Reddit (official API via PRAW) | 60 requests per minute, honoring rate-limit headers; 5 retries with exponential backoff and jitter on 5xx | Wait inside the run; never rotate accounts, apps or IPs |
| Gemini free tier | 8 requests per minute; 400 requests per day (resets midnight Pacific); on 429 back off 30s, 60s, 120s; on 5xx or a dropped connection retry after 10s, 30s, 60s, each retry counted | Pause the search until the reset |
| Apify free plan | $0.50 per search; $3.50 total; 5-minute timeout | Skip Instagram for the rest of the search; mark coverage |

- Limiters are token buckets per service. Usage counters persist in the database per service and day. Cache keys are a hash of service, model, prompt version and input for AI calls, and the request signature for Reddit and Apify. Failed calls are never cached. Cached responses are reused indefinitely, except S5's Reddit requests, which count as stale after the 7-day reuse window so a restaurant collected again gets fresh data. At most 3 concurrent requests within a run.

### Schema (Postgres, JSON columns as `jsonb`)

- `searches`: id, query, normalized query, status, outcome, stage, counts, variations, status note, resume time, queue timestamps, result snapshot, run summary.
- `search_threads`: which query found which thread for a search.
- `search_frozen`: the frozen list per search with rank and discovery stats (threads, authors, upvotes); insert-only.
- `restaurants`: canonical name, aliases, area, cuisine, common-word flag, last collected time and the search that collected it (so a restarted search does not treat its own collection as reused), Instagram coverage.
- `mentions`: stable id (hash of platform, source id, restaurant and span offset), restaurant, platform, source type, URL, raw and clean text, relevant sentence, parent context, language and script, upvotes, timestamp, salted author hash, flags, exclusion reason, signal, model, prompt version.
- `restaurant_scores`: latest per-restaurant aggregates (per-aspect totals of weights, weighted sentiment, squared weights, authors, platforms and sentiment counts, from which shrunk scores are computed), the evidence summary and evidence notes, and the cited explanation (or the reason it was omitted) with the headline it explains, each with its model and prompt version, used to build snapshots and partial results.
- `evaluations`: status, queue place (shared with searches), status note and resume time, timestamps, report payload.
- `api_cache`, `budget_usage`, `schema_migrations`.

### API contract

- Create a search from a question; returns the search id and whether an existing search was reused.
- List searches for the sidebar (newest first, with status).
- Get one search: status, outcome, stage, counts, queue position, status note, resume time, discovery info, and either partial results or the snapshot.
- Cancel a search; retry a failed search; run a search again.
- Get a restaurant's evidence within a search: aspects, overall reading, evidence summary or explanation with citations, mentions including excluded ones with reasons.
- Start an evaluation; get the latest evaluation report.
- Get status: today's usage against caps per service, model and prompt versions.
- The UI polls the search endpoint every 2 seconds while a search is queued, running or paused.

### Interface

- Left sidebar: "New search" button, past searches newest first with a status marker, and a footer with service usage and the "Run evaluation" entry.
- Main area: the new-search box with example questions; for an active search, the progress card (stage checklist, counts, elapsed time, queue position, fixed free-tier notice, pause or failure note with Retry, Cancel); for a finished search, the results filter, the sortable results table of ranked restaurants, an "Also mentioned" list of the restaurants with not enough evidence and their evidence summaries, the "How were these chosen?" section and the run summary.
- Right-side detail panel for a restaurant: aspect and overall scores with confidence, n_eff and distribution bar; evidence summary with clickable citations when there is no headline; "How is this calculated?" tooltips; explanation with clickable citations; mentions grouped by aspect and sentiment with highlighted evidence spans; platform filter; excluded-mentions toggle with reasons.
- Keyboard navigation, sufficient contrast and labeled controls.

### Demo data

- Four seeded searches: "best food spots in Indiranagar", "best biryani in Bengaluru", "good cafes in Koramangala", "overrated restaurants in Bengaluru", expected to give roughly 50 distinct restaurants.
- Committed demo data holds snippets capped at 500 characters, links and salted author hashes, never full raw dumps.

## Testing Decisions

- Good tests exercise external behavior through public interfaces and assert on outcomes a user or caller can observe (status, snapshot contents, scores, exclusion reasons), never on internal call order or private helpers. A test should survive a refactor that keeps behavior the same.
- **Seam 1, the HTTP API with fake external services.** Tests create a search through the API, drive the worker one step at a time, and read the search back through the API. Reddit, Gemini and Apify clients are replaced by fakes that replay recorded fixtures; time comes from a fake clock. Runs against a disposable Postgres container started with Docker Compose (port 5433, image major version pinned to match the Supabase project, checked in its dashboard), reached through `TEST_DATABASE_URL`; each test run starts from an empty schema, and these tests are skipped when the variable is unset. The test database never touches Supabase. Scenarios:
  - a normal search produces a snapshot with ranked restaurants, citations that resolve, and evidence spans that are substrings of their mentions;
  - an out-of-scope question completes with zero Reddit calls;
  - too little discussion completes as `not_enough_discussion`;
  - an identical question within 7 days returns the existing search;
  - a restaurant scored by an earlier search is reused without new AI calls;
  - two searches run in FIFO order and report queue position;
  - hitting the daily AI cap pauses with partial results and resumes after the fake clock passes the reset;
  - an unexpected Reddit failure sets `failed`, and Retry completes without repeating cached calls;
  - cancel stops the run and keeps partial results;
  - Instagram failure finishes the search with coverage `none`;
  - restarting the worker mid-run resumes from the last completed stage.
- **Seam 2, pure functions, no database or network.**
  - Scoring: mentions with signals to aspect scores, confidence labels, headline, ranking; includes "two glowing mentions do not outrank a well-evidenced restaurant", "one heavily discussed restaurant does not move another's score", the single-platform rule, the ranking tiers (a one-aspect or overall-only headline never outranks a multi-aspect one), and "not enough evidence" sorting last.
  - Cleaning: raw texts to mentions with exclusion reasons; fixtures for sarcasm, a mixed Hindi-Kannada-English comment, a promo post, duplicate reposts, deleted content, a bot, and an out-of-city Instagram post.
  - AI response checking: malformed JSON, missing ids, an evidence span not in the text (for an aspect or the overall reading), and an unknown or foreign citation in an evidence summary or explanation are each rejected with a reason.
  - Rate limiter and budget with a fake clock: throttling, 429 backoff sequence, daily reset at midnight Pacific, spend cap.
- No UI tests, and no tests for individual stages or database helpers beyond what Seam 1 exercises.
- Prior art: none yet; the repository has no code. These tests set the pattern.

## Out of Scope

- Follow-up questions within a search, conversational context, or any AI over a finished search's results.
- Authentication, user accounts, hosting, or any network exposure beyond the local machine.
- Deleting or renaming searches.
- "Mark as wrong" flags on mentions.
- A fallback AI model (Groq or other).
- Instagram comments; more than one Apify call per search; Meta Graph API.
- Secondary aspects (service, ambience, consistency).
- Hand-labeled evaluation set, external rating comparison, weighting ablations, credible intervals.
- Parallel runs, scheduled refresh, multi-city support.
- UI tests.

## Further Notes

- Free-tier Gemini content may be used by Google to improve its products, and Reddit's terms restrict using its content for model training. The README states this; the production path is a paid tier with no data use.
- Scraping Instagram through Apify is not an official API and Instagram's terms restrict automated collection. Public posts only, no login or cookies, small capped runs, authors stored as salted hashes. Disclosed in the README.
- Scores are per restaurant brand, not per branch, so a search about an area can surface opinion from other branches. Discovery favors frequently discussed places by design.
- Gemini's published docs give no free-tier numbers and report occasional 429s below limits; the internal caps sit well under the forum-reported 15 requests per minute and 500 per day, and the model id must be checked in AI Studio before building.
- Supabase free projects pause after inactivity; open the project before the demo. The README explains restoring it and loading the demo data into a fresh project.
- The walkthrough is a recording: start a search on camera, show the progress card, switch to the seeded searches, follow one restaurant's evidence trail, then scoring and trust, evaluation, limits and next steps.
