# Bengaluru Restaurant Sentiment Chat

A chat app: a user's question ("best food spots in Indiranagar") starts a background pipeline run that searches Reddit and Instagram, freezes a restaurant list, scores each restaurant on quality, taste and value, and replies in the chat with evidence-backed results. Luckd take-home assessment, 6-8 hours of effort.

**Read [docs/PRD.md](docs/PRD.md) before any design or implementation decision.** It is the source of truth for stages, scoring math, caps, the data model and the slice plan (`S-xx`). Use its glossary terms exactly (run, frozen list, mention, evidence span, n_eff). When code and PRD disagree, surface the conflict to the user before changing either.

## Stack

- `backend/`: Python 3.11+, FastAPI, one worker thread running one run at a time.
- `ui/`: React + Vite + TypeScript, Claude-style chat layout.
- Database: Supabase Postgres through `psycopg` 3, raw SQL, schema in `backend/migrations/`. Connect with the **session pooler** URL (port 5432) from `DATABASE_URL`: the direct host is IPv6-only on the free plan, and transaction mode (6543) breaks prepared statements.

## Invariants

- **Free tiers are the design constraint.** Every Reddit, Apify and LLM call goes through the rate limiter, the budget counter and the cache in `backend/core/`. A hit cap pauses the run with a plain-language note and partial results; the UI never sees a stack trace.
- **Evidence trail is sacred.** Every score traces to mention ids; every evidence span is a substring of its mention; explanations cite only that restaurant's mentions.
- **Frozen means immutable.** A run's frozen list is insert-only after stage S4.
- **Prompts are versioned files.** Change a prompt by adding `name.v2.md`, never by editing `v1`; model and prompt version are stored on every LLM output and are part of its cache key.
- **Simple over production-grade.** Pick the simplest design that runs correctly end to end and respects the limits.
- Secrets come from environment variables only; `.env.example` lists them.

## Agent skills

### Issue tracker

Issues and specs live as local markdown files under `.scratch/<feature>/`. See `docs/agents/issue-tracker.md`.

### Triage labels

Default five-role vocabulary (`needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`), recorded as a `Status:` line. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: `GLOSSARY.md` and `docs/adr/` at the repo root, created lazily; until then the PRD glossary (Section 4) is authoritative. See `docs/agents/domain.md`.
