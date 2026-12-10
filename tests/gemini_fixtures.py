"""Recorded Gemini `generateContent` responses and a fake that replays them."""

import json
from collections import Counter
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from backend.ai.gemini import parse_answer_json
from backend.ai.prompts import load_prompt
from backend.discovery.threads import thread_items
from backend.reddit.listings import parse_thread
from tests.reddit_fixtures import FIXTURES_DIR as REDDIT_FIXTURES_DIR

FIXTURES_DIR = Path(__file__).parent / "fixtures" / "gemini"

# The names-related fixtures cover every post and comment in the recorded
# Reddit fixtures. The extraction answer cites Reddit ids; the fake turns
# them into the batch's own numbering, so one answer serves every batch.
DEFAULT_EXTRACT_FIXTURES = ("extract_names_recorded",)
DEFAULT_DISAMBIGUATE_FIXTURES = ("disambiguate_names_recorded",)
# S6 asks only about uncertain one-word matches; the recorded answer
# covers those the recorded Reddit fixtures produce.
DEFAULT_RESOLVE_FIXTURES = ("resolve_mentions_recorded",)

# Words that make the synthetic signal reader call a mention positive or
# negative; anything else is mildly positive.
_POSITIVE_WORDS = ("best", "great", "amazing", "love", "good", "awesome", "must")
_NEGATIVE_WORDS = ("bad", "worst", "overrated", "avoid", "bland", "meh", "pricey")
_VALUE_WORDS = ("price", "cheap", "worth", "value", "budget", "expensive", "cost")


def recorded_response(name: str) -> dict[str, Any]:
    """Return the recorded HTTP body of `fixtures/gemini/<name>.json`."""
    return json.loads((FIXTURES_DIR / f"{name}.json").read_text(encoding="utf-8"))


class FakeGeminiClient:
    """Replays recorded responses through the real answer parser.

    Each prompt has its own queue of fixtures: the positional names answer
    the check-and-expand prompt, the keywords the later prompts. A queue
    repeats its last fixture. Mention signals depend on the exact texts
    in each batch, so with no `score_mentions` fixtures they are read by
    a small keyword rule instead (`synthetic_signals`); evidence
    summaries and explanations are written the same way
    (`synthetic_summaries`, `synthetic_explanations`); `explain_scores`
    replaces the explanation writer, so a test can make it misbehave.
    Counts calls per prompt and keeps each user input, so tests can check that a cached
    answer made no call.
    """

    model = "fake-gemini"

    def __init__(
        self,
        *check_fixtures: str,
        extract_names: Sequence[str] = DEFAULT_EXTRACT_FIXTURES,
        disambiguate_names: Sequence[str] = DEFAULT_DISAMBIGUATE_FIXTURES,
        resolve_mentions: Sequence[str] = DEFAULT_RESOLVE_FIXTURES,
        score_mentions: Sequence[str] = (),
        explain_scores: Callable[[dict[str, Any]], Any] | None = None,
    ) -> None:
        self._queues = {
            "check_and_expand": list(check_fixtures),
            "extract_names": list(extract_names),
            "disambiguate_names": list(disambiguate_names),
            "resolve_mentions": list(resolve_mentions),
            "score_mentions": list(score_mentions),
            "summarize_evidence": [],
            "explain_scores": [],
        }
        self._explain = explain_scores or synthetic_explanations
        self._prompt_by_text = {load_prompt(name).text: name for name in self._queues}
        self.user_inputs: list[str] = []
        self.calls_by_prompt: Counter[str] = Counter()

    @property
    def calls(self) -> int:
        """How many requests reached the fake."""
        return len(self.user_inputs)

    def replay(self, *fixture_names: str) -> None:
        """Answer the next check-and-expand calls with these fixtures."""
        self._queues["check_and_expand"] = list(fixture_names)

    def generate_json(self, instructions: str, user_input: str) -> Any:
        """Parse the next recorded response for this prompt."""
        prompt = self._prompt_by_text[instructions]
        self.user_inputs.append(user_input)
        self.calls_by_prompt[prompt] += 1
        queue = self._queues[prompt]
        if prompt == "score_mentions" and not queue:
            return synthetic_signals(json.loads(user_input))
        if prompt == "summarize_evidence" and not queue:
            return synthetic_summaries(json.loads(user_input))
        if prompt == "explain_scores":
            return self._explain(json.loads(user_input))
        name = queue.pop(0) if len(queue) > 1 else queue[0]
        answer = parse_answer_json(recorded_response(name))
        if prompt == "extract_names":
            return _renumbered(answer, json.loads(user_input))
        return answer


