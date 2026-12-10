-- S7: a restaurant left with "not enough evidence" for a headline gets an
-- evidence summary: 1-3 sentences citing its mention ids, with the model
-- and prompt version that wrote it. Like the totals, a summary older than
-- the restaurant's last collection describes older mentions and is not
-- shown until S7 writes it again.
alter table restaurant_scores
    add column if not exists summary jsonb,
    add column if not exists summarized_at timestamptz;
