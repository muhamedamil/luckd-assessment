"""The Gemini client sends a JSON, temperature-0 request and reads the answer."""

import json

import httpx2
import pytest

from backend.ai.gemini import AiResponseError, AiUnavailableError, GeminiClient
from backend.core.rate_limiter import RateLimitedError, ServerBusyError
from tests.gemini_fixtures import recorded_response


def _client_answering(
    status_code: int, body: object, seen: list[httpx2.Request] | None = None
) -> GeminiClient:
    def handle(request: httpx2.Request) -> httpx2.Response:
        if seen is not None:
            seen.append(request)
        return httpx2.Response(status_code, json=body)

    return GeminiClient(
        api_key="test-key",
        model="gemini-test-model",
        timeout_seconds=5,
        http_client=httpx2.Client(transport=httpx2.MockTransport(handle)),
    )


def test_a_valid_answer_is_parsed_from_the_recorded_response() -> None:
    seen: list[httpx2.Request] = []
    client = _client_answering(200, recorded_response("check_in_scope"), seen)

    answer = client.generate_json("Decide the scope.", '{"question": "biryani"}')

    assert answer["in_scope"] is True
    assert len(answer["variations"]) == 2
    request = seen[0]
    assert "models/gemini-test-model:generateContent" in str(request.url)
    assert request.headers["x-goog-api-key"] == "test-key"
    sent = json.loads(request.content)
    assert sent["generationConfig"] == {
        "temperature": 0,
        "responseMimeType": "application/json",
    }
    assert sent["systemInstruction"]["parts"][0]["text"] == "Decide the scope."


def test_truncated_json_is_rejected_with_a_reason() -> None:
    client = _client_answering(200, recorded_response("check_malformed_json"))

    with pytest.raises(AiResponseError) as rejected:
        client.generate_json("Decide the scope.", "{}")

    assert "not valid JSON" in rejected.value.reason
    assert "Retry" in rejected.value.note


def test_a_blocked_prompt_is_rejected_with_a_reason() -> None:
    client = _client_answering(200, recorded_response("blocked_prompt"))

    with pytest.raises(AiResponseError) as rejected:
        client.generate_json("Decide the scope.", "{}")

    assert "SAFETY" in rejected.value.reason


def test_a_429_is_reported_as_rate_limited_for_the_backoff() -> None:
    client = _client_answering(429, {"error": {"code": 429}})

    with pytest.raises(RateLimitedError):
        client.generate_json("Decide the scope.", "{}")


def test_a_server_error_becomes_a_plain_note() -> None:
    client = _client_answering(503, {"error": {"code": 503}})

    with pytest.raises(AiUnavailableError) as unavailable:
        client.generate_json("Decide the scope.", "{}")

    assert "503" in unavailable.value.detail
    assert "503" not in unavailable.value.note
    # Worth retrying: the guarded call backs off before giving up.
    assert isinstance(unavailable.value, ServerBusyError)


def test_a_client_error_is_not_retried() -> None:
    client = _client_answering(400, {"error": {"code": 400}})

    with pytest.raises(AiUnavailableError) as unavailable:
        client.generate_json("Decide the scope.", "{}")

    assert not isinstance(unavailable.value, ServerBusyError)


def test_a_missing_api_key_says_what_to_set_without_calling() -> None:
    seen: list[httpx2.Request] = []

    def handle(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(200, json=recorded_response("check_in_scope"))

    client = GeminiClient(
        api_key=None,
        model="gemini-test-model",
        timeout_seconds=5,
        http_client=httpx2.Client(transport=httpx2.MockTransport(handle)),
    )

    with pytest.raises(AiUnavailableError) as unavailable:
        client.generate_json("Decide the scope.", "{}")

    assert "GEMINI_API_KEY" in unavailable.value.note
    assert seen == []
