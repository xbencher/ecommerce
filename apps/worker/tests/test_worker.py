import importlib
from collections.abc import Iterator

import pytest
from arq.connections import ArqRedis, create_pool
from pydantic import ValidationError

from commerce_worker.config import WorkerConfig, get_worker_config
from commerce_worker.jobs import HEARTBEAT_KEY, record_heartbeat

REDIS_URL = "redis://app:secret@redis.internal:6380/2"


@pytest.fixture
def worker_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("REDIS_URL", REDIS_URL)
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
    with pytest.raises(ValidationError):
        WorkerConfig()


@pytest.mark.usefixtures("worker_env")
def test_worker_settings_register_heartbeat_cron() -> None:
    module = importlib.import_module("commerce_worker.main")
    names = [job.name for job in module.WorkerSettings.cron_jobs]
    assert names == ["cron:record_heartbeat"]
    assert module.WorkerSettings.redis_settings.host == "redis.internal"


async def test_heartbeat_requires_redis_in_context() -> None:
    with pytest.raises(TypeError):
        await record_heartbeat({})


async def test_heartbeat_writes_ttl_key(monkeypatch: pytest.MonkeyPatch) -> None:
    import os  # noqa: PLC0415

    url = os.environ.get("TEST_REDIS_URL")
    if not url:
        pytest.skip("TEST_REDIS_URL not set: integration test needs a live Redis")
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("REDIS_URL", url)
    redis: ArqRedis = await create_pool(WorkerConfig().redis_settings())
    try:
        stamp = await record_heartbeat({"redis": redis})
        assert await redis.get(HEARTBEAT_KEY) == stamp.encode()
        assert 0 < await redis.ttl(HEARTBEAT_KEY) <= 180
    finally:
        await redis.aclose()
