-- How much Instagram evidence the restaurant's latest collection got:
-- `full` when its hashtag was scraped to the end, `partial` when the run
-- stopped early but found some of its posts, `none` otherwise.
alter table restaurants
    add column if not exists instagram_coverage text not null default 'none'
        check (instagram_coverage in ('full', 'partial', 'none'));
