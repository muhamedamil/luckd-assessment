"""Daily reset at midnight Pacific and spend caps, with a fake clock."""

from datetime import UTC, date, datetime

import pytest

from backend.core.budget import (
    BudgetExceededError,
    Usage,
    check_budget,
    next_reset,
    usage_day,
)
from backend.settings import ServiceLimits

GEMINI = ServiceLimits(
    name="gemini",
    label="Gemini calls",
    usage_unit="requests",
    day_resets_in="America/Los_Angeles",
    daily_cap=400,
)
APIFY = ServiceLimits(
    name="apify",
    label="Apify spend",
    usage_unit="usd",
    day_resets_in="UTC",
    per_search_cap=0.50,
    total_cap=3.50,
)

# 23:59 on 9 December in Pacific time (UTC-8 in winter).
JUST_BEFORE_PACIFIC_MIDNIGHT = datetime(2026, 12, 10, 7, 59, tzinfo=UTC)


def test_the_gemini_day_turns_over_at_midnight_pacific_not_utc() -> None:
    before = usage_day(JUST_BEFORE_PACIFIC_MIDNIGHT, GEMINI.day_resets_in)
    after = usage_day(
        JUST_BEFORE_PACIFIC_MIDNIGHT.replace(minute=0, hour=8), GEMINI.day_resets_in
    )

    assert before == date(2026, 12, 9)
    assert after == date(2026, 12, 10)


def test_other_services_turn_over_at_midnight_utc() -> None:
    assert usage_day(JUST_BEFORE_PACIFIC_MIDNIGHT, "UTC") == date(2026, 12, 10)


def test_next_reset_is_the_coming_pacific_midnight_in_utc() -> None:
    assert next_reset(JUST_BEFORE_PACIFIC_MIDNIGHT, "America/Los_Angeles") == (
        datetime(2026, 12, 10, 8, 0, tzinfo=UTC)
    )


def test_next_reset_follows_daylight_saving_time() -> None:
    summer = datetime(2026, 7, 1, 12, 0, tzinfo=UTC)
    assert next_reset(summer, "America/Los_Angeles") == (
        datetime(2026, 7, 2, 7, 0, tzinfo=UTC)
    )


def test_a_call_under_the_daily_cap_is_allowed() -> None:
    check_budget(
        GEMINI, Usage(today=399, this_search=0, total=399), 1, datetime.now(UTC)
    )


def test_the_daily_cap_pauses_until_midnight_pacific() -> None:
    with pytest.raises(BudgetExceededError) as raised:
        check_budget(
            GEMINI,
            Usage(today=400, this_search=12, total=5000),
            1,
            JUST_BEFORE_PACIFIC_MIDNIGHT,
        )

    assert raised.value.resume_at == datetime(2026, 12, 10, 8, 0, tzinfo=UTC)
    assert "midnight Pacific time" in raised.value.note


def test_the_per_search_spend_cap_has_no_resume_time() -> None:
    with pytest.raises(BudgetExceededError) as raised:
        check_budget(
            APIFY, Usage(today=0.4, this_search=0.4, total=0.4), 0.2, datetime.now(UTC)
        )

    assert raised.value.resume_at is None
    assert "$0.50" in raised.value.note


def test_the_total_spend_cap_holds_across_searches() -> None:
    with pytest.raises(BudgetExceededError) as raised:
        check_budget(
            APIFY, Usage(today=0.0, this_search=0.0, total=3.40), 0.2, datetime.now(UTC)
        )

    assert "$3.50" in raised.value.note


def test_spend_exactly_at_the_cap_is_allowed() -> None:
    check_budget(
        APIFY, Usage(today=0.0, this_search=0.25, total=1.0), 0.25, datetime.now(UTC)
    )
