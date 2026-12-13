"""Order operations (CP-8, ADR 0016): design review and proofs, shipments, GST invoices,
the email outbox, and single-use account tokens."""

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from commerce_api.db.base import Base, CreatedAt, Timestamps, UUIDPrimaryKey, str_enum
from commerce_api.db.enums import (
    DesignReviewAction,
    DesignReviewStatus,
    EmailStatus,
    ReviewParty,
    UserTokenPurpose,
)
from commerce_api.domain.json import JsonObject


class DesignReview(UUIDPrimaryKey, Timestamps, Base):
    """The atelier's review of one customised order line, and the proof the customer approves.
    The order line itself is immutable; this row carries the workflow."""

    __tablename__ = "design_reviews"
    __table_args__ = (
        CheckConstraint("proof_revision >= 0", name="proof_revision_nonneg"),
        # A proof can only be sent, or approved, once it exists.
        # A proof can be removed later only by the retention sweep, which records when.
        CheckConstraint(
            "status NOT IN ('proof_sent', 'approved') OR (proof_revision > 0 "
            "AND (proof_key IS NOT NULL OR proof_purged_at IS NOT NULL))",
            name="sent_has_proof",
        ),
        CheckConstraint("proof_purged_at IS NULL OR proof_key IS NULL", name="purged_proof_gone"),
        CheckConstraint(
            "print_file_purged_at IS NULL OR print_file_key IS NULL", name="purged_print_gone"
        ),
        Index("ix_design_reviews_status_created", "status", "created_at"),
    )

    order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("orders.id", ondelete="RESTRICT"), index=True
    )
    order_item_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("order_items.id", ondelete="RESTRICT"), unique=True
    )
    status: Mapped[DesignReviewStatus] = mapped_column(
        str_enum(DesignReviewStatus, "design_review_status"),
        server_default=DesignReviewStatus.AWAITING_REVIEW.value,
    )
    # How many times a proof has been sent to the customer.
    proof_revision: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    # Server-composited proof (private bucket); null until the worker has drawn it.
    proof_key: Mapped[str | None] = mapped_column(String(512))
    proof_rendered_at: Mapped[datetime | None]
    # Print-ready bundle (artwork per zone + spec sheet PDF), drawn once the customer approves.
    print_file_key: Mapped[str | None] = mapped_column(String(512))
    print_file_rendered_at: Mapped[datetime | None]
    # Set when the retention sweep removed the file (docs/adr/0020): never drawn again.
    proof_purged_at: Mapped[datetime | None]
    print_file_purged_at: Mapped[datetime | None]
    # Why the last render failed (a stable code, never a stack trace).
    render_error: Mapped[str | None] = mapped_column(String(100))


class DesignReviewEvent(UUIDPrimaryKey, CreatedAt, Base):
    """Append-only conversation between atelier and customer about one design."""

    __tablename__ = "design_review_events"
    __table_args__ = (
        CheckConstraint(
            "party <> 'atelier' OR actor_user_id IS NOT NULL", name="atelier_has_actor"
        ),
        CheckConstraint(
            "action NOT IN ('changes_requested', 'rejected', 'message') OR message IS NOT NULL",
            name="explained",
        ),
        Index("ix_design_review_events_review_created", "review_id", "created_at"),
    )

    review_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("design_reviews.id", ondelete="RESTRICT")
    )
    party: Mapped[ReviewParty] = mapped_column(str_enum(ReviewParty, "review_party"))
    action: Mapped[DesignReviewAction] = mapped_column(
        str_enum(DesignReviewAction, "design_review_action")
    )
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    proof_revision: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    message: Mapped[str | None] = mapped_column(String(1000))


class Shipment(UUIDPrimaryKey, Timestamps, Base):
    """How an order left the atelier. The carrier integration point: labels are bought in the
    carrier's own portal for now, and the tracking reference is recorded here."""

    __tablename__ = "shipments"
    __table_args__ = (
        CheckConstraint("tracking_url IS NULL OR tracking_url ~ '^https://'", name="https_url"),
        CheckConstraint(
            "delivered_at IS NULL OR delivered_at >= shipped_at", name="delivered_after_shipped"
        ),
    )

    order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("orders.id", ondelete="RESTRICT"), unique=True
    )
    carrier: Mapped[str] = mapped_column(String(60))
    tracking_number: Mapped[str] = mapped_column(String(60))
    tracking_url: Mapped[str | None] = mapped_column(String(500))
    shipped_at: Mapped[datetime]
    delivered_at: Mapped[datetime | None]
    created_by_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )


