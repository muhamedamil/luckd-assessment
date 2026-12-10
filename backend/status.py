"""What the status area shows: usage against caps, model, prompt versions."""

import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from backend.core.budget import Usage, next_reset
from backend.settings import ServiceLimits

PROMPTS_DIR = Path(__file__).parent / "prompts"

_PROMPT_FILE = re.compile(r"^(?P<name>.+)\.v(?P<version>\d+)\.md$")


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


def latest_prompt_versions(prompts_dir: Path = PROMPTS_DIR) -> dict[str, str]:
    """Return each prompt's newest version, e.g. {"check_and_expand": "v2"}."""
    latest: dict[str, int] = {}
    if prompts_dir.is_dir():
        for path in prompts_dir.glob("*.md"):
            match = _PROMPT_FILE.match(path.name)
            if match:
                name, version = match["name"], int(match["version"])
                latest[name] = max(version, latest.get(name, 0))
    return {name: f"v{version}" for name, version in sorted(latest.items())}
