"""Admin users and roles: invite, edit roles, deactivate, reset access, sessions; the role
matrix. The guards live in `service`; these routes only check the permission and limit."""

import uuid
from enum import Enum
from typing import Final

from fastapi import APIRouter, Depends, Response, status

from commerce_api.auth.deps import admin_ip_allowed
from commerce_api.backoffice import ERRORS, RolesManage, SessionsManage, StaffManage, StaffRead
from commerce_api.staff import service
from commerce_api.staff.schemas import (
    ActiveChange,
    RoleCreate,
    RoleOut,
    RoleUpdate,
    StaffDetail,
    StaffInvite,
    StaffOut,
    StaffUpdate,
)

router = APIRouter(prefix="/admin", dependencies=[Depends(admin_ip_allowed)])
_STAFF: Final[list[str | Enum]] = ["admin-staff"]
_ROLES: Final[list[str | Enum]] = ["admin-roles"]
_NO_CONTENT: Final = status.HTTP_204_NO_CONTENT


@router.get("/staff", tags=_STAFF, responses=ERRORS, summary="Every admin user")
async def list_staff(ctx: StaffRead) -> list[StaffOut]:
    return await service.list_staff(ctx)


@router.post(
    "/staff",
    tags=_STAFF,
    status_code=status.HTTP_201_CREATED,
    responses=ERRORS,
    summary="Invite an admin: they set a password and authenticator from the emailed link",
)
async def invite(body: StaffInvite, ctx: StaffManage) -> StaffOut:
    return await service.invite(ctx, body)


@router.get("/staff/{user_id}", tags=_STAFF, responses=ERRORS, summary="One admin and sessions")
async def staff_detail(user_id: uuid.UUID, ctx: StaffRead) -> StaffDetail:
    return await service.staff_detail(ctx, user_id)


@router.patch("/staff/{user_id}", tags=_STAFF, responses=ERRORS, summary="Rename or change roles")
async def update_staff(user_id: uuid.UUID, body: StaffUpdate, ctx: StaffManage) -> StaffOut:
    return await service.update(ctx, user_id, body)


@router.post(
    "/staff/{user_id}/active",
    tags=_STAFF,
    responses=ERRORS,
    summary="Deactivate (ends every session) or reactivate an admin",
)
async def set_active(user_id: uuid.UUID, body: ActiveChange, ctx: StaffManage) -> StaffOut:
    return await service.set_active(ctx, user_id, active=body.active)


@router.post(
    "/staff/{user_id}/reset-access",
    tags=_STAFF,
    responses=ERRORS,
    summary="Clear password and authenticator, end sessions, send a new invitation",
)
async def reset_access(user_id: uuid.UUID, ctx: StaffManage) -> StaffOut:
    return await service.reset_access(ctx, user_id)


@router.post(
    "/staff/{user_id}/invitation",
    tags=_STAFF,
    status_code=_NO_CONTENT,
    responses=ERRORS,
    summary="Send the invitation again (older links stop working)",
)
async def resend_invite(user_id: uuid.UUID, ctx: StaffManage) -> Response:
    await service.resend_invite(ctx, user_id)
    return Response(status_code=_NO_CONTENT)


@router.delete(
    "/staff/{user_id}/sessions/{session_id}",
    tags=_STAFF,
    status_code=_NO_CONTENT,
    responses=ERRORS,
    summary="Sign an admin out of one device",
)
async def revoke_session(
    user_id: uuid.UUID, session_id: uuid.UUID, ctx: SessionsManage
) -> Response:
    await service.revoke_session(ctx, user_id, session_id)
    return Response(status_code=_NO_CONTENT)


@router.delete(
    "/staff/{user_id}/sessions",
    tags=_STAFF,
    status_code=_NO_CONTENT,
    responses=ERRORS,
    summary="Sign an admin out everywhere",
)
async def revoke_all_sessions(user_id: uuid.UUID, ctx: SessionsManage) -> Response:
    await service.revoke_all_sessions(ctx, user_id)
    return Response(status_code=_NO_CONTENT)


@router.get("/roles", tags=_ROLES, responses=ERRORS, summary="Roles with their permissions")
async def list_roles(ctx: StaffRead) -> list[RoleOut]:
    return await service.list_roles(ctx)


@router.post(
    "/roles",
    tags=_ROLES,
    status_code=status.HTTP_201_CREATED,
    responses=ERRORS,
    summary="Create a role",
)
async def create_role(body: RoleCreate, ctx: RolesManage) -> RoleOut:
    return await service.create_role(ctx, body)


@router.patch("/roles/{role_id}", tags=_ROLES, responses=ERRORS, summary="Edit a role")
async def update_role(role_id: uuid.UUID, body: RoleUpdate, ctx: RolesManage) -> RoleOut:
    return await service.update_role(ctx, role_id, body)


@router.delete(
    "/roles/{role_id}",
    tags=_ROLES,
    status_code=_NO_CONTENT,
    responses=ERRORS,
    summary="Delete an unused custom role",
)
async def delete_role(role_id: uuid.UUID, ctx: RolesManage) -> Response:
    await service.delete_role(ctx, role_id)
    return Response(status_code=_NO_CONTENT)
