"""Redis cache for public catalog reads, invalidated by tag.

A cached response is stored under `cache:<key>` and its key added to `cachetag:<tag>` for each
tag it depends on (`catalog`, `catalog:nav`, `category:<id>`, `product:<id>`). Invalidating a
tag deletes every response that depends on it and asks the storefront to revalidate the same
tags (the worker delivers that webhook with retries).
"""

import inspect
from collections.abc import Awaitable, Callable, Iterable
from datetime import datetime
from typing import Final

import structlog
from arq.connections import ArqRedis
from pydantic import BaseModel, ValidationError
from redis.exceptions import RedisError

log = structlog.get_logger(__name__)

CACHE_TTL_SECONDS: Final = 300
REVALIDATE_JOB: Final = "revalidate_storefront"


def _key(key: str) -> str:
    return f"cache:{key}"


def _tag(tag: str) -> str:
    return f"cachetag:{tag}"


async def cached[M: BaseModel](
    redis: ArqRedis,
    key: str,
    model: type[M],
    load: Callable[[], Awaitable[M]],
    tags: Callable[[M], Iterable[str]],
) -> M:
    """Read-through cache. `tags` names what the loaded value depends on (often only known
    after loading). A `load` that raises (a 404) caches nothing. Redis trouble degrades to an
    uncached read, never an error."""
    try:
        raw = await redis.get(_key(key))
    except RedisError:
        log.warning("catalog.cache_unavailable")
        return await load()
    if isinstance(raw, bytes):
        try:
            return model.model_validate_json(raw)
        except ValidationError:
            log.warning("catalog.cache_corrupt", key=key)
    value = await load()
    try:
        async with redis.pipeline(transaction=True) as pipe:
            pipe.set(_key(key), value.model_dump_json(), ex=CACHE_TTL_SECONDS)
            for tag in tags(value):
                pipe.sadd(_tag(tag), _key(key))
                pipe.expire(_tag(tag), CACHE_TTL_SECONDS * 2)
            await pipe.execute()
    except RedisError:
        log.warning("catalog.cache_write_failed", key=key)
    return value


async def schedule_invalidation(redis: ArqRedis, tags: set[str], at: datetime) -> None:
    """Revalidate when a scheduled product goes live. The job id makes rescheduling to the
    same time idempotent; a superseded job only costs one harmless extra revalidation."""
    try:
        await redis.enqueue_job(
            REVALIDATE_JOB,
            sorted(tags),
            _job_id=f"{REVALIDATE_JOB}:{at.isoformat()}:{','.join(sorted(tags))}",
            _defer_until=at,
        )
    except RedisError:
        log.exception("catalog.schedule_failed", tags=sorted(tags))


async def drop_cached(redis: ArqRedis, tags: set[str]) -> None:
    """Delete every cached response that depends on any of these tags. Raises RedisError."""
    for tag in sorted(tags):
        pending = redis.smembers(_tag(tag))
        # redis-py types this as "set or awaitable"; the asyncio client always awaits.
        members = await pending if inspect.isawaitable(pending) else pending
        keys = [m for m in members if isinstance(m, bytes)]
        await redis.delete(_tag(tag), *keys)


async def invalidate(redis: ArqRedis, tags: set[str]) -> None:
    """Drop cached responses for these tags and schedule storefront revalidation. Failures are
    logged, not raised: the change is already committed, and cached entries expire anyway."""
    try:
        await drop_cached(redis, tags)
        await redis.enqueue_job(REVALIDATE_JOB, sorted(tags))
    except RedisError:
        log.exception("catalog.invalidate_failed", tags=sorted(tags))
