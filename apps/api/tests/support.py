"""Helpers shared by the integration suites: run the app in-process and sign staff in."""

import asyncio
import hashlib
import hmac
import io
import json
import secrets
import time
import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import override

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
from commerce_api.media.scanner import ScannerUnavailableError, Verdict
from commerce_api.payments.gateway import (
    GatewayError,
    PaymentState,
    ProviderOrder,
    ProviderPayment,
    ProviderRefund,
    RefundState,
)
from commerce_api.payments.razorpay import RazorpayGateway
from commerce_api.resources import Overrides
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
        overrides: Overrides | None = None,
    ) -> None:
        given = overrides or Overrides()
        self.app = create_app(
            settings,
            replace(
                given,
                http_transport=given.http_transport or httpx2.MockTransport(_offline),
                uploads=given.uploads or MemoryPrivateStorage(),
                scanner=given.scanner or FakeScanner(),
            ),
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


# Long enough for any test that uses several codes; short enough to wait out cheaply.
_TOTP_HEADROOM_SECONDS = 10


async def fresh_totp_step() -> None:
    """Wait for the next 30-second step if this one is nearly over. A test that uses several
    codes (each works once) then runs inside one step: "this step", "the one before" and "the
    one after" stay three distinct codes, all within the accepted drift."""
    remaining = 30 - time.time() % 30
    if remaining < _TOTP_HEADROOM_SECONDS:
        await asyncio.sleep(remaining + 0.1)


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


@dataclass
class MemoryPrivateStorage:
    """A PrivateStorage in a dict; signed URLs are recognisable fakes."""

    objects: dict[str, tuple[bytes, str]] = field(default_factory=dict)

    async def put(self, key: str, body: bytes, content_type: str) -> None:
        self.objects[key] = (body, content_type)

    async def delete(self, key: str) -> None:
        self.objects.pop(key, None)

    def signed_url(self, key: str) -> str:
        return f"https://uploads.test/{key}?X-Amz-Signature=test"

    def signed_download_url(self, key: str, filename: str) -> str:
        return f"https://uploads.test/{key}?download={filename}&X-Amz-Signature=test"


# The standard antivirus test string, assembled at runtime so this file itself is never
# flagged by a scanner on a developer machine or in CI.
EICAR = b"".join(
    (b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$", b"EICAR-STANDARD-ANTIVIRUS", b"-TEST-FILE!$H+H*")
)


@dataclass
class FakeScanner:
    """Flags the EICAR test file as clamd does (the test signature matches only at the start of
    a file); can be told to be unreachable."""

    unavailable: bool = False
    scanned: int = 0

    async def scan(self, data: bytes) -> Verdict:
        if self.unavailable:
            msg = "clamd unreachable"
            raise ScannerUnavailableError(msg)
        self.scanned += 1
        return Verdict.INFECTED if data.startswith(EICAR) else Verdict.CLEAN


async def customer_headers(api: httpx2.AsyncClient) -> dict[str, str]:
    """A new, signed-in customer, as request headers."""
    email = new_email()
    signup = await api.post(
        "/auth/signup",
        json={
            "email": email,
            "password": GOOD_PHRASE,
            "full_name": "Customer",
            "turnstile_token": "ok",
        },
    )
    assert signup.status_code == 202, signup.text
    response = await login(api, "/auth/login", email, GOOD_PHRASE)
    assert response.status_code == 200, response.text
    return bearer(response.json()["tokens"]["access_token"])


class FakeRazorpay(RazorpayGateway):
    """Razorpay without the network: orders and payments live in memory, while signatures
    are made and checked by the real gateway code (with test-only secrets)."""

    SIGNING_PHRASE = "test-only-key-secret-0001"
    HOOK_PHRASE = "test-only-webhook-secret-0001"

    def __init__(self) -> None:
        super().__init__(
            httpx2.AsyncClient(transport=httpx2.MockTransport(_offline)),
            key_id="rzp_test_FAKEKEY000001",
            key_secret=self.SIGNING_PHRASE,
            webhook_secret=self.HOOK_PHRASE,
        )
        self.orders: dict[str, ProviderOrder] = {}
        self.attempts: dict[str, list[ProviderPayment]] = {}
        self.refunds: dict[str, list[ProviderRefund]] = {}
        self.down = False
        # How refunds come back from the provider: "pending" until settled, as Razorpay does.
        self.refund_state: RefundState = "pending"

    @override
    async def create_order(
        self, *, amount_minor: int, currency: str, receipt: str, notes: Mapping[str, str]
    ) -> ProviderOrder:
        if self.down:
            raise GatewayError
        assert receipt
        assert "order_id" in notes
        order = ProviderOrder(
            id=f"order_{secrets.token_hex(7)}", amount_minor=amount_minor, currency=currency
        )
        self.orders[order.id] = order
        return order

    @override
    async def payments_of(self, provider_order_id: str) -> list[ProviderPayment]:
        if self.down:
            raise GatewayError
        return list(self.attempts.get(provider_order_id, []))

    @override
    async def capture(self, payment: ProviderPayment) -> ProviderPayment:
        if self.down:
            raise GatewayError
        captured = replace(payment, state="captured")
        self.attempts[payment.order_id] = [
            captured if p.id == payment.id else p for p in self.attempts[payment.order_id]
        ]
        return captured

    @override
    async def refund(
        self, *, provider_payment_id: str, amount_minor: int, reference: str
    ) -> ProviderRefund:
        if self.down:
            raise GatewayError
        made = ProviderRefund(
            id=f"rfnd_{secrets.token_hex(7)}",
            payment_id=provider_payment_id,
            state=self.refund_state,
            amount_minor=amount_minor,
            reference=reference,
        )
        self.refunds.setdefault(provider_payment_id, []).append(made)
        return made

    @override
    async def refunds_of(self, provider_payment_id: str) -> list[ProviderRefund]:
        if self.down:
            raise GatewayError
        return list(self.refunds.get(provider_payment_id, []))

    def settle_refunds(self, state: RefundState = "processed") -> None:
        """The provider finishes every refund it holds (as its later webhook would report)."""
        self.refunds = {
            payment: [replace(r, state=state) for r in made]
            for payment, made in self.refunds.items()
        }

    def pay(
        self, provider_order_id: str, *, state: PaymentState = "captured", amount: int | None = None
    ) -> ProviderPayment:
        """A payment attempt, as the shopper's checkout would make it."""
        order = self.orders[provider_order_id]
        attempt = ProviderPayment(
            id=f"pay_{secrets.token_hex(7)}",
            order_id=provider_order_id,
            state=state,
            amount_minor=order.amount_minor if amount is None else amount,
            currency=order.currency,
            method="upi",
            error_code="BAD_REQUEST_ERROR" if state == "failed" else None,
            error_description="Payment declined" if state == "failed" else None,
        )
        self.attempts.setdefault(provider_order_id, []).append(attempt)
        return attempt

    def checkout_signature(self, provider_order_id: str, provider_payment_id: str) -> str:
        message = f"{provider_order_id}|{provider_payment_id}".encode()
        return hmac.new(self.SIGNING_PHRASE.encode(), message, hashlib.sha256).hexdigest()

    def webhook(self, event: str, payment: ProviderPayment) -> tuple[bytes, str]:
        """A signed webhook body for `payment`, in Razorpay's shape."""
        body = json.dumps(
            {
                "entity": "event",
                "event": event,
                "contains": ["payment"],
                "payload": {
                    "payment": {
                        "entity": {
                            "id": payment.id,
                            "order_id": payment.order_id,
                            "status": payment.state,
                            "amount": payment.amount_minor,
                            "currency": payment.currency,
                            "method": payment.method,
                            "error_code": payment.error_code,
                            "error_description": payment.error_description,
                        }
                    }
                },
            }
        ).encode()
        signature = hmac.new(self.HOOK_PHRASE.encode(), body, hashlib.sha256).hexdigest()
        return body, signature
