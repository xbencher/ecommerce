from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Annotated

import httpx2
from arq.connections import ArqRedis
from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from commerce_api.media.scanner import ClamdScanner, MalwareScanner
from commerce_api.media.storage import (
    ObjectStorage,
    PrivateStorage,
    s3_private_storage,
    s3_storage,
)
from commerce_api.settings import Settings

# Outbound calls (Turnstile, breach check) must never hold a request hostage.
_OUTBOUND_TIMEOUT = httpx2.Timeout(5.0, connect=2.0)


@dataclass(frozen=True, slots=True)
class Resources:
    """Process-wide configuration and connection pools, created in the app lifespan."""

    settings: Settings
    engine: AsyncEngine
    sessions: async_sessionmaker[AsyncSession]
    # ArqRedis is a Redis client that can also enqueue background jobs.
    redis: ArqRedis
    http: httpx2.AsyncClient
    storage: ObjectStorage
    # Customer uploads: private bucket and the malware scanner they pass through first.
    uploads: PrivateStorage
    scanner: MalwareScanner


def open_resources(
    settings: Settings,
    *,
    http_transport: httpx2.AsyncBaseTransport | None = None,
    storage: ObjectStorage | None = None,
    uploads: PrivateStorage | None = None,
    scanner: MalwareScanner | None = None,
) -> Resources:
    engine = create_async_engine(
        settings.DATABASE_URL.get_secret_value(),
        pool_size=10,
        max_overflow=10,
        pool_pre_ping=True,
        pool_recycle=1800,
        connect_args={"server_settings": {"application_name": "commerce-api"}, "timeout": 5},
    )
    redis = ArqRedis.from_url(
        settings.REDIS_URL.get_secret_value(),
        socket_connect_timeout=2,
        socket_timeout=2,
        health_check_interval=30,
    )
    http = httpx2.AsyncClient(
        timeout=_OUTBOUND_TIMEOUT,
        follow_redirects=False,
        headers={"User-Agent": "commerce-api"},
        transport=http_transport,
    )
    return Resources(
        settings=settings,
        engine=engine,
        sessions=async_sessionmaker(engine, expire_on_commit=False),
        redis=redis,
        http=http,
        storage=storage or s3_storage(settings),
        uploads=uploads or s3_private_storage(settings),
        scanner=scanner or ClamdScanner(settings.CLAMAV_HOST, settings.CLAMAV_PORT),
    )


async def close_resources(resources: Resources) -> None:
    await resources.http.aclose()
    await resources.redis.aclose()
    await resources.engine.dispose()


def get_resources(request: Request) -> Resources:
    """FastAPI dependency: typed access to the pools stored on application state."""
    resources = getattr(request.app.state, "resources", None)
    if not isinstance(resources, Resources):
        msg = "application resources are not initialised"
        raise TypeError(msg)
    return resources


async def get_db(
    resources: Annotated[Resources, Depends(get_resources)],
) -> AsyncIterator[AsyncSession]:
    """One session per request. Services commit explicitly at the point their work is durable
    (a failed login must persist its counter even though the request then fails); anything
    left uncommitted is rolled back when the session closes."""
    async with resources.sessions() as session:
        yield session
