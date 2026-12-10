# Bengaluru Restaurant Sentiment Pipeline: PRD and Build Plan

> Status: v2, background document. Decisions made after v2 (grilling session) live in [SPEC.md](SPEC.md), which is the source of truth for building; where the two disagree, the spec wins.
> Owner: Muhammed. Target: Luckd take-home assessment, 6-8 hours of build effort.
> Snapshot date for all external limits and prices: 2026-12-10. Re-verify before building (see Appendix B).

## 0. How to use this document

This file is the single source of truth for what to build and why.

- Items tagged **[DECIDED]** are settled. Challenge one only if you find a conflict or a gap.
- Items tagged **[OPEN]** need a human decision. They are collected in Section 11.
- User stories are numbered `US-xx`. Candidate tickets in Section 12 are numbered `S-xx` and reference the stories they cover.
- Domain terms are defined in Section 4. Use them exactly.
- Nothing in this project may call a paid service. Every external dependency runs on a free tier with an enforced cap (Section 6.7).
- Guiding rule: **simple, but it runs correctly end to end.** This is an assessment, not a production system. When in doubt, pick the simpler option that still respects rate limits and keeps the evidence trail.

### 0.1 What changed from v1 [DECIDED]

| Area | v1 | v2 |
|---|---|---|
| How the pipeline runs | Offline, from the terminal, writes a static `results.json` | Triggered from a chat message in the UI; runs as a background job on a small backend |
| UI | Filter box over precomputed data | Claude-style chat: history sidebar, message box, streamed progress, results as the reply |
| Query expansion | 3-5 paraphrases per seed, once | 2 LLM variations of every user query, at run time (3 searches total) |
| Frozen list | One global list of 25-30 restaurants | One frozen list per run (top 15-20 restaurants for that query), stored and immutable |
| Storage | JSONL files plus `results.json` | Supabase Postgres via the session pooler (chats, runs, cache, mentions, scores) |
| Simplifications | MinHash, Groq fallback, six aspects | Simple near-duplicate check, Gemini only (Groq optional), headline aspects only |
| Slowness | Hidden in a batch job | Expected and shown: the chat tells the user it runs on free tiers and may take 10-15 minutes |

## 1. Context

### 1.1 The assignment (summary of the email from Luckd)

Build a small pipeline that collects what people say about restaurants in Bengaluru on Reddit and Instagram and turns it into a score per restaurant.

| ID | Requirement |
|---|---|
| A1 | Collect Reddit posts and comments mentioning restaurants from relevant subreddits (for example r/bangalore). |
| A2 | Collect Instagram public posts, captions and comments about the same restaurants. |
| A3 | Cover at least 20 restaurants. |
| A4 | Use official APIs or publicly available data. Respect each platform's terms and rate limits. |
| A5 | Identify which restaurant each mention refers to, including spelling variants and nicknames. |
| A6 | Score each restaurant on quality, value for money and taste. Other dimensions are optional. |
| A7 | Every score must be backed by evidence: the mentions it came from. |
| A8 | A simple interface that lists restaurants with scores and lets the reviewer open one to see the reasoning and source mentions. |
| A9 | Handle noisy data: sarcasm, mixed Hindi, Kannada and English, promotional or paid posts, duplicates. |
| A10 | Decide when a score is trustworthy when a restaurant has few mentions. |
| A11 | Show how the scores would be checked for correctness. |
| A12 | Interface and code must be clear. |
| D1 | Deliver a repository link with a README covering setup, approach, and what would be done with more time. |
| D2 | Deliver a short walkthrough (5-minute recording or live demo). |
| D3 | Deliver a note on which AI tools were used and where. |
| E1 | A narrow version that works end to end beats a broad half-finished one. Expected effort is 6-8 hours. |

### 1.2 Constraints

- Free tiers only: Reddit free API, Apify free plan ($5 monthly credit), Gemini free tier. Groq free tier is an optional fallback.
- 6-8 hours total. Evaluation is automated only (no hand-labeled set in this version).
- Reproducible: pinned model and prompt versions, fixed random seeds, cached raw responses.
- Slow runs are acceptable. They are explained in the UI and in the README.

## 2. Problem Statement

A reviewer (and later a Luckd teammate) wants to know which Bengaluru restaurants people genuinely like, and why. Opinions are scattered across Reddit threads and Instagram posts, written in English, Hindi, Kannada and mixes of them, full of sarcasm, duplicates and promotional content. Reading it by hand does not scale, and a naive average of sentiment is untrustworthy: a restaurant with two glowing comments can outrank one with three hundred good ones. The user needs to ask a plain question ("best food spots in Indiranagar") and get a ranked, explainable answer in which every number traces to the actual comments behind it, and thin evidence is labeled as thin.

## 3. Solution

