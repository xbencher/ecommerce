import uuid
from enum import Enum
from typing import Annotated, Final

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import select

from commerce_api.auth.deps import CurrentAdmin, Db, Res, admin_ip_allowed, require_permission
from commerce_api.auth.routes_common import ERROR, ERRORS_AUTHENTICATED, ERRORS_PUBLIC, Service
from commerce_api.auth.schemas import (
    AdminProfile,
    AuthenticatedResponse,
    InvitationAccept,
    InvitationSetup,
    InvitationStart,
    LoginRequest,
    LoginResponse,
    PasswordChangeRequest,
    PendingCodeRequest,
    PendingRequest,
    PermissionCatalog,
    PermissionInfo,
    RefreshRequest,
    RoleInfo,
    SessionInfo,
    TotpSetupResponse,
)
from commerce_api.auth.sessions import AccessClaims, SessionTokens
from commerce_api.authz.resolve import user_permissions
from commerce_api.db.enums import AuthRealm
from commerce_api.db.models import Permission, Role, RolePermission
from commerce_api.errors import ApiError

# Every admin route, including sign-in, sits behind the optional IP allowlist.
router = APIRouter(prefix="/admin", dependencies=[Depends(admin_ip_allowed)])
_REALM = AuthRealm.ADMIN
_AUTH: Final[list[str | Enum]] = ["admin-auth"]


@router.post(
    "/auth/login",
    tags=_AUTH,
    responses=ERRORS_PUBLIC,
    summary="Admin sign-in, step 1: password. Always continues to a second factor.",
)
async def login(body: LoginRequest, service: Service) -> LoginResponse:
    return await service.login(_REALM, body)


@router.post("/auth/totp/verify", tags=_AUTH, responses=ERRORS_PUBLIC, summary="Step 2: code")
async def totp_verify(body: PendingCodeRequest, service: Service) -> AuthenticatedResponse:
    return await service.complete_totp_login(_REALM, body.pending_token, body.code)


@router.post(
    "/auth/invitation/start",
    tags=_AUTH,
    responses={**ERRORS_PUBLIC, status.HTTP_400_BAD_REQUEST: ERROR},
    summary="Open an invitation link: who it is for, and an authenticator secret to scan",
)
async def invitation_start(body: InvitationStart, service: Service) -> InvitationSetup:
    return await service.begin_invitation(body.token)


@router.post(
    "/auth/invitation/accept",
    tags=_AUTH,
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        **ERRORS_PUBLIC,
        status.HTTP_400_BAD_REQUEST: ERROR,
        status.HTTP_422_UNPROCESSABLE_CONTENT: ERROR,
    },
    summary="Set a password and enable the authenticator from an invitation link",
)
async def invitation_accept(body: InvitationAccept, service: Service) -> Response:
    await service.accept_invitation(body)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/auth/totp/setup",
    tags=_AUTH,
    responses=ERRORS_PUBLIC,
    summary="Step 2 (first sign-in): get a secret to enrol an authenticator",
)
async def totp_setup(body: PendingRequest, service: Service) -> TotpSetupResponse:
    return await service.begin_admin_totp_setup(body.pending_token)


@router.post(
    "/auth/totp/enroll",
    tags=_AUTH,
    responses=ERRORS_PUBLIC,
    summary="Step 3 (first sign-in): confirm the authenticator and sign in",
)
async def totp_enroll(body: PendingCodeRequest, service: Service) -> AuthenticatedResponse:
    return await service.complete_admin_totp_setup(body.pending_token, body.code)


@router.post(
    "/auth/refresh", tags=_AUTH, responses=ERRORS_PUBLIC, summary="Rotate the refresh token"
)
async def refresh(body: RefreshRequest, service: Service) -> SessionTokens:
    return await service.refresh(_REALM, body.refresh_token)


@router.post(
    "/auth/logout",
    tags=_AUTH,
    status_code=status.HTTP_204_NO_CONTENT,
    summary="End this session (idempotent)",
)
async def logout(body: RefreshRequest, service: Service) -> Response:
    await service.logout(_REALM, body.refresh_token)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/auth/me", tags=_AUTH, responses=ERRORS_AUTHENTICATED, summary="The signed-in admin")
async def me(claims: CurrentAdmin, service: Service, db: Db, resources: Res) -> AdminProfile:
    user = await service.current_user(claims)
    permissions = await user_permissions(db, resources.redis, user.id)
    return AdminProfile(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        email_verified=user.email_verified_at is not None,
        totp_enabled=user.totp_enabled_at is not None,
        permissions=sorted(permissions),
    )


@router.post(
    "/auth/password",
    tags=_AUTH,
    responses=ERRORS_AUTHENTICATED,
    summary="Change password; ends every admin session and returns a new one",
)
async def change_password(
    body: PasswordChangeRequest, claims: CurrentAdmin, service: Service
) -> SessionTokens:
    return await service.change_password(claims, body.current_password, body.new_password)


@router.get(
    "/auth/sessions", tags=_AUTH, responses=ERRORS_AUTHENTICATED, summary="My active sessions"
)
async def sessions(claims: CurrentAdmin, service: Service) -> list[SessionInfo]:
    rows = await service.sessions.list_active(claims.user_id, _REALM)
    return [
        SessionInfo(
            id=row.id,
            created_at=row.created_at,
            last_used_at=row.last_used_at,
            expires_at=row.expires_at,
            user_agent=row.user_agent,
            ip_address=row.ip_address,
            current=row.family_id == claims.family_id,
        )
        for row in rows
    ]


@router.delete(
    "/auth/sessions/{session_id}",
    tags=_AUTH,
    status_code=status.HTTP_204_NO_CONTENT,
    responses={**ERRORS_AUTHENTICATED, status.HTTP_404_NOT_FOUND: ERROR},
    summary="Sign out one of my sessions",
)
async def revoke_session(session_id: uuid.UUID, claims: CurrentAdmin, service: Service) -> Response:
    if not await service.revoke_own_session(claims, session_id):
        raise ApiError(status.HTTP_404_NOT_FOUND, "not_found", "Session not found.")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/permissions",
    tags=["admin-access"],
    responses={**ERRORS_AUTHENTICATED, status.HTTP_403_FORBIDDEN: ERROR},
    summary="The permission catalogue and role matrix",
)
async def permission_catalog(
    _claims: Annotated[AccessClaims, Depends(require_permission("admin_users:read"))], db: Db
) -> PermissionCatalog:
    permissions = (await db.scalars(select(Permission).order_by(Permission.key))).all()
    roles = (await db.scalars(select(Role).order_by(Role.key))).all()
    grants = (
        await db.execute(
            select(RolePermission.role_id, Permission.key).join(
                Permission, Permission.id == RolePermission.permission_id
            )
        )
    ).all()
    by_role: dict[uuid.UUID, list[str]] = {}
    for role_id, key in grants:
        by_role.setdefault(role_id, []).append(key)
    return PermissionCatalog(
        permissions=[PermissionInfo(key=p.key, description=p.description) for p in permissions],
        roles=[
            RoleInfo(key=r.key, name=r.name, permissions=sorted(by_role.get(r.id, [])))
            for r in roles
        ],
    )
