"""Tell the storefront which cached data changed, so Next.js refetches it (`revalidateTag`).

The request is signed: HMAC-SHA256 over "<unix seconds>.<body>" with REVALIDATE_SECRET, sent
as `X-Revalidate-Signature: sha256=<hex>` next to `X-Revalidate-Timestamp`. The storefront
rejects bad signatures and timestamps outside a five-minute window. A replay inside the window
can only repeat an idempotent cache refresh.
"""

import hashlib
import hmac
import json
import time
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Final

import httpx2
import structlog
from arq import Retry
from arq.connections import ArqRedis
from redis.exceptions import RedisError

from commerce_api import ops
from commerce_api.catalog.cache import drop_cached
from commerce_worker.config import WorkerConfig

log = structlog.get_logger(__name__)

SIGNATURE_HEADER: Final = "X-Revalidate-Signature"
TIMESTAMP_HEADER: Final = "X-Revalidate-Timestamp"
MAX_TRIES: Final = 6
_RETRY_STATUSES: Final = frozenset({408, 425, 429, 500, 502, 503, 504})


def sign(secret: bytes, timestamp: str, body: bytes) -> str:
    digest = hmac.new(secret, timestamp.encode() + b"." + body, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def _ctx_value[T](ctx: Mapping[str, object], key: str, kind: type[T]) -> T:
    value = ctx.get(key)
    if not isinstance(value, kind):
        msg = f"arq context is missing {key}"
        raise TypeError(msg)
    return value


async def revalidate_storefront(ctx: Mapping[str, object], tags: list[str]) -> int:
    """arq job. Returns the storefront's status code; retries with backoff on transient
    failures. The API's own Redis cache for the tags is dropped first, so a deferred run (a
    scheduled product going live) never lets the storefront refetch stale data."""
    config = _ctx_value(ctx, "config", WorkerConfig)
    http = _ctx_value(ctx, "http", httpx2.AsyncClient)
    redis = _ctx_value(ctx, "redis", ArqRedis)
    attempt = _ctx_value(ctx, "job_try", int)

    try:
        await drop_cached(redis, set(tags))
    except RedisError as exc:
        raise Retry(defer=_backoff(attempt)) from exc

    body = json.dumps({"tags": sorted(set(tags))}, separators=(",", ":")).encode()
    timestamp = str(int(time.time()))
    secret = config.REVALIDATE_SECRET.get_secret_value().encode()
    try:
        response = await http.post(
            str(config.REVALIDATE_URL),
            content=body,
            headers={
                "Content-Type": "application/json",
                TIMESTAMP_HEADER: timestamp,
                SIGNATURE_HEADER: sign(secret, timestamp, body),
            },
        )
    except httpx2.TransportError as exc:
        log.warning("worker.revalidate_unreachable", attempt=attempt, error=type(exc).__name__)
        raise await _retry_or_give_up(redis, attempt) from exc

    if response.status_code in _RETRY_STATUSES:
        log.warning("worker.revalidate_retry", attempt=attempt, status=response.status_code)
        raise await _retry_or_give_up(redis, attempt)
    if response.is_error:
        # 4xx other than the above is a configuration problem (secret, URL): retrying won't fix it.
        log.error("worker.revalidate_rejected", status=response.status_code, tags=sorted(tags))
        await ops.count(redis, ops.Signal.REVALIDATION_FAILED, datetime.now(UTC))
    else:
        log.info("worker.revalidated", tags=sorted(tags))
    return response.status_code


def _backoff(attempt: int) -> int:
    return min(300, 5 * (1 << attempt))


async def _retry_or_give_up(redis: ArqRedis, attempt: int) -> Exception:
    if attempt >= MAX_TRIES:
        # Cached pages still expire on their own; this only delays freshness.
        log.error("worker.revalidate_gave_up", attempt=attempt)
        await ops.count(redis, ops.Signal.REVALIDATION_FAILED, datetime.now(UTC))
        return RuntimeError("storefront revalidation failed")
    return Retry(defer=_backoff(attempt))
