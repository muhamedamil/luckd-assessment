-- S5 collection state per restaurant. A restaurant collected within the
-- reuse window is not collected again. `last_collected_by_search` tells a
-- restaurant this search already collected (before a restart) from one
-- an earlier search collected, which this search reuses.
alter table restaurants
    add column if not exists common_word boolean not null default false,
    add column if not exists last_collected_at timestamptz,
    add column if not exists last_collected_by_search uuid
        references searches (id) on delete set null;

-- One piece of text judged to be about one restaurant. `id` is a stable
-- hash of platform, source id, restaurant and span offset, so collecting
-- the same text again adds nothing. Shared across searches like the
-- restaurant it belongs to. `author_hash` is a salted hash, never the raw
-- handle. Cleaning, signal and model columns are filled by later stages.
create table if not exists mentions (
    id text primary key,
    restaurant_id uuid not null references restaurants (id),
    platform text not null check (platform in ('reddit', 'instagram')),
    source_type text not null,
    source_id text not null,
    url text not null,
    raw_text text not null,
    clean_text text,
    relevant_sentence text not null,
    parent_context text,
    language text,
    script text,
    upvotes integer not null,
    posted_at timestamptz not null,
    author_hash text,
    flags jsonb not null default '{}',
    exclusion_reason text,
    signal jsonb,
    model text,
    prompt_version text,
    collected_at timestamptz not null
);

create index if not exists mentions_restaurant_idx on mentions (restaurant_id);
