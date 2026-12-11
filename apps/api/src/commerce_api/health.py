import asyncio
from typing import Annotated, Literal

import structlog
from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy import text

from commerce_api.resources import Resources, get_resources

router = APIRouter(prefix="/health", tags=["health"])
log = structlog.get_logger(__name__)

CheckStatus = Literal["ok", "fail"]
_CHECK_TIMEOUT_SECONDS = 2.0


class LivenessResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    status: Literal["ok"]


class ReadinessChecks(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    database: CheckStatus
    redis: CheckStatus


class ReadinessResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    status: Literal["ok", "unavailable"]
    checks: ReadinessChecks


async def _check_database(resources: Resources) -> CheckStatus:
    try:
        async with asyncio.timeout(_CHECK_TIMEOUT_SECONDS), resources.engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception:
        log.exception("readiness.database_failed")
        return "fail"
    return "ok"


async def _check_redis(resources: Resources) -> CheckStatus:
    try:
        async with asyncio.timeout(_CHECK_TIMEOUT_SECONDS):
            await resources.redis.ping()
    except Exception:
        log.exception("readiness.redis_failed")
        return "fail"
    return "ok"


@router.get("/live", summary="Liveness probe")
async def live() -> LivenessResponse:
    return LivenessResponse(status="ok")


@router.get(
    "/ready",
    summary="Readiness probe (database + Redis)",
    responses={status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ReadinessResponse}},
)
async def ready(
    response: Response, resources: Annotated[Resources, Depends(get_resources)]
) -> ReadinessResponse:
    database, redis = await asyncio.gather(_check_database(resources), _check_redis(resources))
    checks = ReadinessChecks(database=database, redis=redis)
    healthy = database == "ok" and redis == "ok"
    if not healthy:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return ReadinessResponse(status="ok" if healthy else "unavailable", checks=checks)
