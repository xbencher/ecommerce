import hashlib
import hmac
import importlib
import json
import os
from collections.abc import AsyncIterator, Callable, Iterator

import httpx2
import pytest
from arq import Retry
from arq.connections import ArqRedis, create_pool
from pydantic import BaseModel, ValidationError

from commerce_api.catalog.cache import REVALIDATE_JOB, cached
from commerce_worker.config import WorkerConfig, get_worker_config
from commerce_worker.jobs import HEARTBEAT_KEY, record_heartbeat
from commerce_worker.orders import expire_unpaid_orders
from commerce_worker.revalidate import (
    MAX_TRIES,
    SIGNATURE_HEADER,
    TIMESTAMP_HEADER,
    revalidate_storefront,
    sign,
)

REDIS_URL = "redis://app:secret@redis.internal:6380/2"
REVALIDATE_URL = "http://web:3000/api/revalidate"
DATABASE_URL = "postgresql+asyncpg://commerce_app:example@postgres:5432/commerce"
SHARED_KEY = "k" * 40


@pytest.fixture
def worker_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("REDIS_URL", REDIS_URL)
    monkeypatch.setenv("REVALIDATE_URL", REVALIDATE_URL)
    monkeypatch.setenv("REVALIDATE_SECRET", SHARED_KEY)
    monkeypatch.setenv("DATABASE_URL", DATABASE_URL)
    get_worker_config.cache_clear()
    yield
    get_worker_config.cache_clear()


@pytest.mark.usefixtures("worker_env")
def test_config_builds_arq_redis_settings() -> None:
    settings = get_worker_config().redis_settings()
    assert (settings.host, settings.port, settings.database) == ("redis.internal", 6380, 2)
    assert settings.username == "app"


def test_config_rejects_invalid_redis_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("REDIS_URL", "http://example.com")
    monkeypatch.setenv("REVALIDATE_URL", REVALIDATE_URL)
    monkeypatch.setenv("REVALIDATE_SECRET", SHARED_KEY)
    monkeypatch.setenv("DATABASE_URL", DATABASE_URL)
    with pytest.raises(ValidationError):
        WorkerConfig()


@pytest.mark.usefixtures("worker_env")
def test_config_rejects_a_short_revalidation_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("REVALIDATE_SECRET", "too-short")
    with pytest.raises(ValidationError):
        WorkerConfig()


@pytest.mark.usefixtures("worker_env")
def test_worker_settings_register_heartbeat_and_expiry_crons() -> None:
    module = importlib.import_module("commerce_worker.main")
    names = [job.name for job in module.WorkerSettings.cron_jobs]
    assert names == ["cron:record_heartbeat", "cron:expire_unpaid_orders"]
    assert revalidate_storefront in module.WorkerSettings.functions
    assert revalidate_storefront.__name__ == REVALIDATE_JOB
    assert module.WorkerSettings.redis_settings.host == "redis.internal"


async def test_heartbeat_requires_redis_in_context() -> None:
    with pytest.raises(TypeError):
        await record_heartbeat({})


async def test_heartbeat_writes_ttl_key(monkeypatch: pytest.MonkeyPatch) -> None:
    url = os.environ.get("TEST_REDIS_URL")
    if not url:
        pytest.skip("TEST_REDIS_URL not set: integration test needs a live Redis")
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("REDIS_URL", url)
    redis: ArqRedis = await create_pool(_config(url).redis_settings())
    try:
        stamp = await record_heartbeat({"redis": redis})
        assert await redis.get(HEARTBEAT_KEY) == stamp.encode()
        assert 0 < await redis.ttl(HEARTBEAT_KEY) <= 180
    finally:
        await redis.aclose()


# ================================================================ storefront revalidation


def test_signature_is_hmac_over_timestamp_and_body() -> None:
    body = b'{"tags":["catalog"]}'
    expected = hmac.new(b"key", b"1700000000." + body, hashlib.sha256).hexdigest()
    assert sign(b"key", "1700000000", body) == f"sha256={expected}"
    # The storefront's verifier test pins the same vector (apps/web/src/lib/revalidation.test.ts).
    assert expected == "42e12c38ec76f14920aad258f8c4bbba3e5a927c9b0c9a0ce0952bb0a6f6127a"


