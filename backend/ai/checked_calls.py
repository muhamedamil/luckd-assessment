"""AI calls that pass through the limits and only accept checked answers."""

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Generic, TypeVar
from uuid import UUID

from backend.ai.gemini import AiClient
from backend.ai.prompts import Prompt
from backend.core.cache import ai_signature
from backend.core.guarded_calls import GuardedService

logger = logging.getLogger(__name__)

T = TypeVar("T")


@dataclass(frozen=True)
class AiOutput(Generic[T]):
    """A checked AI answer with the model and prompt version behind it."""

    value: T
    model: str
    prompt_version: str


def ask_checked(
    gemini: GuardedService,
    client: AiClient,
    search_id: UUID | None,
    prompt: Prompt,
    payload: Any,
    check: Callable[[Any], T],
) -> AiOutput[T]:
    """Ask the AI about `payload` and return the answer once `check` accepts it.

    The call is cached, budgeted and rate limited under the model and
    prompt version. `check` runs before the answer is cached, so an answer
    it rejects (raising `AiResponseError`) is never reused: Retry asks
    again. It runs once more on the stored answer, which is cheap.
    """
    user_input = json.dumps(payload, ensure_ascii=False)

    def ask_and_check() -> Any:
        answer = client.generate_json(prompt.text, user_input)
        check(answer)
        return answer

    answer = gemini.call(
        search_id,
        ai_signature(client.model, prompt.version, payload),
        ask_and_check,
    )
    return AiOutput(
        value=check(answer), model=client.model, prompt_version=prompt.version
    )
