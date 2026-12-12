import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    Sequence,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from commerce_api.db.base import (
    Base,
    CreatedAt,
    SoftDelete,
    Timestamps,
    UUIDPrimaryKey,
    currency_code,
    non_negative,
    str_enum,
)
from commerce_api.db.enums import (
    CartStatus,
    DiscountType,
    OrderStatus,
    PaymentProvider,
    PaymentStatus,
    RefundStatus,
)
from commerce_api.domain.json import JsonObject

# Human-facing order numbers come from a sequence, never from the UUID.
order_number_seq = Sequence("order_number_seq", start=100001)


class Cart(UUIDPrimaryKey, Timestamps, Base):
    """Durable cart record; the hot copy lives in Redis (CP-7). Holds no prices: the server
    re-prices from the catalog every time."""

    __tablename__ = "carts"
    __table_args__ = (
        currency_code(),
        CheckConstraint("user_id IS NOT NULL OR guest_token_hash IS NOT NULL", name="has_owner"),
        CheckConstraint(
            "guest_token_hash IS NULL OR octet_length(guest_token_hash) = 32",
            name="guest_token_hash_sha256",
        ),
        Index(
            "uq_carts_active_user",
            "user_id",
            unique=True,
            postgresql_where=text("status = 'active' AND user_id IS NOT NULL"),
        ),
    )

    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    guest_token_hash: Mapped[bytes | None] = mapped_column(LargeBinary, unique=True)
    status: Mapped[CartStatus] = mapped_column(
        str_enum(CartStatus, "cart_status"), server_default=CartStatus.ACTIVE.value
    )
    currency: Mapped[str] = mapped_column(String(3), server_default="INR")
    coupon_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("coupons.id", ondelete="SET NULL"), index=True
    )
    expires_at: Mapped[datetime]


class CartItem(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "cart_items"
    __table_args__ = (
        CheckConstraint("quantity BETWEEN 1 AND 20", name="quantity_range"),
        # One line per piece: adding the same variant (and design) again raises the quantity.
        UniqueConstraint("cart_id", "variant_id", "design_id", postgresql_nulls_not_distinct=True),
        CheckConstraint(
            "gift_message IS NULL OR gift_wrap", name="gift_message_requires_gift_wrap"
        ),
    )

    cart_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("carts.id", ondelete="CASCADE"), index=True
    )
    variant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("product_variants.id", ondelete="CASCADE"), index=True
    )
    design_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("designs.id", ondelete="CASCADE"), index=True
    )
    quantity: Mapped[int] = mapped_column(Integer)
    gift_wrap: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    gift_message: Mapped[str | None] = mapped_column(String(300))


class Coupon(UUIDPrimaryKey, Timestamps, SoftDelete, Base):
    """`value` is basis points for percentage coupons (1500 = 15%) and minor units for fixed ones.
    `rules` (eligible categories/products, first order only…) is validated by Pydantic (CP-9)."""

    __tablename__ = "coupons"
    __table_args__ = (
        CheckConstraint("code ~ '^[A-Z0-9][A-Z0-9_-]{2,39}$'", name="code_format"),
        *non_negative("value"),
        CheckConstraint(
            "discount_type <> 'percentage' OR value BETWEEN 1 AND 10000", name="percentage_range"
        ),
        CheckConstraint(
            "discount_type <> 'fixed_amount' OR currency IS NOT NULL", name="fixed_has_currency"
        ),
        CheckConstraint("currency IS NULL OR currency ~ '^[A-Z]{3}$'", name="currency_iso4217"),
        CheckConstraint(
            "min_subtotal_minor IS NULL OR min_subtotal_minor >= 0",
            name="min_subtotal_nonneg",
        ),
        CheckConstraint(
            "max_discount_minor IS NULL OR max_discount_minor > 0", name="max_discount_positive"
        ),
        CheckConstraint("usage_limit IS NULL OR usage_limit > 0", name="usage_limit_positive"),
        CheckConstraint(
            "per_customer_limit IS NULL OR per_customer_limit > 0",
            name="per_customer_limit_positive",
        ),
        CheckConstraint(
            "ends_at IS NULL OR starts_at IS NULL OR ends_at > starts_at", name="window"
        ),
        CheckConstraint("jsonb_typeof(rules) = 'object'", name="rules_is_object"),
        Index(
            "uq_coupons_code_live", "code", unique=True, postgresql_where=text("deleted_at IS NULL")
        ),
    )

    code: Mapped[str] = mapped_column(String(40))
    description: Mapped[str] = mapped_column(String(300), server_default="")
    discount_type: Mapped[DiscountType] = mapped_column(str_enum(DiscountType, "discount_type"))
    value: Mapped[int] = mapped_column(BigInteger)
    currency: Mapped[str | None] = mapped_column(String(3))
    min_subtotal_minor: Mapped[int | None] = mapped_column(BigInteger)
    max_discount_minor: Mapped[int | None] = mapped_column(BigInteger)
    starts_at: Mapped[datetime | None]
    ends_at: Mapped[datetime | None]
    usage_limit: Mapped[int | None] = mapped_column(Integer)
    per_customer_limit: Mapped[int | None] = mapped_column(Integer)
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    rules: Mapped[JsonObject] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))