def synthetic_signals(sent: dict[str, Any]) -> dict[str, Any]:
    """Answer a score_mentions batch the way the model would, by keywords.

    Every mention is read as about its restaurant, with quality and taste
    (and value when it talks price) sharing one sentiment, an overall
    verdict when a positive or negative word gives one, and an evidence
    span cut from the text itself.
    """
    return {"mentions": [_synthetic_signal(item) for item in sent["mentions"]]}


def _synthetic_signal(item: dict[str, Any]) -> dict[str, Any]:
    text = item["text"]
    lowered = text.lower()
    verdict = True
    if any(word in lowered for word in _NEGATIVE_WORDS):
        sentiment = -0.6
    elif any(word in lowered for word in _POSITIVE_WORDS):
        sentiment = 0.8
    else:
        sentiment, verdict = 0.3, False
    reading = {"sentiment": sentiment, "confidence": 0.8, "evidence": text[:60]}
    aspects = {"quality": reading, "taste": reading}
    if any(word in lowered for word in _VALUE_WORDS):
        aspects["value"] = reading
    if verdict:
        aspects["overall"] = reading
    return {
        "id": item["id"],
        "restaurant_match": 0.9,
        "language": "en",
        "aspects": aspects,
        "flags": {"sarcasm": False, "second_hand": "friend" in lowered},
    }


def synthetic_summaries(sent: dict[str, Any]) -> dict[str, Any]:
    """Answer a summarize_evidence batch as the model would, from counts.

    A restaurant asked for a summary gets one sentence citing every
    mention sent for it; each thin reading gets a note citing the
    mentions that gave it.
    """
    return {
        "restaurants": [
            {
                "id": restaurant["id"],
                "sentences": [
                    {
                        "text": f"Mentioned {len(restaurant['mentions'])} times.",
                        "mention_ids": [m["id"] for m in restaurant["mentions"]],
                    }
                ]
                if restaurant["summarize"]
                else [],
                "readings": {
                    reading: {
                        "text": f"{len(items)} people gave an opinion",
                        "mention_ids": [item["mention_id"] for item in items],
                    }
                    for reading, items in restaurant["readings"].items()
                },
            }
            for restaurant in sent["restaurants"]
        ]
    }


def synthetic_explanations(sent: dict[str, Any]) -> dict[str, Any]:
    """Answer an explain_scores batch with three sentences per restaurant.

    The first cites every mention sent for the restaurant; the other
    two cite its first and its last mention.
    """
    return {
        "restaurants": [
            {
                "id": restaurant["id"],
                "sentences": [
                    {
                        "text": f"Built from {len(ids)} mentions.",
                        "mention_ids": ids,
                    },
                    {
                        "text": "The first mention sets the tone.",
                        "mention_ids": ids[:1],
                    },
                    {"text": "The last one agrees.", "mention_ids": ids[-1:]},
                ],
            }
            for restaurant in sent["restaurants"]
            if (ids := [m["id"] for m in restaurant["mentions"]])
        ]
    }


def _renumbered(answer: Any, sent: dict[str, Any]) -> Any:
    """Rewrite Reddit ids in a recorded extraction as the batch's numbers.

    A batch item is matched to its Reddit post or comment by its text;
    cited items not in the batch are left out, as the model would.
    """
    reddit_ids = _reddit_id_by_text()
    batch_id = {reddit_ids.get(item["text"]): item["id"] for item in sent["items"]}
    restaurants = []
    for entry in answer.get("restaurants", []):
        ids = [batch_id[i] for i in entry.get("item_ids", []) if i in batch_id]
        if ids:
            restaurants.append({**entry, "item_ids": ids})
    return {"restaurants": restaurants}


_REDDIT_ID_BY_TEXT: dict[str, str] = {}


def _reddit_id_by_text() -> dict[str, str]:
    if not _REDDIT_ID_BY_TEXT:
        for path in REDDIT_FIXTURES_DIR.glob("thread_*.json"):
            thread = parse_thread(json.loads(path.read_text(encoding="utf-8")))
            for item in thread_items(thread, max_chars=2000):
                _REDDIT_ID_BY_TEXT[item.text] = item.item_id
    return _REDDIT_ID_BY_TEXT
