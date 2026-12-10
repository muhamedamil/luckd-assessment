"""Stage S1: decide whether a question is in scope and reword it twice."""

import logging
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from backend.ai.checked_calls import ask_checked
from backend.ai.gemini import AiClient, AiResponseError
from backend.ai.prompts import load_prompt
from backend.pipeline import StageContext, StageFunction, StageResult

logger = logging.getLogger(__name__)

PROMPT_NAME = "check_and_expand"
VARIATION_COUNT = 2
MAX_REASON_LENGTH = 200
MAX_VARIATION_LENGTH = 200

_EXAMPLE_QUESTION = "best biryani in Bengaluru"


class _ScopeAnswer(BaseModel):
    """The JSON shape the check-and-expand prompt asks for."""

    model_config = ConfigDict(strict=True, str_strip_whitespace=True)

    in_scope: bool
    reason: str = Field(min_length=1, max_length=MAX_REASON_LENGTH)
    variations: list[str]

    @model_validator(mode="after")
    def _require_two_distinct_variations_when_in_scope(self) -> "_ScopeAnswer":
        if not self.in_scope:
            return self
        if len(self.variations) != VARIATION_COUNT:
            raise ValueError(
                f"expected {VARIATION_COUNT} variations, got {len(self.variations)}"
            )
        cleaned = [variation.strip() for variation in self.variations]
        if any(not 0 < len(v) <= MAX_VARIATION_LENGTH for v in cleaned):
            raise ValueError(
                f"each variation must be 1-{MAX_VARIATION_LENGTH} characters"
            )
        if len({v.casefold() for v in cleaned}) != len(cleaned):
            raise ValueError("variations must differ from each other")
        self.variations = cleaned
        return self


@dataclass(frozen=True)
class ScopeCheck:
    """A checked S1 answer; `variations` is empty when out of scope."""

    in_scope: bool
    reason: str
    variations: tuple[str, ...]


def check_scope_answer(answer: Any) -> ScopeCheck:
    """Validate the AI's answer to the check-and-expand prompt.

    Raises:
        AiResponseError: naming every field that is missing or wrong.
    """
    try:
        parsed = _ScopeAnswer.model_validate(answer)
    except ValidationError as error:
        raise AiResponseError(
            f"check_and_expand answer rejected: {_describe(error)}"
        ) from error
    return ScopeCheck(
        in_scope=parsed.in_scope,
        reason=parsed.reason,
        variations=tuple(parsed.variations) if parsed.in_scope else (),
    )


def out_of_scope_reply(reason: str) -> str:
    """Return the polite reply shown for an out-of-scope question."""
    return (
        f"{reason} This app only answers questions about restaurants and food "
        f'in Bengaluru, so it did not search. Try something like "{_EXAMPLE_QUESTION}".'
    )


def check_and_expand_stage(client: AiClient) -> StageFunction:
    """Build stage S1 around `client`, using the newest prompt version."""
    prompt = load_prompt(PROMPT_NAME)

    def check_and_expand(context: StageContext) -> StageResult:
        output = ask_checked(
            context.services["gemini"],
            client,
            context.search.id,
            prompt,
            {"question": context.search.query},
            check_scope_answer,
        )
        check = output.value
        variations = {
            "queries": list(check.variations),
            "model": output.model,
            "prompt_version": output.prompt_version,
        }
        logger.info(
            "search=%s stage=check in_scope=%s variations=%d",
            context.search.id,
            check.in_scope,
            len(check.variations),
        )
        if not check.in_scope:
            return StageResult(
                outcome="out_of_scope",
                note=out_of_scope_reply(check.reason),
                variations=variations,
            )
        return StageResult(
            counts={"variations": len(check.variations)}, variations=variations
        )

    return check_and_expand


def _describe(error: ValidationError) -> str:
    """Summarize validation errors by field, leaving out the AI's text."""
    return "; ".join(
        f"{'.'.join(str(part) for part in issue['loc']) or 'answer'}: {issue['msg']}"
        for issue in error.errors(include_input=False, include_url=False)
    )
