"""Run stages. Each stage is replaced by its real implementation ticket by ticket."""

from dataclasses import dataclass

from backend.ai.gemini import AiClient
from backend.frozen_lists import FrozenListRepository
from backend.mentions import MentionRepository
from backend.pipeline import Stage, StageContext, StageFunction, StageResult
from backend.reddit.client import RedditClient
from backend.restaurants import RestaurantRepository
from backend.search_candidates import SearchCandidateRepository
from backend.search_threads import SearchThreadRepository
from backend.settings import Settings
from backend.stages import stubs
from backend.stages.broad_pass import broad_pass_stage
from backend.stages.check_and_expand import check_and_expand_stage
from backend.stages.clean import clean_stage
from backend.stages.collect import collect_stage
from backend.stages.extract_names import extract_names_stage
from backend.stages.freeze import freeze_stage


@dataclass(frozen=True)
class StageStores:
    """The repositories the stages read and write."""

    search_threads: SearchThreadRepository
    search_candidates: SearchCandidateRepository
    restaurants: RestaurantRepository
    frozen_lists: FrozenListRepository
    mentions: MentionRepository


def default_stages(
    ai_client: AiClient,
    reddit_client: RedditClient,
    settings: Settings,
    stores: StageStores,
) -> list[Stage]:
    """Return the eight stages of a run in execution order.

    Real stages make their AI calls through `ai_client` and their Reddit
    requests through `reddit_client`, and keep their output in `stores`.
    `settings.stub_stage_seconds` makes each placeholder stage wait that
    long, so a run can be watched by hand; it has no effect on real stages.
    """

    def stub(run: StageFunction) -> StageFunction:
        return _delayed(run, settings.stub_stage_seconds)

    return [
        Stage(
            "check", "Check and expand the question", check_and_expand_stage(ai_client)
        ),
        Stage(
            "broad_pass",
            "Search Reddit for discussion",
            broad_pass_stage(reddit_client, settings.reddit, stores.search_threads),
        ),
        Stage(
            "extract",
            "Find restaurant names",
            extract_names_stage(
                ai_client,
                reddit_client,
                settings.reddit,
                settings.discovery,
                stores.search_threads,
                stores.restaurants,
                stores.search_candidates,
            ),
        ),
        Stage(
            "freeze",
            "Freeze the most discussed restaurants",
            freeze_stage(
                settings.discovery,
                stores.search_candidates,
                stores.restaurants,
                stores.frozen_lists,
            ),
        ),
        Stage(
            "collect",
            "Collect mentions per restaurant",
            collect_stage(
                reddit_client,
                settings.reddit,
                settings.collection,
                settings.author_hash_salt,
                stores.mentions,
            ),
        ),
        Stage(
            "clean",
            "Clean the evidence",
            clean_stage(
                ai_client, settings.cleaning, settings.collection, stores.mentions
            ),
        ),
        Stage("score", "Score quality, taste and value", stub(stubs.score)),
        Stage("snapshot", "Save the results", stub(stubs.snapshot)),
    ]


def _delayed(run: StageFunction, seconds: float) -> StageFunction:
    if seconds <= 0:
        return run

    def run_after_delay(context: StageContext) -> StageResult:
        context.clock.sleep(seconds)
        return run(context)

    return run_after_delay
