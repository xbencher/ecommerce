"""End-to-end auth flows through the real app against live Postgres and Redis. Outbound calls
(Turnstile, Have I Been Pwned) go to an in-process fake. Each test uses fresh accounts; the
test Redis database is flushed per test (TEST_REDIS_URL must point at a dedicated db)."""

import hashlib
import io
import json
import time
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

import httpx2
import pyotp
import pytest
from alembic import command
from redis.asyncio import Redis
from sqlalchemy import func, make_url, select, update
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from commerce_api.auth import bootstrap, totp
from commerce_api.auth.passwords import hash_password
from commerce_api.auth.sessions import REUSE_GRACE
from commerce_api.authz.permissions import PERMISSION_KEYS
from commerce_api.db.enums import UserKind
from commerce_api.db.migrate import alembic_config
from commerce_api.db.models import AuditLog, Role, Session, User, UserRole
from commerce_api.main import create_app
from commerce_api.settings import Settings, get_settings
from tests.conftest import BASE_ENV, integration_env, make_settings

# Fixture credentials: deliberately not named like secrets.
GOOD_PHRASE = "correct horse battery staple"
BREACH_CHECK_ON = dict.fromkeys(["PASSWORD_BREACH_CHECK"], "true")
BREACHED = "password1234567"
TOTP_KEY = bytes.fromhex("0" * 64)


def _sha1(value: str) -> str:
    return hashlib.sha1(value.encode(), usedforsecurity=False).hexdigest().upper()


def _fake_outbound(request: httpx2.Request) -> httpx2.Response:
    if request.url.host == "challenges.cloudflare.com":
        form = dict(item.split("=", 1) for item in request.content.decode().split("&"))
        return httpx2.Response(200, json={"success": form["response"] != "fail"})
    if request.url.host == "api.pwnedpasswords.com":
        digest = _sha1(BREACHED)
        prefix = request.url.path.rsplit("/", 1)[-1]
        body = (
            f"{digest[5:]}:42\r\n"
            if prefix == digest[:5]
            else "00000000000000000000000000000000000:0"
        )
        return httpx2.Response(200, text=body)
    return httpx2.Response(404)


@pytest.fixture(scope="module")
def database_url() -> str:
    migrator = integration_env("TEST_MIGRATOR_DATABASE_URL")
    app_url = integration_env("TEST_DATABASE_URL")
    if not (make_url(migrator).database or "").endswith("_test"):
        pytest.fail("TEST_MIGRATOR_DATABASE_URL must name a *_test database")
    command.upgrade(alembic_config(migrator), "head")
    return app_url


@pytest.fixture
async def redis_url() -> str:
    url = integration_env("TEST_REDIS_URL")
    redis = Redis.from_url(url)
    await redis.flushdb()
    await redis.aclose()
    return url


@pytest.fixture
async def engine(database_url: str) -> AsyncIterator[AsyncEngine]:
    engine = create_async_engine(database_url, poolclass=NullPool)
    yield engine
    await engine.dispose()


@pytest.fixture
def settings(database_url: str, redis_url: str) -> Settings:
    return make_settings(DATABASE_URL=database_url, REDIS_URL=redis_url, **BREACH_CHECK_ON)


@pytest.fixture
async def api(settings: Settings) -> AsyncIterator[httpx2.AsyncClient]:
    async with _Running(settings) as client:
        yield client


class _Running:
    """Runs the app's lifespan around an in-process client."""

    def __init__(self, settings: Settings) -> None:
        self._app = create_app(settings, http_transport=httpx2.MockTransport(_fake_outbound))
        self._lifespan = self._app.router.lifespan_context(self._app)
        self._client = httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=self._app), base_url="http://api"
        )

    async def __aenter__(self) -> httpx2.AsyncClient:
        await self._lifespan.__aenter__()
        return self._client

    async def __aexit__(self, *_exc: object) -> None:
        await self._client.aclose()
        await self._lifespan.__aexit__(None, None, None)


