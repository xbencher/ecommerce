"""Admin users and roles (ADR 0017).

Guards, all enforced here rather than in the UI:
- nobody grants a permission they do not hold (roles given to a person, or added to a role);
- nobody changes their own access (roles, deactivation, reset);
- the store always keeps an active Super Admin with a usable second factor;
- the Super Admin role always holds every permission, and system roles cannot be deleted.
Every change is audited and takes effect at once: permission caches are dropped and, where
access shrinks, sessions end.
"""

import uuid
from collections.abc import Iterable, Sequence

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

from commerce_api.auth import account_tokens
from commerce_api.auth.sessions import RevokeReason, SessionStore, utcnow
from commerce_api.authz.permissions import PERMISSION_KEYS
from commerce_api.authz.resolve import invalidate_permissions
from commerce_api.catalog.common import Ctx
from commerce_api.db.enums import AuthRealm, UserKind, UserTokenPurpose
from commerce_api.db.ids import uuid7
from commerce_api.db.models import Permission, Role, RolePermission, Session, User, UserRole
from commerce_api.domain.json import JsonObject, JsonValue
from commerce_api.notifications import outbox
from commerce_api.notifications.messages import AccountMessage, Template
from commerce_api.staff.problems import (
    CANNOT_GRANT,
    EMAIL_IN_USE,
    LAST_SUPER_ADMIN,
    NOT_INVITED,
    ROLE_IN_USE,
    ROLE_KEY_TAKEN,
    ROLE_NOT_FOUND,
    SELF_CHANGE,
    SESSION_NOT_FOUND,
    STAFF_NOT_FOUND,
    SYSTEM_ROLE,
    UNKNOWN_PERMISSION,
)
from commerce_api.staff.schemas import (
    RoleCreate,
    RoleOut,
    RoleRef,
    RoleUpdate,
    StaffDetail,
    StaffInvite,
    StaffOut,
    StaffSession,
    StaffStatus,
    StaffUpdate,
)

SUPER_ADMIN: str = "super_admin"
# How many missing permissions an error message names before it trails off.
_SHOWN_MISSING = 5
_STAFF = "staff_user"
_ROLE = "role"


# ---------------------------------------------------------------- reads


def _status(user: User) -> StaffStatus:
    if not user.is_active:
        return "deactivated"
    return "invited" if user.password_hash is None else "active"


async def _roles_by_user(ctx: Ctx, user_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, list[Role]]:
    rows = await ctx.db.execute(
        select(UserRole.user_id, Role)
        .join(Role, Role.id == UserRole.role_id)
        .where(UserRole.user_id.in_(user_ids))
        .order_by(Role.name)
    )
    found: dict[uuid.UUID, list[Role]] = {}
    for user_id, role in rows:
        found.setdefault(user_id, []).append(role)
    return found


def _out(user: User, roles: Iterable[Role]) -> StaffOut:
    return StaffOut(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        status=_status(user),
        totp_enabled=user.totp_enabled_at is not None,
        roles=[RoleRef(id=r.id, key=r.key, name=r.name) for r in roles],
        last_login_at=user.last_login_at,
        created_at=user.created_at,
    )


async def list_staff(ctx: Ctx) -> list[StaffOut]:
    users = list(
        await ctx.db.scalars(
            select(User)
            .where(User.kind == UserKind.STAFF, User.deleted_at.is_(None))
            .order_by(User.full_name, User.email)
        )
    )
    roles = await _roles_by_user(ctx, [u.id for u in users])
    return [_out(u, roles.get(u.id, [])) for u in users]


async def _staff(ctx: Ctx, user_id: uuid.UUID, *, lock: bool = False) -> User:
    user = await ctx.db.get(User, user_id, with_for_update=lock)
    if user is None or user.kind is not UserKind.STAFF or user.deleted_at is not None:
        raise STAFF_NOT_FOUND.error()
    return user


