import asyncio
import hmac
from typing import Annotated, Literal

import structlog
from fastapi import APIRouter, Depends, Header, Response, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy import text

from commerce_api import ops
from commerce_api.errors import ApiError, ErrorResponse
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


class AlertsResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    status: Literal["ok", "alerting"]
    # Alert codes only (docs/runbooks/operations.md says what each means); never any detail.
    alerts: list[str]


def _authorised(resources: Resources, authorization: str) -> None:
    token = resources.settings.ALERTS_TOKEN
    if token is None:
        # Not configured: the endpoint does not exist.
        raise ApiError(status.HTTP_404_NOT_FOUND, "not_found", "There is nothing at this address.")
    expected = f"Bearer {token.get_secret_value()}".encode()
    if not hmac.compare_digest(expected, authorization.encode()):
        raise ApiError(status.HTTP_401_UNAUTHORIZED, "unauthorized", "Authentication required.")


@router.get(
    "/alerts",
    summary="Firing alerts, for an uptime monitor (bearer token)",
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse},
        status.HTTP_404_NOT_FOUND: {"model": ErrorResponse},
        status.HTTP_503_SERVICE_UNAVAILABLE: {"model": AlertsResponse},
    },
)
async def alerts(
    response: Response,
    resources: Annotated[Resources, Depends(get_resources)],
    authorization: Annotated[str, Header(max_length=300)] = "",
) -> AlertsResponse:
    _authorised(resources, authorization)
    try:
        async with asyncio.timeout(_CHECK_TIMEOUT_SECONDS):
            firing = sorted(alert.value for alert in await ops.firing_now(resources.redis))
    except Exception:
        log.exception("alerts.state_unreadable")
        firing = ["state_unreadable"]
    if firing:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return AlertsResponse(status="alerting" if firing else "ok", alerts=firing)
