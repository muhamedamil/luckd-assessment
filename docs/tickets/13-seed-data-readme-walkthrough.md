# 13: Demo data, README and walkthrough prep

**What to build:** The four demo searches are run for real and exported as committed demo data, so a reviewer with only a database URL can load them with one command and browse real results. The README explains setup, approach, why a search takes 10-15 minutes, scoring and trust, noisy-data handling, evaluation results, compliance, limitations, "with more time" and the AI tools note. See [SPEC.md](../SPEC.md) "Demo data", "Running it as a reviewer" stories and "Further Notes".

**Blocked by:** 10, 11, 12

**Status:** ready-for-human (needs real runs with your keys and the final review)

- [ ] Four demo searches run: "best food spots in Indiranagar", "best biryani in Bengaluru", "good cafes in Koramangala", "overrated restaurants in Bengaluru"; at least 20 distinct restaurants across them
- [ ] Evaluation run on the seeded data; results copied into the README
- [ ] Demo data export holds snippets capped at 500 characters, links and salted author hashes only; no raw dumps or secrets
- [ ] One-off load command populates a fresh Supabase project; verified from a clean checkout with only `DATABASE_URL` set
- [ ] README sections per the spec, including the free-tier limits table with call counts, the Supabase session pooler setup and pause note, Instagram and Reddit terms, Gemini free-tier data use, brand-level scores and popularity bias
- [ ] AI tools note (which tools, where used)
- [ ] Walkthrough script follows the recorded order in the spec
