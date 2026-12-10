-- How much Instagram evidence the restaurant's latest collection got:
-- `full` when its hashtag was scraped to the end, `partial` when the run
-- stopped early but found some of its posts, `none` otherwise. A reused
-- restaurant with `none` is still covered by the next search, and
-- `instagram_collected_by_search` keeps the search that set it covering
-- it after a restart, so its scrape request (and cache key) is unchanged.
alter table restaurants
    add column if not exists instagram_coverage text not null default 'none'
        check (instagram_coverage in ('full', 'partial', 'none')),
    add column if not exists instagram_collected_by_search uuid
        references searches (id) on delete set null;