async def staff_detail(ctx: Ctx, user_id: uuid.UUID) -> StaffDetail:
    user = await _staff(ctx, user_id)
    roles = await _roles_by_user(ctx, [user.id])
    sessions = await SessionStore(ctx.db, ctx.resources.redis).list_active(user.id, AuthRealm.ADMIN)
    base = _out(user, roles.get(user.id, []))
    return StaffDetail(
        **base.model_dump(),
        sessions=[
            StaffSession(
                id=s.id,
                created_at=s.created_at,
                last_used_at=s.last_used_at,
                expires_at=s.expires_at,
                ip_address=s.ip_address,
                user_agent=s.user_agent,
            )
            for s in sessions
        ],
    )


# ---------------------------------------------------------------- guards


async def _permissions_of_roles(ctx: Ctx, role_ids: Iterable[uuid.UUID]) -> set[str]:
    rows = await ctx.db.scalars(
        select(Permission.key)
        .join(RolePermission, RolePermission.permission_id == Permission.id)
        .where(RolePermission.role_id.in_(list(role_ids)))
    )
    return set(rows.all())


def _may_grant(ctx: Ctx, permissions: Iterable[str]) -> None:
    missing = sorted(set(permissions) - ctx.permissions)
    if missing:
        shown = ", ".join(missing[:_SHOWN_MISSING])
        if len(missing) > _SHOWN_MISSING:
            shown += " …"
        raise CANNOT_GRANT.error(missing=shown)


async def _roles(ctx: Ctx, role_ids: Sequence[uuid.UUID]) -> list[Role]:
    roles = list(await ctx.db.scalars(select(Role).where(Role.id.in_(role_ids))))
    if len(roles) != len(set(role_ids)):
        raise ROLE_NOT_FOUND.error()
    return roles


def _not_self(ctx: Ctx, user: User) -> None:
    if user.id == ctx.actor_id:
        raise SELF_CHANGE.error()


async def _may_manage(ctx: Ctx, user: User) -> None:
    """Changing someone's access needs every permission they hold: a junior admin cannot
    deactivate, reset or sign out a more senior one."""
    roles = await ctx.db.scalars(select(UserRole.role_id).where(UserRole.user_id == user.id))
    _may_grant(ctx, await _permissions_of_roles(ctx, roles.all()))


async def _other_super_admins(ctx: Ctx, excluding: uuid.UUID) -> int:
    """Active Super Admins who can sign in (password and authenticator set), other than one."""
    count = await ctx.db.scalar(
        select(func.count(func.distinct(User.id)))
        .join(UserRole, UserRole.user_id == User.id)
        .join(Role, Role.id == UserRole.role_id)
        .where(
            Role.key == SUPER_ADMIN,
            User.id != excluding,
            User.is_active.is_(True),
            User.deleted_at.is_(None),
            User.password_hash.is_not(None),
            User.totp_enabled_at.is_not(None),
        )
    )
    return count or 0


async def _keeps_a_super_admin(ctx: Ctx, user: User) -> None:
    """Called before `user` loses Super Admin powers in any way."""
    holds = await ctx.db.scalar(
        select(func.count())
        .select_from(UserRole)
        .join(Role, Role.id == UserRole.role_id)
        .where(UserRole.user_id == user.id, Role.key == SUPER_ADMIN)
    )
    if holds and await _other_super_admins(ctx, user.id) == 0:
        raise LAST_SUPER_ADMIN.error()


async def _end_access(ctx: Ctx, user_id: uuid.UUID) -> None:
    await invalidate_permissions(ctx.resources.redis, user_id)
    await SessionStore(ctx.db, ctx.resources.redis).revoke_user(
        user_id, RevokeReason.ACCOUNT_DISABLED, realm=AuthRealm.ADMIN
    )


async def _queue_invite(ctx: Ctx, user: User) -> None:
    context = AccountMessage(user_id=user.id, customer_name=user.full_name)
    await outbox.enqueue(
        ctx.db, Template.ADMIN_INVITE, user.email, context, dedupe_key=f"admin-invite:{uuid7()}"
    )


