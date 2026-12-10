# 04: S1 check and expand with the real Gemini client

**What to build:** A submitted question is validated, then one Gemini call decides whether it is about restaurants or food in Bengaluru and returns two query variations. Out-of-scope questions complete immediately with a polite explanation and zero Reddit calls; in-scope ones show their variations on the progress card. This introduces the Gemini client used by every later AI stage. See [SPEC.md](../SPEC.md) "Stages" (S1) and "AI usage".

**Blocked by:** 02

**Status:** ready-for-agent

- [ ] API rejects empty questions and questions over 200 characters with a clear message, before any run
- [ ] Gemini client (model id from settings, temperature 0, JSON output) goes through the limiter, budget and cache
- [ ] Prompts load from versioned files; model and prompt version are stored with every AI output and are part of the cache key
- [ ] S1 returns in-scope flag, reason and two variations; out of scope completes the search with outcome `out_of_scope` and a polite reply shown in the UI
- [ ] Variations are recorded on the search and shown on the progress card
- [ ] Unit tests with recorded fixtures: valid response, malformed JSON, missing fields are rejected with a reason
- [ ] Seam 1 test: an out-of-scope question completes with zero Reddit calls
