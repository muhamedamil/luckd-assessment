# Bengaluru Restaurant Search

Ask a question like "best food spots in Indiranagar". The app reads what people say on Reddit and Instagram, scores each restaurant on quality, taste and value, and shows the evidence behind every score.

> Work in progress. The full README (approach, scoring, limits, evaluation) arrives with the last ticket. See [docs/SPEC.md](docs/SPEC.md) for the design and [docs/tickets/](docs/tickets/) for the build plan.

## Requirements

- [uv](https://docs.astral.sh/uv/) (installs Python 3.12 for you)
- Node.js 20+ and npm
- A free [Supabase](https://supabase.com/) project
- Docker (only for running the tests)

## Setup

```bash
cp .env.example .env
```

In `.env`, set `DATABASE_URL` to your Supabase **session pooler** URL: in the Supabase dashboard, open **Connect**, choose **Session pooler**, and copy the URI (port 5432). Use the pooler, not the direct connection: the direct host is IPv6-only on the free plan and fails on IPv4 networks.

For Reddit, create a "script" app at https://www.reddit.com/prefs/apps and put its id and secret in `REDDIT_CLIENT_ID` and `REDDIT_CLIENT_SECRET`. Set `REDDIT_USER_AGENT` to something that names you, as Reddit asks (for example `windows:bengaluru-restaurant-search:0.1 (by /u/yourname)`).

```bash
uv sync
cd ui && npm install
```

Check that the subreddits in `backend/config/settings.yaml` exist (remove any reported as missing):

```bash
uv run python -m backend.reddit.verify_subreddits
```

## Run

Two terminals:

```bash
# 1. Backend API and background worker on http://127.0.0.1:8000
uv run python -m backend
```

```bash
# 2. UI on http://127.0.0.1:5180
cd ui && npm run dev
```

Open http://127.0.0.1:5180. The backend creates its database tables automatically on startup. Both servers listen on localhost only.

## Tests

The API-level tests run against a throwaway Postgres in Docker, never against Supabase.

```bash
docker compose up -d --wait
uv run pytest
```

`TEST_DATABASE_URL` in `.env` must point at the local Docker database (the default in `.env.example`); the tests refuse any other host because they reset the schema.
