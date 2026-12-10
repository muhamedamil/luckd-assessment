-- One "Run evaluation" request and its report. It waits in the same
-- first-in, first-out queue as searches: `queue_seq` is drawn from the
-- searches' sequence, so the worker takes both in one order. A paused
-- evaluation holds the queue like a paused search.
create table if not exists evaluations (
    id uuid primary key default gen_random_uuid(),
    status text not null
        check (status in ('queued', 'running', 'paused', 'completed', 'failed')),
    queue_seq bigint not null default nextval('searches_queue_seq_seq'),
    status_note text,
    resume_at timestamptz,
    created_at timestamptz not null,
    started_at timestamptz,
    finished_at timestamptz,
    report jsonb
);

create index if not exists evaluations_status_queue_seq_idx
    on evaluations (status, queue_seq);
