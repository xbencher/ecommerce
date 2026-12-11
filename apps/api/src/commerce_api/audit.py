import ipaddress
import uuid
from dataclasses import dataclass
from typing import Final

import structlog
from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from commerce_api.db.enums import ActorType
from commerce_api.db.models import AuditLog
from commerce_api.domain.json import JsonObject

_USER_AGENT_MAX: Final = 512

log = structlog.get_logger(__name__)


@dataclass(frozen=True, slots=True)
class RequestMeta:
    """Who is on the other end of a request, as far as the API can tell. The client IP is the
    end user's: uvicorn's proxy-header handling rewrites it from X-Forwarded-For, trusted only
    from the BFF network (FORWARDED_ALLOW_IPS)."""

    ip: str | None
    user_agent: str | None
    request_id: str | None


def _valid_ip(value: str | None) -> str | None:
    if value is None:
        return None
    try:
        return str(ipaddress.ip_address(value))
    except ValueError:
        return None


def request_meta(request: Request) -> RequestMeta:
    """FastAPI dependency."""
    user_agent = request.headers.get("user-agent")
    request_id = structlog.contextvars.get_contextvars().get("request_id")
    return RequestMeta(
        ip=_valid_ip(request.client.host if request.client else None),
        user_agent=user_agent[:_USER_AGENT_MAX] if user_agent else None,
        request_id=request_id if isinstance(request_id, str) else None,
    )


@dataclass(frozen=True, slots=True)
class AuditEvent:
    action: str
    entity_type: str
    entity_id: uuid.UUID | str | None
    actor_user_id: uuid.UUID | None
    before: JsonObject | None = None
    after: JsonObject | None = None


def record(db: AsyncSession, meta: RequestMeta, event: AuditEvent) -> None:
    """Append an audit row in the caller's transaction, so the record and the change it
    describes commit (or roll back) together. Callers pass no PII in before/after."""
    db.add(
        AuditLog(
            actor_type=ActorType.USER if event.actor_user_id else ActorType.SYSTEM,
            actor_user_id=event.actor_user_id,
            action=event.action,
            entity_type=event.entity_type,
            entity_id=str(event.entity_id) if event.entity_id is not None else None,
            before=event.before,
            after=event.after,
            ip_address=meta.ip,
            user_agent=meta.user_agent,
            request_id=meta.request_id,
        )
    )
    log.info("audit.recorded", action=event.action, entity_type=event.entity_type)
