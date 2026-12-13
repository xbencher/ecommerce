"""Every transactional email, with the exact data it carries (ADR 0016).

An outbox row stores a template name and a context validated by that template's model. Links
are not stored: the worker builds them when it sends, from ids in the context. Account links
(verify email, reset password) get their single-use token minted at that moment, so no usable
token ever sits in the database.
"""

import uuid
from datetime import date
from enum import StrEnum
from typing import Annotated, Final

from pydantic import BaseModel, ConfigDict, Field


class Template(StrEnum):
    ORDER_CONFIRMED = "order_confirmed"
    PROOF_READY = "proof_ready"
    DESIGN_REJECTED = "design_rejected"
    PRODUCTION_STARTED = "production_started"
    ORDER_SHIPPED = "order_shipped"
    ORDER_DELIVERED = "order_delivered"
    ORDER_CANCELLED = "order_cancelled"
    REFUND_PROCESSED = "refund_processed"
    VERIFY_EMAIL = "verify_email"
    ACCOUNT_RECOVERY = "reset_password"
    ACCOUNT_EXISTS = "account_exists"
    CREDENTIALS_CHANGED = "password_changed"
    LOW_STOCK = "low_stock"
    ADMIN_INVITE = "admin_invite"
    STAFF_CREDENTIALS_CHANGED = "staff_credentials_changed"
    NEWSLETTER_CONFIRM = "newsletter_confirm"
    GIFT_CARD = "gift_card"
    NEWSLETTER_CAMPAIGN = "newsletter_campaign"


Text = Annotated[str, Field(max_length=1000)]
Name = Annotated[str, Field(max_length=120)]