A chat application. The user types a question. The backend starts a **run**: a sequential, resumable pipeline of eight stages that executes in the background and streams progress into the chat. When it finishes, the reply is a ranked list of restaurants with scores and confidence badges; clicking one opens its evidence.

Plain deterministic code does most of the work. An LLM is used only where judgment is needed: query variations, restaurant name extraction, ambiguous matches, per-mention aspect sentiment, and a short explanation per restaurant. Aggregation is explainable math (weighted average with shrinkage) that also produces a confidence label.

```
User message ("best food spots in Indiranagar")
 -> S1 Expand query        (1 LLM call: original + 2 variations)
 -> S2 Broad Reddit pass   (3 queries across the subreddits, top 50-60 threads + comments)
 -> S3 Extract names       (LLM, batched; fuzzy merge of variants)
 -> S4 Rank and freeze     (top 15-20 by threads, authors, upvotes; frozen for this run)
 -> S5 Deep collection     (per-restaurant Reddit search + capped Instagram via Apify)
 -> S6 Clean               (deterministic: normalize, dedupe, promo, language, entity resolve, cap)
 -> S7 Score               (LLM per-mention signals, weighted shrinkage, explanations)
 -> S8 Reply               (ranked results posted into the chat; evidence in a detail panel)
```

Restaurants already collected and scored by an earlier run are reused (Section 6.4, S5), so later runs are faster and spend less quota.

## 4. Glossary (use these terms exactly)

- **Chat**: one conversation in the sidebar. Holds the user's messages and the run results posted as replies.
- **Run**: one execution of the pipeline for one user message. Has a status (`queued`, `running`, `paused`, `done`, `failed`) and a current stage.
- **Query variation**: an LLM rewording of the user's message used to widen the broad pass. Two per run.
- **Broad pass**: Stage S2, a Reddit search over the query and its variations to find candidate restaurants.
- **Frozen list**: the ranked, immutable set of 15-20 restaurants a run selects at S4, with aliases and discovery stats. Nothing after S4 may add restaurants to that run.
- **Mention**: one piece of text (Reddit post, Reddit comment, Instagram caption, Instagram comment) judged to refer to one restaurant. A comment about two restaurants yields two mentions.
- **Restaurant (brand level)**: the unit being scored. Branches are recorded but scores are per brand. Restaurants are shared across runs.
- **Alias table**: mapping from canonical restaurant name to spelling variants and nicknames.
- **Aspect**: a scored dimension: quality, taste, value.
- **Mention signal**: the LLM output for one mention: matched restaurant, per-aspect sentiment, confidence, evidence span, flags.
- **Evidence span**: the exact phrase in the mention that justifies an aspect sentiment. Mandatory.
- **Weight (w)**: how much one mention counts toward an aspect score.
- **Effective sample size (n_eff)**: `(sum w)^2 / (sum w^2)`. Counts independent evidence, not raw mentions.
- **Shrinkage**: pulling a restaurant's aspect score toward the global mean when evidence is thin.
- **Confidence label**: high, medium, low, or insufficient, derived from n_eff, distinct authors and platform spread.
- **Excluded mention**: a mention kept in storage with zero weight (promo, duplicate, low-confidence match, capped). Shown in the UI behind a toggle.
- **Instagram coverage**: per restaurant, whether Instagram data is full, partial or none, given the spend cap.

## 5. User Stories

Personas: **R** = reviewer evaluating the submission, **U** = end user of the chat, **D** = developer running the project.

- US-01 (R) I can read the README and start the app (backend and UI) from a clean checkout with documented commands.
- US-02 (U) I can type a question such as "best food spots in Indiranagar" into a chat box and start a run.
- US-03 (U) While a run is in progress I see live progress in the chat: the current stage, counts (threads found, restaurants frozen, mentions scored), and a notice that the app runs on free API tiers and may take 10-15 minutes.
- US-04 (U) If a rate limit or daily quota is hit, the chat says so in plain words, shows partial results if any, and states when the run will resume. No raw error is shown.
- US-05 (U) I can close the tab and come back; the run continues on the server and the chat shows its current state.
- US-06 (U) The sidebar lists my past chats; opening one shows its messages and results without re-running anything.
- US-07 (U) A finished run replies with a ranked list: name, area, cuisine, headline score, quality, taste, value, confidence badge, mention count, Instagram coverage chip. I can sort by any aspect.
- US-08 (U) I can open a restaurant and see each aspect's score, confidence, n_eff and a positive/neutral/negative bar.
- US-09 (U) I can read a short explanation of why the restaurant scored as it did, where every claim cites specific mentions, and clicking a citation scrolls to it.
- US-10 (U) I can see the source mentions behind each aspect, each with platform, link, upvotes or likes, the highlighted evidence phrase, sentiment and weight.
- US-11 (U) I can toggle on excluded mentions and see why each was excluded.
- US-12 (U) Restaurants with too little evidence show "not enough evidence" instead of a number and sort below scored ones.
- US-13 (U) I can hover "How is this calculated?" on any score and get a one-sentence explanation.
- US-14 (U) I can see how a run chose its restaurants: query variations used, threads found, names discovered, and the frozen list with its discovery stats.
- US-15 (U) I can flag any mention as wrong with a reason; flags persist in the browser and export as JSON.
- US-16 (R) I can trigger the automated evaluation from the UI and read its report.
- US-17 (D) The pipeline never exceeds the configured request, token or spend caps, and pauses cleanly when a cap is hit.
- US-18 (D) Repeating a request with unchanged inputs makes zero new external calls (cache hit).
- US-19 (D) Credentials live in environment variables only and are never committed.
- US-20 (R) I can see how the system treats sarcasm, mixed-language text, promotional posts and duplicates, with tests that demonstrate each.
- US-21 (R) With only a database URL (no Reddit, Gemini or Apify keys) I can load the seed data and browse pre-seeded chats with real results.
- US-22 (R) I can read the README's honest list of limitations and its "with more time" plan.

