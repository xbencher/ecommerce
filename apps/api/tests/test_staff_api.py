"""Admin users and roles against a real database and Redis (CP-9, ADR 0017)."""

import secrets
import string
import uuid
from collections.abc import AsyncIterator

import httpx2
import pyotp
import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from commerce_api.db.models import Role, User, UserRole
from commerce_api.settings import Settings
from tests.conftest import make_settings
from tests.shops import Caller, obj, rows
from tests.support import (
    GOOD_PHRASE,
    Running,
    admin_headers,
    admin_session,
    bearer,
    login,
    new_email,
    staff,
    totp_code,
)
from tests.test_orders_api import Inbox, deliver

NEW_PHRASE = "lanterns hum over the copper harbour"


@pytest.fixture
def settings(database_url: str, redis_url: str) -> Settings:
    return make_settings(DATABASE_URL=database_url, REDIS_URL=redis_url)


@pytest.fixture
async def api(settings: Settings) -> AsyncIterator[httpx2.AsyncClient]:
    async with Running(settings) as client:
        yield client


def role_key(prefix: str) -> str:
    """Role keys are lower-case letters and underscores."""
    return f"{prefix}_{''.join(secrets.choice(string.ascii_lowercase) for _ in range(8))}"


async def super_admin(api: httpx2.AsyncClient, engine: AsyncEngine) -> Caller:
    return Caller(api, await admin_headers(api, engine, "super_admin"))


async def role_id(admin: Caller, key: str) -> str:
    for role in await admin.items("/admin/roles"):
        if role["key"] == key:
            return str(role["id"])
    pytest.fail(f"no role {key}")


async def accept(api: httpx2.AsyncClient, token: str) -> str:
    """Opens an invitation and completes it; returns the authenticator secret. Uses the next
    step's code (within the allowed drift): codes are claimed per account and step, and this
    account may already have signed in during the current and previous steps."""
    started = await api.post("/admin/auth/invitation/start", json={"token": token})
    assert started.status_code == 200, started.text
    secret = str(obj(started.json()["totp"])["secret"])
    done = await api.post(
        "/admin/auth/invitation/accept",
        json={"token": token, "password": NEW_PHRASE, "code": totp_code(secret, steps_ago=-1)},
    )
    assert done.status_code == 204, done.text
    return secret


async def test_an_invited_admin_sets_password_and_authenticator_together(
    api: httpx2.AsyncClient, engine: AsyncEngine
) -> None:
    boss = await super_admin(api, engine)
    address = new_email()
    viewer = await role_id(boss, "viewer")
    invited = await boss.json(
        "POST",
        "/admin/staff",
        201,
        json={"email": address, "full_name": "Meera Iyer", "role_ids": [viewer]},
    )
    assert invited["status"] == "invited"
    # No password yet: signing in is impossible until the invitation is used.
    assert (await login(api, "/admin/auth/login", address, NEW_PHRASE)).status_code == 401

    inbox = Inbox()
    await deliver(engine, inbox)
    message = next(m for m in inbox.sent if m["To"] == address)
    assert "/accept-invite#token=" in str(message.get_body(preferencelist=("plain",)))
    token = inbox.token_for(address)

    started = await api.post("/admin/auth/invitation/start", json={"token": token})
    secret = str(obj(started.json()["totp"])["secret"])
    # A wrong code or a weak password leaves the link usable.
    wrong = await api.post(
        "/admin/auth/invitation/accept",
        json={"token": token, "password": NEW_PHRASE, "code": "000000"},
    )
    assert wrong.json()["code"] == "invalid_code"
    weak = await api.post(
        "/admin/auth/invitation/accept",
        json={"token": token, "password": "short", "code": totp_code(secret)},
    )
    assert weak.json()["code"] == "invalid_request"
    assert weak.json()["errors"][0]["loc"] == ["body", "password"]
    done = await api.post(
        "/admin/auth/invitation/accept",
        json={"token": token, "password": NEW_PHRASE, "code": totp_code(secret, steps_ago=1)},
    )
    assert done.status_code == 204, done.text
    again = await api.post("/admin/auth/invitation/start", json={"token": token})
    assert (again.status_code, again.json()["code"]) == (404, "link_invalid")

    first = await login(api, "/admin/auth/login", address, NEW_PHRASE)
    assert first.json()["status"] == "totp_required"
    member = obj(await boss.json("GET", f"/admin/staff/{invited['id']}"))
    assert (member["status"], member["totp_enabled"]) == ("active", True)


