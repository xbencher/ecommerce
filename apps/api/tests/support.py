"""Helpers shared by the integration suites: run the app in-process and sign staff in."""

import io
import time
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime

import httpx2
import pyotp
from PIL import Image
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from commerce_api.auth import totp
from commerce_api.auth.passwords import hash_password
from commerce_api.db.enums import UserKind
from commerce_api.db.models import Role, User, UserRole
from commerce_api.main import create_app
from commerce_api.media.storage import ObjectStorage
from commerce_api.settings import Settings

# Fixture credentials: deliberately not named like secrets.
GOOD_PHRASE = "correct horse battery staple"
TOTP_KEY = bytes.fromhex("0" * 64)


def _offline(request: httpx2.Request) -> httpx2.Response:
    """Turnstile passes; every other outbound call finds nothing."""
    if request.url.host == "challenges.cloudflare.com":
        return httpx2.Response(200, json={"success": True})
    return httpx2.Response(404)


class Running:
    """Runs the app's lifespan around an in-process client."""

    def __init__(
        self,
        settings: Settings,
        *,
        outbound: httpx2.MockTransport | None = None,
        storage: ObjectStorage | None = None,
    ) -> None:
        self.app = create_app(
            settings, http_transport=outbound or httpx2.MockTransport(_offline), storage=storage
        )
        self._lifespan = self.app.router.lifespan_context(self.app)
        self._client = httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=self.app), base_url="http://api"
        )

    async def __aenter__(self) -> httpx2.AsyncClient:
        await self._lifespan.__aenter__()
        return self._client

    async def __aexit__(self, *_exc: object) -> None:
        await self._client.aclose()
        await self._lifespan.__aexit__(None, None, None)


def new_email() -> str:
    return f"user-{uuid.uuid4().hex[:12]}@example.com"


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def totp_code(secret: str, steps_ago: int = 0) -> str:
    return pyotp.TOTP(secret).at(time.time() - 30 * steps_ago)


async def login(
    api: httpx2.AsyncClient, path: str, email: str, password: str, turnstile: str = "ok"
) -> httpx2.Response:
    return await api.post(
        path, json={"email": email, "password": password, "turnstile_token": turnstile}
    )


async def staff(engine: AsyncEngine, role: str, *, with_totp: str | None = None) -> str:
    email = new_email()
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


async def admin_session(api: httpx2.AsyncClient, email: str, secret: str) -> dict[str, str]:
    first = await login(api, "/admin/auth/login", email, GOOD_PHRASE)
    assert first.json()["status"] == "totp_required", first.text
    verify = await api.post(
        "/admin/auth/totp/verify",
        json={"pending_token": first.json()["pending_token"], "code": totp_code(secret)},
    )
    assert verify.status_code == 200, verify.text
    tokens: dict[str, str] = verify.json()["tokens"]
    return tokens


async def admin_headers(api: httpx2.AsyncClient, engine: AsyncEngine, role: str) -> dict[str, str]:
    """A signed-in admin with `role`, as request headers."""
    secret = pyotp.random_base32()
    email = await staff(engine, role, with_totp=secret)
    return bearer((await admin_session(api, email, secret))["access_token"])


@dataclass
class MemoryStorage:
    """An ObjectStorage that keeps objects in a dict, and can be told to fail."""

    objects: dict[str, tuple[bytes, str]] = field(default_factory=dict)
    fail_puts: bool = False

    async def put(self, key: str, body: bytes, content_type: str) -> None:
        if self.fail_puts:
            msg = "storage unavailable"
            raise OSError(msg)
        self.objects[key] = (body, content_type)

    async def delete(self, key: str) -> None:
        self.objects.pop(key, None)

    def public_url(self, key: str) -> str:
        return f"https://media.test/{key}"


def image_bytes(width: int = 640, height: int = 480, fmt: str = "PNG") -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), (120, 80, 40)).save(buffer, format=fmt)
    return buffer.getvalue()