## 6. Implementation Decisions

### 6.1 Principles [DECIDED]

1. Deterministic code first. The LLM is used only for query variations, name extraction, ambiguous entity matching, mention signals and explanations.
2. Discover by mention volume, not positivity, to avoid selection bias.
3. Freeze each run's restaurant list before deep collection.
4. Store raw responses untouched. Everything later is derived and reproducible.
5. Every score decomposes into specific mentions. Unmentioned aspects get no value (never default to neutral).
6. Free-tier limits are a design input: filter first, batch, cache, throttle, checkpoint, resume. A limit is a pause, never a crash.
7. Slowness is shown honestly to the user, not hidden.
8. Be explicit about weaknesses in the README.

### 6.2 Tech stack and repo layout [DECIDED]

- **Backend and pipeline**: Python 3.11+, FastAPI, Uvicorn. Libraries: `praw`, `apify-client`, `google-genai`, `pydantic`, `rapidfuzz`, `pyyaml`, `tenacity`, `pytest`. Optional: `groq`.
- **Storage**: Supabase Postgres, used as plain Postgres through `psycopg` 3 with `psycopg_pool` (small pool, max 5). No ORM, no `supabase-py`. Schema lives in versioned SQL files under `backend/migrations/`.
  - **Connection**: the Supavisor **session pooler** URL (`postgresql://postgres.<project-ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres`), stored as `DATABASE_URL`. The direct connection (`db.<project-ref>.supabase.co`) is IPv6-only on the free plan and fails on IPv4-only networks; the shared pooler is IPv4. Session mode (port 5432) is chosen over transaction mode (port 6543) because the backend is a long-lived process and transaction mode does not support prepared statements. Copy the exact host from the dashboard's Connect panel.
- **Background jobs**: one worker thread in the backend process runs one run at a time from a queue. Run state is persisted after every stage, so a restart resumes the run.
- **Progress**: Server-Sent Events (`GET /runs/{id}/events`); the UI falls back to polling `GET /runs/{id}`.
- **UI**: React + Vite + TypeScript. Vitest for pure logic.
- Pin dependencies (`uv.lock` or `requirements.lock`, and `package-lock.json`).

```
README.md
docs/PRD.md
.env.example
backend/
  app.py                 FastAPI routes
  worker.py              run queue and stage runner
  config/ settings.yaml  (caps, weights, thresholds, subreddits)
  config/prompts/ expand_query.v1.md extract_names.v1.md disambiguate.v1.md mention_signal.v1.md explain.v1.md
  core/ db.py ratelimit.py budget.py cache.py schema.py
  clients/ reddit.py instagram.py llm.py
  stages/ s1_expand.py s2_broad.py s3_extract.py s4_freeze.py s5_collect.py s6_clean.py s7_score.py s8_reply.py
  eval/ evaluate.py
  migrations/ 001_init.sql ...
data/ seed.sql (committed demo data, loaded into Supabase)
tests/
ui/ (Vite app)
```

### 6.3 API [DECIDED]

| Method and path | Purpose |
|---|---|
| `POST /chats` | Create a chat |
| `GET /chats` | List chats for the sidebar |
| `GET /chats/{id}` | Messages and run results for one chat |
| `POST /chats/{id}/messages` | Post a user message; creates and queues a run; returns `run_id` |
| `GET /runs/{id}` | Run status, stage, counts, partial results |
| `GET /runs/{id}/events` | SSE stream of progress events |
| `GET /restaurants/{id}` | Detail: aspects, explanation, mentions (with excluded) |
| `POST /eval` | Start the evaluation; `GET /eval/latest` returns the report |
| `GET /status` | Budget usage per service, models, prompt versions |

### 6.4 Data model [DECIDED]

