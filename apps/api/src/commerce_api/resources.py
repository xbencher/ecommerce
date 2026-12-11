from dataclasses import dataclass

from fastapi import Request
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from commerce_api.settings import Settings


@dataclass(frozen=True, slots=True)
class Resources:
    """Process-wide connection pools, created in the app lifespan."""

    engine: AsyncEngine
    redis: Redis


def open_resources(settings: Settings) -> Resources:
    engine = create_async_engine(
        settings.DATABASE_URL.get_secret_value(),
        pool_size=10,
        max_overflow=10,
        pool_pre_ping=True,
        pool_recycle=1800,
        connect_args={"server_settings": {"application_name": "commerce-api"}, "timeout": 5},
    )
    redis = Redis.from_url(
        settings.REDIS_URL.get_secret_value(),
        socket_connect_timeout=2,
        socket_timeout=2,
        health_check_interval=30,
    )
    return Resources(engine=engine, redis=redis)


async def close_resources(resources: Resources) -> None:
    await resources.redis.aclose()
    await resources.engine.dispose()


def get_resources(request: Request) -> Resources:
    """FastAPI dependency: typed access to the pools stored on application state."""
    resources = getattr(request.app.state, "resources", None)
    if not isinstance(resources, Resources):
        msg = "application resources are not initialised"
        raise TypeError(msg)
    return resources
