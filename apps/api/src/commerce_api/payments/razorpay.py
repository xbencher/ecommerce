"""Razorpay (Orders API + Checkout), over plain HTTPS with the shared HTTP client.

No SDK: the six calls used are small, and a hand-written client keeps timeouts, redirects and
logging under our control. Signatures are HMAC-SHA256 and compared in constant time:
- checkout callback: `hex(hmac(key_secret, order_id + "|" + payment_id))`;
- webhook: `hex(hmac(webhook_secret, raw_body))` in `X-Razorpay-Signature`.
"""

import hashlib
import hmac
from collections.abc import Mapping
from typing import Final

import httpx2
import structlog
from pydantic import BaseModel, ConfigDict, ValidationError

from commerce_api.db.enums import PaymentProvider
from commerce_api.payments.gateway import (
    GatewayError,
    GatewayEvent,
    PaymentState,
    ProviderOrder,
    ProviderPayment,
    ProviderRefund,
    RefundState,
)

log = structlog.get_logger(__name__)

API: Final = "https://api.razorpay.com/v1"
_TIMEOUT: Final = httpx2.Timeout(10.0, connect=3.0)


class _Model(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)


class _Order(_Model):
    id: str
    amount: int
    currency: str


class _Payment(_Model):
    id: str
    order_id: str | None = None
    status: PaymentState
    amount: int
    currency: str
    method: str | None = None
    error_code: str | None = None
    error_description: str | None = None


class _Payments(_Model):
    items: list[_Payment]


class _PaymentEntity(_Model):
    entity: _Payment


class _Refund(_Model):
    id: str
    payment_id: str
    status: RefundState
    amount: int
    # Razorpay returns `[]` for empty notes and an object otherwise.
    notes: dict[str, str] | list[str] = {}


class _Refunds(_Model):
    items: list[_Refund]


class _RefundEntity(_Model):
    entity: _Refund


class _EventPayload(_Model):
    payment: _PaymentEntity | None = None
    refund: _RefundEntity | None = None


class _Event(_Model):
    event: str
    payload: _EventPayload


def _payment(raw: _Payment) -> ProviderPayment:
    return ProviderPayment(
        id=raw.id,
        order_id=raw.order_id or "",
        state=raw.status,
        amount_minor=raw.amount,
        currency=raw.currency,
        method=raw.method,
        error_code=raw.error_code,
        error_description=raw.error_description,
    )


_REFERENCE: Final = "refund_id"


def _refund(raw: _Refund) -> ProviderRefund:
    reference = raw.notes.get(_REFERENCE) if isinstance(raw.notes, dict) else None
    return ProviderRefund(
        id=raw.id,
        payment_id=raw.payment_id,
        state=raw.status,
        amount_minor=raw.amount,
        reference=reference,
    )


def _sign(secret: str, message: bytes) -> str:
    return hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()


class RazorpayGateway:
    def __init__(
        self, http: httpx2.AsyncClient, *, key_id: str, key_secret: str, webhook_secret: str
    ) -> None:
        self._http = http
        self._auth = httpx2.BasicAuth(key_id, key_secret)
        self._key_id = key_id
        self._key_secret = key_secret
        self._webhook_secret = webhook_secret

    @property
    def provider(self) -> PaymentProvider:
        return PaymentProvider.RAZORPAY

    @property
    def public_key(self) -> str:
        return self._key_id

    async def _call(self, method: str, path: str, body: Mapping[str, object] | None) -> bytes:
        try:
            response = await self._http.request(
                method, f"{API}{path}", json=body, auth=self._auth, timeout=_TIMEOUT
            )
        except httpx2.HTTPError as exc:
            log.warning("razorpay.unreachable", path=path, error=type(exc).__name__)
            raise GatewayError from exc
        if not response.is_success:
            log.warning("razorpay.error", path=path, status=response.status_code)
            raise GatewayError
        return response.content

    async def create_order(
        self, *, amount_minor: int, currency: str, receipt: str, notes: Mapping[str, str]
    ) -> ProviderOrder:
        body = {"amount": amount_minor, "currency": currency, "receipt": receipt, "notes": notes}
        content = await self._call("POST", "/orders", body)
        try:
            order = _Order.model_validate_json(content)
        except ValidationError as exc:
            raise GatewayError from exc
        if order.amount != amount_minor or order.currency != currency:
            log.error("razorpay.order_mismatch", order=order.id)
            raise GatewayError
        return ProviderOrder(id=order.id, amount_minor=order.amount, currency=order.currency)

    async def payments_of(self, provider_order_id: str) -> list[ProviderPayment]:
        content = await self._call("GET", f"/orders/{provider_order_id}/payments", None)
        try:
            payments = _Payments.model_validate_json(content)
        except ValidationError as exc:
            raise GatewayError from exc
        return [_payment(item) for item in payments.items]

    async def capture(self, payment: ProviderPayment) -> ProviderPayment:
        body = {"amount": payment.amount_minor, "currency": payment.currency}
        content = await self._call("POST", f"/payments/{payment.id}/capture", body)
        try:
            return _payment(_Payment.model_validate_json(content))
        except ValidationError as exc:
            raise GatewayError from exc

    async def refund(
        self, *, provider_payment_id: str, amount_minor: int, reference: str
    ) -> ProviderRefund:
        body = {
            "amount": amount_minor,
            "speed": "normal",
            "receipt": reference[:40],
            "notes": {_REFERENCE: reference},
        }
        content = await self._call("POST", f"/payments/{provider_payment_id}/refund", body)
        try:
            refund = _refund(_Refund.model_validate_json(content))
        except ValidationError as exc:
            raise GatewayError from exc
        if refund.amount_minor != amount_minor or refund.payment_id != provider_payment_id:
            log.error("razorpay.refund_mismatch", refund=refund.id)
            raise GatewayError
        return refund

    async def refunds_of(self, provider_payment_id: str) -> list[ProviderRefund]:
        content = await self._call("GET", f"/payments/{provider_payment_id}/refunds", None)
        try:
            refunds = _Refunds.model_validate_json(content)
        except ValidationError as exc:
            raise GatewayError from exc
        return [_refund(item) for item in refunds.items]

    def checkout_signature_valid(
        self, provider_order_id: str, provider_payment_id: str, signature: str
    ) -> bool:
        expected = _sign(self._key_secret, f"{provider_order_id}|{provider_payment_id}".encode())
        return hmac.compare_digest(expected, signature)

    def webhook_signature_valid(self, body: bytes, signature: str) -> bool:
        return hmac.compare_digest(_sign(self._webhook_secret, body), signature)

    def parse_webhook(self, body: bytes) -> GatewayEvent:
        """Only for a body whose signature has been verified."""
        try:
            event = _Event.model_validate_json(body)
        except ValidationError as exc:
            raise GatewayError from exc
        payment = event.payload.payment
        refund = event.payload.refund
        return GatewayEvent(
            event_type=event.event,
            payment=None if payment is None else _payment(payment.entity),
            refund=None if refund is None else _refund(refund.entity),
        )
