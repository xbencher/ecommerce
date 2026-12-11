import ipaddress
from collections.abc import Awaitable, Callable
from typing import Annotated

import structlog
from fastapi import Depends, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from commerce_api.audit import RequestMeta, request_meta
from commerce_api.auth.sessions import AccessClaims, authenticate_access
from commerce_api.authz.permissions import PERMISSION_KEYS
from commerce_api.authz.resolve import user_permissions
from commerce_api.db.enums import AuthRealm
from commerce_api.errors import ApiError
from commerce_api.resources import Resources, get_db, get_resources

log = structlog.get_logger(__name__)

_bearer = HTTPBearer(auto_error=False, description="Opaque access token from /auth or /admin/auth")

Db = Annotated[AsyncSession, Depends(get_db)]
Meta = Annotated[RequestMeta, Depends(request_meta)]
Res = Annotated[Resources, Depends(get_resources)]
Bearer = Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]


def unauthenticated() -> ApiError:
    return ApiError(
        status.HTTP_401_UNAUTHORIZED,
        "unauthenticated",
        "Sign in to continue.",
        headers={"WWW-Authenticate": "Bearer"},
    )


async def _claims(
    realm: AuthRealm, credentials: HTTPAuthorizationCredentials | None, resources: Resources
) -> AccessClaims:
    if credentials is None:
        raise unauthenticated()
    claims = await authenticate_access(resources.redis, credentials.credentials, realm)
    if claims is None:
        raise unauthenticated()
    structlog.contextvars.bind_contextvars(user_id=str(claims.user_id))
    return claims


async def current_customer(credentials: Bearer, resources: Res) -> AccessClaims:
    return await _claims(AuthRealm.CUSTOMER, credentials, resources)


async def current_admin(credentials: Bearer, resources: Res) -> AccessClaims:
    return await _claims(AuthRealm.ADMIN, credentials, resources)


CurrentCustomer = Annotated[AccessClaims, Depends(current_customer)]
CurrentAdmin = Annotated[AccessClaims, Depends(current_admin)]


PermissionCheck = Callable[[AccessClaims, AsyncSession, Resources], Awaitable[AccessClaims]]


def require_permission(*keys: str) -> PermissionCheck:
    """Dependency factory: the admin must hold every listed permission. Unknown keys fail at
    import time, so a typo can never silently grant or deny."""
    unknown = set(keys) - PERMISSION_KEYS
    if not keys or unknown:
        msg = f"unknown permission keys: {sorted(unknown)}"
        raise ValueError(msg)
    required = frozenset(keys)

    async def dependency(claims: CurrentAdmin, db: Db, resources: Res) -> AccessClaims:
        granted = await user_permissions(db, resources.redis, claims.user_id)
        if not required <= granted:
            log.warning(
                "security.permission_denied",
                user_id=str(claims.user_id),
                missing=sorted(required - granted),
            )
            raise ApiError(
                status.HTTP_403_FORBIDDEN,
                "forbidden",
                "You do not have permission to do that.",
            )
        return claims

    return dependency


async def admin_ip_allowed(meta: Meta, resources: Res) -> None:
    """Optional network restriction for the whole admin API (ADMIN_IP_ALLOWLIST)."""
    networks = resources.settings.ADMIN_IP_ALLOWLIST
    if not networks:
        return
    address = ipaddress.ip_address(meta.ip) if meta.ip else None
    if address is None or not any(address in network for network in networks):
        log.warning("security.admin_ip_denied", ip=meta.ip)
        raise ApiError(status.HTTP_403_FORBIDDEN, "forbidden", "Access denied.")
