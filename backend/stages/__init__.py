"""The eight stages of a run, wired to their clients and stores."""

from dataclasses import dataclass

from backend.ai.gemini import AiClient
from backend.ai.prompts import load_prompt
from backend.frozen_lists import FrozenListRepository
from backend.instagram.client import ApifyClient
from backend.mentions import MentionRepository
from backend.pipeline import Stage
from backend.reddit.client import RedditClient
from backend.restaurant_scores import RestaurantScoreRepository
from backend.restaurants import RestaurantRepository
from backend.search_candidates import SearchCandidateRepository
from backend.search_threads import SearchThreadRepository
from backend.settings import Settings
from backend.stages.broad_pass import broad_pass_stage
from backend.stages.check_and_expand import check_and_expand_stage
from backend.stages.clean import clean_stage
from backend.stages.collect import collect_stage
from backend.stages.extract_names import extract_names_stage
from backend.stages.freeze import freeze_stage
from backend.stages.score import SCORE_PROMPT_NAME, score_stage
from backend.stages.snapshot import snapshot_stage


@dataclass(frozen=True)
class StageStores:
    """The repositories the stages read and write."""

    search_threads: SearchThreadRepository
    search_candidates: SearchCandidateRepository
    restaurants: RestaurantRepository
    frozen_lists: FrozenListRepository
    mentions: MentionRepository
    scores: RestaurantScoreRepository


def default_stages(
    ai_client: AiClient,
    reddit_client: RedditClient,
    apify_client: ApifyClient,
    settings: Settings,
    stores: StageStores,
) -> list[Stage]:
    """Return the eight stages of a run in execution order.

    Stages make their AI calls through `ai_client`, their Reddit
    requests through `reddit_client` and their Instagram scrape through
    `apify_client`, and keep their output in `stores`.
    """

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
                apify_client,
                settings.instagram,
            ),
        ),
        Stage(
            "clean",
            "Clean the evidence",
            clean_stage(
                ai_client, settings.cleaning, settings.collection, stores.mentions
            ),
        ),
        Stage(
            "score",
            "Score quality, taste and value",
            score_stage(ai_client, settings.scoring, stores.mentions, stores.scores),
        ),
        Stage(
            "snapshot",
            "Save the results",
            snapshot_stage(
                settings.scoring,
                ai_client.model,
                load_prompt(SCORE_PROMPT_NAME).version,
                stores.mentions,
                stores.scores,
                stores.frozen_lists,
            ),
        ),
    ]
