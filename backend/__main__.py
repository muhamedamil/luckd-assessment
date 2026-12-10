"""Start the backend: `uv run python -m backend`.

The host comes from settings and is the loopback address, so the API is
reachable only from this machine.
"""

import logging

import uvicorn

from backend.settings import SettingsError, load_settings


def main() -> None:
    """Run the API server with its background worker."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    try:
        settings = load_settings()
    except SettingsError as error:
        raise SystemExit(str(error)) from error
    uvicorn.run(
        "backend.app:create_app",
        factory=True,
        host=settings.host,
        port=settings.port,
    )


if __name__ == "__main__":
    main()