def _keys(values: Iterable[str]) -> list[JsonValue]:
    """Sorted, as JSON for the audit log."""
    return [*sorted(values)]


def _role_snapshot(roles: Iterable[Role]) -> JsonObject:
    return {"roles": _keys(r.key for r in roles)}


# ---------------------------------------------------------------- staff changes


async def invite(ctx: Ctx, body: StaffInvite) -> StaffOut:
    roles = await _roles(ctx, body.role_ids)
    _may_grant(ctx, await _permissions_of_roles(ctx, body.role_ids))
    taken = await ctx.db.scalar(
        select(User.id).where(User.email == body.email, User.deleted_at.is_(None))
    )
    if taken is not None:
        raise EMAIL_IN_USE.error()
    user = User(
        id=uuid7(),
        email=body.email,
        full_name=body.full_name,
        kind=UserKind.STAFF,
        password_hash=None,
        is_active=True,
    )
    ctx.db.add(user)
    try:
        await ctx.db.flush()
    except IntegrityError as exc:
        await ctx.db.rollback()
        raise EMAIL_IN_USE.error() from exc
    for role in roles:
        ctx.db.add(UserRole(user_id=user.id, role_id=role.id, granted_by_id=ctx.actor_id))
    await _queue_invite(ctx, user)
    ctx.record(
        "staff.invited", _STAFF, user.id, after={"email": user.email, **_role_snapshot(roles)}
    )
    await ctx.db.commit()
    await ctx.db.refresh(user)
    return _out(user, roles)


async def update(ctx: Ctx, user_id: uuid.UUID, body: StaffUpdate) -> StaffOut:
    user = await _staff(ctx, user_id, lock=True)
    await _may_manage(ctx, user)
    current = (await _roles_by_user(ctx, [user.id])).get(user.id, [])
    roles = current
    if body.role_ids is not None:
        _not_self(ctx, user)
        roles = await _roles(ctx, body.role_ids)
        added = {r.id for r in roles} - {r.id for r in current}
        removed = {r.id for r in current} - {r.id for r in roles}
        # Adding needs the permissions; so does removing (taking away access you lack is
        # still changing it).
        _may_grant(ctx, await _permissions_of_roles(ctx, added | removed))
        if any(r.key == SUPER_ADMIN for r in current) and all(r.key != SUPER_ADMIN for r in roles):
            await _keeps_a_super_admin(ctx, user)
        await ctx.db.execute(
            delete(UserRole).where(UserRole.user_id == user.id, UserRole.role_id.in_(removed))
        )
        for role_id in added:
            ctx.db.add(UserRole(user_id=user.id, role_id=role_id, granted_by_id=ctx.actor_id))
        ctx.record(
            "staff.roles_changed",
            _STAFF,
            user.id,
            before=_role_snapshot(current),
            after=_role_snapshot(roles),
        )
    if body.full_name is not None and body.full_name != user.full_name:
        ctx.record(
            "staff.renamed",
            _STAFF,
            user.id,
            before={"full_name": user.full_name},
            after={"full_name": body.full_name},
        )
        user.full_name = body.full_name
    await ctx.db.commit()
    await invalidate_permissions(ctx.resources.redis, user.id)
    await ctx.db.refresh(user)
    return _out(user, sorted(roles, key=lambda r: r.name))


async def set_active(ctx: Ctx, user_id: uuid.UUID, *, active: bool) -> StaffOut:
    user = await _staff(ctx, user_id, lock=True)
    _not_self(ctx, user)
    await _may_manage(ctx, user)
    roles = (await _roles_by_user(ctx, [user.id])).get(user.id, [])
    if user.is_active == active:
        return _out(user, roles)
    if not active:
        await _keeps_a_super_admin(ctx, user)
    user.is_active = active
    ctx.record(
        "staff.activated" if active else "staff.deactivated",
        _STAFF,
        user.id,
        before={"is_active": not active},
        after={"is_active": active},
    )
    await ctx.db.commit()
    if not active:
        await _end_access(ctx, user.id)
    await ctx.db.refresh(user)
    return _out(user, roles)


