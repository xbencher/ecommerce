"""What checkout needs from a payment provider. Razorpay implements it; Stripe can later.

The interface is deliberately small: create a provider order for an amount, read back the
payments made against it, capture an authorised payment, and verify the two signatures the
provider issues (the checkout callback's and the webhook's). Everything that changes an order
is decided by our code from data the provider returns, never from what a browser says.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal, Protocol

from commerce_api.db.enums import PaymentProvider

PaymentState = Literal["created", "authorized", "captured", "refunded", "failed"]


class GatewayError(Exception):
    """The provider could not be reached or answered unexpectedly. Safe to retry."""


@dataclass(frozen=True, slots=True)
class ProviderOrder:
    id: str
    amount_minor: int
    currency: str


@dataclass(frozen=True, slots=True)
class ProviderPayment:
    id: str
    order_id: str
    state: PaymentState
    amount_minor: int
    currency: str
    method: str | None
    error_code: str | None
    error_description: str | None


@dataclass(frozen=True, slots=True)
class GatewayEvent:
    """A verified webhook: its type, and the payment it is about, if any."""

    event_type: str
    payment: ProviderPayment | None


class PaymentGateway(Protocol):
    @property
    def provider(self) -> PaymentProvider: ...

    @property
    def public_key(self) -> str:
        """Identifies the merchant to the browser checkout; not a secret."""
        ...

    async def create_order(
        self, *, amount_minor: int, currency: str, receipt: str, notes: Mapping[str, str]
    ) -> ProviderOrder: ...

    async def payments_of(self, provider_order_id: str) -> list[ProviderPayment]: ...

    async def capture(self, payment: ProviderPayment) -> ProviderPayment: ...

    def checkout_signature_valid(
        self, provider_order_id: str, provider_payment_id: str, signature: str
    ) -> bool: ...

    def webhook_signature_valid(self, body: bytes, signature: str) -> bool: ...

    def parse_webhook(self, body: bytes) -> GatewayEvent: ...