class _Cached(BaseModel):
    n: int


@pytest.fixture
async def live_redis(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[ArqRedis]:
    url = os.environ.get("TEST_REDIS_URL")
    if not url:
        pytest.skip("TEST_REDIS_URL not set: integration test needs a live Redis")
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("REDIS_URL", url)
    redis: ArqRedis = await create_pool(_config(url).redis_settings())
    await redis.flushdb()
    yield redis
    await redis.aclose()


def _config(redis_url: str) -> WorkerConfig:
    return WorkerConfig.model_validate(
        {
            "ENVIRONMENT": "test",
            "REDIS_URL": redis_url,
            "REVALIDATE_URL": REVALIDATE_URL,
            "REVALIDATE_SECRET": SHARED_KEY,
            "DATABASE_URL": DATABASE_URL,
        }
    )


def _ctx(
    redis: ArqRedis, handler: Callable[[httpx2.Request], httpx2.Response], attempt: int = 1
) -> dict[str, object]:
    return {
        "redis": redis,
        "config": _config(os.environ["TEST_REDIS_URL"]),
        "http": httpx2.AsyncClient(transport=httpx2.MockTransport(handler)),
        "job_try": attempt,
    }


async def test_revalidation_drops_api_cache_and_posts_a_signed_request(
    live_redis: ArqRedis,
) -> None:
    async def load() -> _Cached:
        return _Cached(n=1)

    await cached(live_redis, "product:x", _Cached, load, lambda _: ["product:1"])
    assert await live_redis.exists("cache:product:x")
    seen: list[httpx2.Request] = []

    def storefront(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(200, json={"revalidated": True})

    status = await revalidate_storefront(_ctx(live_redis, storefront), ["product:1", "catalog"])
    assert status == 200
    assert not await live_redis.exists("cache:product:x")
    (request,) = seen
    assert str(request.url) == REVALIDATE_URL
    assert json.loads(request.content) == {"tags": ["catalog", "product:1"]}
    timestamp = request.headers[TIMESTAMP_HEADER]
    assert request.headers[SIGNATURE_HEADER] == sign(
        SHARED_KEY.encode(), timestamp, request.content
    )


@pytest.mark.parametrize("failure", ["status", "network"])
async def test_transient_failures_retry_then_give_up(live_redis: ArqRedis, failure: str) -> None:
    def storefront(request: httpx2.Request) -> httpx2.Response:
        if failure == "network":
            msg = "refused"
            raise httpx2.ConnectError(msg, request=request)
        return httpx2.Response(503)

    with pytest.raises(Retry):
        await revalidate_storefront(_ctx(live_redis, storefront), ["catalog"])
    with pytest.raises(RuntimeError):
        await revalidate_storefront(_ctx(live_redis, storefront, MAX_TRIES), ["catalog"])


async def test_rejected_requests_are_not_retried(live_redis: ArqRedis) -> None:
    status = await revalidate_storefront(
        _ctx(live_redis, lambda _r: httpx2.Response(401)), ["catalog"]
    )
    assert status == 401


async def test_job_requires_its_context() -> None:
    with pytest.raises(TypeError):
        await revalidate_storefront({}, ["catalog"])


def test_config_requires_an_asyncpg_database_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("REDIS_URL", REDIS_URL)
    monkeypatch.setenv("REVALIDATE_URL", REVALIDATE_URL)
    monkeypatch.setenv("REVALIDATE_SECRET", SHARED_KEY)
    monkeypatch.setenv("DATABASE_URL", "postgresql://commerce_app:example@postgres/commerce")
    with pytest.raises(ValidationError, match="asyncpg"):
        WorkerConfig()


async def test_order_expiry_requires_database_sessions() -> None:
    with pytest.raises(TypeError, match="database sessions"):
        await expire_unpaid_orders({})