class Order(UUIDPrimaryKey, Timestamps, Base):
    """Totals are server-computed and GST-inclusive: total = subtotal - discount + shipping +
    gift wrap; `tax_minor` is the GST contained in the total (ADR 0009)."""

    __tablename__ = "orders"
    __table_args__ = (
        currency_code(),
        *non_negative(
            "subtotal_minor", "discount_minor", "shipping_minor", "gift_wrap_minor", "tax_minor"
        ),
        CheckConstraint("discount_minor <= subtotal_minor", name="discount_within_subtotal"),
        CheckConstraint(
            "total_minor = subtotal_minor - discount_minor + shipping_minor + gift_wrap_minor",
            name="total_balances",
        ),
        CheckConstraint("tax_minor <= total_minor", name="tax_within_total"),
        *non_negative("cgst_minor", "sgst_minor", "igst_minor"),
        CheckConstraint(
            "cgst_minor + sgst_minor + igst_minor = tax_minor", name="tax_split_balances"
        ),
        # Within the store's state GST is split CGST + SGST; across states it is IGST only.
        CheckConstraint("igst_minor = 0 OR cgst_minor + sgst_minor = 0", name="tax_split_kind"),
        CheckConstraint("place_of_supply ~ '^[0-9]{2}$'", name="place_of_supply_format"),
        CheckConstraint(
            "guest_token_hash IS NULL OR octet_length(guest_token_hash) = 32",
            name="guest_token_hash_sha256",
        ),
        CheckConstraint(
            "status <> 'pending_payment' OR payment_due_at IS NOT NULL",
            name="pending_has_deadline",
        ),
        Index(
            "ix_orders_pending_due",
            "payment_due_at",
            postgresql_where=text("status = 'pending_payment'"),
        ),
        CheckConstraint("email = lower(email)", name="email_lowercase"),
        CheckConstraint(
            "jsonb_typeof(shipping_address) = 'object'", name="shipping_address_object"
        ),
        CheckConstraint(
            "billing_address IS NULL OR jsonb_typeof(billing_address) = 'object'",
            name="billing_address_object",
        ),
        Index("ix_orders_status_created_at", "status", "created_at"),
        Index("ix_orders_email", "email"),
    )

    number: Mapped[int] = mapped_column(
        BigInteger, order_number_seq, server_default=order_number_seq.next_value(), unique=True
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    email: Mapped[str] = mapped_column(String(254))
    phone: Mapped[str | None] = mapped_column(String(20))
    status: Mapped[OrderStatus] = mapped_column(
        str_enum(OrderStatus, "order_status"), server_default=OrderStatus.PENDING_PAYMENT.value
    )
    currency: Mapped[str] = mapped_column(String(3))
    subtotal_minor: Mapped[int] = mapped_column(BigInteger)
    discount_minor: Mapped[int] = mapped_column(BigInteger, server_default=text("0"))
    shipping_minor: Mapped[int] = mapped_column(BigInteger, server_default=text("0"))
    gift_wrap_minor: Mapped[int] = mapped_column(BigInteger, server_default=text("0"))
    tax_minor: Mapped[int] = mapped_column(BigInteger, server_default=text("0"))
    cgst_minor: Mapped[int] = mapped_column(BigInteger, server_default=text("0"))
    sgst_minor: Mapped[int] = mapped_column(BigInteger, server_default=text("0"))
    igst_minor: Mapped[int] = mapped_column(BigInteger, server_default=text("0"))
    # GST state code of the delivery address (two digits, e.g. "27" Maharashtra).
    place_of_supply: Mapped[str] = mapped_column(String(2))
    total_minor: Mapped[int] = mapped_column(BigInteger)
    coupon_code: Mapped[str | None] = mapped_column(String(40))
    # Address snapshots: the order keeps the address as it was, even if the user edits it.
    shipping_address: Mapped[JsonObject] = mapped_column(JSONB)
    billing_address: Mapped[JsonObject | None] = mapped_column(JSONB(none_as_null=True))
    gift_message: Mapped[str | None] = mapped_column(String(300))
    # A guest checkout's owner (SHA-256 of the guest session token), like designs (ADR 0013).
    guest_token_hash: Mapped[bytes | None] = mapped_column(LargeBinary, index=True)
    # Checkout idempotency: a retried submit returns the same order.
    idempotency_key: Mapped[str | None] = mapped_column(String(64), unique=True)
    # Unpaid orders are cancelled after this, and their reserved stock released.
    payment_due_at: Mapped[datetime | None]
    placed_at: Mapped[datetime | None]


class OrderItem(UUIDPrimaryKey, CreatedAt, Base):
    """Immutable snapshot of what was bought, at what price, with which design. References to the
    live catalog are informational (SET NULL); the snapshot is the record."""

    __tablename__ = "order_items"
    __table_args__ = (
        *non_negative("unit_price_minor", "lead_time_days"),
        CheckConstraint("quantity BETWEEN 1 AND 20", name="quantity_range"),
        CheckConstraint(
            "line_total_minor = unit_price_minor * quantity", name="line_total_balances"
        ),
        CheckConstraint(
            "reserved_quantity BETWEEN 0 AND quantity", name="reserved_within_quantity"
        ),
        CheckConstraint("gst_rate_bps BETWEEN 0 AND 10000", name="gst_rate_bps_range"),
        CheckConstraint("jsonb_typeof(snapshot) = 'object'", name="snapshot_is_object"),
        CheckConstraint(
            "design_spec IS NULL OR jsonb_typeof(design_spec) = 'object'", name="design_spec_object"
        ),
    )

    order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("orders.id", ondelete="RESTRICT"), index=True
    )
    product_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("products.id", ondelete="SET NULL"), index=True
    )
    variant_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("product_variants.id", ondelete="SET NULL"), index=True
    )
    design_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("designs.id", ondelete="SET NULL"), index=True
    )
    sku: Mapped[str] = mapped_column(String(64))
    product_name: Mapped[str] = mapped_column(String(200))
    variant_label: Mapped[str] = mapped_column(String(200))
    unit_price_minor: Mapped[int] = mapped_column(BigInteger)
    quantity: Mapped[int] = mapped_column(Integer)
    line_total_minor: Mapped[int] = mapped_column(BigInteger)
    gst_rate_bps: Mapped[int] = mapped_column(Integer)
    hsn_code: Mapped[str | None] = mapped_column(String(8))
    lead_time_days: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    gift_wrap: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    # Ready-stock units held for this line until it ships or the order is cancelled.
    reserved_quantity: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    # Full pricing breakdown and product facts at purchase time.
    snapshot: Mapped[JsonObject] = mapped_column(JSONB)
    design_spec: Mapped[JsonObject | None] = mapped_column(JSONB(none_as_null=True))