Postgres tables in Supabase (columns abbreviated; JSON columns are `jsonb`):

- `chats(id, title, created_at)`
- `messages(id, chat_id, role user|assistant, text, run_id, created_at)`
- `runs(id, chat_id, query, variations_json, status, stage, counts_json, error_note, resume_at, created_at, finished_at)`
- `run_frozen(run_id, restaurant_id, rank, threads, authors, upvotes)`: the frozen list, insert-only.
- `restaurants(id, canonical_name, aliases_json, area, cuisine, last_collected_at, last_scored_at)`
- `mentions(mention_id, restaurant_id, platform, source_type, url, text_raw, text_clean, relevant_sentence, parent_context, language, upvotes, timestamp, author_hash, flags_json, exclusion_reason, signal_json, model, prompt_version)`
- `scores(restaurant_id, aspect, score_0_10, confidence, n_eff, n_mentions, n_authors, dist_json, computed_at)`
- `explanations(restaurant_id, text, citations_json, model, prompt_version)`
- `cache(key, service, response_json, created_at)`
- `budget(service, day, requests, tokens, spend_usd)`

`mention_id` = stable hash of platform + source id + restaurant_id + span offset. `author_hash` = salted hash, never the raw handle. `exclusion_reason` is null or one of `promo`, `duplicate`, `low_confidence_match`, `no_opinion`, `capped`, `not_bengaluru`.

### 6.5 Stage specifications [DECIDED]

All caps live in `settings.yaml`. Each stage writes its output to the database and updates `runs.stage` and `runs.counts_json` before the next stage starts, so a run resumes from the last completed stage.

**S1 Expand query**
- One LLM call returns two variations of the user's message (different wording, same intent; keep the area). Cached by the normalized query text.
- Progress: "Searching 3 variations of your question".

**S2 Broad pass (Reddit)**
- Search the query and both variations across the configured subreddits in one multi-subreddit request each (`r/bangalore+bengaluru+BangaloreFood+indiafood`, verify names at build time). `sort=relevance`, `time_filter=all`.
- Merge and dedupe threads by id, keep the top 50-60 by search rank, fetch each thread with top-level comments (`replace_more` limited to 2).
- Record which query found which thread.
- About 65 Reddit requests, 1-2 minutes.

**S3 Extract names**
- Batched LLM calls over thread titles, bodies and comments (about 10-15 calls). Output: restaurant names with optional branch or area.
- Fuzzy-merge variants with `rapidfuzz` against the run's candidates and against existing `restaurants` rows; LLM disambiguation only for ambiguous merges. Reject dishes and generic words.
- Test: "Meghana", "Meghana's", "Meghana Foods" resolve to one restaurant; a dish name does not become a restaurant.

**S4 Rank and freeze**
- Rank by distinct threads, then distinct authors, then total upvotes. Qualify at 2 threads and 2 authors; take the top 15-20 (`freeze_size`, default 18).
- Write `run_frozen` rows. Insert-only: the list for a run never changes after this point.
- Progress: "Found 112 names, froze the top 18: Truffles, Toit, ..."
- If fewer than 5 restaurants qualify, the run replies with what it found and says the query was too narrow.

**S5 Deep collection**
- **Reuse first**: if a frozen restaurant was collected less than `reuse_days` (default 7) ago, skip collection and scoring for it and reuse its stored mentions and scores.
- **Reddit**: per restaurant, search the exact name in quotes across the subreddits (one multi-subreddit request per name or alias, max 2). For names that are common words (Toit, Social, Third Wave), add a food qualifier ("Social pub"). Fetch up to 10 threads per restaurant with `replace_more` limited to 4.
- **Instagram (optional, capped)**: Apify's official Instagram Scraper, hashtag and search terms from the name. Public data only, no login or cookies. Cap 20 results per restaurant and `$0.50` per run; total spend cap `$3.50`. When a cap is hit, mark the rest `instagram_coverage = partial` or `none` and continue. The pipeline works with Instagram absent.
- About 200 Reddit requests for 18 new restaurants, 3-4 minutes.

**S6 Clean** (deterministic, in this order)
1. Drop `[deleted]` and `[removed]` text, AutoModerator and known bots, and posts by the restaurant's own account when identifiable.
2. Normalize: unicode NFKC, strip URLs, keep sentiment-bearing emoji as tokens, collapse whitespace. Keep raw beside clean.
3. Dedupe: exact hash on normalized text, then near-duplicates by token-set similarity (`rapidfuzz.token_set_ratio >= 90`) within a restaurant. Keep one, mark others `duplicate`.
4. Language and script tag: script by Unicode range (Devanagari, Kannada, Latin); romanized Hindi or Kannada by small word lists. The LLM confirms in S7. Do not translate.
5. Promo flags: `#ad`, `#sponsored`, `#collab`, `#paidpartnership`; "use code", "% off", "link in bio", "DM for"; the scraper's sponsored field; one account posting near-identical text about several restaurants.
6. Entity resolution: alias fuzzy match first; LLM only for ambiguous cases. One comment about several restaurants yields several mentions, each with its relevant sentence and truncated parent context.
7. Bengaluru check: exclude Instagram posts whose location is outside Bengaluru (`not_bengaluru`); otherwise the LLM may set `low_confidence_match`.
8. Filter and cap: drop texts under 4 words or with no opinion; cap at 40 mentions per restaurant, top by weight plus a seeded random sample (seed 42). Removed ones get `capped`.
- Counts before and after each step are stored in `runs.counts_json`.

