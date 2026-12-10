-- Which query found which thread in a search's broad pass. Only threads the
-- broad pass kept are recorded; a thread found by several queries has one row
-- per query. `query_rank` is its position in that query's results, from 1.
create table if not exists search_threads (
    search_id uuid not null references searches (id) on delete cascade,
    thread_id text not null,
    query text not null,
    query_rank integer not null,
    primary key (search_id, thread_id, query)
);
