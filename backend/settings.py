"""Load runtime settings from the YAML config file and the environment."""

import os
from dataclasses import dataclass
from pathlib import Path

import yaml
from dotenv import load_dotenv

_CONFIG_PATH = Path(__file__).parent / "config" / "settings.yaml"


class SettingsError(Exception):
    """Raised when required configuration is missing or invalid."""


@dataclass(frozen=True)
class Settings:
    """Runtime configuration for the backend."""

    database_url: str
    host: str
    port: int
    pool_min_size: int
    pool_max_size: int
    worker_idle_poll_seconds: float


def load_settings(database_url: str | None = None) -> Settings:
    """Build settings from the config file, using `DATABASE_URL` unless overridden.

    Raises:
        SettingsError: if no database URL is available.
    """
    load_dotenv()
    url = database_url or os.environ.get("DATABASE_URL")
    if not url:
        raise SettingsError(
            "DATABASE_URL is not set. Copy .env.example to .env and paste the "
            "Supabase session pooler URL."
        )
    with _CONFIG_PATH.open(encoding="utf-8") as config_file:
        config = yaml.safe_load(config_file)
    return Settings(
        database_url=url,
        host=config["server"]["host"],
        port=int(config["server"]["port"]),
        pool_min_size=int(config["database"]["pool_min_size"]),
        pool_max_size=int(config["database"]["pool_max_size"]),
        worker_idle_poll_seconds=float(config["worker"]["idle_poll_seconds"]),
    )