class OrderStatusHistory(UUIDPrimaryKey, CreatedAt, Base):
    """Append-only trail of order state transitions."""

    __tablename__ = "order_status_history"
    __table_args__ = (
        CheckConstraint("from_status IS NULL OR from_status <> to_status", name="status_changes"),
        Index("ix_order_status_history_order_created", "order_id", "created_at"),
    )

    order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("orders.id", ondelete="RESTRICT"))
    from_status: Mapped[OrderStatus | None] = mapped_column(
        str_enum(OrderStatus, "order_status_from")
    )
    to_status: Mapped[OrderStatus] = mapped_column(str_enum(OrderStatus, "order_status_to"))
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    note: Mapped[str | None] = mapped_column(String(500))


class CouponRedemption(UUIDPrimaryKey, CreatedAt, Base):
    __tablename__ = "coupon_redemptions"
    __table_args__ = (
        CheckConstraint("discount_minor >= 0", name="discount_minor_nonneg"),
        CheckConstraint("email = lower(email)", name="email_lowercase"),
        Index("ix_coupon_redemptions_coupon_user", "coupon_id", "user_id"),
        Index("ix_coupon_redemptions_coupon_email", "coupon_id", "email"),
    )

    coupon_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("coupons.id", ondelete="RESTRICT"))
    order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("orders.id", ondelete="RESTRICT"), unique=True
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    # Per-customer caps also apply to guests, by email.
    email: Mapped[str] = mapped_column(String(254))
    discount_minor: Mapped[int] = mapped_column(BigInteger)