class InvoiceCounter(Base):
    """Gapless invoice numbering per Indian financial year (April-March), under a row lock."""

    __tablename__ = "invoice_counters"
    __table_args__ = (
        CheckConstraint("financial_year ~ '^[0-9]{4}-[0-9]{2}$'", name="financial_year_format"),
        CheckConstraint("last_number >= 0", name="last_number_nonneg"),
    )

    financial_year: Mapped[str] = mapped_column(String(7), primary_key=True)
    last_number: Mapped[int] = mapped_column(Integer, server_default=text("0"))


class Invoice(UUIDPrimaryKey, CreatedAt, Base):
    """A GST tax invoice, issued once when the order ships. Append-only: everything printed on
    it comes from this row and the order's immutable snapshot, so the PDF is reproducible."""

    __tablename__ = "invoices"
    __table_args__ = (
        CheckConstraint("sequence > 0", name="sequence_positive"),
        CheckConstraint("financial_year ~ '^[0-9]{4}-[0-9]{2}$'", name="financial_year_format"),
        CheckConstraint("jsonb_typeof(seller) = 'object'", name="seller_is_object"),
        CheckConstraint("char_length(number) <= 16", name="number_length"),
        Index("uq_invoices_year_sequence", "financial_year", "sequence", unique=True),
    )

    order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("orders.id", ondelete="RESTRICT"), unique=True
    )
    number: Mapped[str] = mapped_column(String(16), unique=True)
    financial_year: Mapped[str] = mapped_column(String(7))
    sequence: Mapped[int] = mapped_column(Integer)
    issued_at: Mapped[datetime]
    # The seller's legal identity as it was on the day (name, GSTIN, address).
    seller: Mapped[JsonObject] = mapped_column(JSONB)


class EmailOutbox(UUIDPrimaryKey, Timestamps, Base):
    """Transactional email, written in the same transaction as the change it reports and sent
    by the worker. `context` is validated per template; it holds PII, so sent rows are purged."""

    __tablename__ = "email_outbox"
    __table_args__ = (
        CheckConstraint("recipient = lower(recipient)", name="recipient_lowercase"),
        CheckConstraint("jsonb_typeof(context) = 'object'", name="context_is_object"),
        CheckConstraint("attempts >= 0", name="attempts_nonneg"),
        CheckConstraint("template ~ '^[a-z][a-z0-9_]*$'", name="template_format"),
        Index(
            "ix_email_outbox_due",
            "next_attempt_at",
            postgresql_where=text("status = 'pending'"),
        ),
    )

    recipient: Mapped[str] = mapped_column(String(254))
    template: Mapped[str] = mapped_column(String(40))
    context: Mapped[JsonObject] = mapped_column(JSONB)
    # One email per business event, however often the event is retried.
    dedupe_key: Mapped[str | None] = mapped_column(String(200), unique=True)
    status: Mapped[EmailStatus] = mapped_column(
        str_enum(EmailStatus, "email_status"), server_default=EmailStatus.PENDING.value
    )
    attempts: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    next_attempt_at: Mapped[datetime] = mapped_column(server_default=text("now()"))
    sent_at: Mapped[datetime | None]
    last_error: Mapped[str | None] = mapped_column(String(100))


class UserToken(UUIDPrimaryKey, CreatedAt, Base):
    """Single-use, short-lived links (verify email, reset password). Only the SHA-256 of the
    token is stored; the token itself exists only in the email."""

    __tablename__ = "user_tokens"
    __table_args__ = (
        CheckConstraint("octet_length(token_hash) = 32", name="token_hash_sha256"),
        CheckConstraint("expires_at > created_at", name="expires_after_created"),
        Index("ix_user_tokens_user_purpose", "user_id", "purpose"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    purpose: Mapped[UserTokenPurpose] = mapped_column(
        str_enum(UserTokenPurpose, "user_token_purpose")
    )
    token_hash: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    expires_at: Mapped[datetime]
    used_at: Mapped[datetime | None]
