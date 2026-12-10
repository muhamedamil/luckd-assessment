"""Recorded Gemini `generateContent` responses and a fake that replays them."""

import json
from pathlib import Path
from typing import Any

from backend.ai.gemini import parse_answer_json

FIXTURES_DIR = Path(__file__).parent / "fixtures" / "gemini"


def recorded_response(name: str) -> dict[str, Any]:
    """Return the recorded HTTP body of `fixtures/gemini/<name>.json`."""
    return json.loads((FIXTURES_DIR / f"{name}.json").read_text(encoding="utf-8"))


class FakeGeminiClient:
    """Replays one recorded response per call through the real answer parser.

    Counts calls and keeps each user input, so tests can check that a
    cached answer made no call.
    """

    model = "fake-gemini"

    def __init__(self, *fixture_names: str) -> None:
        self._fixture_names = list(fixture_names)
        self.user_inputs: list[str] = []

    @property
    def calls(self) -> int:
        """How many requests reached the fake."""
        return len(self.user_inputs)

    def replay(self, *fixture_names: str) -> None:
        """Answer the next calls with these fixtures instead."""
        self._fixture_names = list(fixture_names)

    def generate_json(self, instructions: str, user_input: str) -> Any:
        """Parse the next recorded response, repeating the last one."""
        self.user_inputs.append(user_input)
        name = (
            self._fixture_names.pop(0)
            if len(self._fixture_names) > 1
            else self._fixture_names[0]
        )
        return parse_answer_json(recorded_response(name))