class Payment(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "payments"
    __table_args__ = (
        currency_code(),
        CheckConstraint("amount_minor > 0", name="amount_positive"),
        UniqueConstraint("provider", "provider_order_id"),
        UniqueConstraint("provider", "provider_payment_id"),
    )

    order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("orders.id", ondelete="RESTRICT"), index=True
    )
    provider: Mapped[PaymentProvider] = mapped_column(str_enum(PaymentProvider, "payment_provider"))
    provider_order_id: Mapped[str] = mapped_column(String(100))
    provider_payment_id: Mapped[str | None] = mapped_column(String(100))
    status: Mapped[PaymentStatus] = mapped_column(
        str_enum(PaymentStatus, "payment_status"), server_default=PaymentStatus.CREATED.value
    )
    amount_minor: Mapped[int] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(String(3))
    method: Mapped[str | None] = mapped_column(String(40))
    failure_code: Mapped[str | None] = mapped_column(String(100))
    failure_reason: Mapped[str | None] = mapped_column(String(300))


class Refund(UUIDPrimaryKey, Timestamps, Base):
    """Four-eyes: support initiates, finance approves, and the database refuses self-approval."""

    __tablename__ = "refunds"
    __table_args__ = (
        currency_code(),
        CheckConstraint("amount_minor > 0", name="amount_positive"),
        CheckConstraint(
            "approved_by_id IS NULL OR approved_by_id <> requested_by_id", name="four_eyes"
        ),
        CheckConstraint(
            "status NOT IN ('approved', 'processing', 'succeeded') OR approved_by_id IS NOT NULL",
            name="approved_has_approver",
        ),
    )

    payment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("payments.id", ondelete="RESTRICT"), index=True
    )
    order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("orders.id", ondelete="RESTRICT"), index=True
    )
    amount_minor: Mapped[int] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(String(3))
    reason: Mapped[str] = mapped_column(String(500))
    status: Mapped[RefundStatus] = mapped_column(
        str_enum(RefundStatus, "refund_status"), server_default=RefundStatus.REQUESTED.value
    )
    requested_by_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    approved_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    provider_refund_id: Mapped[str | None] = mapped_column(String(100), unique=True)
    # The approver's (or rejecter's) note, and what the provider said if it failed.
    decision_note: Mapped[str | None] = mapped_column(String(500))
    failure_reason: Mapped[str | None] = mapped_column(String(300))
    decided_at: Mapped[datetime | None]
    processed_at: Mapped[datetime | None]


class WebhookEvent(UUIDPrimaryKey, CreatedAt, Base):
    """Every payment webhook accepted, once: a replayed or retried delivery of the same event id
    is acknowledged and ignored. Holds no payload (the provider keeps the record)."""

    __tablename__ = "webhook_events"
    __table_args__ = (
        UniqueConstraint("provider", "event_id"),
        CheckConstraint("octet_length(body_sha256) = 32", name="body_sha256_length"),
    )

    provider: Mapped[PaymentProvider] = mapped_column(str_enum(PaymentProvider, "webhook_provider"))
    event_id: Mapped[str] = mapped_column(String(100))
    event_type: Mapped[str] = mapped_column(String(100))
    body_sha256: Mapped[bytes] = mapped_column(LargeBinary)
