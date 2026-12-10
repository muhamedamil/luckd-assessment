"""Gemini over its REST API: temperature 0, JSON output, no fallback model."""

import json
import logging
from typing import Any, Protocol

import httpx2

from backend.core.errors import UserFacingError
from backend.core.rate_limiter import RateLimitedError, ServerBusyError

logger = logging.getLogger(__name__)

_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"

AI_UNAVAILABLE_NOTE = (
    "The AI service could not be reached. Nothing that was already collected "
    "was lost; use Retry to try again."
)
AI_RESPONSE_NOTE = (
    "The AI gave an answer the app could not read. Nothing that was already "
    "collected was lost; use Retry to ask again."
)
MISSING_KEY_NOTE = (
    "GEMINI_API_KEY is not set, so the app cannot ask the AI. Add it to .env, "
    "restart the backend and use Retry."
)


class AiUnavailableError(UserFacingError):
    """The AI service is missing a key, unreachable or answered an error."""


class AiServerBusyError(AiUnavailableError, ServerBusyError):
    """Gemini answered 5xx or the connection failed; worth retrying."""


class AiResponseError(UserFacingError):
    """The AI answered, but not with usable JSON of the expected shape.

    `reason` says what was wrong, for the log and for tests.
    """

    def __init__(self, reason: str) -> None:
        super().__init__(AI_RESPONSE_NOTE, reason)
        self.reason = reason


class AiClient(Protocol):
    """Anything that answers a prompt with parsed JSON.

    `model` is stored with every output and is part of its cache key.
    """

    @property
    def model(self) -> str:
        """The model id the answers come from."""
        ...

    def generate_json(self, instructions: str, user_input: str) -> Any:
        """Return the parsed JSON answer to `user_input` under `instructions`.

        Raises:
            RateLimitedError: on a 429, so the caller can back off.
            AiUnavailableError: if the service cannot answer.
            AiResponseError: if the answer is not valid JSON.
        """
        ...


class GeminiClient:
    """Calls one Gemini model through `generateContent`."""

    def __init__(
        self,
        api_key: str | None,
        model: str,
        timeout_seconds: float,
        http_client: httpx2.Client | None = None,
    ) -> None:
        self._api_key = api_key
        self._model = model
        self._http = http_client or httpx2.Client(timeout=timeout_seconds)

    @property
    def model(self) -> str:
        """The configured model id."""
        return self._model

    def generate_json(self, instructions: str, user_input: str) -> Any:
        """Ask the model and return its parsed JSON answer."""
        if not self._api_key:
            raise AiUnavailableError(MISSING_KEY_NOTE, "GEMINI_API_KEY is not set")
        try:
            response = self._http.post(
                f"{_API_BASE}/{self._model}:generateContent",
                headers={"x-goog-api-key": self._api_key},
                json=_request_body(instructions, user_input),
            )
        except httpx2.HTTPError as error:
            raise AiServerBusyError(
                AI_UNAVAILABLE_NOTE, f"Gemini request failed: {type(error).__name__}"
            ) from error
        if response.status_code == 429:
            raise RateLimitedError("gemini answered 429")
        if response.status_code >= 500:
            raise AiServerBusyError(
                AI_UNAVAILABLE_NOTE, f"Gemini answered HTTP {response.status_code}"
            )
        if response.status_code >= 400:
            # The body can echo the request, so only the status is logged.
            raise AiUnavailableError(
                AI_UNAVAILABLE_NOTE, f"Gemini answered HTTP {response.status_code}"
            )
        try:
            body = response.json()
        except ValueError as error:
            raise AiResponseError("Gemini's HTTP body is not JSON") from error
        return parse_answer_json(body)


def _request_body(instructions: str, user_input: str) -> dict[str, Any]:
    return {
        "systemInstruction": {"parts": [{"text": instructions}]},
        "contents": [{"role": "user", "parts": [{"text": user_input}]}],
        "generationConfig": {
            "temperature": 0,
            "responseMimeType": "application/json",
        },
    }


def parse_answer_json(body: Any) -> Any:
    """Extract and parse the JSON answer from a `generateContent` response.

    Raises:
        AiResponseError: if the prompt was blocked, there is no answer
            text, or the text is not valid JSON.
    """
    if not isinstance(body, dict):
        raise AiResponseError("Gemini response is not a JSON object")
    block_reason = (body.get("promptFeedback") or {}).get("blockReason")
    if block_reason:
        raise AiResponseError(f"Gemini blocked the prompt: {block_reason}")
    candidates = body.get("candidates")
    if not isinstance(candidates, list) or not candidates:
        raise AiResponseError("Gemini response has no candidates")
    candidate = candidates[0] if isinstance(candidates[0], dict) else {}
    parts = (candidate.get("content") or {}).get("parts") or []
    # Thinking models may add "thought" parts; only the answer counts.
    text = "".join(
        part.get("text", "")
        for part in parts
        if isinstance(part, dict) and not part.get("thought")
    )
    if not text.strip():
        finish_reason = candidate.get("finishReason", "unknown")
        raise AiResponseError(f"Gemini returned no text (finish: {finish_reason})")
    try:
        return json.loads(text)
    except json.JSONDecodeError as error:
        raise AiResponseError(
            f"Gemini answer is not valid JSON: {error.msg}"
        ) from error
