"""FastAPI application: HTTP routes plus the background worker's lifecycle."""

import logging
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from uuid import UUID

from fastapi import APIRouter, FastAPI, HTTPException, Request, Response, status

from backend.ai.gemini import AiClient, GeminiClient
from backend.ai.prompts import latest_prompt_versions
from backend.api_models import (
    CreateSearchRequest,
    CreateSearchResponse,
    EvaluationResponse,
    FrozenRestaurantResponse,
    MentionAspect,
    MentionResponse,
    QueryThreads,
    RestaurantEvidence,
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
from backend.current_results import current_results
from backend.evaluation.run import EvaluationRunner
from backend.evaluations import Evaluation, EvaluationRepository
from backend.frozen_lists import FrozenListRepository
from backend.instagram.client import ApifyClient, HttpApifyClient
from backend.mentions import MentionRepository, StoredMention
from backend.pipeline import Stage, stage_descriptions
from backend.reddit.client import PrawRedditClient, RedditClient
from backend.restaurant_scores import RestaurantScoreRepository
from backend.restaurants import RestaurantRepository
from backend.scoring.aggregate import mention_weights, sentiment_bucket
from backend.scoring.signals import FLAG_NAMES, Signal
from backend.search_candidates import SearchCandidateRepository
from backend.search_threads import SearchThreadRepository
from backend.searches import ACTIVE_STATUSES, Search, SearchRepository
from backend.settings import Settings, load_settings
from backend.stages import StageStores, default_stages
from backend.status import summarize_usage
from backend.worker import Worker

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api")


def create_app(
    settings: Settings | None = None,
    clock: Clock | None = None,
    stages: list[Stage] | None = None,
    start_worker: bool = True,
    ai_client: AiClient | None = None,
    reddit_client: RedditClient | None = None,
    apify_client: ApifyClient | None = None,
) -> FastAPI:
    """Build the app; tests pass fakes and drive the worker themselves."""
    resolved_clock = clock or SystemClock()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        resolved_settings = settings or load_settings()
        pool = open_pool(resolved_settings)
        apply_migrations(pool)
        searches = SearchRepository(pool)
        stores = StageStores(
            search_threads=SearchThreadRepository(pool),
            search_candidates=SearchCandidateRepository(pool),
            restaurants=RestaurantRepository(pool),
            frozen_lists=FrozenListRepository(pool),
            mentions=MentionRepository(pool),
            scores=RestaurantScoreRepository(pool),
        )
        resolved_stages = stages or default_stages(
            ai_client or _gemini_client(resolved_settings),
            reddit_client or PrawRedditClient(resolved_settings.reddit),
            apify_client
            or HttpApifyClient(
                resolved_settings.instagram,
                resolved_settings.services["apify"].timeout_seconds or 300,
                resolved_clock,
            ),
            resolved_settings,
            stores,
        )
        services = build_guarded_services(resolved_settings, pool, resolved_clock)
        evaluations = EvaluationRepository(pool)
        worker = Worker(
            searches=searches,
            stages=resolved_stages,
            clock=resolved_clock,
            services=services,
            idle_poll_seconds=resolved_settings.worker_idle_poll_seconds,
            paused_check_seconds=resolved_settings.paused_check_seconds,
            evaluations=evaluations,
            evaluation_runner=EvaluationRunner(
                ai_client or _gemini_client(resolved_settings),
                stores.mentions,
                stores.scores,
                resolved_settings.scoring,
                resolved_settings.evaluation,
            ),
        )
        app.state.searches = searches
        app.state.evaluations = evaluations
        app.state.search_threads = stores.search_threads
        app.state.frozen_lists = stores.frozen_lists
        app.state.mentions = stores.mentions
        app.state.scores = stores.scores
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
def create_search(
    body: CreateSearchRequest, request: Request, response: Response
) -> CreateSearchResponse:
    """Queue a new search, or reopen a recent completed one of the same question."""
    searches: SearchRepository = request.app.state.searches
    now = request.app.state.clock.now()
    existing = searches.find_reusable(body.query, now)
    if existing is not None:
        logger.info("search=%s reused for an identical question", existing.id)
        response.status_code = status.HTTP_200_OK
        return CreateSearchResponse(search_id=existing.id, reused=True)
    search = searches.create(body.query, now)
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
    return _to_detail(_get_or_404(searches, search_id), request)


@router.post("/searches/{search_id}/cancel", response_model=SearchDetail)
def cancel_search(search_id: UUID, request: Request) -> SearchDetail:
    """Cancel a queued, running or paused search; its progress is kept."""
    searches: SearchRepository = request.app.state.searches
    _get_or_404(searches, search_id)
    cancelled = searches.cancel(search_id, request.app.state.clock.now())
    if cancelled is None:
        raise HTTPException(status_code=409, detail="This search has already finished.")
    logger.info("search=%s cancelled", search_id)
    return _to_detail(cancelled, request)


@router.post("/searches/{search_id}/retry", response_model=SearchDetail)
def retry_search(search_id: UUID, request: Request) -> SearchDetail:
    """Queue a failed search again; it continues from its last completed stage."""
    searches: SearchRepository = request.app.state.searches
    _get_or_404(searches, search_id)
    requeued = searches.requeue_failed(search_id)
    if requeued is None:
        raise HTTPException(status_code=409, detail="Only a failed search can retry.")
    logger.info(
        "search=%s requeued for retry from stage %d",
        search_id,
        requeued.stages_completed,
    )
    return _to_detail(requeued, request)


@router.post(
    "/searches/{search_id}/run-again",
    response_model=CreateSearchResponse,
    status_code=status.HTTP_201_CREATED,
)
def run_search_again(search_id: UUID, request: Request) -> CreateSearchResponse:
    """Start a fresh search for the same question, skipping reuse."""
    searches: SearchRepository = request.app.state.searches
    original = _get_or_404(searches, search_id)
    if original.status in ACTIVE_STATUSES:
        raise HTTPException(status_code=409, detail="This search is still in progress.")
    search = searches.create(original.query, request.app.state.clock.now())
    logger.info("search=%s queued to run %s again", search.id, original.id)
    return CreateSearchResponse(search_id=search.id, reused=False)


@router.get(
    "/searches/{search_id}/restaurants/{restaurant_id}",
    response_model=RestaurantEvidence,
)
def get_restaurant_evidence(
    search_id: UUID, restaurant_id: UUID, request: Request
) -> RestaurantEvidence:
    """Return the mentions behind one restaurant of a search's frozen list.

    A finished search shows only mentions collected by the time it
    finished, so a newer search's collection does not change it.
    """
    searches: SearchRepository = request.app.state.searches
    search = _get_or_404(searches, search_id)
    frozen_lists: FrozenListRepository = request.app.state.frozen_lists
    restaurant = next(
        (
            entry
            for entry in frozen_lists.frozen_list(search.id)
            if entry.restaurant_id == restaurant_id
        ),
        None,
    )
    if restaurant is None:
        raise HTTPException(
            status_code=404, detail="That restaurant is not part of this search."
        )
    mentions: MentionRepository = request.app.state.mentions
    settings: Settings = request.app.state.settings
    stored = mentions.for_restaurant(restaurant_id, search.finished_at)
    scored = mentions.scored([restaurant_id], search.finished_at).get(restaurant_id, [])
    weights = mention_weights(scored, settings.scoring)
    return RestaurantEvidence(
        restaurant_id=restaurant.restaurant_id,
        name=restaurant.name,
        area=restaurant.area,
        scores=_restaurant_scores(search, restaurant_id, request),
        mentions=[
            _mention_response(mention, weights.get(mention.id, {}), settings)
            for mention in stored
        ],
    )


def _mention_response(
    mention: StoredMention, weights: dict[str, float], settings: Settings
) -> MentionResponse:
    """Describe one mention with its reading and weight per aspect."""
    signal = Signal.from_json(mention.signal) if mention.signal else None
    return MentionResponse(
        id=mention.id,
        platform=mention.platform,
        source_type=mention.source_type,
        url=mention.url,
        text=mention.raw_text,
        clean_text=mention.clean_text,
        relevant_sentence=mention.relevant_sentence,
        parent_context=mention.parent_context,
        upvotes=mention.upvotes,
        posted_at=mention.posted_at,
        language=mention.language,
        exclusion_reason=mention.exclusion_reason,
        aspects={}
        if signal is None
        else {
            aspect: MentionAspect(
                sentiment=reading.sentiment,
                bucket=sentiment_bucket(reading.sentiment, settings.scoring),
                confidence=reading.confidence,
                evidence=reading.evidence,
                # An excluded mention carries no weight whatever it says.
                weight=round(weights.get(aspect, 0.0), 3),
            )
            for aspect, reading in signal.aspects.items()
        },
        signal_flags=[]
        if signal is None
        else [name for name in FLAG_NAMES if signal.flagged(name)],
        signal_failed=mention.signal_failed,
    )


def _restaurant_scores(
    search: Search, restaurant_id: UUID, request: Request
) -> dict[str, Any] | None:
    """Return the restaurant's row of the snapshot or the partial results."""
    if search.result_snapshot is not None:
        rows = search.result_snapshot.get("restaurants", [])
    else:
        rows = (_partial_results(search, request) or {}).get("restaurants", [])
    return next((row for row in rows if row.get("id") == str(restaurant_id)), None)


@router.post(
    "/evaluations",
    response_model=EvaluationResponse,
    status_code=status.HTTP_201_CREATED,
)
def start_evaluation(request: Request, response: Response) -> EvaluationResponse:
    """Queue an evaluation, or return the one already waiting or running."""
    evaluations: EvaluationRepository = request.app.state.evaluations
    active = evaluations.active()
    if active is not None:
        response.status_code = status.HTTP_200_OK
        return _evaluation_response(active, request)
    evaluation = evaluations.create(request.app.state.clock.now())
    logger.info("evaluation=%s queued", evaluation.id)
    return _evaluation_response(evaluation, request)


@router.get("/evaluations/latest", response_model=EvaluationResponse | None)
def latest_evaluation(request: Request) -> EvaluationResponse | None:
    """Return the most recent evaluation, or null if none was ever run."""
    evaluations: EvaluationRepository = request.app.state.evaluations
    latest = evaluations.latest()
    return _evaluation_response(latest, request) if latest is not None else None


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


def _gemini_client(settings: Settings) -> GeminiClient:
    gemini_limits = settings.services["gemini"]
    return GeminiClient(
        api_key=settings.gemini_api_key,
        model=settings.ai_model,
        timeout_seconds=gemini_limits.timeout_seconds or 60,
    )


def _evaluation_response(
    evaluation: Evaluation, request: Request
) -> EvaluationResponse:
    searches: SearchRepository = request.app.state.searches
    return EvaluationResponse(
        id=evaluation.id,
        status=evaluation.status,
        queue_position=searches.count_ahead(evaluation.queue_seq)
        if evaluation.status == "queued"
        else None,
        status_note=evaluation.status_note,
        resume_at=evaluation.resume_at,
        created_at=evaluation.created_at,
        started_at=evaluation.started_at,
        finished_at=evaluation.finished_at,
        report=evaluation.report,
    )


def _get_or_404(searches: SearchRepository, search_id: UUID) -> Search:
    search = searches.get(search_id)
    if search is None:
        raise HTTPException(status_code=404, detail="Search not found.")
    return search


def _to_detail(search: Search, request: Request) -> SearchDetail:
    searches: SearchRepository = request.app.state.searches
    stages: list[Stage] = request.app.state.stages
    return SearchDetail(
        id=search.id,
        query=search.query,
        status=search.status,
        outcome=search.outcome,
        stages=[StageDescription(**stage) for stage in stage_descriptions(stages)],
        stages_completed=search.stages_completed,
        counts=search.counts,
        queue_position=searches.queue_position(search),
        status_note=search.status_note,
        resume_at=search.resume_at,
        created_at=search.created_at,
        started_at=search.started_at,
        finished_at=search.finished_at,
        result_snapshot=search.result_snapshot,
        run_summary=search.run_summary,
        partial_results=_partial_results(search, request),
        variations=(search.variations or {}).get("queries", []),
        threads_per_query=_threads_per_query(search, request),
        frozen_list=_frozen_list(search, request),
    )


def _partial_results(search: Search, request: Request) -> dict[str, Any] | None:
    """Rank the restaurants scored so far, until the snapshot exists."""
    if search.result_snapshot is not None or search.outcome is not None:
        return None
    settings: Settings = request.app.state.settings
    results = current_results(
        search.id,
        request.app.state.frozen_lists,
        request.app.state.mentions,
        request.app.state.scores,
        settings.scoring,
    )
    if not results.restaurants:
        return None
    return {"restaurants": results.restaurants, "unscored": results.unscored}


def _frozen_list(search: Search, request: Request) -> list[FrozenRestaurantResponse]:
    """Return the search's frozen list with the stats it was chosen by."""
    frozen_lists: FrozenListRepository = request.app.state.frozen_lists
    return [
        FrozenRestaurantResponse(**vars(entry))
        for entry in frozen_lists.frozen_list(search.id)
    ]


def _threads_per_query(search: Search, request: Request) -> list[QueryThreads]:
    """List each broad-pass query with its kept threads, question first."""
    search_threads: SearchThreadRepository = request.app.state.search_threads
    counts = search_threads.threads_per_query(search.id)
    if not counts:
        return []
    queries = [
        query.strip()
        for query in [search.query, *(search.variations or {}).get("queries", [])]
    ]
    ordered = [query for query in queries if query in counts]
    ordered += sorted(set(counts) - set(ordered))
    return [QueryThreads(query=query, threads=counts[query]) for query in ordered]
