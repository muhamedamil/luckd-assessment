"""What the status area shows: usage against caps, model, prompt versions."""

from dataclasses import dataclass
from datetime import datetime

from backend.core.budget import Usage, next_reset
from backend.settings import ServiceLimits


@dataclass(frozen=True)
class ServiceUsage:
    """One service's usage measured against the cap that matters most.

    `period` is "today" for daily caps (and uncapped services) and "total"
    for lifetime spend caps; `cap` is None when the service has no such cap.
    """

    service: str
    label: str
    usage_unit: str
    used: float
    cap: float | None
    period: str
    resets_at: datetime | None


def summarize_usage(limits: ServiceLimits, usage: Usage, now: datetime) -> ServiceUsage:
    """Pick the cap to show for a service and pair it with its usage."""
    if limits.daily_cap is not None:
        return ServiceUsage(
            service=limits.name,
            label=limits.label,
            usage_unit=limits.usage_unit,
            used=usage.today,
            cap=limits.daily_cap,
            period="today",
            resets_at=next_reset(now, limits.day_resets_in),
        )
    if limits.total_cap is not None:
        return ServiceUsage(
            service=limits.name,
            label=limits.label,
            usage_unit=limits.usage_unit,
            used=usage.total,
            cap=limits.total_cap,
            period="total",
            resets_at=None,
        )
    return ServiceUsage(
        service=limits.name,
        label=limits.label,
        usage_unit=limits.usage_unit,
        used=usage.today,
        cap=None,
        period="today",
        resets_at=next_reset(now, limits.day_resets_in),
    )