**S7 Score** (formulas in 6.6, LLM rules in 6.7)
- Per-mention signals in batches of 15 (about 50 calls for 18 new restaurants, 6-8 minutes at 8 requests per minute).
- Aggregate, label confidence, compute headline, rank.
- One explanation per restaurant with citation validation.
- Results are written per restaurant as soon as each is scored, so partial results can be shown if the run pauses.

**S8 Reply**
- Post an assistant message to the chat with the ranked frozen list, linking each restaurant to its detail panel, plus a one-line run summary (time taken, LLM calls, Reddit requests, restaurants reused).

**Expected time for a new run**: 12-15 minutes. A run where most restaurants are reused: 2-4 minutes.

### 6.6 Scoring specification [DECIDED]

- Sentiment `s` in [-1, 1] per mention per aspect. Display score = `(s + 1) * 5`, giving 0-10.
- Aspect score: `score = (k * mu_a + sum(w_i * s_i)) / (k + sum(w_i))` over the restaurant's non-excluded mentions that discuss aspect a. `mu_a` is the global weighted mean for aspect a across all scored restaurants. `k` = 5 (config).
- Weight: `w = c_entity * c_sentiment * promo_f * upvote_f * author_f * second_hand_f`
  - `c_entity` = match confidence; `c_sentiment` = LLM confidence, multiplied by 0.7 when sarcasm or hedging is flagged.
  - `promo_f` = 0 if promo, else 1.
  - `upvote_f` = `min(1 + 0.25 * log2(1 + max(upvotes, 0)), 2.0)`.
  - `author_f` = `1 / sqrt(n)` where n is that author's mention count for this restaurant.
  - `second_hand_f` = 0.5 for hearsay.
- `n_eff = (sum w)^2 / sum(w^2)`; `n_authors` = distinct authors with non-zero weight.
- Confidence: insufficient if `n_eff < 3` or `n_authors < 3`; low if `n_eff < 6`; medium if `n_eff < 15`; high otherwise. Single-platform restaurants cannot be high unless `n_eff >= 25`.
- Headline = quality 0.4, taste 0.4, value 0.2, renormalized over aspects with sufficient evidence. Fewer than two sufficient headline aspects means "not enough evidence".
- Ranking: headline descending, tiebreak by `n_eff`; insufficient last.
- Distribution (positive, neutral, negative counts) reported per aspect.

### 6.7 LLM usage [DECIDED; model id [OPEN] Q2]

- **Model**: Gemini Flash-Lite (whichever version AI Studio lists), temperature 0, JSON output. Optional fallback: Groq `openai/gpt-oss-120b` with batches of 5, recorded on the run when used. Model and prompt version are stored on every output and are part of the cache key.
- **Calls per new run**: 1 expansion, 10-15 extraction, 0-5 disambiguation, about 50 signals, about 18 explanations. Total about 80-90.
- **Batching**: 15 mentions per call. Validate that returned ids match those sent; retry only missing ones once, then mark `llm_failed`.
- **Mention signal JSON**: `mention_id`, `restaurant_match {restaurant_id|null, confidence}`, `language`, `aspects[{aspect, sentiment, confidence, evidence_span}]`, `flags {sarcasm, hedging, second_hand, comparison, promo_suspected}`. Unmentioned aspects omitted. `evidence_span` must be a substring of the mention text; reject otherwise.
- **Explanation**: 3-6 sentences, each claim tagged with mention ids, built only from aspect scores and the top 8 mentions per aspect. A validator rejects ids that do not exist or do not belong to the restaurant.
- **Language**: the prompt states text may mix English, Hindi and Kannada (native and romanized), asks for sentiment in the original language, sarcasm flags, and untranslated evidence spans.

### 6.8 External services, limits and caps [DECIDED]

