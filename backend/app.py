"""FastAPI application: HTTP routes plus the background worker's lifecycle."""

import logging
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID

from fastapi import APIRouter, FastAPI, HTTPException, Request, status

from backend.api_models import (
    CreateSearchRequest,
    CreateSearchResponse,
    SearchDetail,
    SearchSummary,
    ServiceUsageResponse,
    StageDescription,
    StatusResponse,
)
from backend.core.budget import BudgetLedger
from backend.core.clock import Clock, SystemClock
from backend.core.db import apply_migrations, open_pool
from backend.core.guarded_calls import build_guarded_services
from backend.pipeline import Stage, stage_descriptions
from backend.searches import Search, SearchRepository
from backend.settings import Settings, load_settings
from backend.stages import default_stages
from backend.status import latest_prompt_versions, summarize_usage
from backend.worker import Worker

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api")


def create_app(
    settings: Settings | None = None,
    clock: Clock | None = None,
    stages: list[Stage] | None = None,
    start_worker: bool = True,
) -> FastAPI:
    """Build the app; tests pass fakes and drive the worker themselves."""
    resolved_clock = clock or SystemClock()
    resolved_stages = stages or default_stages()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        resolved_settings = settings or load_settings()
        pool = open_pool(resolved_settings)
        apply_migrations(pool)
        searches = SearchRepository(pool)
        services = build_guarded_services(resolved_settings, pool, resolved_clock)
        worker = Worker(
            searches=searches,
            stages=resolved_stages,
            clock=resolved_clock,
            services=services,
            idle_poll_seconds=resolved_settings.worker_idle_poll_seconds,
            paused_check_seconds=resolved_settings.paused_check_seconds,
        )
        app.state.searches = searches
        app.state.budget = BudgetLedger(pool, resolved_clock)
        app.state.settings = resolved_settings
        app.state.worker = worker
        app.state.clock = resolved_clock
        app.state.stages = resolved_stages

        stop_event = threading.Event()
        worker_thread: threading.Thread | None = None
        if start_worker:
            worker_thread = threading.Thread(
                target=worker.run_forever, args=(stop_event,), daemon=True
            )
            worker_thread.start()
        try:
            yield
        finally:
            stop_event.set()
            if worker_thread is not None:
                worker_thread.join(timeout=10)
            pool.close()

    app = FastAPI(title="Bengaluru Restaurant Search", lifespan=lifespan)
    app.include_router(router)
    return app


@router.post(
    "/searches",
    response_model=CreateSearchResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_search(body: CreateSearchRequest, request: Request) -> CreateSearchResponse:
    """Queue a new search for the question."""
    searches: SearchRepository = request.app.state.searches
    search = searches.create(body.query, request.app.state.clock.now())
    logger.info("search=%s queued", search.id)
    return CreateSearchResponse(search_id=search.id, reused=False)


@router.get("/searches", response_model=list[SearchSummary])
def list_searches(request: Request) -> list[SearchSummary]:
    """List searches newest first for the sidebar."""
    searches: SearchRepository = request.app.state.searches
    return [
        SearchSummary(
            id=search.id,
            query=search.query,
            status=search.status,
            outcome=search.outcome,
            created_at=search.created_at,
        )
        for search in searches.list_recent()
    ]


@router.get("/searches/{search_id}", response_model=SearchDetail)
def get_search(search_id: UUID, request: Request) -> SearchDetail:
    """Return one search with its progress or result snapshot."""
    searches: SearchRepository = request.app.state.searches
    search = searches.get(search_id)
    if search is None:
        raise HTTPException(status_code=404, detail="Search not found.")
    return _to_detail(search, request.app.state.stages)


@router.get("/status", response_model=StatusResponse)
def get_status(request: Request) -> StatusResponse:
    """Return today's usage against each cap, the model and prompt versions."""
    settings: Settings = request.app.state.settings
    budget: BudgetLedger = request.app.state.budget
    now = request.app.state.clock.now()
    return StatusResponse(
        services=[
            ServiceUsageResponse(
                **vars(summarize_usage(limits, budget.usage(limits), now))
            )
            for limits in settings.services.values()
        ],
        model=settings.ai_model,
        prompt_versions=latest_prompt_versions(),
    )


def _to_detail(search: Search, stages: list[Stage]) -> SearchDetail:
    return SearchDetail(
        id=search.id,
        query=search.query,
        status=search.status,
        outcome=search.outcome,
        stages=[StageDescription(**stage) for stage in stage_descriptions(stages)],
        stages_completed=search.stages_completed,
        counts=search.counts,
        status_note=search.status_note,
        resume_at=search.resume_at,
        created_at=search.created_at,
        started_at=search.started_at,
        finished_at=search.finished_at,
        result_snapshot=search.result_snapshot,
        run_summary=search.run_summary,
    )
