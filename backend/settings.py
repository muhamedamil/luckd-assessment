"""Load runtime settings from the YAML config file and the environment."""

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import psycopg
import yaml
from dotenv import load_dotenv
from psycopg.conninfo import conninfo_to_dict

_CONFIG_PATH = Path(__file__).parent / "config" / "settings.yaml"


class SettingsError(Exception):
    """Raised when required configuration is missing or invalid."""


@dataclass(frozen=True)
class ServiceLimits:
    """The caps one external service is held to.

    Usage is counted in `usage_unit` (requests, or US dollars for spend);
    a cap of None does not apply to the service.
    """

    name: str
    label: str
    usage_unit: str
    day_resets_in: str
    requests_per_minute: float | None = None
    daily_cap: float | None = None
    per_search_cap: float | None = None
    total_cap: float | None = None
    timeout_seconds: float | None = None
    backoff_seconds_on_429: tuple[float, ...] = ()
    backoff_seconds_on_server_error: tuple[float, ...] = ()


@dataclass(frozen=True)
class RedditSettings:
    """What the Reddit stages ask for and the credentials they use.

    Credentials are None when unset: the app still starts, and a search
    that reaches Reddit fails with a note saying what to set.
    """

    client_id: str | None
    client_secret: str | None
    user_agent: str
    subreddits: tuple[str, ...]
    search_results_per_query: int
    broad_pass_threads: int
    comments_per_thread: int
    more_comments_requests_per_thread: int
    more_comments_batch_size: int
    server_error_retries: int
    server_error_backoff_base_seconds: float


@dataclass(frozen=True)
class DiscoverySettings:
    """How S3 extracts restaurant names and S4 freezes the list."""

    extraction_batch_input_tokens: int
    chars_per_token: int
    max_item_chars: int
    disambiguation_pairs_per_call: int
    max_disambiguation_pairs: int
    min_threads: int
    min_authors: int
    frozen_list_size: int
    min_qualifying_restaurants: int


@dataclass(frozen=True)
class CollectionSettings:
    """How S5 collects each frozen restaurant's mentions from Reddit."""

    reuse_days: int
    name_search_results: int
    threads_per_restaurant: int
    food_qualifier: str
    max_mention_chars: int
    relevant_sentence_chars: int
    parent_context_chars: int


@dataclass(frozen=True)
class InstagramSettings:
    """How S5's Instagram pass calls the Apify hashtag scraper.

    `apify_token` is None when unset: the app still starts, and the
    Instagram pass is skipped with coverage `none`.
    """

    apify_token: str | None
    actor_id: str
    actor_build: str
    restaurants_per_search: int
    posts_per_hashtag: int
    results_type: str
    city_hashtag_suffix: str
    price_per_result_usd: float
    run_start_usd: float
    poll_wait_seconds: int


@dataclass(frozen=True)
class CleaningSettings:
    """Stage S6 limits; see settings.yaml for what each one means."""

    near_duplicate_similarity: float
    min_words: int
    mentions_per_restaurant: int
    top_by_weight: int
    sample_seed: int
    resolution_batch_size: int
    max_resolution_calls: int


@dataclass(frozen=True)
class ScoringSettings:
    """Stage S7 and S8 parameters; see settings.yaml for what each one means."""

    signal_batch_size: int
    prior_strength: float
    sarcasm_or_hedging_factor: float
    second_hand_factor: float
    upvote_factor_per_doubling: float
    upvote_factor_cap: float
    insufficient_below_n_eff: float
    insufficient_below_authors: int
    low_below_n_eff: float
    medium_below_n_eff: float
    single_platform_high_n_eff: float
    neutral_band: float
    # Aspect name to its share of the headline; the keys are the aspects.
    headline_weights: dict[str, float]
    summary_batch_size: int
    summary_mentions: int
    summary_mention_chars: int
    summary_note_mentions: int
    explanation_batch_size: int
    explanation_mentions_per_reading: int
    explanation_mention_chars: int


@dataclass(frozen=True)
class EvaluationSettings:
    """The evaluation report's parameters; see settings.yaml."""

    seed: int
    split_half_repeats: int
    agreement_points: float
    mention_count_bounds: tuple[int, ...]
    rerun_sample: int
    top_n: int


@dataclass(frozen=True)
class Settings:
    """Runtime configuration for the backend."""

    database_url: str
    host: str
    port: int
    pool_min_size: int
    pool_max_size: int
    worker_idle_poll_seconds: float
    paused_check_seconds: float
    ai_model: str
    # None when unset: the app still starts (demo data needs no keys) and
    # a search that needs the AI fails with a note saying what to set.
    gemini_api_key: str | None
    max_concurrent_requests: int
    services: dict[str, ServiceLimits]
    reddit: RedditSettings
    discovery: DiscoverySettings
    collection: CollectionSettings
    instagram: InstagramSettings
    cleaning: CleaningSettings
    scoring: ScoringSettings
    evaluation: EvaluationSettings
    # Salt for hashing author handles; None when unset, and a search that
    # reaches S5 then fails with a note saying what to set.
    author_hash_salt: str | None


