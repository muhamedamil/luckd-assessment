-- A search's place in the FIFO queue. A sequence rather than a timestamp, so
-- searches created in the same instant keep their insertion order. Retry
-- draws a new number, which puts the search at the back of the queue.
alter table searches add column if not exists queue_seq bigserial;

-- An unreleased draft of this migration added `queued_at`; remove it where
-- that draft was applied to a local database.
alter table searches drop column if exists queued_at;
drop index if exists searches_status_queued_at_idx;

create index if not exists searches_status_queue_seq_idx
    on searches (status, queue_seq);

-- Finding a recent identical search on submit.
create index if not exists searches_normalized_query_idx
    on searches (normalized_query, finished_at);