async def reset_access(ctx: Ctx, user_id: uuid.UUID) -> StaffOut:
    """For a lost authenticator or a suspected compromise: password and second factor are
    cleared, every session ends, and a new invitation sets both up again."""
    user = await _staff(ctx, user_id, lock=True)
    _not_self(ctx, user)
    await _may_manage(ctx, user)
    if not user.is_active:
        raise STAFF_NOT_FOUND.error()
    await _keeps_a_super_admin(ctx, user)
    now = utcnow()
    user.password_hash = None
    user.totp_secret_encrypted = None
    user.totp_enabled_at = None
    user.failed_login_count = 0
    user.locked_until = None
    await account_tokens.spend_all(ctx.db, user.id, UserTokenPurpose.ADMIN_INVITE, now)
    await _queue_invite(ctx, user)
    ctx.record("staff.access_reset", _STAFF, user.id)
    await ctx.db.commit()
    await _end_access(ctx, user.id)
    roles = (await _roles_by_user(ctx, [user.id])).get(user.id, [])
    await ctx.db.refresh(user)
    return _out(user, roles)


async def resend_invite(ctx: Ctx, user_id: uuid.UUID) -> None:
    user = await _staff(ctx, user_id, lock=True)
    if not user.is_active:
        raise STAFF_NOT_FOUND.error()
    if user.password_hash is not None:
        raise NOT_INVITED.error()
    # Older links stop working: only the newest invitation is live.
    await account_tokens.spend_all(ctx.db, user.id, UserTokenPurpose.ADMIN_INVITE, utcnow())
    await _queue_invite(ctx, user)
    ctx.record("staff.invite_resent", _STAFF, user.id)
    await ctx.db.commit()


async def revoke_session(ctx: Ctx, user_id: uuid.UUID, session_id: uuid.UUID) -> None:
    user = await _staff(ctx, user_id)
    await _may_manage(ctx, user)
    row = await ctx.db.get(Session, session_id)
    if row is None or row.user_id != user.id or row.realm is not AuthRealm.ADMIN:
        raise SESSION_NOT_FOUND.error()
    ctx.record("staff.session_revoked", _STAFF, user.id, after={"session_id": str(session_id)})
    await SessionStore(ctx.db, ctx.resources.redis).revoke_family(
        row.family_id, RevokeReason.ACCOUNT_DISABLED
    )


async def revoke_all_sessions(ctx: Ctx, user_id: uuid.UUID) -> None:
    user = await _staff(ctx, user_id)
    await _may_manage(ctx, user)
    ctx.record("staff.sessions_revoked", _STAFF, user.id)
    await ctx.db.commit()
    await _end_access(ctx, user.id)


# ---------------------------------------------------------------- roles


async def _role_out(ctx: Ctx, roles: Sequence[Role]) -> list[RoleOut]:
    ids = [r.id for r in roles]
    grants = await ctx.db.execute(
        select(RolePermission.role_id, Permission.key)
        .join(Permission, Permission.id == RolePermission.permission_id)
        .where(RolePermission.role_id.in_(ids))
    )
    by_role: dict[uuid.UUID, list[str]] = {}
    for role_id, key in grants:
        by_role.setdefault(role_id, []).append(key)
    counted = await ctx.db.execute(
        select(UserRole.role_id, func.count().label("members"))
        .join(User, User.id == UserRole.user_id)
        .where(UserRole.role_id.in_(ids), User.deleted_at.is_(None))
        .group_by(UserRole.role_id)
    )
    counts = {row.role_id: row.members for row in counted}
    return [
        RoleOut(
            id=r.id,
            key=r.key,
            name=r.name,
            description=r.description,
            is_system=r.is_system,
            permissions=sorted(by_role.get(r.id, [])),
            member_count=counts.get(r.id, 0),
        )
        for r in roles
    ]