def _email() -> str:
    return f"user-{uuid.uuid4().hex[:12]}@example.com"


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def _signup_and_login(api: httpx2.AsyncClient, email: str) -> dict[str, str]:
    signup = await api.post(
        "/auth/signup",
        json={
            "email": email,
            "password": GOOD_PHRASE,
            "full_name": "Jane Doe",
            "turnstile_token": "ok",
        },
    )
    assert signup.status_code == 202, signup.text
    login = await _login(api, "/auth/login", email, GOOD_PHRASE)
    assert login.status_code == 200, login.text
    body = login.json()
    assert body["status"] == "authenticated"
    tokens: dict[str, str] = body["tokens"]
    return tokens


async def _login(
    api: httpx2.AsyncClient, path: str, email: str, password: str, turnstile: str = "ok"
) -> httpx2.Response:
    return await api.post(
        path, json={"email": email, "password": password, "turnstile_token": turnstile}
    )


async def _staff(engine: AsyncEngine, role: str, *, with_totp: str | None = None) -> str:
    email = _email()
    async with async_sessionmaker(engine, expire_on_commit=False)() as db:
        user = User(
            email=email,
            full_name="Staff Member",
            password_hash=await hash_password(GOOD_PHRASE),
            kind=UserKind.STAFF,
        )
        db.add(user)
        await db.flush()
        role_id = await db.scalar(select(Role.id).where(Role.key == role))
        assert role_id is not None
        db.add(UserRole(user_id=user.id, role_id=role_id))
        if with_totp is not None:
            user.totp_secret_encrypted = totp.encrypt_secret(TOTP_KEY, user.id, with_totp)
            user.totp_enabled_at = datetime.now(UTC)
        await db.commit()
    return email


def _code(secret: str, steps_ago: int = 0) -> str:
    return pyotp.TOTP(secret).at(time.time() - 30 * steps_ago)


async def _admin_session(api: httpx2.AsyncClient, email: str, secret: str) -> dict[str, str]:
    login = await _login(api, "/admin/auth/login", email, GOOD_PHRASE)
    assert login.json()["status"] == "totp_required", login.text
    verify = await api.post(
        "/admin/auth/totp/verify",
        json={"pending_token": login.json()["pending_token"], "code": _code(secret)},
    )
    assert verify.status_code == 200, verify.text
    tokens: dict[str, str] = verify.json()["tokens"]
    return tokens


async def _audit_actions(engine: AsyncEngine, email: str) -> list[str]:
    async with engine.connect() as conn:
        user_id = await conn.scalar(select(User.id).where(User.email == email))
        rows = await conn.scalars(
            select(AuditLog.action).where(AuditLog.actor_user_id == user_id).order_by(AuditLog.id)
        )
        return list(rows.all())


# ================================================================ customer


async def test_signup_login_me_and_audit(api: httpx2.AsyncClient, engine: AsyncEngine) -> None:
    email = _email()
    tokens = await _signup_and_login(api, email.upper())
    assert tokens["access_token"].startswith("cat_")
    assert tokens["refresh_token"].startswith("crt_")
    me = await api.get("/auth/me", headers=_bearer(tokens["access_token"]))
    assert me.status_code == 200
    assert me.json()["email"] == email
    assert me.json()["totp_enabled"] is False
    assert await _audit_actions(engine, email) == ["auth.signup", "auth.login.succeeded"]
    async with engine.connect() as conn:
        row = (
            await conn.execute(
                select(Session).where(
                    Session.user_id == select(User.id).where(User.email == email).scalar_subquery()
                )
            )
        ).one()
    assert row.realm == "customer"
    assert row.ip_address == "127.0.0.1"  # INET surfaces as str


