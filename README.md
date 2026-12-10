# Bengaluru Restaurant Search

Ask a question like *"best food spots in Indiranagar"*. The app reads what people say about it on Reddit and Instagram and scores each restaurant on **quality, taste and value**. Every number links back to the comments it came from.

A search is not a lookup in data collected beforehand. Each one runs the whole pipeline in the background:

1. find the threads where people discuss the question;
2. extract the restaurants named in them and freeze the most-discussed ones;
3. collect evidence for each frozen restaurant;
4. clean that evidence;
5. read every mention for sentiment;
6. combine the readings into scores with confidence labels and cited explanations.

All of it runs on **free tiers** (Reddit API, Gemini, Apify), so the limits shaped the design from the start rather than being worked around at the end.

| | |
|---|---|
| **Stack** | Python 3.12 + FastAPI · React + Vite + TypeScript + Tailwind · Supabase Postgres (raw SQL through `psycopg` 3, no ORM) |
| **AI** | Gemini (`gemini-3.5-flash-lite`), temperature 0, JSON output, used only where a judgment on language is needed ([see below](#3-where-ai-is-used-and-where-it-is-not)) |
| **Tests** | 217 tests, no live API calls, against a throwaway Postgres in Docker |
| **Design docs** | [docs/SPEC.md](docs/SPEC.md) (source of truth) · [GLOSSARY.md](GLOSSARY.md) · [ADR 0001](docs/adr/0001-searches-run-the-pipeline-on-demand.md) · [build tickets](docs/tickets/) with implementation notes and live-run findings |

---

## Contents

1. [How the brief is covered](#how-the-brief-is-covered)
2. [Setup and run](#setup-and-run)
3. [How a search works](#how-a-search-works)
4. [Engineering decisions and trade-offs](#engineering-decisions-and-trade-offs)
5. [Scoring and trust](#scoring-and-trust)
6. [Noisy data](#noisy-data)
7. [Why a search takes 10-15 minutes](#why-a-search-takes-10-15-minutes)
8. [Evaluation: how the scores are checked](#evaluation-how-the-scores-are-checked)
9. [Testing](#testing)
10. [Compliance and data handling](#compliance-and-data-handling)
11. [Limitations](#limitations)
12. [With more time](#with-more-time)
13. [Repository map](#repository-map)
14. [AI tools used](#ai-tools-used)

---

## How the brief is covered

| Requirement | How it is met |
|---|---|
| Reddit posts and comments | Official Reddit API (PRAW, app-only OAuth) across r/bangalore, r/bengaluru and r/bangalorefoodies. One broad pass per search, then searches by restaurant name. |
| Instagram public posts | One capped run per search of the Apify Instagram Hashtag Scraper: captions of public posts, no login. Comments are left out (see [Limitations](#limitations)). |
| At least 20 restaurants | Each search freezes the 18 most-discussed restaurants for that question; the database holds 33 restaurants from the live runs so far. |
| Which restaurant a mention refers to | Fuzzy merging of spelling variants, aliases and nicknames, a longest-match rule ("Subko" in "Ajji House by Subko" counts for Ajji House), and names written as hashtags or handles (`#thirdwavecoffee`). The AI is asked only about ambiguous pairs. |
| Quality, value and taste | Each mention is read separately for each aspect, plus an overall verdict. The per-mention readings are combined with weighting and shrinkage. |
| Every score backed by evidence | Every evidence span is checked to be an exact substring of its mention, and every explanation sentence must cite mentions of that restaurant. The evidence panel shows each source with a link and the span highlighted. |
| Noisy data | Sarcasm, mixed English, Hindi and Kannada (native script and romanized), promos, duplicates, bots, owners' own accounts and other cities. See [Noisy data](#noisy-data). |
| Trusting scores with few mentions | Shrinkage toward neutral, an effective mention count (n_eff), a count of distinct authors, confidence labels, and "not enough evidence" instead of a number. |
| Showing the scores are correct | A **Run evaluation** action that measures split-half reliability, rerun stability and how the ranking holds up when evidence is removed. Results are in [Evaluation](#evaluation-how-the-scores-are-checked). |
| Clear interface | A layout like Claude's: a sidebar of searches, a progress card, a sortable results table and an evidence panel. |

---

## Setup and run

### Requirements

- [uv](https://docs.astral.sh/uv/) (installs Python 3.12 for you)
- Node.js 20+ and npm
- A free [Supabase](https://supabase.com/) project
- Docker (only for running the tests)

### Setup

```bash
cp .env.example .env
```

In `.env`:

- **`DATABASE_URL`**: your Supabase **session pooler** URL. In the Supabase dashboard, open **Connect**, choose **Session pooler** and copy the URI (port 5432).
  - Use the pooler, not the direct connection: the direct host is IPv6-only on the free plan and fails on IPv4 networks.
  - Avoid the transaction pooler (port 6543): it breaks prepared statements.
- **`REDDIT_CLIENT_ID`** and **`REDDIT_CLIENT_SECRET`**: create a "script" app at https://www.reddit.com/prefs/apps and copy its id and secret.
- **`REDDIT_USER_AGENT`**: a string that names you, as Reddit asks (for example `windows:bengaluru-restaurant-search:0.1 (by /u/yourname)`).
- **`GEMINI_API_KEY`**: a key from Google AI Studio.
- **`APIFY_TOKEN`**: optional. Without it, searches run on Reddit alone and Instagram coverage shows as `none`.
- **`AUTHOR_HASH_SALT`**: any long random string. Author handles are stored only as salted hashes.

```bash
uv sync
cd ui && npm install
```

Optionally, check that the subreddits in [backend/config/settings.yaml](backend/config/settings.yaml) still exist:

```bash
uv run python -m backend.reddit.verify_subreddits
```

### Run

Two terminals:

```bash
# 1. Backend API and background worker on http://127.0.0.1:8000
uv run python -m backend
```

```bash
# 2. UI on http://127.0.0.1:5180
cd ui && npm run dev
```

Open http://127.0.0.1:5180.

- The backend creates its database tables on startup (ordered, idempotent migrations in [backend/migrations/](backend/migrations/)).
- Both servers listen on localhost only, so nobody else on the network can spend your quotas.
- Supabase pauses free projects after a period of inactivity. If the backend cannot connect, restore the project from the Supabase dashboard.

### Tests

The tests run against a throwaway Postgres in Docker, never against Supabase.

```bash
docker compose up -d --wait
uv run pytest
uv run ruff check
```

`TEST_DATABASE_URL` in `.env` must point at the local Docker database (the default in `.env.example`). The tests refuse any other host, because they reset the schema.

---

## How a search works

```mermaid
flowchart LR
    Q[Question] --> S1[S1 Check and expand<br/>1 AI call]
    S1 -->|out of scope| X[Polite reply,<br/>0 Reddit calls]
    S1 --> S2[S2 Broad pass<br/>3 Reddit searches, top 60 threads]
    S2 --> S3[S3 Extract names<br/>~5 AI calls + fuzzy merge]
    S3 --> S4[S4 Rank and freeze<br/>top 18 by discussion volume]
    S4 --> S5[S5 Deep collection<br/>Reddit by name + 1 Instagram run]
    S5 --> S6[S6 Clean<br/>rules; AI only for ambiguous matches]
    S6 --> S7[S7 Score<br/>AI reads mentions; math combines]
    S7 --> S8[S8 Snapshot<br/>stored forever]
```

| Stage | What happens |
|---|---|
| **S1 Check and expand** | One AI call decides whether the question is about food in Bengaluru and rewords it two ways. An out-of-scope question ("best pizza in Mumbai") gets a polite reply and costs nothing more. |
| **S2 Broad pass** | The question and both rewordings are each searched once across the subreddits. Threads are merged and deduplicated, and the top 60 are fetched with their top-level comments. |
| **S3 Extract names** | The AI reads the thread text in batches of about 35K tokens and lists the restaurants named. Each name must cite a post or comment that actually contains it; a citation that does not is dropped. Spellings are merged by fuzzy matching, and only ambiguous pairs go to the AI. |
| **S4 Rank and freeze** | Restaurants are ranked by distinct threads, then distinct authors, then upvotes, and the top 18 are frozen. Selection is by **how much people discuss a place, not how positively**, so the list is not biased toward the answer. The frozen list is insert-only: a database trigger rejects any update or delete. |
| **S5 Deep collection** | Each frozen restaurant is searched on Reddit by its quoted name, and one Apify run covers the top 10 by hashtag. A restaurant collected by any search in the last 7 days is reused, with no new calls. |
| **S6 Clean** | Deterministic rules run in a fixed order and record counts before and after each step. Nothing is deleted: every excluded mention keeps its reason, and the UI can show it. |
| **S7 Score** | The AI reads 25 mentions per call and returns, per aspect, a sentiment in [-1, 1], a confidence, an exact evidence span and flags (sarcasm, hedging, hearsay, promo). Plain arithmetic then turns the readings into scores. Ranked restaurants get cited explanations; the others get cited evidence summaries. |
| **S8 Snapshot** | The ranked result is stored on the search. A past search always shows its own snapshot, even after later searches score more restaurants. |

While a search runs, a **progress card** shows:

- the current stage and live counts;
- the elapsed time and the queue position;
- a fixed notice that free tiers make a new search slow.

You can close the tab and come back later.

---

## Engineering decisions and trade-offs

The full reasoning is in [docs/SPEC.md](docs/SPEC.md) and the ticket notes. These are the decisions that matter most.

### 1. Each search runs the whole pipeline, with its own frozen list

**Decision:** every search runs discovery from scratch and freezes its own list. The alternative was one offline batch whose results the UI only filters. ([ADR 0001](docs/adr/0001-searches-run-the-pipeline-on-demand.md))

**Why:** a question like "best biryani" or "overrated places" finds restaurants that a list fixed in advance would miss. Freezing per search also keeps the selection explainable: the **"How were these chosen?"** panel shows the rewordings, the threads found and each frozen restaurant's thread, author and upvote counts.

**Trade-off:** a new search takes 10-15 minutes on free tiers. To soften that:

- collected mentions and AI readings are shared between searches, so later searches that overlap are fast;
- the same question asked again within 7 days opens the existing result instantly;
- the UI explains the wait instead of hiding it.

### 2. Free-tier limits are enforced in one place, not by discipline

Every Reddit, Gemini and Apify call goes through one path, `GuardedService.call` in [backend/core/guarded_calls.py](backend/core/guarded_calls.py). For each call it:

1. checks the **cache**: an identical request makes no new call, so retries, reruns and restarts are free;
2. charges the **budget ledger**, which is stored in Postgres per service and per day, so it survives restarts;
3. waits on a **token bucket** per service;
4. on a 429 or a server error, **backs off** on a fixed schedule.

Reaching a cap **pauses** the search instead of crashing it:

- The search is marked `paused` with a plain-language note ("daily AI quota reached; resumes after midnight Pacific").
- The restaurants already scored are shown as partial results.
- The worker resumes the search automatically, even after the app restarts.
- Every stage records its progress, so **Retry** continues from the last completed stage without repeating calls that were already made.

The internal caps sit well below the published ones (Gemini: 8 requests per minute and 400 per day, against forum-reported limits of 15 and 500), because Gemini's free tier sometimes returns 429s below its limits.

### 3. Where AI is used, and where it is not

The AI is used only where a judgment on language is needed. Everything that can be computed is computed, so it can be tested, reproduced and explained.

| Uses Gemini (judgment on language) | Plain code (deterministic, tested) |
|---|---|
| Is the question in scope? Two rewordings (1 call) | Thread selection, merging and ranking |
| Extract restaurant names from thread text | Counting threads, authors and upvotes per restaurant, by whole-word text matching |
| *Only for ambiguous pairs:* are "Champaca" and "Champak" one place? | Fuzzy merging of names that are clearly the same ([difflib](https://docs.python.org/3/library/difflib.html), no ML library) |
| *Only for ambiguous matches:* does "idc" here mean the restaurant IDC? (at most 3 calls per search) | Deduplication, language and script tagging, promo flags, bot and owner rules, other-city exclusion |
| Read each mention: sentiment per aspect, evidence span, sarcasm and hearsay flags | **All scoring math**: weights, shrinkage, n_eff, confidence labels, headline blend, ranking |
| Short cited explanations and evidence summaries | All evaluation statistics (Spearman, Kendall tau, top-10 overlap) in plain Python |
| | Sorting and filtering the results table: no AI over finished results |

The backend has 10 runtime dependencies, none of them an ML or NLP library.

### 4. AI output is checked before it is trusted or cached

All AI calls go through `ask_checked` ([backend/ai/checked_calls.py](backend/ai/checked_calls.py)), which validates each answer against a pydantic schema **before** caching it. A rejected answer is never reused, so Retry asks again. The checks:

- An evidence span that is not an **exact substring** of the mention is rejected. That one reading is dropped; the rest of the signal is kept.
- Mention ids in the answer must match the ids that were sent. Missing ones are asked once more, then marked as failed.
- An explanation is checked as a whole. An uncited sentence, a citation to another restaurant's mention, or fewer than 3 sentences rejects it. It is asked once more, then shown as "omitted" with the reason. A broken explanation is never shown.
- The AI gets short batch numbers (1-25) instead of real ids, and the code maps them back. In testing, Gemini garbled raw Reddit ids ("i47br2" for "t3_1i47br2").

### 5. Prompts are versioned files

Prompts live in [backend/prompts/](backend/prompts/) as `name.v1.md`, `name.v2.md` and so on. A change adds a new version and never edits an old one.

- The model and prompt version are stored on every AI output and form part of its cache key.
- A mention read with an older prompt version is read again automatically.

The history is visible in the files. For example, `score_mentions.v2` added an "overall verdict" reading after the first live run showed that 59% of mentions gave no aspect at all ("overhyped", "just go to X").

### 6. Simple, not production-grade

- One worker thread runs one search at a time from a FIFO queue.
- Raw SQL with no ORM; the schema is in 12 numbered migration files.
- No message broker and no extra services.
- The worker exposes a "process one step" operation, so tests drive the pipeline synchronously and deterministically.

This is enough for a local, single-user app that has to respect strict rate limits. Running searches in parallel would only fight over the same quotas.

### 7. Findings from live runs changed the design

The ticket notes record design changes made after real data contradicted an assumption:

- **Shrinkage toward neutral instead of a global mean.** In the first live run, one restaurant's food-poisoning threads made up 56% of all quality evidence. Through the global mean, they pulled an unrelated restaurant's quality from 6.8 to 5.3. A neutral prior cannot be moved by other restaurants. ([ticket 09](docs/tickets/09-s7-scoring-s8-snapshot.md))
- **Every name must be cited.** Gemini missed some mentions, so restaurants are counted by text matching over every post. Each name Gemini returns must cite a post that contains it.
- **Instagram cost.** The Apify run reported its cost while that cost was still rising. The app now records the amount it charged against the cap before the run started (the most the run can cost), so its ledger never shows less than the real spend.

---

## Scoring and trust

Each AI reading is a sentiment `s` in [-1, 1]. A restaurant's score on an aspect is computed in five steps.

**1. Weight each mention:**

```
w = c_entity × c_sentiment × promo_f × upvote_f × author_f × second_hand_f
```

| Factor | Effect | Why |
|---|---|---|
| `c_entity`, `c_sentiment` | AI confidence in the restaurant match and in the sentiment; `c_sentiment` × 0.7 if sarcasm or hedging is flagged | An unsure reading counts less |
| `promo_f` | 0 for a suspected promotion | Marketing counts for nothing |
| `upvote_f` | `min(1 + 0.25·log2(1 + upvotes), 2.0)` | Popular comments count more, but one viral comment cannot dominate |
| `author_f` | `1/√n` for an author's n mentions of the restaurant | One enthusiast cannot outvote many people |
| `second_hand_f` | 0.5 for hearsay ("my friend said") | First-hand experience counts more |

**2. Shrink toward neutral:**

```
score = Σ(w·s) / (k + Σw),   k = 5
```

The formula acts as if every restaurant also had 5 neutral mentions. Two glowing comments therefore land near 5.0, while three hundred good ones move the score fully. Shown on a 0-10 scale as `(s + 1) × 5`.

**3. Measure how much independent evidence there is:**

```
n_eff = (Σw)² / Σ(w²)
```

This is the effective number of independent mentions. Ten mentions that are almost all weight in one comment have an n_eff close to 1.

**4. Label the confidence:**

| Label | Rule |
|---|---|
| Not enough evidence | `n_eff < 3` or fewer than 3 distinct authors: **no number is shown** |
| Low | `n_eff < 6` |
| Medium | `n_eff < 15` |
| High | otherwise. Evidence from a single platform needs `n_eff ≥ 25` |

**5. Blend into a headline and rank:**

- The headline blends quality 0.4, taste 0.4 and value 0.2, renormalized over the aspects that have enough evidence.
- If no aspect has enough evidence, the headline is the overall-verdict score, if that has enough.
- Ranking happens in **tiers**:
  1. restaurants scored on two or more aspects;
  2. then those scored on one aspect;
  3. then those scored on the overall verdict only;
  4. then those with not enough evidence.
- A taste-only score never outranks a full score, because they measure different things.

**In the UI:**

- Each score has a "How is this calculated?" tooltip and a positive, neutral and negative distribution bar.
- Restaurants without enough evidence are listed under "Also mentioned", with a cited summary of what people said and never a score.

All parameters are in [backend/config/settings.yaml](backend/config/settings.yaml). The math is in [backend/scoring/aggregate.py](backend/scoring/aggregate.py) and is covered by pure-function tests, including "two glowing mentions do not outrank a well-evidenced restaurant" and "one heavily discussed restaurant does not move another's score".

---

## Noisy data

| Problem | Handling |
|---|---|
| **Sarcasm** ("great, waited 2 hours for cold food") | The AI flags sarcasm and reads the real sentiment. The flag also multiplies the sentiment confidence by 0.7. |
| **Mixed English, Hindi and Kannada** | Script and language are tagged from Unicode ranges and small lists of romanized words, with no translation. Prompts ask for sentiment in the original language and for **untranslated** evidence spans. |
| **Promotional and paid posts** | Flagged by hashtags and phrases, by the scraper's paid-partnership field, by one account posting near-identical text about several restaurants, and by the AI. A promo gets weight 0. |
| **Duplicates** | Exact duplicates are matched by hash. Near-duplicates are matched by word-set overlap of at least 90% within a restaurant, measured so that a short comment is not a "duplicate" of a longer one that contains it. |
| **Bots, deleted posts, owner accounts** | Dropped, with the reason kept. Raw handles are checked before hashing, so the restaurant's own account is caught. |
| **Other cities** | Instagram posts tagged with a place outside Bengaluru are excluded. Reddit sentences that put the restaurant in another city become uncertain matches. |
| **Ambiguous names** ("idc" as "I don't care", "Toit") | A short or everyday one-word name written in lower case goes to the AI to confirm. Matches that stay unconfirmed are excluded as `uncertain_match`. |
| **One restaurant dominating** | At most 40 mentions per restaurant: the 30 heaviest plus a seeded random sample of 10, so a rerun keeps the same ones. |

The evidence panel's **excluded-mentions toggle** shows every left-out mention with its reason.

Example from the live Instagram pass: out of 149 posts, cleaning kept 99 and excluded:

- 30 uncertain matches;
- 7 owner accounts;
- 6 promos;
- 6 posts tagged outside Bengaluru;
- 2 too short.

---

## Why a search takes 10-15 minutes

| Service | Internal cap | What a new search uses | At the cap |
|---|---|---|---|
| **Gemini** (free tier) | 8 requests/min, 400/day (reset at midnight Pacific); backoff of 30s, 60s and 120s on 429 | About 44 calls: 1 check, ~5 extraction, 0-5 disambiguation, 0-3 cleaning, ~29 scoring batches, ~6 summary and ~6 explanation batches | The search pauses until the reset, with partial results shown |
| **Reddit** (official API) | 60 requests/min, following Reddit's rate-limit headers; 5 retries with backoff and jitter | S2: about 64 requests (measured: 3 searches, 60 threads, 1 "load more"). S5: up to 2 searches and 10 threads per restaurant | Waits inside the run. Never rotates accounts, apps or IPs |
| **Apify** (free plan, $5/month) | $0.50 per search, $3.50 in total, 5-minute timeout | One run: 10 hashtags × 15 posts × $0.0026 ≈ $0.39 | Instagram is skipped and coverage is marked; the search finishes on Reddit alone |

At 8 requests per minute, 44 Gemini calls take at least 5.5 minutes, and a few hundred Reddit requests at 60 per minute take several more. That adds up to 10-15 minutes, and about 9 new searches per day under the Gemini cap.

**Reuse shortens this.** A restaurant collected by any search in the last 7 days costs no Reddit requests and no AI scoring calls. In a live check, "Run again" on "best cafes in bangalore" reused all 18 restaurants, made 0 Reddit requests, added one Instagram run, and finished in about 7 minutes.

The sidebar footer shows today's usage against each cap, and the model and prompt versions in use.

---

## Evaluation: how the scores are checked

There is no hand-labeled ground truth, so the checks that need none are built in. Click **Run evaluation** in the sidebar. The evaluation joins the same queue as searches, respects the same caps, and stores a report in which each number comes with one plain sentence explaining it.

| Check | What it answers | Method |
|---|---|---|
| **Split-half reliability** | Do the scores reflect the restaurant or the luck of which comments were collected? | Split each restaurant's mentions randomly in half (20 seeded repeats), score each half, and compare. Reported as Spearman correlation and as agreement within 1 point, broken down by mention count and by whether both halves pass the evidence threshold. |
| **Rerun stability** | Does the AI read the same text the same way twice? | Re-read 30 seeded mentions with the cache bypassed (about 2 AI calls). Compare the sentiment direction and the set of aspects found. |
| **Perturbation** | Does the ranking depend on a few mentions? | Rerank three times: without suspected promos, without each restaurant's most-upvoted mention, and with one mention per author. Reported as Kendall tau and top-10 overlap. |

### Results from the live run (2026-12-11)

The run covered 18 restaurants (the "best cafes in bangalore" searches), 348 scored mentions and 2 Gemini calls.

| Check | Result | What it means |
|---|---|---|
| Split-half, mean Spearman | **0.18** (range -0.06 to 0.53) | **Poor.** The order of restaurants is not reproducible from half the evidence. Most ranked cafes score between 5.7 and 7.5, a spread smaller than the noise in half the evidence. |
| Agreement within 1 point, by mention count | 37% (6-11 mentions) → 69% (12-29) → 70% (30+) | Agreement rises with evidence, which supports having a minimum-evidence threshold. |
| Agreement, by whether the threshold is passed | 73% when both halves pass, 56% when one does not | The "not enough evidence" line separates more reliable scores from less reliable ones. |
| Rerun: same sentiment direction | **100%** (14 readings) | The AI is consistent about whether an opinion is positive or negative. |
| Rerun: same set of aspects | 60% | The AI is **less** consistent about *which* aspects a mention discusses. This is the clearest target for the next prompt version. |
| Without suspected promos | tau 1.00 | Cleaning had already caught the promos, so removing them changes nothing. |
| Without each top-upvoted mention | tau 0.89, top 10 unchanged | No ranking hangs on one viral comment. |
| One mention per author | tau 1.00 | No ranking hangs on one enthusiastic author. |

**What I take from it:** the ranking is robust to promos, viral comments and prolific authors, and the AI is consistent on sentiment. But with roughly 20 mentions per restaurant, close scores cannot be ordered reliably. The honest reading of the current results is **"these restaurants are all well liked; the order within that band is not meaningful."** The spec says the parameters are revisited only if split-half reliability is poor. It is poor, and that is the first item under [With more time](#with-more-time).

---

## Testing

Tests follow two seams, defined in the spec, and check outcomes a caller can see, not internal call order.

- **Seam 1, the HTTP API with fake external services.** A test creates a search through the API, drives the worker one step at a time, and reads the result back through the API.
  - Reddit, Gemini and Apify are replaced by fakes that replay recorded fixtures, and time comes from a fake clock.
  - Covered: a full search with resolving citations and evidence spans that are substrings of their mentions; out of scope with 0 Reddit calls; not enough discussion; reuse of an identical question; reuse of a restaurant without new AI calls; FIFO order and queue position; pause at the daily AI cap and resume after the reset; failure and Retry without repeated calls; cancel with partial results kept; Instagram failure giving coverage `none`; resume after a worker restart; evaluation queueing and pausing.
- **Seam 2, pure functions** (no database, no network): the scoring math, cleaning fixtures (sarcasm, a mixed Hindi-Kannada-English comment, a promo, reposts, deleted content, a bot, an out-of-city post), the checks on AI answers (malformed JSON, missing ids, spans that are not substrings, foreign citations), the rate limiter and budget with a fake clock, and the evaluation statistics.

**A lesson built into the harness:** while Instagram collection was being wired, one test run built the real Apify client from `.env` and paid for 5 real scrapes ($1.94). The test setup now forces `APIFY_TOKEN` to be empty and uses the fake client by default, so no test can reach a paid service again.

---

## Compliance and data handling

- **Reddit:** the official API with OAuth, a descriptive user agent, and its rate-limit headers honored. Reddit's terms restrict using its content to train models; this app trains nothing, and only reads and scores content.
- **Instagram:** collected through a third-party scraper (Apify). This is **not an official API**, and Instagram's terms restrict automated collection. To limit the impact: public posts only, no login or cookies, small capped runs (150 posts per search), and authors stored only as salted hashes.
- **Gemini free tier:** Google may use free-tier content to improve its products. In production the app would use a paid tier, under which Google does not use the data.
- **Personal data:**
  - Author handles are hashed with a salt before they are stored. The raw handle is read only to detect bots and owner accounts.
  - Logs carry search ids, stages, services and counts, never secrets, handles or full user text.
- **Secrets** come only from environment variables. `.env` is not committed, and [.env.example](.env.example) lists the variables.
- **Network exposure:** both servers bind to `127.0.0.1`.

---

## Limitations

- **Scores are per brand, not per branch.** A search about Indiranagar can draw on opinions of the same chain's branch in Koramangala. Results are labeled "restaurants discussed for this search", not "located in".
- **Discovery favors popular places, by design.** Restaurants are frozen by how much they are discussed, so a great place nobody posts about is never found.
- **Split-half reliability is poor (0.18)** on the current data. Scores within a narrow band should not be read as a strict order. See [Evaluation](#evaluation-how-the-scores-are-checked).
- **No ground truth.** Nothing here measures accuracy against human judgment, such as the precision of sarcasm or promo detection.
- **Instagram coverage is thin:**
  - captions only, no comments;
  - one hashtag per restaurant;
  - one-word names written inside longer hashtags are not matched. Champaca kept only 1 of 16 posts, because `#champacabangalore` is not matched as the word "Champaca".
- **Live data so far:** only "best cafes in bangalore" has been scored end to end. The other live searches were stopped during development before scoring. The four planned demo searches (Indiranagar, biryani, Koramangala cafes, overrated restaurants) and the demo data a reviewer could load without API keys are the remaining step of [ticket 13](docs/tickets/13-seed-data-readme-walkthrough.md).
- **A single Gemini model with no fallback.** When the daily quota is used up, searches pause until midnight Pacific.

---

## With more time

### 1. Measure accuracy, not only consistency

The current evaluation shows that the scores are *stable*, not that they are *right*. It runs on the data the app has collected, so no check yet compares the app's readings with a person's.

- **Build a labeled test set.** Take a few hundred mentions, sampled across languages (English, Hindi, Kannada, romanized and mixed) and across hard cases (sarcasm, hearsay, promos, comparisons), and have them labeled by hand with the restaurant, the aspect sentiment and the flags.
- **Report accuracy per component:**
  - restaurant matching (precision and recall);
  - sentiment direction per aspect, broken down by language;
  - sarcasm and promo detection (precision and recall);
  - whether the evidence span supports the label.
  This shows *which* stage is losing accuracy, not only that the end result moves.
- **Compare against outside signals**, such as Google Maps ratings, as a sanity check on the ranking.
- **Run every new prompt version against this set** before it ships, as a regression gate, so prompt changes are judged by numbers instead of by eye.

### 2. Score Reddit opinion in a way that makes more sense

The split-half result says the current scoring cannot separate restaurants that are close together. Ideas to work through:

- **Fix the aspect inconsistency first.** The rerun matched only 60% of aspect sets. A `score_mentions.v3` prompt would say that an overall verdict never replaces an aspect the text discusses, and that remarks about restaurants in general ("many places are overhyped") are not verdicts.
- **Use thread context.** A reply such as "agreed, the dosa is the best" inherits its subject from its parent. Today only a truncated parent is sent.
- **Treat comparisons explicitly.** "Better than Rameshwaram" is evidence about two restaurants and should be scored as a relative judgment, not as two independent sentiments.
- **Weight by recency.** A 2019 review of a restaurant that has since changed should count less.
- **Show uncertainty instead of false precision.** Credible intervals per score, and an ordering in tiers ("clearly better", "about the same") wherever intervals overlap.
- **Tune the prior strength (`k`) from data.** Choose it by the split-half reliability it produces instead of fixing it at 5. Run ablations on the weighting factors to see which ones actually help.

### 3. Strengthen the Instagram source

- **Reduce the dependence on a third-party scraper.** Apify works, but it is outside Instagram's terms, costs money per post, and the actor can change underneath the app. Options:
  - the Meta Graph API for business accounts, where it applies;
  - narrowing Instagram's role to coverage signals;
  - moving it behind an interface, so the source can be swapped without touching the pipeline.
- **Collect more of the evidence:** comments as well as captions, several hashtags per restaurant (name, name plus area, the official handle), and joined-name matching for one-word names (the Champaca case).
- **Measure Instagram's contribution separately.** Instagram captions lean toward promotion, so check whether adding them makes scores more reliable or only noisier.

### 4. Finish the reviewer experience

- Run the four demo searches and commit their exported results: snippets capped at 500 characters, links and hashed authors only.
- Add a one-command loader, so a reviewer can browse real results with only a database URL and no API keys.

---

## Repository map

```
backend/
  core/         guarded calls: cache, budget ledger, token bucket, backoff, clock
  ai/           Gemini client, prompt loading, ask_checked (validate before caching)
  prompts/      versioned prompt files (name.vN.md)
  reddit/       PRAW reader, pydantic-validated listings, subreddit check
  instagram/    Apify client, hashtags, caption-to-mention, pilot command
  discovery/    name keys, fuzzy merge, thread batching, ranking (S3, S4)
  cleaning/     rules, normalization, entity resolution (S6)
  scoring/      aggregation math, signals, citations, summaries, explanations (S7)
  evaluation/   split-half, rerun, perturbation, statistics, report
  stages/       one module per pipeline stage, S1-S8
  migrations/   ordered SQL schema, applied at startup
  config/       settings.yaml: every tunable number in one file
  worker.py     single worker thread: FIFO queue, pause, resume, retry
  app.py        FastAPI routes, bound to localhost
ui/src/         React app: sidebar, progress card, results table, evidence panel, evaluation view
tests/          Seam 1 API tests and Seam 2 pure tests, with fakes and recorded fixtures
docs/           SPEC (source of truth), PRD (background), ADR, tickets with build notes
```

---

## AI tools used

- **Claude Code** (Anthropic), as a pair programmer throughout:
  - turning the PRD into the spec, the glossary and the tickets, through a question-by-question design review;
  - implementing tickets against the spec, test-first where the seams allowed;
  - reviewing code, diagnosing live-run problems and drafting documentation.

  Every design decision in the spec and the tickets was reviewed and chosen by me. Where the AI proposed a choice, the ticket notes record what was decided and why. All commits are mine.
- **Gemini** (`gemini-3.5-flash-lite`) is a component of the app itself, used as described in [Where AI is used](#3-where-ai-is-used-and-where-it-is-not).
