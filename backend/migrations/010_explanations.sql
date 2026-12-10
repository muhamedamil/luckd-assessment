-- S7: a restaurant with a headline gets an explanation: 3-6 sentences on
-- why it scored as it did, each citing mention ids, with the headline it
-- explains and the model and prompt version that wrote it. One rejected
-- twice is stored with the reason instead of sentences. Like the summary,
-- an explanation older than the restaurant's last collection is not shown.
alter table restaurant_scores
    add column if not exists explanation jsonb,
    add column if not exists explained_at timestamptz;