def load_settings(database_url: str | None = None) -> Settings:
    """Build settings from the config file, using `DATABASE_URL` unless overridden.

    Raises:
        SettingsError: if no database URL is available or the config is invalid.
    """
    load_dotenv()
    url = database_url or os.environ.get("DATABASE_URL")
    if not url:
        raise SettingsError(
            "DATABASE_URL is not set. Copy .env.example to .env and paste the "
            "Supabase session pooler URL."
        )
    _require_parseable_database_url(url)
    with _CONFIG_PATH.open(encoding="utf-8") as config_file:
        config = yaml.safe_load(config_file)
    external_calls = config["external_calls"]
    return Settings(
        database_url=url,
        host=config["server"]["host"],
        port=int(config["server"]["port"]),
        pool_min_size=int(config["database"]["pool_min_size"]),
        pool_max_size=int(config["database"]["pool_max_size"]),
        worker_idle_poll_seconds=float(config["worker"]["idle_poll_seconds"]),
        paused_check_seconds=float(config["worker"]["paused_check_seconds"]),
        ai_model=str(config["ai"]["model"]),
        gemini_api_key=os.environ.get("GEMINI_API_KEY") or None,
        max_concurrent_requests=int(external_calls["max_concurrent_requests"]),
        services={
            name: _parse_service_limits(name, raw)
            for name, raw in external_calls["services"].items()
        },
        reddit=_parse_reddit_settings(config["reddit"]),
        discovery=_parse_discovery_settings(config["discovery"]),
        collection=_parse_collection_settings(config["collection"]),
        instagram=_parse_instagram_settings(config["instagram"]),
        cleaning=_parse_cleaning_settings(config["cleaning"]),
        scoring=_parse_scoring_settings(config["scoring"]),
        evaluation=_parse_evaluation_settings(config["evaluation"]),
        author_hash_salt=os.environ.get("AUTHOR_HASH_SALT") or None,
    )


def _require_parseable_database_url(url: str) -> None:
    """Reject a malformed database URL without ever echoing it.

    psycopg's parse errors quote the offending part of the URL, which is
    often the password, and its pool would log that on every retry. So the
    URL is checked once here and the original message is dropped.

    Raises:
        SettingsError: if the URL cannot be parsed.
    """
    try:
        conninfo_to_dict(url)
    except psycopg.ProgrammingError:
        raise SettingsError(
            "DATABASE_URL could not be parsed. If the password contains special "
            "characters such as ( ) % @ : / #, percent-encode them (for example "
            "% becomes %25) or reset the password to letters and digits."
        ) from None


def _parse_service_limits(name: str, raw: dict[str, Any]) -> ServiceLimits:
    try:
        return ServiceLimits(
            name=name,
            label=str(raw["label"]),
            usage_unit=str(raw["usage_unit"]),
            day_resets_in=str(raw["day_resets_in"]),
            requests_per_minute=_optional_float(raw.get("requests_per_minute")),
            daily_cap=_optional_float(raw.get("daily_cap")),
            per_search_cap=_optional_float(raw.get("per_search_cap")),
            total_cap=_optional_float(raw.get("total_cap")),
            timeout_seconds=_optional_float(raw.get("timeout_seconds")),
            backoff_seconds_on_429=tuple(
                float(delay) for delay in raw.get("backoff_seconds_on_429", [])
            ),
            backoff_seconds_on_server_error=tuple(
                float(delay) for delay in raw.get("backoff_seconds_on_server_error", [])
            ),
        )
    except (KeyError, TypeError, ValueError) as error:
        raise SettingsError(
            f"Invalid limits for service {name!r} in settings.yaml: {error}"
        ) from error


def _parse_reddit_settings(raw: dict[str, Any]) -> RedditSettings:
    try:
        return RedditSettings(
            client_id=os.environ.get("REDDIT_CLIENT_ID") or None,
            client_secret=os.environ.get("REDDIT_CLIENT_SECRET") or None,
            user_agent=os.environ.get("REDDIT_USER_AGENT")
            or "bengaluru-restaurant-search/0.1",
            subreddits=tuple(str(name) for name in raw["subreddits"]),
            search_results_per_query=int(raw["search_results_per_query"]),
            broad_pass_threads=int(raw["broad_pass_threads"]),
            comments_per_thread=int(raw["comments_per_thread"]),
            more_comments_requests_per_thread=int(
                raw["more_comments_requests_per_thread"]
            ),
            more_comments_batch_size=int(raw["more_comments_batch_size"]),
            server_error_retries=int(raw["server_error_retries"]),
            server_error_backoff_base_seconds=float(
                raw["server_error_backoff_base_seconds"]
            ),
        )
    except (KeyError, TypeError, ValueError) as error:
        raise SettingsError(
            f"Invalid reddit settings in settings.yaml: {error}"
        ) from error


