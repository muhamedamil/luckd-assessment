"""Request and response shapes for the HTTP API."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

MAX_QUERY_LENGTH = 200


class CreateSearchRequest(BaseModel):
    """A new question from the user."""

    query: str = Field(min_length=1, max_length=MAX_QUERY_LENGTH)

    @field_validator("query")
    @classmethod
    def _strip_and_require_text(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Type a question about restaurants in Bengaluru.")
        return stripped


class CreateSearchResponse(BaseModel):
    """The search created (or reused) for a question."""

    search_id: UUID
    reused: bool


class SearchSummary(BaseModel):
    """One row of the sidebar."""

    id: UUID
    query: str
    status: str
    outcome: str | None
    created_at: datetime


class StageDescription(BaseModel):
    """One entry of the progress checklist."""

    key: str
    label: str


class QueryThreads(BaseModel):
    """How many of the broad pass's kept threads one query found."""

    query: str
    threads: int


class FrozenRestaurantResponse(BaseModel):
    """One restaurant of a search's frozen list and why it was chosen."""

    rank: int
    restaurant_id: UUID
    name: str
    area: str | None
    threads: int
    authors: int
    upvotes: int


class SearchDetail(BaseModel):
    """Everything the UI needs to show one search."""

    id: UUID
    query: str
    status: str
    outcome: str | None
    stages: list[StageDescription]
    stages_completed: int
    counts: dict[str, Any]
    # Searches ahead of this one; set only while it is queued.
    queue_position: int | None
    status_note: str | None
    resume_at: datetime | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    result_snapshot: dict[str, Any] | None
    run_summary: dict[str, Any] | None
    # Rewordings of the question from stage S1; empty until it has run.
    variations: list[str]
    # The question and each variation with the kept threads it found;
    # empty until the broad pass has run.
    threads_per_query: list[QueryThreads]
    # The restaurants S4 froze, ranked by discussion; empty until then
    # and for a search that stopped with too little discussion.
    frozen_list: list[FrozenRestaurantResponse]


class ServiceUsageResponse(BaseModel):
    """One service's usage against its cap, for the sidebar footer."""

    service: str
    label: str
    usage_unit: str
    used: float
    cap: float | None
    period: str
    resets_at: datetime | None


class StatusResponse(BaseModel):
    """Today's usage per service plus the AI model and prompt versions."""

    services: list[ServiceUsageResponse]
    model: str
    prompt_versions: dict[str, str]
