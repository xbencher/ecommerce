"""Order operations API shapes: the admin's orders, design queue and refunds, and the
customer's proof decisions."""

import uuid
from datetime import datetime
from typing import Annotated

from pydantic import AnyHttpUrl, BaseModel, ConfigDict, Field, StringConstraints, field_validator

from commerce_api.checkout.schemas import OrderOut
from commerce_api.db.enums import (
    DesignReviewAction,
    DesignReviewStatus,
    OrderStatus,
    PaymentStatus,
    RefundStatus,
    ReviewParty,
)
from commerce_api.domain.text import Trimmed

Note = Annotated[str, Trimmed(max_length=500)]
Message = Annotated[str, Trimmed(min_length=1, max_length=1000)]
_MAX_URL = 500
Reason = Annotated[str, Trimmed(min_length=5, max_length=500)]


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class _Out(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


# ---------------------------------------------------------------- admin: orders


class OrderFilters(_In):
    status: OrderStatus | None = None
    # An order number, or (part of) the customer's email.
    q: Annotated[str, Trimmed(max_length=100)] | None = None
    page: Annotated[int, Field(ge=1, le=10_000)] = 1
    page_size: Annotated[int, Field(ge=1, le=100)] = 25


class OrderListItem(_Out):
    id: uuid.UUID
    number: int
    status: OrderStatus
    email: str
    customer_name: str
    total_minor: int
    currency: str
    items: int
    customised: bool
    created_at: datetime
    placed_at: datetime | None


class OrderPage(_Out):
    items: list[OrderListItem]
    total: int
    page: int
    page_size: int
    # Open orders per state, for the filter tabs.
    counts: dict[OrderStatus, int]


class AdminItemOut(_Out):
    id: uuid.UUID
    product_name: str
    variant_label: str
    sku: str
    quantity: int
    unit_price_minor: int
    line_total_minor: int
    gst_rate_bps: int
    hsn_code: str | None
    ready_stock_units: int
    gift_wrap: bool
    gift_message: str | None
    design_lines: list[str]


class HistoryOut(_Out):
    from_status: OrderStatus | None
    to_status: OrderStatus
    note: str | None
    actor_name: str | None
    created_at: datetime


class PaymentOut(_Out):
    id: uuid.UUID
    status: PaymentStatus
    amount_minor: int
    method: str | None
    provider_payment_id: str | None
    created_at: datetime


class RefundOut(_Out):
    id: uuid.UUID
    order_id: uuid.UUID
    order_number: int
    status: RefundStatus
    amount_minor: int
    currency: str
    reason: str
    requested_by: str
    approved_by: str | None
    decision_note: str | None
    failure_reason: str | None
    created_at: datetime
    decided_at: datetime | None
    # Whether the caller may approve or reject it (four eyes, permission).
    can_decide: bool


class ShipmentOut(_Out):
    carrier: str
    tracking_number: str
    tracking_url: str | None
    shipped_at: datetime
    delivered_at: datetime | None


class InvoiceOut(_Out):
    number: str
    issued_at: datetime


class ActionOut(_Out):
    """A move the caller may make from the order's current state."""

    target: OrderStatus
    note_required: bool


class ReviewEventOut(_Out):
    party: ReviewParty
    action: DesignReviewAction
    message: str | None
    proof_revision: int
    # Staff names are shown to staff only; customers see "The atelier".
    author: str | None
    created_at: datetime


class ChoiceOut(_Out):
    label: str
    value: str


class ReviewOut(_Out):
    id: uuid.UUID
    order_id: uuid.UUID
    order_number: int
    order_item_id: uuid.UUID
    product_name: str
    variant_label: str
    quantity: int
    status: DesignReviewStatus
    proof_revision: int
    # Short-lived signed URL of the proof image, once drawn.
    proof_url: str | None
    print_file_ready: bool
    # The proof or print file was removed under the retention policy (ADR 0020).
    files_purged: bool
    render_error: str | None
    choices: list[ChoiceOut]
    events: list[ReviewEventOut]
    created_at: datetime
    updated_at: datetime


class OrderDetail(_Out):
    id: uuid.UUID
    number: int
    status: OrderStatus
    email: str
    phone: str | None
    customer_name: str
    user_id: uuid.UUID | None
    currency: str
    subtotal_minor: int
    discount_minor: int
    shipping_minor: int
    gift_wrap_minor: int
    tax_minor: int
    cgst_minor: int
    sgst_minor: int
    igst_minor: int
    total_minor: int
    # Paid by gift card; the rest went through the payment provider.
    gift_card_minor: int
    coupon_code: str | None
    place_of_supply: str
    shipping_address: dict[str, str | None]
    billing_address: dict[str, str | None] | None
    created_at: datetime
    placed_at: datetime | None
    items: list[AdminItemOut]
    history: list[HistoryOut]
    reviews: list[ReviewOut]
    payments: list[PaymentOut]
    refunds: list[RefundOut]
    refundable_minor: int
    shipment: ShipmentOut | None
    invoice: InvoiceOut | None
    actions: list[ActionOut]
    can_ship: bool


class StatusChangeIn(_In):
    target: OrderStatus
    # The state the admin saw: a stale screen cannot move an order twice.
    expected_status: OrderStatus
    note: Note | None = None


def _printable(value: str) -> str:
    if any(not char.isprintable() for char in value):
        msg = "must not contain control characters"
        raise ValueError(msg)
    return value


class ShipIn(_In):
    expected_status: OrderStatus
    carrier: Annotated[str, Trimmed(min_length=2, max_length=60)]
    tracking_number: Annotated[str, Trimmed(pattern=r"^[A-Za-z0-9-]{4,60}$")]
    tracking_url: AnyHttpUrl | None = None

    _carrier = field_validator("carrier")(_printable)

    @field_validator("tracking_url")
    @classmethod
    def _https(cls, value: AnyHttpUrl | None) -> AnyHttpUrl | None:
        if value is not None and (value.scheme != "https" or len(str(value)) > _MAX_URL):
            msg = "tracking_url must be an https URL of at most 500 characters"
            raise ValueError(msg)
        return value


class RefundIn(_In):
    amount_minor: Annotated[int, Field(gt=0, le=100_000_000)]
    reason: Reason


class RefundDecisionIn(_In):
    note: Note | None = None


class RefundRejectIn(_In):
    note: Reason


class RefundFilters(_In):
    status: RefundStatus | None = RefundStatus.REQUESTED
    page: Annotated[int, Field(ge=1, le=10_000)] = 1
    page_size: Annotated[int, Field(ge=1, le=100)] = 25


class RefundPage(_Out):
    items: list[RefundOut]
    total: int
    page: int
    page_size: int


# ---------------------------------------------------------------- admin: design queue


class ReviewFilters(_In):
    status: DesignReviewStatus | None = None
    # Without a status: the ones waiting for the atelier.
    page: Annotated[int, Field(ge=1, le=10_000)] = 1
    page_size: Annotated[int, Field(ge=1, le=100)] = 25


class ReviewPage(_Out):
    items: list[ReviewOut]
    total: int
    page: int
    page_size: int


class ReviewActionIn(_In):
    expected_status: DesignReviewStatus
    message: Message | None = None


class FileLinkOut(_Out):
    url: str
    expires_in: int


# ---------------------------------------------------------------- customer


class CustomerDecisionIn(_In):
    """The customer's answer to the proof revision they were shown."""

    revision: Annotated[int, Field(ge=1, le=1000)]
    message: Message | None = None


class OrderLinkIn(_In):
    token: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{20,64}$")]


class OrderLinkOut(_Out):
    order_id: uuid.UUID


class TimelineOut(_Out):
    status: OrderStatus
    at: datetime


class CustomerOrderOut(_Out):
    """The order page: the checkout view of the order, plus what happened after payment."""

    order: OrderOut
    timeline: list[TimelineOut]
    designs: list[ReviewOut]
    shipment: ShipmentOut | None
    invoice: InvoiceOut | None
