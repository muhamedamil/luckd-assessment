# Searches run the whole pipeline on demand, with a per-run frozen list

Each user search triggers a full pipeline run from the UI (broad Reddit pass, name extraction, a frozen list of the top restaurants for that search, then per-restaurant deep collection and scoring) instead of one offline batch run from the terminal that the UI only filters. We accept 10-15 minute runs on free-tier rate limits, explained in the UI and README, because a reviewer can drive everything from the app and watch the evidence trail being built. Freezing the list per run keeps restaurant selection explainable (volume, not positivity); collected mentions and LLM signals are reused across searches to keep later runs fast and within quota.

## Considered Options

- Offline batch pipeline plus a static results file: fast UI, but the pipeline is terminal-only and the query box can only filter precomputed data.
- Live lightweight lookup against a precomputed base: faster, but restaurants outside the base are never discovered.