async def test_nobody_grants_access_they_do_not_hold(
    api: httpx2.AsyncClient, engine: AsyncEngine
) -> None:
    boss = await super_admin(api, engine)
    hiring = await boss.json(
        "POST",
        "/admin/roles",
        201,
        json={
            "key": role_key("hiring"),
            "name": "Hiring",
            "permissions": ["admin_users:read", "admin_users:manage", "orders:read"],
        },
    )
    secret = pyotp.random_base32()
    email = await staff(engine, str(hiring["key"]), with_totp=secret)
    recruiter = Caller(api, bearer((await admin_session(api, email, secret))["access_token"]))

    everything = await role_id(boss, "super_admin")
    code = await recruiter.error(
        "POST",
        "/admin/staff",
        403,
        json={"email": new_email(), "full_name": "Too Much", "role_ids": [everything]},
    )
    assert code == "cannot_grant"
    # Their own level of access is fine to hand out.
    await recruiter.json(
        "POST",
        "/admin/staff",
        201,
        json={"email": new_email(), "full_name": "Peer", "role_ids": [str(hiring["id"])]},
    )
    # Editing roles needs roles:manage, which they lack entirely.
    await recruiter.call("PATCH", f"/admin/roles/{hiring['id']}", 403, json={"name": "Mine"})


async def test_role_edits_cannot_escalate_and_take_effect_at_once(
    api: httpx2.AsyncClient, engine: AsyncEngine
) -> None:
    boss = await super_admin(api, engine)
    editor_role = await boss.json(
        "POST",
        "/admin/roles",
        201,
        json={
            "key": role_key("role_editor"),
            "name": "Role editor",
            "permissions": ["roles:manage", "admin_users:read", "orders:read"],
        },
    )
    target = await boss.json(
        "POST",
        "/admin/roles",
        201,
        json={"key": role_key("packers"), "name": "Packers", "permissions": []},
    )
    secret = pyotp.random_base32()
    email = await staff(engine, str(editor_role["key"]), with_totp=secret)
    editor = Caller(api, bearer((await admin_session(api, email, secret))["access_token"]))
    path = f"/admin/roles/{target['id']}"
    code = await editor.error("PATCH", path, 403, json={"permissions": ["refunds:approve"]})
    assert code == "cannot_grant"
    granted = await editor.json("PATCH", path, json={"permissions": ["orders:read"]})
    assert granted["permissions"] == ["orders:read"]
    # They cannot widen (or narrow) a role they hold themselves.
    own = f"/admin/roles/{editor_role['id']}"
    assert await editor.error("PATCH", own, 409, json={"permissions": []}) == "self_change"

    # A member of the role sees the change on their next request, not a minute later.
    packer_secret = pyotp.random_base32()
    packer_email = await staff(engine, str(target["key"]), with_totp=packer_secret)
    packer = Caller(
        api, bearer((await admin_session(api, packer_email, packer_secret))["access_token"])
    )
    await packer.call("GET", "/admin/orders")
    await boss.json("PATCH", path, json={"permissions": []})
    await packer.call("GET", "/admin/orders", 403)

    assert await boss.error("DELETE", path, 409) == "role_in_use"
    viewer = await role_id(boss, "viewer")
    assert await boss.error("DELETE", f"/admin/roles/{viewer}", 409) == "system_role"
    everything = await role_id(boss, "super_admin")
    code = await boss.error("PATCH", f"/admin/roles/{everything}", 409, json={"permissions": []})
    assert code == "system_role"


