"""Cart, checkout and order models. Money is integer paise; every input is bounded and rejects
unknown fields. No input carries a price: totals are always computed by the server."""

import uuid
from datetime import date, datetime
from typing import Annotated, Literal, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

from commerce_api.auth.schemas import Email, FullName, TurnstileToken
from commerce_api.catalog.public_schemas import PublicImage
from commerce_api.checkout.gst import STATES
from commerce_api.db.enums import OrderStatus, PaymentStatus
from commerce_api.domain.text import Trimmed

Quantity = Annotated[int, Field(ge=1, le=20)]
GiftMessage = Annotated[str, Trimmed(min_length=1, max_length=300)]
CouponCode = Annotated[
    str,
    # The pattern is checked before upper-casing, so it accepts either case.
    Trimmed(to_upper=True, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{2,39}$"),
]
Line = Annotated[str, Trimmed(min_length=1, max_length=200)]
ShortLine = Annotated[str, Trimmed(min_length=1, max_length=120)]
City = Annotated[str, Trimmed(min_length=1, max_length=100)]
# Indian mobile numbers, stored as +91 and ten digits.
Phone = Annotated[str, Trimmed(pattern=r"^(\+91)?[6-9][0-9]{9}$")]
PinCode = Annotated[str, Trimmed(pattern=r"^[1-9][0-9]{5}$")]


def _known_state(code: str) -> str:
    if code not in STATES:
        msg = "state_code must be an Indian GST state code"
        raise ValueError(msg)
    return code


StateCode = Annotated[str, StringConstraints(pattern=r"^[0-9]{2}$"), AfterValidator(_known_state)]
IdempotencyKey = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{16,64}$")]


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class _Out(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


# ---------------------------------------------------------------- cart


class CartItemIn(_In):
    variant_id: uuid.UUID
    design_id: uuid.UUID | None = None
    quantity: Quantity = 1
    gift_wrap: bool = False
    gift_message: GiftMessage | None = None

    @model_validator(mode="after")
    def _message_needs_wrap(self) -> Self:
        if self.gift_message is not None and not self.gift_wrap:
            msg = "a gift message needs gift wrapping"
            raise ValueError(msg)
        return self


class CartItemUpdate(_In):
    quantity: Quantity
    gift_wrap: bool
    gift_message: GiftMessage | None

    @model_validator(mode="after")
    def _message_needs_wrap(self) -> Self:
        if self.gift_message is not None and not self.gift_wrap:
            msg = "a gift message needs gift wrapping"
            raise ValueError(msg)
        return self


class CouponIn(_In):
    code: CouponCode


class CartLineOut(_Out):
    id: uuid.UUID
    product_id: uuid.UUID | None
    product_name: str
    product_path: str | None
    image: PublicImage | None
    variant_id: uuid.UUID
    variant_label: str
    sku: str
    design_id: uuid.UUID | None
    design_name: str | None
    # What the design adds, one line per option ("Monogram “AK”").
    design_lines: list[str]
    quantity: int
    unit_price_minor: int
    line_total_minor: int
    gift_wrap: bool
    gift_message: str | None
    lead_time_days: int
    # Why this line cannot be bought as it is; checkout is refused until it is fixed.
    issue: str | None


class TaxOut(_Out):
    """GST contained in the total. The split is known once the delivery state is."""

    total_minor: int
    cgst_minor: int | None
    sgst_minor: int | None
    igst_minor: int | None


class TotalsOut(_Out):
    currency: str
    subtotal_minor: int
    discount_minor: int
    shipping_minor: int
    gift_wrap_minor: int
    total_minor: int
    tax: TaxOut
    # Spend this much more (after discounts) for free shipping; null when it already applies.
    free_shipping_gap_minor: int | None
    # The shipping zone for the delivery state; null for the standard domestic rates (and
    # before an address is known).
    shipping_zone: str | None
    # Paid by the gift card on the bag; GST and the total are unchanged by it.
    gift_card_minor: int
    # What is left to pay by card, UPI or netbanking.
    amount_due_minor: int


class CartGiftCardOut(_Out):
    code_last4: str
    balance_minor: int
    expires_at: datetime


class DeliveryOut(_Out):
    ships_by: date
    delivery_from: date
    delivery_to: date


class CartOut(_Out):
    lines: list[CartLineOut]
    item_count: int
    coupon_code: str | None
    coupon_issue: str | None
    gift_card: CartGiftCardOut | None
    # Why the card on the bag cannot pay (expired, cancelled, empty); checkout refuses it.
    gift_card_issue: str | None
    totals: TotalsOut
    delivery: DeliveryOut | None
    gift_wrap_price_minor: int
    # Checkout is possible: lines present and every line purchasable.
    ready: bool


class CartSummaryOut(_Out):
    item_count: int


# ---------------------------------------------------------------- checkout


class AddressIn(_In):
    full_name: FullName
    phone: Phone
    line1: Line
    line2: Line | None = None
    landmark: ShortLine | None = None
    city: City
    state_code: StateCode
    postal_code: PinCode
    country_code: Literal["IN"] = "IN"

    @property
    def e164_phone(self) -> str:
        return self.phone if self.phone.startswith("+91") else f"+91{self.phone}"

    def snapshot(self) -> dict[str, str | None]:
        return {
            "full_name": self.full_name,
            "phone": self.e164_phone,
            "line1": self.line1,
            "line2": self.line2,
            "landmark": self.landmark,
            "city": self.city,
            "state": STATES[self.state_code],
            "state_code": self.state_code,
            "postal_code": self.postal_code,
            "country_code": self.country_code,
        }


class CheckoutQuoteIn(_In):
    state_code: StateCode
    email: Email | None = None


class CheckoutIn(_In):
    email: Email
    shipping_address: AddressIn
    # Null: bill to the shipping address.
    billing_address: AddressIn | None = None
    # The total the shopper agreed to; a different server total refuses the order (409).
    expected_total_minor: Annotated[int, Field(ge=0)]
    # What they agreed to pay after any gift card; null means the whole total (no card).
    expected_amount_due_minor: Annotated[int, Field(ge=0)] | None = None
    turnstile_token: TurnstileToken


class CheckoutQuoteOut(_Out):
    cart: CartOut
    place_of_supply: str


class PaymentSessionOut(_Out):
    """What the browser checkout needs. The key id is public; no secret leaves the server."""

    provider: Literal["razorpay"]
    key_id: str
    provider_order_id: str
    amount_minor: int
    currency: str
    name: str
    description: str
    prefill_name: str
    prefill_email: str
    prefill_contact: str


class CheckoutOut(_Out):
    order_id: uuid.UUID
    order_number: int
    # Null when a gift card paid the whole order: it is already paid.
    payment: PaymentSessionOut | None


class PaymentConfirmIn(_In):
    provider_order_id: Annotated[str, StringConstraints(pattern=r"^order_[A-Za-z0-9]{8,30}$")]
    provider_payment_id: Annotated[str, StringConstraints(pattern=r"^pay_[A-Za-z0-9]{8,30}$")]
    signature: Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]


# ---------------------------------------------------------------- orders


class OrderItemOut(_Out):
    product_name: str
    product_path: str | None
    variant_label: str
    sku: str
    design_id: uuid.UUID | None
    design_lines: list[str]
    quantity: int
    unit_price_minor: int
    line_total_minor: int
    gift_wrap: bool


class OrderTotalsOut(_Out):
    currency: str
    subtotal_minor: int
    discount_minor: int
    shipping_minor: int
    gift_wrap_minor: int
    total_minor: int
    tax_minor: int
    cgst_minor: int
    sgst_minor: int
    igst_minor: int
    gift_card_minor: int
    amount_due_minor: int


class OrderOut(_Out):
    id: uuid.UUID
    number: int
    status: OrderStatus
    payment_status: PaymentStatus | None
    email: str
    created_at: datetime
    placed_at: datetime | None
    payment_due_at: datetime | None
    coupon_code: str | None
    totals: OrderTotalsOut
    items: list[OrderItemOut]
    shipping_address: dict[str, str | None]
    delivery: DeliveryOut | None