class _Context(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class OrderLine(_Context):
    name: Name
    detail: Annotated[str, Field(max_length=300)]
    quantity: Annotated[int, Field(ge=1, le=20)]
    total_minor: Annotated[int, Field(ge=0)]


class OrderRef(_Context):
    """Enough to greet the customer, name the order and link to it."""

    order_id: uuid.UUID
    number: int
    customer_name: Name


class OrderConfirmed(OrderRef):
    lines: Annotated[list[OrderLine], Field(max_length=50)]
    currency: str
    total_minor: int
    tax_minor: int
    customised: bool


class ProofReady(OrderRef):
    piece: Name
    revision: Annotated[int, Field(ge=1)]
    message: Text | None = None


class DesignRejected(OrderRef):
    piece: Name
    message: Text


class ProductionStarted(OrderRef):
    pass


class OrderShipped(OrderRef):
    carrier: Annotated[str, Field(max_length=60)]
    tracking_number: Annotated[str, Field(max_length=60)]
    tracking_url: Annotated[str, Field(max_length=500)] | None


class OrderDelivered(OrderRef):
    pass


class OrderCancelled(OrderRef):
    reason: Text
    refund_due: bool


class RefundProcessed(OrderRef):
    amount_minor: Annotated[int, Field(gt=0)]
    currency: str


class AccountMessage(_Context):
    """An email about the account itself; links are minted for `user_id` at send time."""

    user_id: uuid.UUID
    customer_name: Name


class NewsletterMessage(_Context):
    """Double opt-in: links are signed for `subscriber_id` at send time."""

    subscriber_id: uuid.UUID


class CampaignMessage(_Context):
    """One newsletter to one subscriber. The row holds ids only: the campaign's words are read
    when it is sent (so a campaign is stored once, not once per subscriber). A test send to
    staff has no subscriber and so no unsubscribe link."""

    campaign_id: uuid.UUID
    subscriber_id: uuid.UUID | None
    # Filled by the sender from the campaign, just before rendering.
    subject: Annotated[str, Field(max_length=150)] = ""
    paragraphs: Annotated[
        list[Annotated[str, Field(max_length=20_000)]], Field(max_length=200)
    ] = []


class StockLine(_Context):
    name: Name
    available: int
    threshold: int
    unit: Annotated[str, Field(max_length=20)]


class LowStock(_Context):
    lines: Annotated[list[StockLine], Field(min_length=1, max_length=100)]


class GiftCardMessage(_Context):
    """A gift card for its recipient. Holds the code: sent rows are purged (outbox)."""

    gift_card_id: uuid.UUID
    recipient_name: Name | None
    amount_minor: Annotated[int, Field(gt=0)]
    currency: str
    code: Annotated[str, Field(pattern=r"^[0-9A-Z]{4}(-[0-9A-Z]{4}){3}$")]
    expires_on: date
    message: Text | None = None


CONTEXTS: Final[dict[Template, type[_Context]]] = {
    Template.ORDER_CONFIRMED: OrderConfirmed,
    Template.PROOF_READY: ProofReady,
    Template.DESIGN_REJECTED: DesignRejected,
    Template.PRODUCTION_STARTED: ProductionStarted,
    Template.ORDER_SHIPPED: OrderShipped,
    Template.ORDER_DELIVERED: OrderDelivered,
    Template.ORDER_CANCELLED: OrderCancelled,
    Template.REFUND_PROCESSED: RefundProcessed,
    Template.VERIFY_EMAIL: AccountMessage,
    Template.ACCOUNT_RECOVERY: AccountMessage,
    Template.ACCOUNT_EXISTS: AccountMessage,
    Template.CREDENTIALS_CHANGED: AccountMessage,
    Template.LOW_STOCK: LowStock,
    Template.ADMIN_INVITE: AccountMessage,
    Template.STAFF_CREDENTIALS_CHANGED: AccountMessage,
    Template.NEWSLETTER_CONFIRM: NewsletterMessage,
    Template.GIFT_CARD: GiftCardMessage,
    Template.NEWSLETTER_CAMPAIGN: CampaignMessage,
}

# Marketing email: never sent to a suppressed address, and carries one-click unsubscribe.
MARKETING_TEMPLATES: Final = frozenset({Template.NEWSLETTER_CAMPAIGN})

# Account emails sent to staff accounts; every other account email goes to customers.
STAFF_TEMPLATES: Final = frozenset({Template.ADMIN_INVITE, Template.STAFF_CREDENTIALS_CHANGED})

SUBJECTS: Final[dict[Template, str]] = {
    Template.ORDER_CONFIRMED: "Your order {number} is confirmed",
    Template.PROOF_READY: "Your proof for order {number} is ready to approve",
    Template.DESIGN_REJECTED: "About your design for order {number}",
    Template.PRODUCTION_STARTED: "Order {number} is now in the atelier",
    Template.ORDER_SHIPPED: "Order {number} is on its way",
    Template.ORDER_DELIVERED: "Order {number} has been delivered",
    Template.ORDER_CANCELLED: "Order {number} has been cancelled",
    Template.REFUND_PROCESSED: "Your refund for order {number}",
    Template.VERIFY_EMAIL: "Confirm your email address",
    Template.ACCOUNT_RECOVERY: "Reset your password",
    Template.ACCOUNT_EXISTS: "You already have an account with us",
    Template.CREDENTIALS_CHANGED: "Your password was changed",
    Template.LOW_STOCK: "Low stock: {count} item(s) need attention",
    Template.ADMIN_INVITE: "You are invited to the store admin",
    Template.STAFF_CREDENTIALS_CHANGED: "Your admin password was changed",
    Template.NEWSLETTER_CONFIRM: "Confirm your subscription",
    Template.GIFT_CARD: "A gift card for you",
    Template.NEWSLETTER_CAMPAIGN: "{subject}",
}


def subject(template: Template, context: _Context) -> str:
    fields: dict[str, object] = {}
    if isinstance(context, OrderRef):
        fields["number"] = context.number
    if isinstance(context, LowStock):
        fields["count"] = len(context.lines)
    if isinstance(context, CampaignMessage):
        fields["subject"] = context.subject
    return SUBJECTS[template].format(**fields)


def parse(template: Template, context: object) -> _Context:
    return CONTEXTS[template].model_validate(context)
