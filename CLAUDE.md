# Bengaluru Restaurant Search

A local web app: a user's search ("best food spots in Indiranagar") starts a background run that searches Reddit and Instagram, freezes a restaurant list, scores each restaurant on quality, taste and value, and stores an evidence-backed result snapshot. Luckd take-home assessment, 6-8 hours of effort.

**Read [docs/SPEC.md](docs/SPEC.md) before any design or implementation decision.** It is the source of truth for the lifecycle, stages, scoring math, caps, schema, API and test seams; [docs/PRD.md](docs/PRD.md) is background. Use the vocabulary in [GLOSSARY.md](GLOSSARY.md) exactly. When code and spec disagree, surface the conflict to the user before changing either.

## Stack

- `backend/`: Python 3.11+ (uv, ruff), FastAPI bound to localhost, one worker thread running one search at a time from a FIFO queue.
- `ui/`: React + Vite + TypeScript + Tailwind, Claude-style layout (search sidebar, new-search box, results, evidence panel).
- Database: Supabase Postgres through `psycopg` 3, raw SQL, schema in `backend/migrations/`. Connect with the **session pooler** URL (port 5432) from `DATABASE_URL`: the direct host is IPv6-only on the free plan, and transaction mode (6543) breaks prepared statements.

## Invariants

- **Free tiers are the design constraint.** Every Reddit, Apify and LLM call goes through the rate limiter, the budget counter and the cache in `backend/core/`. A hit cap pauses the run with a plain-language note and partial results; the UI never sees a stack trace.
- **Evidence trail is sacred.** Every score traces to mention ids; every evidence span is a substring of its mention; explanations cite only that restaurant's mentions.
- **Frozen means immutable.** A run's frozen list is insert-only after stage S4.
- **Prompts are versioned files.** Change a prompt by adding `name.v2.md`, never by editing `v1`; model and prompt version are stored on every LLM output and are part of its cache key.
- **Simple over production-grade.** Pick the simplest design that runs correctly end to end and respects the limits.
- Secrets come from environment variables only; `.env.example` lists them.
- **Commits are the owner's alone.** Small step-by-step commits with no Claude co-author or "Generated with Claude Code" lines; conventions in `.claude/rules/git.md`.

## Agent skills

### Issue tracker

The spec is `docs/SPEC.md`; tickets are markdown files under `docs/tickets/`. See `docs/agents/issue-tracker.md`.

### Triage labels

Default five-role vocabulary (`needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`), recorded as a `Status:` line. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: `GLOSSARY.md` at the repo root and ADRs in `docs/adr/`. See `docs/agents/domain.md`.
