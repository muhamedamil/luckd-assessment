-- A search is one user question plus the run it triggers and its result snapshot.
create table if not exists searches (
    id uuid primary key default gen_random_uuid(),
    query text not null,
    normalized_query text not null,
    status text not null
        check (status in ('queued', 'running', 'paused', 'completed', 'failed', 'cancelled')),
    outcome text
        check (outcome in ('results', 'out_of_scope', 'not_enough_discussion')),
    -- Number of stages completed so far; the next stage to run has this index.
    stages_completed integer not null default 0,
    counts jsonb not null default '{}'::jsonb,
    status_note text,
    resume_at timestamptz,
    created_at timestamptz not null,
    started_at timestamptz,
    finished_at timestamptz,
    result_snapshot jsonb,
    run_summary jsonb
);

create index if not exists searches_status_created_at_idx
    on searches (status, created_at);