async def test_signup_does_not_reveal_or_touch_existing_accounts(api: httpx2.AsyncClient) -> None:
    email = _email()
    await _signup_and_login(api, email)
    again = await api.post(
        "/auth/signup",
        json={
            "email": email,
            "password": "another long passphrase",
            "full_name": "Mallory",
            "turnstile_token": "ok",
        },
    )
    assert again.status_code == 202
    assert again.json() == {"status": "accepted"}
    assert (await _login(api, "/auth/login", email, GOOD_PHRASE)).status_code == 200
    assert (await _login(api, "/auth/login", email, "another long passphrase")).status_code == 401


@pytest.mark.parametrize(
    ("password", "code"), [("short", "weak_password"), (BREACHED, "breached_password")]
)
async def test_signup_password_rules(api: httpx2.AsyncClient, password: str, code: str) -> None:
    response = await api.post(
        "/auth/signup",
        json={"email": _email(), "password": password, "full_name": "J", "turnstile_token": "ok"},
    )
    assert response.status_code == 422
    assert response.json()["code"] == code


async def test_turnstile_failure_blocks_login(api: httpx2.AsyncClient) -> None:
    email = _email()
    await _signup_and_login(api, email)
    response = await _login(api, "/auth/login", email, GOOD_PHRASE, turnstile="fail")
    assert response.status_code == 400
    assert response.json()["code"] == "challenge_failed"


async def test_unknown_email_and_wrong_password_look_identical(api: httpx2.AsyncClient) -> None:
    email = _email()
    await _signup_and_login(api, email)
    unknown = await _login(api, "/auth/login", _email(), GOOD_PHRASE)
    wrong = await _login(api, "/auth/login", email, "not the right password")
    assert unknown.status_code == wrong.status_code == 401
    assert (
        unknown.json()
        == wrong.json()
        == {
            "code": "invalid_credentials",
            "detail": "Email or password is incorrect.",
        }
    )


async def test_lockout_after_repeated_failures(
    api: httpx2.AsyncClient, engine: AsyncEngine
) -> None:
    email = _email()
    await _signup_and_login(api, email)
    for _ in range(5):
        assert (await _login(api, "/auth/login", email, "wrong password!!")).status_code == 401
    # Locked: even the right password is refused, with the same answer.
    locked = await _login(api, "/auth/login", email, GOOD_PHRASE)
    assert locked.status_code == 401
    assert locked.json()["code"] == "invalid_credentials"
    async with engine.connect() as conn:
        user = (await conn.execute(select(User).where(User.email == email))).one()
    assert user.failed_login_count == 5
    assert user.locked_until is not None
    actions = await _audit_actions(engine, email)
    assert actions.count("auth.login.failed") == 5
    assert actions[-1] == "auth.login.locked"
    # Once the lock lapses, a correct password works and resets the counter.
    async with engine.begin() as conn:
        await conn.execute(
            update(User).where(User.email == email).values(locked_until=datetime.now(UTC))
        )
    assert (await _login(api, "/auth/login", email, GOOD_PHRASE)).status_code == 200
    async with engine.connect() as conn:
        assert await conn.scalar(select(User.failed_login_count).where(User.email == email)) == 0


async def test_rate_limit_returns_429_with_retry_after(api: httpx2.AsyncClient) -> None:
    email = _email()
    statuses = [
        (await _login(api, "/auth/login", email, GOOD_PHRASE)).status_code for _ in range(11)
    ]
    assert statuses[:10] == [401] * 10
    assert statuses[10] == 429
    limited = await _login(api, "/auth/login", email, GOOD_PHRASE)
    assert limited.json()["code"] == "rate_limited"
    assert 1 <= int(limited.headers["Retry-After"]) <= 900


