"""Alerting (ADR 0020): failure counters, the minute check, and GET /health/alerts."""

import json
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

import httpx2
import pytest
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import PlainTextResponse
from starlette.routing import Route
from starlette.types import Scope
from structlog.testing import capture_logs

from commerce_api import ops
from commerce_api.middleware import RequestContextMiddleware
from commerce_api.resources import Overrides
from commerce_api.settings import Settings
from tests.conftest import make_settings
from tests.support import Running

TOKEN = "t" * 40


@pytest.fixture
def settings(database_url: str, redis_url: str) -> Settings:
    return make_settings(DATABASE_URL=database_url, REDIS_URL=redis_url, ALERTS_TOKEN=TOKEN)


@pytest.fixture
async def redis(redis_url: str) -> AsyncIterator[Redis]:
    client = Redis.from_url(redis_url)
    yield client
    await client.aclose()


@pytest.fixture
async def api(settings: Settings) -> AsyncIterator[httpx2.AsyncClient]:
    async with Running(settings, Overrides()) as client:
        yield client


async def test_signals_are_counted_per_minute_within_the_window(redis: Redis) -> None:
    now = datetime(2026, 12, 13, 10, 0, 30, tzinfo=UTC)
    for minutes_ago in (0, 1, 4, 5, 9):
        await ops.count(redis, ops.Signal.SERVER_ERROR, now - timedelta(minutes=minutes_ago))
    # The five-minute window holds the last five minutes, this one included.
    assert await ops.recent(redis, ops.Signal.SERVER_ERROR, now) == 3
    assert await ops.recent(redis, ops.Signal.SCANNER_UNAVAILABLE, now) == 0
    ttl = await redis.ttl(f"ops:signal:server_error:{int(now.timestamp()) // 60}")
    assert 0 < ttl <= 15 * 60


async def test_check_fires_logs_and_resolves(engine: AsyncEngine, redis: Redis) -> None:
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    now = datetime.now(UTC)
    assert await ops.firing_now(redis) == {ops.Alert.WORKER_SILENT}
    await ops.count(redis, ops.Signal.SCANNER_UNAVAILABLE, now)
    with capture_logs() as logs:
        async with sessions() as db:
            firing = await ops.check(db, redis, now)
    assert ops.Alert.SCANNER_DOWN in {f.alert for f in firing}
    assert {"event": "alert.firing", "alert": "scanner_down", "value": 1, "log_level": "error"} in [
        {k: entry[k] for k in ("event", "alert", "value", "log_level") if k in entry}
        for entry in logs
    ]
    assert ops.Alert.SCANNER_DOWN in await ops.firing_now(redis)
    # Once the window has passed it resolves, and the change is logged once.
    later = now + ops.WINDOW + timedelta(minutes=1)
    with capture_logs() as logs:
        async with sessions() as db:
            await ops.check(db, redis, later)
    assert ops.Alert.SCANNER_DOWN not in await ops.firing_now(redis)
    assert any(e["event"] == "alert.resolved" and e["alert"] == "scanner_down" for e in logs)
    assert not any(e["event"] == "alert.firing" and e.get("alert") == "scanner_down" for e in logs)


async def test_server_errors_need_a_run_before_they_fire(engine: AsyncEngine, redis: Redis) -> None:
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    now = datetime.now(UTC)
    for _ in range(9):
        await ops.count(redis, ops.Signal.SERVER_ERROR, now)
    async with sessions() as db:
        assert ops.Alert.SERVER_ERRORS not in {f.alert for f in await ops.check(db, redis, now)}
    await ops.count(redis, ops.Signal.SERVER_ERROR, now)
    async with sessions() as db:
        assert ops.Alert.SERVER_ERRORS in {f.alert for f in await ops.check(db, redis, now)}


async def test_alerts_endpoint(api: httpx2.AsyncClient, redis: Redis, settings: Settings) -> None:
    path = "/health/alerts"
    assert (await api.get(path)).status_code == 401
    wrong = await api.get(path, headers={"Authorization": "Bearer " + "x" * 40})
    assert wrong.status_code == 401
    assert wrong.json()["code"] == "unauthorized"
    auth = {"Authorization": f"Bearer {TOKEN}"}

    silent = await api.get(path, headers=auth)
    assert silent.status_code == 503
    assert silent.json() == {"status": "alerting", "alerts": ["worker_silent"]}

    state = {"checked_at": datetime.now(UTC).isoformat(), "alerts": ["email_backlog"]}
    await redis.set(ops.STATE_KEY, json.dumps(state), ex=60)
    firing = await api.get(path, headers=auth)
    assert (firing.status_code, firing.json()["alerts"]) == (503, ["email_backlog"])

    await redis.set(ops.STATE_KEY, json.dumps({**state, "alerts": []}), ex=60)
    calm = await api.get(path, headers=auth)
    assert (calm.status_code, calm.json()) == (200, {"status": "ok", "alerts": []})

    # Without a configured token the endpoint does not exist.
    off = make_settings(
        DATABASE_URL=settings.DATABASE_URL.get_secret_value(),
        REDIS_URL=settings.REDIS_URL.get_secret_value(),
    )
    async with Running(off, Overrides()) as plain:
        assert (await plain.get(path, headers=auth)).status_code == 404


async def test_middleware_reports_server_errors_only() -> None:
    seen: list[str] = []

    async def hook(scope: Scope) -> None:
        seen.append(str(scope["path"]))

    async def ok(_: Request) -> PlainTextResponse:
        return PlainTextResponse("ok")

    async def broken(_: Request) -> PlainTextResponse:
        return PlainTextResponse("down", status_code=503)

    async def crash(_: Request) -> PlainTextResponse:
        msg = "boom"
        raise RuntimeError(msg)

    app = Starlette(
        routes=[Route("/ok", ok), Route("/broken", broken), Route("/crash", crash)],
    )
    wrapped = RequestContextMiddleware(app, enable_hsts=False, on_server_error=hook)
    # Starlette's own error handler answers 500 and then re-raises, as in the real stack.
    transport = httpx2.ASGITransport(app=wrapped, raise_app_exceptions=False)
    async with httpx2.AsyncClient(transport=transport, base_url="http://test") as client:
        assert (await client.get("/ok")).status_code == 200
        assert (await client.get("/broken")).status_code == 503
        assert (await client.get("/crash")).status_code == 500
    assert seen == ["/broken", "/crash"]