def _parse_discovery_settings(raw: dict[str, Any]) -> DiscoverySettings:
    try:
        return DiscoverySettings(
            **{name: int(raw[name]) for name in DiscoverySettings.__dataclass_fields__}
        )
    except (KeyError, TypeError, ValueError) as error:
        raise SettingsError(
            f"Invalid discovery settings in settings.yaml: {error}"
        ) from error


def _parse_collection_settings(raw: dict[str, Any]) -> CollectionSettings:
    try:
        return CollectionSettings(
            reuse_days=int(raw["reuse_days"]),
            name_search_results=int(raw["name_search_results"]),
            threads_per_restaurant=int(raw["threads_per_restaurant"]),
            food_qualifier=str(raw["food_qualifier"]),
            max_mention_chars=int(raw["max_mention_chars"]),
            relevant_sentence_chars=int(raw["relevant_sentence_chars"]),
            parent_context_chars=int(raw["parent_context_chars"]),
        )
    except (KeyError, TypeError, ValueError) as error:
        raise SettingsError(
            f"Invalid collection settings in settings.yaml: {error}"
        ) from error


def _parse_instagram_settings(raw: dict[str, Any]) -> InstagramSettings:
    try:
        return InstagramSettings(
            apify_token=os.environ.get("APIFY_TOKEN") or None,
            actor_id=str(raw["actor_id"]),
            actor_build=str(raw["actor_build"]),
            restaurants_per_search=int(raw["restaurants_per_search"]),
            posts_per_hashtag=int(raw["posts_per_hashtag"]),
            results_type=str(raw["results_type"]),
            city_hashtag_suffix=str(raw["city_hashtag_suffix"]),
            price_per_result_usd=float(raw["price_per_result_usd"]),
            run_start_usd=float(raw["run_start_usd"]),
            poll_wait_seconds=int(raw["poll_wait_seconds"]),
        )
    except (KeyError, TypeError, ValueError) as error:
        raise SettingsError(
            f"Invalid instagram settings in settings.yaml: {error}"
        ) from error


def _parse_cleaning_settings(raw: dict[str, Any]) -> CleaningSettings:
    try:
        settings = CleaningSettings(
            near_duplicate_similarity=float(raw["near_duplicate_similarity"]),
            **{
                name: int(raw[name])
                for name in CleaningSettings.__dataclass_fields__
                if name != "near_duplicate_similarity"
            },
        )
    except (KeyError, TypeError, ValueError) as error:
        raise SettingsError(
            f"Invalid cleaning settings in settings.yaml: {error}"
        ) from error
    if settings.top_by_weight > settings.mentions_per_restaurant:
        raise SettingsError(
            "Invalid cleaning settings in settings.yaml: top_by_weight must not "
            "exceed mentions_per_restaurant"
        )
    return settings


def _parse_scoring_settings(raw: dict[str, Any]) -> ScoringSettings:
    whole_numbers = {
        "signal_batch_size",
        "insufficient_below_authors",
        "summary_batch_size",
        "summary_mentions",
        "summary_mention_chars",
        "summary_note_mentions",
        "explanation_batch_size",
        "explanation_mentions_per_reading",
        "explanation_mention_chars",
    }
    try:
        return ScoringSettings(
            headline_weights={
                str(aspect): float(weight)
                for aspect, weight in raw["headline_weights"].items()
            },
            **{
                name: int(raw[name]) if name in whole_numbers else float(raw[name])
                for name in ScoringSettings.__dataclass_fields__
                if name != "headline_weights"
            },
        )
    except (AttributeError, KeyError, TypeError, ValueError) as error:
        raise SettingsError(
            f"Invalid scoring settings in settings.yaml: {error}"
        ) from error


def _parse_evaluation_settings(raw: dict[str, Any]) -> EvaluationSettings:
    try:
        settings = EvaluationSettings(
            seed=int(raw["seed"]),
            split_half_repeats=int(raw["split_half_repeats"]),
            agreement_points=float(raw["agreement_points"]),
            mention_count_bounds=tuple(
                int(bound) for bound in raw["mention_count_bounds"]
            ),
            rerun_sample=int(raw["rerun_sample"]),
            top_n=int(raw["top_n"]),
        )
    except (KeyError, TypeError, ValueError) as error:
        raise SettingsError(
            f"Invalid evaluation settings in settings.yaml: {error}"
        ) from error
    if list(settings.mention_count_bounds) != sorted(settings.mention_count_bounds):
        raise SettingsError(
            "Invalid evaluation settings in settings.yaml: mention_count_bounds "
            "must be in increasing order"
        )
    return settings


def _optional_float(value: Any) -> float | None:
    return None if value is None else float(value)
