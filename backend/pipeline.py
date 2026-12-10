"""The ordered stages of a run and the contract each stage implements."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from backend.core.clock import Clock
from backend.core.guarded_calls import GuardedService
from backend.searches import Search


class SearchCancelledError(Exception):
    """Raised inside a stage when the user has cancelled its search."""


@dataclass(frozen=True)
class StageContext:
    """Everything a stage may use while running for one search.

    External calls go only through `services` (keyed by service name), so
    they are cached, budgeted and rate limited. `record_progress` saves
    live counts mid-stage; they stay visible if the stage pauses, fails or
    is cancelled. Long stages call `stop_if_cancelled` between AI batches.
    """

    search: Search
    counts: dict[str, Any]
    clock: Clock
    services: Mapping[str, GuardedService]
    record_progress: Callable[[dict[str, Any]], None]
    is_cancelled: Callable[[], bool]

    def stop_if_cancelled(self) -> None:
        """Raise `SearchCancelledError` if the search has been cancelled."""
        if self.is_cancelled():
            raise SearchCancelledError(str(self.search.id))


@dataclass(frozen=True)
class StageResult:
    """What a stage produced.

    `counts` are merged into the search's progress counts. Setting `outcome`
    ends the run early (for example an out-of-scope question, with `note`
    as the reply shown to the user); the final stage sets it together with
    `result_snapshot` and `run_summary`. `variations` is S1's stored output.
    """

    counts: dict[str, Any] = field(default_factory=dict)
    outcome: str | None = None
    result_snapshot: dict[str, Any] | None = None
    run_summary: dict[str, Any] | None = None
    note: str | None = None
    variations: dict[str, Any] | None = None


StageFunction = Callable[[StageContext], StageResult]


@dataclass(frozen=True)
class Stage:
    """One named step of a run."""

    key: str
    label: str
    run: StageFunction


def stage_descriptions(stages: list[Stage]) -> list[dict[str, str]]:
    """Return the stage keys and labels for the UI checklist."""
    return [{"key": stage.key, "label": stage.label} for stage in stages]
