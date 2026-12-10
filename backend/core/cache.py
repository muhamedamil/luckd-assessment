"""Cache of successful external responses, so identical requests are free."""

import hashlib
import json
from collections.abc import Mapping
from datetime import datetime
from typing import Any

from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool


def ai_signature(model: str, prompt_version: str, payload: Any) -> dict[str, Any]:
    """Return the request signature of an AI call.

    Model and prompt version are part of it, so changing either one
    misses the cache instead of reusing an older answer.
    """
    return {"model": model, "prompt_version": prompt_version, "input": payload}


def cache_key(service: str, signature: Mapping[str, Any]) -> str:
    """Hash the service and request signature into a stable cache key."""
    canonical = json.dumps(
        {"service": service, "request": signature},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        default=str,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class ResponseCache:
    """Stores JSON responses in Postgres by cache key."""

    def __init__(self, pool: ConnectionPool) -> None:
        self._pool = pool

    def get(self, key: str, stored_since: datetime | None = None) -> Any | None:
        """Return the cached response, or None on a miss.

        With `stored_since`, an entry stored before then counts as a miss,
        so the caller asks again for fresh data. A JSON `null` response is
        indistinguishable from a miss, which is fine: no service returns a
        bare null worth caching.
        """
        with self._pool.connection() as conn:
            row = conn.execute(
                "select response from api_cache where cache_key = %s"
                " and (%s::timestamptz is null or created_at >= %s)",
                (key, stored_since, stored_since),
            ).fetchone()
        return row[0] if row is not None else None

    def put(self, key: str, service: str, response: Any, stored_at: datetime) -> None:
        """Store a successful response.

        An existing entry is only there when it was too old for the caller,
        so the fresh response replaces it.
        """
        with self._pool.connection() as conn:
            conn.execute(
                "insert into api_cache (cache_key, service, response, created_at)"
                " values (%s, %s, %s, %s) on conflict (cache_key) do update"
                " set response = excluded.response, created_at = excluded.created_at",
                (key, service, Jsonb(response), stored_at),
            )