async def test_deactivation_and_reset_end_access_immediately(
    api: httpx2.AsyncClient, engine: AsyncEngine
) -> None:
    boss = await super_admin(api, engine)
    secret = pyotp.random_base32()
    email = await staff(engine, "order_manager", with_totp=secret)
    tokens = await admin_session(api, email, secret)
    member = Caller(api, bearer(tokens["access_token"]))
    me = await member.json("GET", "/admin/auth/me")
    member_id = str(me["id"])

    detail = await boss.json("GET", f"/admin/staff/{member_id}")
    assert len(rows(detail["sessions"])) == 1
    await boss.json("POST", f"/admin/staff/{member_id}/active", json={"active": False})
    await member.call("GET", "/admin/auth/me", 401)
    assert (await login(api, "/admin/auth/login", email, GOOD_PHRASE)).status_code == 401
    refreshed = await api.post(
        "/admin/auth/refresh", json={"refresh_token": tokens["refresh_token"]}
    )
    assert refreshed.status_code == 401

    await boss.json("POST", f"/admin/staff/{member_id}/active", json={"active": True})
    # Signs in again (the code from the previous step: each code works once).
    pending = (await login(api, "/admin/auth/login", email, GOOD_PHRASE)).json()["pending_token"]
    back = await api.post(
        "/admin/auth/totp/verify",
        json={"pending_token": pending, "code": totp_code(secret, steps_ago=1)},
    )
    assert back.status_code == 200, back.text
    reset = await boss.json("POST", f"/admin/staff/{member_id}/reset-access")
    assert (reset["status"], reset["totp_enabled"]) == ("invited", False)
    # The old password and authenticator are gone; a fresh invitation sets both up again.
    assert (await login(api, "/admin/auth/login", email, GOOD_PHRASE)).status_code == 401
    inbox = Inbox()
    await deliver(engine, inbox)
    new_secret = await accept(api, inbox.token_for(email))
    assert new_secret != secret

    me_now = await boss.json("GET", "/admin/auth/me")
    own = str(me_now["id"])
    assert await boss.error("POST", f"/admin/staff/{own}/active", 409, json={"active": False}) == (
        "self_change"
    )
    assert await boss.error("POST", f"/admin/staff/{own}/reset-access", 409) == "self_change"


async def test_the_store_keeps_an_active_super_admin(
    api: httpx2.AsyncClient, engine: AsyncEngine
) -> None:
    boss = await super_admin(api, engine)
    catalog = await boss.json("GET", "/admin/permissions")
    every = [str(p["key"]) for p in rows(catalog["permissions"])]
    # Every permission through a custom role: allowed to act on a Super Admin, not one itself.
    all_role = await boss.json(
        "POST",
        "/admin/roles",
        201,
        json={"key": role_key("deputy"), "name": "Deputy", "permissions": every},
    )
    secret = pyotp.random_base32()
    deputy = Caller(
        api,
        bearer(
            (
                await admin_session(
                    api, await staff(engine, str(all_role["key"]), with_totp=secret), secret
                )
            )["access_token"]
        ),
    )
    boss_id = str((await boss.json("GET", "/admin/auth/me"))["id"])
    async with engine.begin() as conn:
        role = await conn.scalar(select(Role.id).where(Role.key == "super_admin"))
        others = list(
            await conn.scalars(
                select(User.id)
                .join(UserRole, UserRole.user_id == User.id)
                .where(
                    UserRole.role_id == role,
                    User.is_active.is_(True),
                    User.id != uuid.UUID(boss_id),
                )
            )
        )
        # Other tests' Super Admins share this database: set them aside for this test.
        await conn.execute(update(User).where(User.id.in_(others)).values(is_active=False))
    try:
        path = f"/admin/staff/{boss_id}"
        viewer = await role_id(boss, "viewer")
        for method, where, body in (
            ("POST", f"{path}/active", {"active": False}),
            ("POST", f"{path}/reset-access", None),
            ("PATCH", path, {"role_ids": [viewer]}),
        ):
            code = await deputy.error(method, where, 409, json=body)
            assert code == "last_super_admin"
        # A junior admin cannot touch a Super Admin at all.
        junior = Caller(api, await admin_headers(api, engine, "store_manager"))
        await junior.call("POST", f"{path}/active", 403, json={"active": False})
    finally:
        async with engine.begin() as conn:
            await conn.execute(update(User).where(User.id.in_(others)).values(is_active=True))