async def list_roles(ctx: Ctx) -> list[RoleOut]:
    roles = list(await ctx.db.scalars(select(Role).order_by(Role.is_system.desc(), Role.name)))
    return await _role_out(ctx, roles)


def _known(keys: Iterable[str]) -> set[str]:
    wanted = set(keys)
    unknown = sorted(wanted - PERMISSION_KEYS)
    if unknown:
        raise UNKNOWN_PERMISSION.error(keys=", ".join(unknown))
    return wanted


async def _set_permissions(ctx: Ctx, role: Role, keys: set[str]) -> None:
    await ctx.db.execute(delete(RolePermission).where(RolePermission.role_id == role.id))
    ids = await ctx.db.scalars(select(Permission.id).where(Permission.key.in_(keys)))
    for permission_id in ids:
        ctx.db.add(RolePermission(role_id=role.id, permission_id=permission_id))


async def _members(ctx: Ctx, role_id: uuid.UUID) -> list[uuid.UUID]:
    return list(await ctx.db.scalars(select(UserRole.user_id).where(UserRole.role_id == role_id)))


async def create_role(ctx: Ctx, body: RoleCreate) -> RoleOut:
    keys = _known(body.permissions)
    _may_grant(ctx, keys)
    if await ctx.db.scalar(select(Role.id).where(Role.key == body.key)) is not None:
        raise ROLE_KEY_TAKEN.error()
    role = Role(
        id=uuid7(), key=body.key, name=body.name, description=body.description, is_system=False
    )
    ctx.db.add(role)
    await ctx.db.flush()
    await _set_permissions(ctx, role, keys)
    ctx.record("role.created", _ROLE, role.id, after={"key": role.key, "permissions": _keys(keys)})
    await ctx.db.commit()
    return (await _role_out(ctx, [role]))[0]


async def _role(ctx: Ctx, role_id: uuid.UUID) -> Role:
    role = await ctx.db.get(Role, role_id, with_for_update=True)
    if role is None:
        raise ROLE_NOT_FOUND.error()
    return role


async def update_role(ctx: Ctx, role_id: uuid.UUID, body: RoleUpdate) -> RoleOut:
    role = await _role(ctx, role_id)
    members = await _members(ctx, role.id)
    if body.permissions is not None:
        if role.key == SUPER_ADMIN:
            raise SYSTEM_ROLE.error(reason="The Super Admin role always holds every permission.")
        if ctx.actor_id in members:
            raise SELF_CHANGE.error()
        keys = _known(body.permissions)
        before = await _permissions_of_roles(ctx, [role.id])
        # Both directions: adding grants access, removing takes it from the members.
        _may_grant(ctx, keys ^ before)
        await _set_permissions(ctx, role, keys)
        ctx.record(
            "role.permissions_changed",
            _ROLE,
            role.id,
            before={"permissions": _keys(before)},
            after={"permissions": _keys(keys)},
        )
    if body.name is not None:
        role.name = body.name
    if body.description is not None:
        role.description = body.description
    if body.name is not None or body.description is not None:
        ctx.record("role.renamed", _ROLE, role.id, after={"name": role.name})
    await ctx.db.commit()
    for user_id in members:
        await invalidate_permissions(ctx.resources.redis, user_id)
    return (await _role_out(ctx, [role]))[0]


async def delete_role(ctx: Ctx, role_id: uuid.UUID) -> None:
    role = await _role(ctx, role_id)
    if role.is_system:
        raise SYSTEM_ROLE.error(reason="Built-in roles cannot be deleted; edit them instead.")
    members = await _members(ctx, role.id)
    if members:
        raise ROLE_IN_USE.error(count=len(members))
    ctx.record("role.deleted", _ROLE, role.id, before={"key": role.key})
    await ctx.db.delete(role)
    await ctx.db.commit()