| Service | Published limit (snapshot) | Internal cap | Behavior at cap |
|---|---|---|---|
| Reddit Data API (OAuth, PRAW) | 100 queries per minute per client, averaged over 10 minutes. Approval required under the Responsible Builder Policy. | 60 requests per minute; honor `X-Ratelimit-*`; 5 retries with backoff and jitter | Wait for reset inside the run; never rotate accounts, apps or IPs |
| Apify free plan | $5 monthly credit; Instagram Scraper about $2.70 per 1,000 results | $0.50 per run; $3.50 total; 20 results per restaurant | Skip Instagram for the rest of the run; mark coverage |
| Gemini Flash-Lite (free) | 10 requests per minute, 250K tokens per minute, 500 per day (resets midnight Pacific) | 8 per minute; 400 per day | Pause the run, show partial results, set `resume_at` to the reset time; the worker resumes it then |
| Groq free (optional) | `openai/gpt-oss-120b`: 30 per minute, 1K per day, 8K tokens per minute | 20 per minute; 6K tokens per minute | Same as Gemini |

Mechanics (`core/ratelimit.py`, `core/budget.py`, `core/cache.py`):
- Token-bucket limiter per service, honoring `Retry-After` and rate-limit headers. Short waits (under 2 minutes) happen inside the run and are reported as "waiting for rate limit".
- Persistent counters in the `budget` table. Exceeding a daily or spend cap raises `BudgetExceeded`; the worker catches it, sets the run to `paused` with a plain-language note, and never surfaces a stack trace to the UI.
- Cache keyed by `sha256(service, model, prompt_version, input)` for LLM calls and by request signature for Reddit and Apify. Failures are not cached.
- One run at a time; at most 3 concurrent requests inside a run, never above the limiter's rate.

### 6.9 Interface specification [DECIDED]

React + Vite + TypeScript, Claude-style layout.

- **Left sidebar**: "New chat" button and the list of past chats (from `GET /chats`), newest first, each titled by its first message. A small footer shows budget usage from `GET /status`.
- **Main panel (chat)**: messages in a column; message box at the bottom with example prompts on an empty chat ("best food spots in Indiranagar", "good biryani in Koramangala", "overrated cafes").
- **Run progress message**: while a run is active, the assistant message is a live progress card:
  - a stage checklist (expand, broad pass, extract, freeze, collect, clean, score, reply) with the current one highlighted;
  - counts as they arrive (threads, names found, restaurants frozen, mentions scored x/y);
  - a fixed notice: "This app runs on free API tiers with strict rate limits, so a new search can take 10-15 minutes. You can leave this page and come back; the search keeps running.";
  - when waiting or paused: the reason in plain words and the expected resume time.
- **Result message**: the ranked list as a table (name, area, cuisine, headline, quality, taste, value, confidence badge, mentions, Instagram chip), sortable by any column. Insufficient evidence shows "not enough evidence" and sorts last. A "How were these chosen?" expander shows the variations, thread count, names found and the frozen list with discovery stats.
- **Detail panel** (right side, opens on click): per-aspect score with confidence, n_eff and a pos/neu/neg bar; "How is this calculated?" tooltip; explanation with clickable citations; mentions grouped by aspect and sentiment with platform, link, upvotes, language, highlighted evidence, weight; platform filter; toggle for excluded mentions with reasons; "Mark as wrong" button (localStorage, export as JSON).
- **Evaluation**: a "Run evaluation" item in the sidebar footer that opens the latest report.
- Basic accessibility: keyboard navigation, contrast, labeled controls.

### 6.10 Compliance and data handling [DECIDED; repo visibility [OPEN] Q3]

- Reddit: official API only, within the approved use. No rotation of accounts, apps or IPs. No profiles of individuals. Content used for analysis only, not training.
- Instagram: Apify scraping of public data is not an official API, and Instagram's terms restrict automated collection. Disclosed in the README. Public posts only; small, capped runs; authors stored as salted hashes. Production path is the Meta Graph API.
- Repo: commit code, config, migrations and `data/seed.sql` holding a few completed demo chats with snippets capped at 500 characters plus links. Do not commit full raw dumps.
- Secrets in `.env` (`DATABASE_URL`, `REDDIT_CLIENT_ID`, `REDDIT_CLIENT_SECRET`, `REDDIT_USER_AGENT`, `APIFY_TOKEN`, `GEMINI_API_KEY`, `GROQ_API_KEY`, `AUTHOR_HASH_SALT`). `.env.example` committed; `.env` gitignored.