async def test_refresh_rotates_and_reuse_revokes_the_family(
    api: httpx2.AsyncClient, engine: AsyncEngine
) -> None:
    email = _email()
    first = await _signup_and_login(api, email)
    rotated = await api.post("/auth/refresh", json={"refresh_token": first["refresh_token"]})
    assert rotated.status_code == 200
    second = rotated.json()
    assert second["refresh_token"] != first["refresh_token"]

    # A concurrent duplicate inside the grace window gets the same successor, not a revocation.
    duplicate = await api.post("/auth/refresh", json={"refresh_token": first["refresh_token"]})
    assert duplicate.status_code == 200
    assert duplicate.json() == second

    # Outside the grace window the old token is a stolen token: the family dies.
    async with engine.begin() as conn:
        await conn.execute(
            update(Session)
            .where(Session.revoke_reason == "rotated")
            .values(revoked_at=func.now() - REUSE_GRACE - timedelta(seconds=1))
        )
    reuse = await api.post("/auth/refresh", json={"refresh_token": first["refresh_token"]})
    assert reuse.status_code == 401
    assert reuse.json()["code"] == "session_invalid"
    assert (
        await api.post("/auth/refresh", json={"refresh_token": second["refresh_token"]})
    ).status_code == 401
    assert (await api.get("/auth/me", headers=_bearer(second["access_token"]))).status_code == 401
    assert "auth.session.reuse_detected" in await _audit_actions(engine, email)


