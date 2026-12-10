# Bengaluru Restaurant Sentiment

Turns what people say about Bengaluru restaurants on Reddit and Instagram into evidence-backed scores, one search at a time.

## Searches

**Search**:
One question a user asks ("best food spots in Indiranagar") together with the run it triggers and the results it produced. Listed in the sidebar; opening it shows its results and never triggers another run.
_Avoid_: Chat, conversation, thread

**Run**:
The single pipeline execution behind a search, from query variations to the result snapshot.
_Avoid_: Job, task

**Query variation**:
A rewording of the user's question used to widen the broad pass.
_Avoid_: Paraphrase, expansion

**Out-of-scope query**:
A question that is not about restaurants or food in Bengaluru; it gets a polite reply and no run work.

**Result snapshot**:
The scores, ranking and explanations of a search's frozen list as computed when its run finished. A search always shows its own snapshot, even after later runs score more restaurants.
_Avoid_: Results cache, live scores

**Results filter**:
A plain lookup over a search's result snapshot by name, area or cuisine. Uses no AI and starts no run.
_Avoid_: Follow-up question, chat reply

## Discovery

**Broad pass**:
The first Reddit sweep over the question and its variations, used only to find which restaurants people discuss.

**Frozen list**:
The ranked set of restaurants a run selects from the broad pass. Fixed once chosen; nothing later in the run adds to it.
_Avoid_: Shortlist, candidates

**Restaurant**:
A brand, scored as one unit across all its branches and shared across searches.
_Avoid_: Outlet, venue, place

**Alias**:
A spelling variant or nickname that refers to a restaurant ("Meghana's" for Meghana Foods).

## Evidence and scoring

**Mention**:
One piece of text (a Reddit post or comment, an Instagram caption or comment) judged to be about one restaurant. A text about two restaurants yields two mentions.
_Avoid_: Review, comment, post

**Excluded mention**:
A mention kept as evidence but given no weight, with a stated reason (promo, duplicate, uncertain match, capped).

**Aspect**:
A dimension a restaurant is scored on: quality, taste or value.
_Avoid_: Category, dimension

**Overall reading**:
A mention's verdict on the restaurant as a whole ("go here", "overhyped"), read and scored like an aspect but never blended into the headline; it is the headline only when no aspect has enough evidence.
_Avoid_: Overall aspect, general sentiment

**Evidence span**:
The exact phrase inside a mention that justifies its sentiment on one aspect or its overall reading.
_Avoid_: Quote, excerpt

**Confidence label**:
How far a score can be trusted given how much independent evidence backs it: high, medium, low, or insufficient.

**Headline basis**:
The aspects a headline blends, or "overall" when it is the overall reading's score; it decides the restaurant's ranking tier.

**Not enough evidence**:
What a restaurant or aspect has instead of a number when its confidence label is insufficient. It is shown as its evidence note, or failing that as which way its few opinions lean and how many people gave them, never as a score.

**Evidence note**:
One cited phrase on what the few opinions about an aspect or overall reading with not enough evidence say, stating how many people gave them ("2 people found it overpriced"); shown instead of a score.
_Avoid_: Lean, hint

**Evidence summary**:
One to three cited sentences on what the mentions say about a restaurant with not enough evidence for a headline, shown instead of a score.
_Avoid_: Explanation (that is the cited reasoning behind a score)

**Explanation**:
Three to six cited sentences on why a restaurant with a headline scored as it did, built only from its scores and its weightiest mentions per reading.
_Avoid_: Summary, rationale

**Instagram coverage**:
Whether a restaurant's Instagram evidence is full (its hashtag was scraped to the end), partial (the scrape stopped early after finding some of its posts) or none.

**Evaluation**:
One run of the automated checks (split-half reliability, rerun stability, perturbation) over every restaurant scored so far, stored as a report with one plain sentence per number. It measures consistency, not accuracy: there is no hand-labeled ground truth.
_Avoid_: Test, benchmark

**Split-half reliability**:
Whether two random halves of each restaurant's mentions give the same scores and the same order of restaurants.

**Rerun stability**:
Whether the AI reads a sample of mentions the same way when asked again without the cache.

**Perturbation**:
A small change to the evidence (suspected promotions removed, the top-upvoted mention removed, one mention per author) and how far it moves the ranking.