## 7. Risks and mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Reddit API approval is slow or denied | No live runs | Apply on day one; use an existing app if available; the seeded demo data keeps the UI usable; documented in README. See Q1. |
| A new run takes 12-15 minutes | Reviewer impatience | Progress card with an honest notice; cross-run reuse; pre-seeded chats for instant browsing; one live run in the walkthrough. |
| Gemini daily quota runs out mid-run | Incomplete results | Pause with partial results and `resume_at`; about 4-5 new runs per day fit the 400-call cap. |
| Location drift (name search returns other branches) | Scores not specific to the queried area | Scores are brand level by design; the reply says "restaurants discussed for this query"; stated in README. |
| Names that are common words (Social, Toit) | Noisy mentions | Quoted search plus food qualifier; entity resolution sets `low_confidence_match`. |
| Discovery favors popular places | Bias toward famous brands | Intended (volume, not positivity); stated in README. |
| Apify actor changes or Instagram is mostly promo | Little useful Instagram data | Pilot first; caps; promo weight 0; pipeline works Reddit-only. |
| LLM returns malformed or hallucinated JSON | Bad scores | Schema validation, id matching, evidence-span substring check, retry missing only. |
| Supabase free project pauses after a period of inactivity, or the network is IPv4-only | Backend cannot connect during review | Session pooler URL (IPv4); open the project before the demo; README explains how to restore a paused project and how to load `seed.sql` into a fresh one. |
| Time overrun | Incomplete submission | Cut order: Instagram, UI polish, explanations. Never cut caching, caps, the evidence trail or the evaluation. |

## 8. Testing and Evaluation [DECIDED]

### 8.1 Unit and contract tests (`pytest`, no live calls)
- Normalization, dedupe, promo rules, alias and fuzzy matching, language tagging, bot and deleted filters.
- Weight function, shrinkage, n_eff, confidence thresholds, headline blend, ranking and the insufficient-evidence rule. A two-glowing-mention restaurant must not outrank a well-evidenced one.
- Rate limiter with a fake clock; `BudgetExceeded` puts the run in `paused`, not `failed`; cache hit means zero calls; a run resumes from its last completed stage after a simulated crash.
- LLM client with recorded fixtures: valid, malformed, missing-id, hallucinated-span.
- Citation validator.
- Fixtures for sarcasm, a mixed-language comment, a promo post and duplicate reposts with expected outcomes (US-20).
- UI (Vitest): result sorting, progress-event reducer, flag export.

### 8.2 Automated evaluation (triggered from the UI, stored in the database)
1. **Split-half reliability**: split each scored restaurant's mentions in two (seeded, 20 repeats), score each half, report Spearman correlation and agreement by mention count. Pure math, no LLM calls.
2. **Rerun stability**: re-score a sample of 30 mentions with the cache bypassed and report agreement on sentiment sign and aspect set (about 2 LLM calls).
3. **Perturbation**: remove promos, remove the top-upvoted mention, cap one mention per author; report Kendall tau and top-10 overlap. No LLM calls.
- No hand-labeled ground truth or external ratings in this version; stated in the README.

## 9. Out of scope (README "with more time")

- Hand-labeled evaluation set with accuracy by language and sarcasm/promo precision and recall.
- Google Maps rating correlation; ablation of weighting choices; credible intervals.
- Secondary aspects (service, ambience, consistency).
- MinHash dedupe at scale; parallel runs; user accounts; server-side flag storage.
- Meta Graph API; larger Instagram volume; scheduled refresh; multi-city.

## 10. README outline and submission checklist

README: overview and screenshot; setup (clone, `.env`, start backend, start UI, load `seed.sql` into Supabase and browse without API keys); approach (diagram, stages, the per-run frozen list); why a search takes 10-15 minutes (free-tier limits table, call counts, reuse); scoring in one page; noisy data handling; trust with few mentions; evaluation results; compliance; limitations; with more time; AI tools note.

Checklist:
- [ ] Repository link; README matches what was actually run.
- [ ] 5-minute walkthrough: problem, start a live query and show the progress card, open a pre-seeded chat, one restaurant's evidence trail, scoring and trust, evaluation, limits, next steps.
- [ ] AI tools note.
- [ ] `.env.example` present, no secrets committed.
- [ ] `seed.sql` lets a reviewer browse results with only a database URL.
- [ ] At least 20 distinct restaurants across the seeded chats (A3).

## 11. Open questions

- Q1 [OPEN] Do you have Reddit API credentials or an approved app?
- Q2 [OPEN] Which Gemini Flash-Lite model id does AI Studio list?
- Q3 [OPEN] Public or private repo?
- Q4 [OPEN] Confirm the subreddit set.
- Q5 [OPEN] Instagram query method after the pilot: hashtags, search terms, or both?
- Q6 [OPEN] Walkthrough: recording or live demo?

Resolved in v2: language is Python plus TypeScript UI; the query box runs the pipeline (not a filter); credible intervals are out of scope; parameters (`k`, thresholds, weights) are fixed up front and only revisited if split-half results are poor.

## 12. Candidate vertical slices

**HITL** = needs a human (credentials, review). **AFK** = an agent can complete it unattended.

**S-00 Walking skeleton** (AFK). Covers US-01, US-02, US-03, US-06, US-07.
FastAPI app, Supabase schema migration, worker thread, stub stages that sleep and emit progress, SSE stream, React chat with sidebar, progress card and result table on fixture data.
Acceptance: posting a message creates a run, the progress card advances through all eight stages, the result table appears, and the chat shows up in the sidebar after a reload.