async def test_logout_ends_the_session(api: httpx2.AsyncClient) -> None:
    tokens = await _signup_and_login(api, _email())
    logout = await api.post("/auth/logout", json={"refresh_token": tokens["refresh_token"]})
    assert logout.status_code == 204
    assert (
        await api.post("/auth/logout", json={"refresh_token": tokens["refresh_token"]})
    ).status_code == 204
    assert (await api.get("/auth/me", headers=_bearer(tokens["access_token"]))).status_code == 401
    refresh = await api.post("/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert refresh.status_code == 401


async def test_password_change_ends_every_session(api: httpx2.AsyncClient) -> None:
    email = _email()
    phone = await _signup_and_login(api, email)
    laptop = (await _login(api, "/auth/login", email, GOOD_PHRASE)).json()["tokens"]
    replacement = "an entirely new passphrase"
    wrong = await api.post(
        "/auth/password",
        headers=_bearer(laptop["access_token"]),
        json={"current_password": "not my password", "new_password": replacement},
    )
    assert wrong.status_code == 401
    changed = await api.post(
        "/auth/password",
        headers=_bearer(laptop["access_token"]),
        json={"current_password": GOOD_PHRASE, "new_password": replacement},
    )
    assert changed.status_code == 200, changed.text
    fresh = changed.json()
    for old in (phone, laptop):
        assert (await api.get("/auth/me", headers=_bearer(old["access_token"]))).status_code == 401
        assert (
            await api.post("/auth/refresh", json={"refresh_token": old["refresh_token"]})
        ).status_code == 401
    assert (await api.get("/auth/me", headers=_bearer(fresh["access_token"]))).status_code == 200
    assert (await _login(api, "/auth/login", email, replacement)).status_code == 200


async def test_customer_totp_lifecycle(api: httpx2.AsyncClient, engine: AsyncEngine) -> None:
    email = _email()
    tokens = await _signup_and_login(api, email)
    auth = _bearer(tokens["access_token"])
    setup = await api.post("/auth/totp/setup", headers=auth, json={"password": GOOD_PHRASE})
    assert setup.status_code == 200
    secret = setup.json()["secret"]
    assert setup.json()["otpauth_uri"].startswith("otpauth://totp/Maison%20Test:")
    assert (
        await api.post("/auth/totp/enable", headers=auth, json={"code": "000000"})
    ).status_code == 401
    assert (
        await api.post("/auth/totp/enable", headers=auth, json={"code": _code(secret)})
    ).status_code == 204
    assert (
        await api.post("/auth/totp/enable", headers=auth, json={"code": _code(secret, 1)})
    ).status_code == 409

    login = await _login(api, "/auth/login", email, GOOD_PHRASE)
    assert login.json()["status"] == "totp_required"
    pending = login.json()["pending_token"]
    # The code used to enable cannot be replayed.
    replay = await api.post(
        "/auth/login/totp", json={"pending_token": pending, "code": _code(secret)}
    )
    assert replay.status_code == 401
    done = await api.post(
        "/auth/login/totp", json={"pending_token": pending, "code": _code(secret, 1)}
    )
    assert done.status_code == 200
    again = await api.post(
        "/auth/login/totp", json={"pending_token": pending, "code": _code(secret, -1)}
    )
    assert again.status_code == 401  # pending login consumed

    disable = await api.post(
        "/auth/totp/disable",
        headers=auth,
        json={"password": GOOD_PHRASE, "code": _code(secret, -1)},
    )
    assert disable.status_code == 204
    assert (await _login(api, "/auth/login", email, GOOD_PHRASE)).json()[
        "status"
    ] == "authenticated"
    actions = await _audit_actions(engine, email)
    assert {"auth.totp.enabled", "auth.totp.disabled", "auth.totp.failed"} <= set(actions)


async def test_pending_login_dies_after_five_bad_codes(
    api: httpx2.AsyncClient, engine: AsyncEngine
) -> None:
    secret = totp.new_secret()
    email = await _staff(engine, "viewer", with_totp=secret)
    pending = (await _login(api, "/admin/auth/login", email, GOOD_PHRASE)).json()["pending_token"]
    for _ in range(5):
        bad = await api.post(
            "/admin/auth/totp/verify", json={"pending_token": pending, "code": "000000"}
        )
        assert bad.json()["code"] == "invalid_code"
    final = await api.post(
        "/admin/auth/totp/verify", json={"pending_token": pending, "code": _code(secret)}
    )
    assert final.json()["code"] == "pending_login_invalid"


# ================================================================ admin


async def test_admin_first_login_enrols_totp(api: httpx2.AsyncClient, engine: AsyncEngine) -> None:
    settings = make_settings(**BREACH_CHECK_ON)
    email = _email()
    async with (
        async_sessionmaker(engine, expire_on_commit=False)() as db,
        httpx2.AsyncClient(transport=httpx2.MockTransport(_fake_outbound)) as http,
    ):
        owner = bootstrap.NewAdmin(email, "Owner", GOOD_PHRASE)
        await bootstrap.create_super_admin(db, http, settings, owner)
        with pytest.raises(bootstrap.BootstrapError, match="already exists"):
            await bootstrap.create_super_admin(db, http, settings, owner)
        with pytest.raises(bootstrap.BootstrapError, match="breach"):
            await bootstrap.create_super_admin(
                db, http, settings, bootstrap.NewAdmin(_email(), "X", BREACHED)
            )
        with pytest.raises(bootstrap.BootstrapError, match="at least 12"):
            await bootstrap.create_super_admin(
                db, http, settings, bootstrap.NewAdmin(_email(), "X", "short")
            )

    login = await _login(api, "/admin/auth/login", email, GOOD_PHRASE)
    assert login.json()["status"] == "totp_setup_required"
    pending = login.json()["pending_token"]
    # The pending token is not a session.
    assert (await api.get("/admin/auth/me", headers=_bearer(pending))).status_code == 401
    setup = await api.post("/admin/auth/totp/setup", json={"pending_token": pending})
    secret = setup.json()["secret"]
    assert "Maison%20Test%20Admin" in setup.json()["otpauth_uri"]
    enrol = await api.post(
        "/admin/auth/totp/enroll", json={"pending_token": pending, "code": _code(secret)}
    )
    assert enrol.status_code == 200, enrol.text
    tokens = enrol.json()["tokens"]

    me = await api.get("/admin/auth/me", headers=_bearer(tokens["access_token"]))
    assert me.status_code == 200
    assert set(me.json()["permissions"]) == PERMISSION_KEYS
    assert me.json()["totp_enabled"] is True
    catalog = await api.get("/admin/permissions", headers=_bearer(tokens["access_token"]))
    assert catalog.status_code == 200
    assert len(catalog.json()["permissions"]) == len(PERMISSION_KEYS)

    # Second sign-in takes the code path, not enrolment.
    login2 = await _login(api, "/admin/auth/login", email, GOOD_PHRASE)
    assert login2.json()["status"] == "totp_required"
    assert "auth.totp.enabled" in await _audit_actions(engine, email)


async def test_admin_sessions_list_and_revoke(api: httpx2.AsyncClient, engine: AsyncEngine) -> None:
    secret = totp.new_secret()
    email = await _staff(engine, "store_manager", with_totp=secret)
    first = await _admin_session(api, email, secret)
    login = await _login(api, "/admin/auth/login", email, GOOD_PHRASE)
    second = (
        await api.post(
            "/admin/auth/totp/verify",
            json={"pending_token": login.json()["pending_token"], "code": _code(secret, 1)},
        )
    ).json()["tokens"]
    listing = await api.get("/admin/auth/sessions", headers=_bearer(second["access_token"]))
    assert listing.status_code == 200
    sessions = listing.json()
    assert len(sessions) == 2
    assert [s["current"] for s in sessions].count(True) == 1
    other = next(s for s in sessions if not s["current"])
    missing = await api.delete(
        f"/admin/auth/sessions/{uuid.uuid4()}", headers=_bearer(second["access_token"])
    )
    assert missing.status_code == 404
    revoke = await api.delete(
        f"/admin/auth/sessions/{other['id']}", headers=_bearer(second["access_token"])
    )
    assert revoke.status_code == 204
    assert (
        await api.get("/admin/auth/me", headers=_bearer(first["access_token"]))
    ).status_code == 401
    assert (
        await api.get("/admin/auth/me", headers=_bearer(second["access_token"]))
    ).status_code == 200
    # Store managers hold admin_users:read, so the catalogue is visible to them.
    assert (
        await api.get("/admin/permissions", headers=_bearer(second["access_token"]))
    ).status_code == 200


async def test_permission_denied_for_viewer(api: httpx2.AsyncClient, engine: AsyncEngine) -> None:
    secret = totp.new_secret()
    email = await _staff(engine, "viewer", with_totp=secret)
    tokens = await _admin_session(api, email, secret)
    denied = await api.get("/admin/permissions", headers=_bearer(tokens["access_token"]))
    assert denied.status_code == 403
    assert denied.json()["code"] == "forbidden"


async def test_realms_do_not_mix(api: httpx2.AsyncClient, engine: AsyncEngine) -> None:
    customer_email = _email()
    customer = await _signup_and_login(api, customer_email)
    # A customer account cannot use the admin sign-in, and vice versa.
    assert (await _login(api, "/admin/auth/login", customer_email, GOOD_PHRASE)).status_code == 401
    secret = totp.new_secret()
    staff_email = await _staff(engine, "super_admin", with_totp=secret)
    assert (await _login(api, "/auth/login", staff_email, GOOD_PHRASE)).status_code == 401
    admin = await _admin_session(api, staff_email, secret)
    # Tokens are bound to their realm.
    assert (
        await api.get("/admin/auth/me", headers=_bearer(customer["access_token"]))
    ).status_code == 401
    assert (await api.get("/auth/me", headers=_bearer(admin["access_token"]))).status_code == 401
    cross = await api.post("/admin/auth/refresh", json={"refresh_token": customer["refresh_token"]})
    assert cross.status_code == 401
    assert (await api.get("/auth/me")).headers["WWW-Authenticate"] == "Bearer"


async def test_disabled_staff_cannot_refresh(api: httpx2.AsyncClient, engine: AsyncEngine) -> None:
    secret = totp.new_secret()
    email = await _staff(engine, "viewer", with_totp=secret)
    tokens = await _admin_session(api, email, secret)
    async with engine.begin() as conn:
        await conn.execute(update(User).where(User.email == email).values(is_active=False))
    refresh = await api.post("/admin/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert refresh.status_code == 401
    assert (await _login(api, "/admin/auth/login", email, GOOD_PHRASE)).status_code == 401


async def test_admin_ip_allowlist(settings: Settings, engine: AsyncEngine) -> None:
    blocked_settings = make_settings(
        DATABASE_URL=settings.DATABASE_URL.get_secret_value(),
        REDIS_URL=settings.REDIS_URL.get_secret_value(),
        ADMIN_IP_ALLOWLIST="10.0.0.0/8",
    )
    secret = totp.new_secret()
    email = await _staff(engine, "viewer", with_totp=secret)
    async with _Running(blocked_settings) as api:
        blocked = await _login(api, "/admin/auth/login", email, GOOD_PHRASE)
        assert blocked.status_code == 403
        # The storefront is unaffected.
        assert (await _login(api, "/auth/login", _email(), GOOD_PHRASE)).status_code == 401
    allowed_settings = make_settings(
        DATABASE_URL=settings.DATABASE_URL.get_secret_value(),
        REDIS_URL=settings.REDIS_URL.get_secret_value(),
        ADMIN_IP_ALLOWLIST="127.0.0.0/8",
    )
    async with _Running(allowed_settings) as api:
        assert (await _login(api, "/admin/auth/login", email, GOOD_PHRASE)).status_code == 200


async def test_permission_cache_is_used(
    api: httpx2.AsyncClient, engine: AsyncEngine, redis_url: str
) -> None:
    secret = totp.new_secret()
    email = await _staff(engine, "super_admin", with_totp=secret)
    tokens = await _admin_session(api, email, secret)
    assert (
        await api.get("/admin/permissions", headers=_bearer(tokens["access_token"]))
    ).status_code == 200
    redis = Redis.from_url(redis_url)
    try:
        keys = [key async for key in redis.scan_iter("authz:perms:*")]
        assert len(keys) == 1
        cached = await redis.get(keys[0])
        assert isinstance(cached, bytes)
        assert set(json.loads(cached)) == PERMISSION_KEYS
        # Raw tokens never appear in Redis keys or values.
        for key in [k async for k in redis.scan_iter("*")]:
            assert tokens["access_token"].encode() not in key
            value = await redis.get(key) if await redis.type(key) == b"string" else b""
            assert isinstance(value, bytes)
            assert tokens["access_token"].encode() not in value
            assert tokens["refresh_token"].encode() not in value
    finally:
        await redis.aclose()


async def test_totp_replay_protection_uses_redis(redis_url: str) -> None:
    redis = Redis.from_url(redis_url)
    try:
        user, secret = uuid.uuid4(), totp.new_secret()
        code = _code(secret)
        assert await totp.verify_code(redis, user, secret, code)
        assert not await totp.verify_code(redis, user, secret, code)
        assert await totp.verify_code(redis, user, secret, _code(secret, 1))
        assert await totp.verify_code(redis, uuid.uuid4(), secret, code)  # per-user
        assert not await totp.verify_code(redis, user, secret, "12345")
    finally:
        await redis.aclose()


def test_bootstrap_cli_reads_the_password_from_stdin(
    database_url: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    for key, value in BASE_ENV.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("REDIS_URL", integration_env("TEST_REDIS_URL"))
    get_settings.cache_clear()
    email = _email()
    try:
        monkeypatch.setattr("sys.stdin", io.StringIO(GOOD_PHRASE + "\n"))
        assert bootstrap.main(["--email", email, "--name", "Owner"]) == 0
        assert "created super admin" in capsys.readouterr().out
        monkeypatch.setattr("sys.stdin", io.StringIO(GOOD_PHRASE + "\n"))
        assert bootstrap.main(["--email", email, "--name", "Owner"]) == 1
        assert "already exists" in capsys.readouterr().err
    finally:
        get_settings.cache_clear()
