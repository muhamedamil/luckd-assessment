-- S7: a mention the AI could not read after one retry is marked failed,
-- so it is not asked about again and counts for nothing.
alter table mentions
    add column if not exists signal_failed boolean not null default false;

-- Each restaurant's latest evidence totals per aspect (sums of weights,
-- weighted sentiment, squared weights, authors, platforms and sentiment
-- counts). Written as soon as a restaurant's mentions are all scored, so
-- a paused search can show partial results, and rewritten by S8. Shared
-- across searches; the global mean per aspect is taken over every row.
create table if not exists restaurant_scores (
    restaurant_id uuid primary key references restaurants (id),
    stats jsonb not null,
    scored_by_search uuid references searches (id) on delete set null,
    scored_at timestamptz not null
);
