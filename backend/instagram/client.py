"""Apify's Instagram Hashtag Scraper over Apify's REST API.

One scrape is one actor run: start it with a spending limit, wait for it
to finish (Apify holds each status request open up to a minute), then
read its dataset. A run Apify stopped early (timed out or aborted) still
returns whatever posts it collected, marked as not finished.
"""

import logging
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Protocol

import httpx2

from backend.core.clock import Clock
from backend.core.rate_limiter import RateLimitedError
from backend.settings import InstagramSettings

logger = logging.getLogger(__name__)

_API_BASE = "https://api.apify.com/v2"
_RUNNING_STATUSES = frozenset({"READY", "RUNNING", "TIMING-OUT", "ABORTING"})
_STOPPED_EARLY_STATUSES = frozenset({"TIMED-OUT", "ABORTED"})
SUCCEEDED = "SUCCEEDED"
# Seconds an HTTP request may take beyond Apify's own long-poll wait.
_HTTP_MARGIN_SECONDS = 30


class ApifyError(Exception):
    """The scrape could not be done: no token, refused, failed or too slow.

    The message names the cause without the token or the request URL.
    """


@dataclass(frozen=True)
class ScrapeRequest:
    """One run of the hashtag scraper."""

    hashtags: tuple[str, ...]
    posts_per_hashtag: int
    # Apify stops the run before it costs more than this.
    max_charge_usd: float
    # Dataset fields to return; None returns every field (the pilot).
    fields: tuple[str, ...] | None


class ApifyClient(Protocol):
    """Anything that runs the hashtag scraper and returns its result."""

    def scrape(self, request: ScrapeRequest) -> dict[str, Any]:
        """Return the run's outcome as JSON-serializable data.

        Keys: `status` (Apify's final run status), `build_number` (the
        actor build that ran), `usage_usd` (what the run cost, or None
        when Apify does not say) and `items` (the dataset items).

        Raises:
            RateLimitedError: on a 429.
            ApifyError: on any other failure, including a run that failed
                outright or outlived the timeout.
        """
        ...


class HttpApifyClient:
    """Runs the configured actor with an Apify API token."""

    def __init__(
        self,
        settings: InstagramSettings,
        timeout_seconds: float,
        clock: Clock,
        http_client: httpx2.Client | None = None,
    ) -> None:
        self._settings = settings
        self._timeout_seconds = timeout_seconds
        self._clock = clock
        self._http = http_client or httpx2.Client(
            timeout=settings.poll_wait_seconds + _HTTP_MARGIN_SECONDS
        )

    def scrape(self, request: ScrapeRequest) -> dict[str, Any]:
        """Start the run, wait for it, and read its dataset."""
        token = self._settings.apify_token
        if not token:
            raise ApifyError("APIFY_TOKEN is not set")
        headers = {"Authorization": f"Bearer {token}"}
        run = self._start(request, headers)
        run = self._wait_until_finished(run, headers)
        status = str(run.get("status"))
        if status != SUCCEEDED and status not in _STOPPED_EARLY_STATUSES:
            raise ApifyError(f"Apify run ended with status {status}")
        items = self._items(str(run.get("defaultDatasetId")), request, headers)
        logger.info(
            "service=apify run=%s status=%s build=%s items=%d usage_usd=%s",
            run.get("id"),
            status,
            run.get("buildNumber"),
            len(items),
            run.get("usageTotalUsd"),
        )
        return {
            "status": status,
            "build_number": run.get("buildNumber"),
            "usage_usd": run.get("usageTotalUsd"),
            "items": items,
        }

    def _start(self, request: ScrapeRequest, headers: dict[str, str]) -> dict[str, Any]:
        settings = self._settings
        body = {
            "hashtags": list(request.hashtags),
            "resultsType": settings.results_type,
            "resultsLimit": request.posts_per_hashtag,
        }
        params: dict[str, str | int | float] = {
            "build": settings.actor_build,
            "timeout": int(self._timeout_seconds),
            "maxItems": len(request.hashtags) * request.posts_per_hashtag,
            "maxTotalChargeUsd": request.max_charge_usd,
            "waitForFinish": settings.poll_wait_seconds,
        }
        return self._run_data(
            self._send(
                "POST",
                f"{_API_BASE}/acts/{settings.actor_id}/runs",
                headers,
                params=params,
                json=body,
            )
        )

    def _wait_until_finished(
        self, run: dict[str, Any], headers: dict[str, str]
    ) -> dict[str, Any]:
        """Poll the run until it stops; abort it if it outlives the timeout."""
        give_up_at = self._clock.now() + timedelta(
            seconds=self._timeout_seconds + self._settings.poll_wait_seconds
        )
        while run.get("status") in _RUNNING_STATUSES:
            if self._clock.now() >= give_up_at:
                self._abort(str(run.get("id")), headers)
                raise ApifyError("Apify run outlived the timeout; aborted")
            run = self._run_data(
                self._send(
                    "GET",
                    f"{_API_BASE}/actor-runs/{run.get('id')}",
                    headers,
                    params={"waitForFinish": self._settings.poll_wait_seconds},
                )
            )
        return run

    def _abort(self, run_id: str, headers: dict[str, str]) -> None:
        try:
            self._send("POST", f"{_API_BASE}/actor-runs/{run_id}/abort", headers)
        except ApifyError:
            logger.warning("service=apify run=%s could not be aborted", run_id)

    def _items(
        self, dataset_id: str, request: ScrapeRequest, headers: dict[str, str]
    ) -> list[Any]:
        params: dict[str, str | int | float] = {"clean": "true", "format": "json"}
        if request.fields is not None:
            params["fields"] = ",".join(request.fields)
        body = self._send(
            "GET", f"{_API_BASE}/datasets/{dataset_id}/items", headers, params=params
        )
        if not isinstance(body, list):
            raise ApifyError("Apify dataset items are not a JSON list")
        return body

    def _send(
        self,
        method: str,
        url: str,
        headers: dict[str, str],
        params: dict[str, str | int | float] | None = None,
        json: Any = None,
    ) -> Any:
        """Send one request and return its JSON body.

        Raises:
            RateLimitedError: on a 429.
            ApifyError: on a network failure, any other error status, or
                a body that is not JSON.
        """
        try:
            response = self._http.request(
                method, url, headers=headers, params=params, json=json
            )
        except httpx2.HTTPError as error:
            raise ApifyError(f"Apify request failed: {type(error).__name__}") from error
        if response.status_code == 429:
            raise RateLimitedError("apify answered 429")
        if response.status_code >= 400:
            # The body can echo the input, so only the status is kept.
            raise ApifyError(f"Apify answered HTTP {response.status_code}")
        try:
            return response.json()
        except ValueError as error:
            raise ApifyError("Apify's HTTP body is not JSON") from error

    @staticmethod
    def _run_data(body: Any) -> dict[str, Any]:
        run = body.get("data") if isinstance(body, dict) else None
        if not isinstance(run, dict) or "id" not in run:
            raise ApifyError("Apify answered without a run object")
        return run
