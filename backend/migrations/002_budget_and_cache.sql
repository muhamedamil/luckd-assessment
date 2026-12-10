-- One row per charged external call. Summing rows gives usage per service and
-- day, per search, or in total, which is everything the caps need.
create table if not exists budget_usage (
    id bigserial primary key,
    service text not null,
    -- The service's own usage day (Gemini's starts at midnight Pacific).
    usage_day date not null,
    search_id uuid,
    amount numeric not null,
    recorded_at timestamptz not null
);

create index if not exists budget_usage_service_day_idx
    on budget_usage (service, usage_day);

create index if not exists budget_usage_search_idx
    on budget_usage (service, search_id);

-- Successful external responses, keyed by a hash of service and request
-- (plus model and prompt version for AI calls). Failed calls are never stored.
create table if not exists api_cache (
    cache_key text primary key,
    service text not null,
    response jsonb not null,
    created_at timestamptz not null
);
