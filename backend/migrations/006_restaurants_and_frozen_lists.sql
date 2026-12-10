-- A restaurant is a brand shared across searches: created once, its
-- spellings collected as aliases. `name_key` is the normalized name that
-- keeps one row per brand.
create table if not exists restaurants (
    id uuid primary key default gen_random_uuid(),
    name text not null,
    name_key text not null unique,
    aliases text[] not null default '{}',
    area text,
    created_at timestamptz not null
);

-- S3's output: every restaurant named in a search's broad-pass threads,
-- in ranked order, with the stats S4 ranks by. Working data, replaced if
-- S3 runs again; `restaurant_id` is set when it matched a stored one.
-- `model` and `prompt_versions` are the AI outputs it was built from.
create table if not exists search_candidates (
    search_id uuid not null references searches (id) on delete cascade,
    position integer not null,
    name text not null,
    aliases text[] not null,
    area text,
    restaurant_id uuid references restaurants (id),
    thread_ids text[] not null,
    author_count integer not null,
    upvotes integer not null,
    model text not null,
    prompt_versions text[] not null,
    primary key (search_id, position)
);

-- S4's frozen list. Insert-only: the trigger below rejects any change.
create table if not exists search_frozen (
    search_id uuid not null references searches (id),
    rank integer not null check (rank >= 1),
    restaurant_id uuid not null references restaurants (id),
    thread_count integer not null,
    author_count integer not null,
    upvotes integer not null,
    frozen_at timestamptz not null,
    primary key (search_id, rank),
    unique (search_id, restaurant_id)
);

create or replace function reject_frozen_list_change() returns trigger
language plpgsql as $$
begin
    raise exception 'search_frozen is insert-only: a frozen list never changes';
end
$$;

drop trigger if exists search_frozen_insert_only on search_frozen;
create trigger search_frozen_insert_only
    before update or delete on search_frozen
    for each row execute function reject_frozen_list_change();
