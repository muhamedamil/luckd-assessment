-- The query variations from stage S1, stored with the model and prompt
-- version that produced them:
-- {"queries": [...], "model": "...", "prompt_version": "check_and_expand.v1"}.
-- An out-of-scope question stores an empty list, so the decision is still
-- traceable to its model and prompt.
alter table searches add column if not exists variations jsonb;
