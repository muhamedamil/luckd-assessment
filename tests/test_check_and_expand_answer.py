"""S1 accepts only a well-formed scope answer and says why it rejects one."""

import pytest

from backend.ai.gemini import AiResponseError, parse_answer_json
from backend.stages.check_and_expand import check_scope_answer
from tests.gemini_fixtures import recorded_response


def _recorded_answer(name: str) -> object:
    return parse_answer_json(recorded_response(name))


def test_an_in_scope_answer_gives_two_variations() -> None:
    check = check_scope_answer(_recorded_answer("check_in_scope"))

    assert check.in_scope is True
    assert check.reason
    assert check.variations == (
        "best restaurants in Indiranagar Bangalore",
        "where to eat in Indiranagar",
    )


def test_an_out_of_scope_answer_gives_a_reason_and_no_variations() -> None:
    check = check_scope_answer(_recorded_answer("check_out_of_scope"))

    assert check.in_scope is False
    assert "Mumbai" in check.reason
    assert check.variations == ()


def test_malformed_json_is_rejected_with_a_reason() -> None:
    with pytest.raises(AiResponseError) as rejected:
        check_scope_answer(_recorded_answer("check_malformed_json"))

    assert "not valid JSON" in rejected.value.reason


def test_missing_fields_are_rejected_naming_the_field() -> None:
    with pytest.raises(AiResponseError) as rejected:
        check_scope_answer(_recorded_answer("check_missing_fields"))

    assert "variations" in rejected.value.reason
    assert "required" in rejected.value.reason.lower()


@pytest.mark.parametrize(
    ("answer", "expected_reason"),
    [
        (
            {"in_scope": True, "reason": "Biryani.", "variations": ["only one"]},
            "expected 2 variations",
        ),
        (
            {"in_scope": True, "reason": "Biryani.", "variations": ["a b", "A B "]},
            "differ",
        ),
        (
            {"in_scope": True, "reason": "Biryani.", "variations": ["ok", "  "]},
            "1-200 characters",
        ),
        (
            {"in_scope": "yes", "reason": "Biryani.", "variations": ["a", "b"]},
            "in_scope",
        ),
        ({"in_scope": False, "reason": "", "variations": []}, "reason"),
        (["not", "an", "object"], "answer"),
    ],
)
def test_wrong_shapes_are_rejected_with_a_reason(
    answer: object, expected_reason: str
) -> None:
    with pytest.raises(AiResponseError) as rejected:
        check_scope_answer(answer)

    assert expected_reason in rejected.value.reason
