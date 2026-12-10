# 01: Walking skeleton: a search end to end on stub stages

**What to build:** A user opens the app, types a question into the "New search" box, and watches a progress card advance through all eight stages until a ranked results table appears. The search shows up in the sidebar and reopens with the same results after a page reload. Every stage is a stub that produces fixture data, but every layer is real: FastAPI bound to localhost, Supabase Postgres through the session pooler with migrations applied automatically at startup, a background worker with a "process one step" operation, the polling UI, and the Seam 1 test harness. See [SPEC.md](../SPEC.md) sections "Architecture", "Search and run lifecycle", "Interface" and "Testing Decisions".

**Blocked by:** None (can start immediately)

**Status:** done

- [x] `uv` project with `ruff` at 88 columns; Vite + React + TypeScript + Tailwind UI; dev server forwards API requests to the backend; both started with the two documented commands
- [x] `.env.example` lists every variable from the spec; `.env` is gitignored
- [x] Backend binds to the loopback address only and connects with `DATABASE_URL` (session pooler)
- [x] Ordered, idempotent SQL migrations apply at startup and are tracked; restarting applies nothing new
- [x] Create, list and get search endpoints work; a search has status, stage, counts and a result snapshot
- [x] Worker picks the oldest queued search and runs eight stub stages, recording stage and counts after each; tests drive it one step at a time
- [x] UI: sidebar of searches (newest first, status marker), new-search box with example questions, progress card polling every 2 seconds with stage checklist, counts, elapsed time and the fixed free-tier notice
- [x] UI: finished search shows the results table with the results filter (name, area, cuisine) and column sorting
- [x] Seam 1 harness: fake clock, fake external clients, a Docker Compose service running Postgres (major version matching the Supabase project) on port 5433 as the test database (reached via `TEST_DATABASE_URL`, fresh schema per test run, skipped when unset); README documents `docker compose up -d` for tests; one passing test "a search completes with a snapshot"

## Comments

- Done. The Seam 1 harness injects the fake clock and drives the worker synchronously; there are no external clients yet, so the fake Reddit, Gemini and Apify clients are added with their real clients in tickets 02, 04, 05 and 11.
- The UI dev server uses fixed port 5180 with `strictPort`, because 5173 is commonly taken by other Vite projects.
- Smoke-tested end to end: a search created through the UI proxy ran all eight stub stages on the background worker and completed with a snapshot.