**S-01 Limits, budget, cache, resume** (AFK). Depends on S-00. Covers US-04, US-05, US-17, US-18.
Acceptance: fake-clock limiter test; `BudgetExceeded` pauses the run with a plain note and `resume_at`; cache hit makes zero calls; killing the backend mid-run and restarting resumes from the last stage.

**S-02 LLM client and S1 expansion** (HITL: key). Depends on S-01.
Acceptance: fixtures for malformed, missing-id and hallucinated-span responses; a real query returns two variations; second run is a cache hit.

**S-03 Reddit client and S2 broad pass** (HITL: credentials). Depends on S-01. Covers A1.
Acceptance: a real query fetches 50-60 threads within 60 requests per minute; query-to-thread mapping stored.

**S-04 S3 extract and S4 freeze** (AFK). Depends on S-02, S-03. Covers US-14, A5.
Acceptance: variant-merge and dish-rejection fixtures pass; frozen list written once and immutable; "How were these chosen?" data available.

**S-05 S5 deep collection with reuse** (AFK). Depends on S-04.
Acceptance: quoted per-name search with qualifier for common-word names; a restaurant collected within `reuse_days` is skipped.

**S-06 S6 cleaning** (AFK; can start on fixtures after S-00). Covers US-11, US-20, A9.
Acceptance: unit test per rule; step counts recorded; excluded mentions kept with reasons; cap of 40 enforced.

**S-07 S7 scoring and explanations** (AFK). Depends on S-02, S-06. Covers US-08, US-09, US-12, US-13, A6, A7, A10.
Acceptance: math tests; every aspect sentiment has a valid evidence span; citation validator; partial results written per restaurant.

**S-08 UI detail panel and flags** (AFK). Depends on S-07. Covers US-08 to US-15.
Acceptance: citations scroll to mentions; excluded toggle; tooltips; flags persist and export.

**S-09 Instagram pilot and capped collection** (HITL: Apify token). Depends on S-05. Covers A2.
Acceptance: pilot on 2 restaurants; per-run and total caps honored; coverage chip correct; runs work without Instagram.

**S-10 Evaluation** (AFK). Depends on S-07. Covers US-16, A11.
Acceptance: report with split-half, rerun stability and perturbation; triggered from the UI.

**S-11 Seed data, README, walkthrough** (HITL). Depends on all. Covers US-01, US-21, US-22.
Acceptance: 3-4 completed demo chats in `seed.sql` covering at least 20 restaurants; clean checkout runs without keys; checklist complete.

## 13. Time budget (6-8 hours)

| Slices | Time |
|---|---|
| S-00, S-01 | 1.5 h |
| S-02, S-03, S-04 | 1.5 h |
| S-05, S-06 | 1.5 h |
| S-07 | 1.0 h |
| S-08, S-10 | 1.0 h |
| S-09, S-11 | 1.0 h |

Start Reddit app approval and the Apify pilot first; they are waiting steps. Seeding demo chats consumes Gemini quota, so plan the seeding runs across two days if needed.

## Appendix A. Requirements traceability

| Requirement | Addressed in | Slices |
|---|---|---|
| A1 Reddit | 6.5 S2, S5 | S-03, S-05 |
| A2 Instagram | 6.5 S5, 6.8, 6.10 | S-09 |
| A3 At least 20 restaurants | 6.5 S4, 10 | S-04, S-11 |
| A4 APIs, terms, rate limits | 6.8, 6.10 | S-01, S-03, S-09 |
| A5 Entity resolution | 6.5 S3, S6 | S-04, S-06 |
| A6 Aspect scores | 6.6, 6.7 | S-07 |
| A7 Evidence | 6.4, 6.7, 6.9 | S-07, S-08 |
| A8 Interface | 6.9 | S-00, S-08 |
| A9 Noisy data | 6.5 S6, 6.7, 8.1 | S-06, S-07 |
| A10 Few-mention trust | 6.6 | S-07 |
| A11 Checking scores | 8.2 | S-10 |
| A12 Clarity | 6.2, 8.1 | all |
| D1-D3 | 10 | S-11 |
| E1 Narrow and complete | 7, 13 | S-00 first |

## Appendix B. Sources and snapshot dates (re-verify before building)

- Reddit Data API: 100 queries per minute per OAuth client ID averaged over 10 minutes; approval required under the Responsible Builder Policy. Confirm in Reddit's developer documentation.
- Apify: free plan with $5 monthly credit; official Instagram Scraper about $2.70 per 1,000 results. Confirm in the pilot.
- Gemini API free tier: 10 RPM, 250K TPM, 500 RPD for Flash-Lite, confirmed against the project's AI Studio page on 2026-12-10.
- Groq: console.groq.com/docs/rate-limits; check the account limits page.
