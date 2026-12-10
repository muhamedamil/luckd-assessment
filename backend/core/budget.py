"""Persistent usage counters and the caps they are checked against."""

import logging
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from psycopg import Connection
from psycopg_pool import ConnectionPool

from backend.core.clock import Clock
from backend.settings import ServiceLimits

logger = logging.getLogger(__name__)

_RESET_DESCRIPTIONS = {
    "America/Los_Angeles": "midnight Pacific time",
    "UTC": "midnight UTC",
}


class BudgetExceededError(Exception):
    """Raised before a call that would push a service past one of its caps.

    `note` is plain language for the user. `resume_at` is when the cap
    resets, or None when it never does within the run (a spend cap).
    """

    def __init__(self, service: str, note: str, resume_at: datetime | None) -> None:
        super().__init__(note)
        self.service = service
        self.note = note
        self.resume_at = resume_at


@dataclass(frozen=True)
class Usage:
    """How much of a service has been used, in its usage unit."""

    today: float
    this_search: float
    total: float


def usage_day(instant: datetime, day_resets_in: str) -> date:
    """Return the service's usage day that `instant` falls in."""
    return instant.astimezone(ZoneInfo(day_resets_in)).date()


def next_reset(instant: datetime, day_resets_in: str) -> datetime:
    """Return the next midnight in the service's time zone, as UTC."""
    zone = ZoneInfo(day_resets_in)
    tomorrow = instant.astimezone(zone).date() + timedelta(days=1)
    return datetime.combine(tomorrow, time.min, tzinfo=zone).astimezone(UTC)


def has_usage_cap(limits: ServiceLimits) -> bool:
    """Return whether any daily, per-search or total cap applies."""
    return any(
        cap is not None
        for cap in (limits.daily_cap, limits.per_search_cap, limits.total_cap)
    )


def check_budget(
    limits: ServiceLimits, usage: Usage, cost: float, now: datetime
) -> None:
    """Raise if spending `cost` more would exceed any of the service's caps.

    Raises:
        BudgetExceededError: naming the cap and when (if ever) it resets.
    """
    if limits.daily_cap is not None and usage.today + cost > limits.daily_cap:
        reset_description = _RESET_DESCRIPTIONS.get(
            limits.day_resets_in, f"midnight ({limits.day_resets_in})"
        )
        raise BudgetExceededError(
            limits.name,
            f"Paused: today's free {limits.label} allowance "
            f"({_format_amount(limits.daily_cap, limits.usage_unit)}) is used up. "
            f"This search resumes automatically after {reset_description}.",
            next_reset(now, limits.day_resets_in),
        )
    if (
        limits.per_search_cap is not None
        and usage.this_search + cost > limits.per_search_cap
    ):
        raise BudgetExceededError(
            limits.name,
            f"The {limits.label} cap for one search "
            f"({_format_amount(limits.per_search_cap, limits.usage_unit)}) "
            "is reached.",
            None,
        )
    if limits.total_cap is not None and usage.total + cost > limits.total_cap:
        raise BudgetExceededError(
            limits.name,
            f"The total {limits.label} cap "
            f"({_format_amount(limits.total_cap, limits.usage_unit)}) is reached.",
            None,
        )


def _format_amount(amount: float, usage_unit: str) -> str:
    if usage_unit == "usd":
        return f"${amount:.2f}"
    return f"{amount:g} {usage_unit}"


class BudgetLedger:
    """Charges external calls against their caps, persisted in Postgres."""

    def __init__(self, pool: ConnectionPool, clock: Clock) -> None:
        self._pool = pool
        self._clock = clock

    def charge(
        self, limits: ServiceLimits, search_id: UUID | None, cost: float = 1.0
    ) -> None:
        """Record `cost` against the service, or raise if a cap would be passed.

        The check and the insert share one transaction holding a per-service
        lock, so concurrent calls cannot both squeeze under a cap.

        Raises:
            BudgetExceededError: if a cap would be exceeded; nothing is recorded.
        """
        now = self._clock.now()
        day = usage_day(now, limits.day_resets_in)
        if not has_usage_cap(limits):
            # Nothing to check, so no lock or read: one insert, one round trip.
            with self._pool.connection() as conn:
                self._record(conn, limits.name, day, search_id, cost, now)
            return
        with self._pool.connection() as conn, conn.transaction():
            conn.execute(
                "select pg_advisory_xact_lock(hashtext('budget:' || %s))",
                (limits.name,),
            )
            usage = self._read_usage(conn, limits.name, day, search_id)
            try:
                check_budget(limits, usage, cost, now)
            except BudgetExceededError:
                logger.info(
                    "service=%s search=%s cap reached (today=%s total=%s)",
                    limits.name,
                    search_id,
                    usage.today,
                    usage.total,
                )
                raise
            self._record(conn, limits.name, day, search_id, cost, now)

    def usage(self, limits: ServiceLimits, search_id: UUID | None = None) -> Usage:
        """Return the service's usage today, for one search, and in total."""
        day = usage_day(self._clock.now(), limits.day_resets_in)
        with self._pool.connection() as conn:
            return self._read_usage(conn, limits.name, day, search_id)

    @staticmethod
    def _record(
        conn: Connection,
        service: str,
        day: date,
        search_id: UUID | None,
        cost: float,
        now: datetime,
    ) -> None:
        conn.execute(
            "insert into budget_usage"
            " (service, usage_day, search_id, amount, recorded_at)"
            " values (%s, %s, %s, %s, %s)",
            (service, day, search_id, cost, now),
        )

    @staticmethod
    def _read_usage(
        conn: Connection, service: str, day: date, search_id: UUID | None
    ) -> Usage:
        row = conn.execute(
            "select"
            " coalesce(sum(amount) filter (where usage_day = %s), 0),"
            " coalesce(sum(amount) filter (where search_id = %s), 0),"
            " coalesce(sum(amount), 0)"
            " from budget_usage where service = %s",
            (day, search_id, service),
        ).fetchone()
        if row is None:
            raise RuntimeError("Aggregate over budget_usage returned no row")
        return Usage(
            today=float(row[0]), this_search=float(row[1]), total=float(row[2])
        )
