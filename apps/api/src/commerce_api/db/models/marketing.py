"""Merchandising, content and customer-care tables added in CP-9 (ADR 0017)."""

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from commerce_api.catalog.text import MAX_SOURCE_LENGTH
from commerce_api.db.base import (
    Base,
    CreatedAt,
    SoftDelete,
    Timestamps,
    UUIDPrimaryKey,
    non_negative,
    slug,
    str_enum,
)
from commerce_api.db.enums import (
    CampaignStatus,
    HomepageSectionKind,
    PublishStatus,
    SubscriberStatus,
    SuppressionReason,
)


class Collection(UUIDPrimaryKey, Timestamps, SoftDelete, Base):
    """A hand-curated set of products (e.g. "Wedding season"), with its own storefront page."""

    __tablename__ = "collections"
    __table_args__ = (
        slug(),
        Index(
            "uq_collections_slug_live",
            "slug",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    slug: Mapped[str] = mapped_column(String(120))
    title: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(String(1000), server_default="")
    status: Mapped[PublishStatus] = mapped_column(
        str_enum(PublishStatus, "publish_status"), server_default=PublishStatus.DRAFT.value
    )


class CollectionProduct(Base):
    __tablename__ = "collection_products"
    __table_args__ = (*non_negative("position"),)

    collection_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("collections.id", ondelete="CASCADE"), primary_key=True
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    position: Mapped[int] = mapped_column(Integer, server_default=text("0"))


class HomepageSection(UUIDPrimaryKey, Timestamps, Base):
    """One block of the homepage. Hero and editorial blocks show a banner; a featured
    collection shows a collection; categories and new arrivals are computed."""

    __tablename__ = "homepage_sections"
    __table_args__ = (
        *non_negative("position"),
        CheckConstraint(
            "(kind IN ('hero', 'editorial')) = (banner_id IS NOT NULL)", name="banner_for_kind"
        ),
        CheckConstraint(
            "(kind = 'featured_collection') = (collection_id IS NOT NULL)",
            name="collection_for_kind",
        ),
    )

    kind: Mapped[HomepageSectionKind] = mapped_column(
        str_enum(HomepageSectionKind, "homepage_section_kind")
    )
    heading: Mapped[str | None] = mapped_column(String(120))
    banner_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("banners.id", ondelete="CASCADE"), index=True
    )
    collection_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("collections.id", ondelete="CASCADE"), index=True
    )
    position: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))


class Faq(UUIDPrimaryKey, Timestamps, Base):
    """`answer` is Markdown source, served as typed rich-text nodes, never HTML (ADR 0017)."""

    __tablename__ = "faqs"
    __table_args__ = (
        *non_negative("position"),
        CheckConstraint("topic ~ '^[a-z0-9]+(-[a-z0-9]+)*$'", name="topic_format"),
    )

    topic: Mapped[str] = mapped_column(String(60))
    question: Mapped[str] = mapped_column(String(300))
    answer: Mapped[str] = mapped_column(String(MAX_SOURCE_LENGTH))
    position: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    is_published: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))


class NewsletterSubscriber(UUIDPrimaryKey, Timestamps, Base):
    """Double opt-in: an address counts as subscribed only after it confirms."""

    __tablename__ = "newsletter_subscribers"
    __table_args__ = (
        CheckConstraint("email = lower(email)", name="email_lowercase"),
        CheckConstraint(
            "status <> 'subscribed' OR confirmed_at IS NOT NULL", name="subscribed_confirmed"
        ),
        CheckConstraint(
            "status <> 'unsubscribed' OR unsubscribed_at IS NOT NULL",
            name="unsubscribed_has_date",
        ),
        UniqueConstraint("email"),
        Index("ix_newsletter_subscribers_status", "status", "created_at"),
    )

    email: Mapped[str] = mapped_column(String(254))
    status: Mapped[SubscriberStatus] = mapped_column(
        str_enum(SubscriberStatus, "subscriber_status"),
        server_default=SubscriberStatus.PENDING.value,
    )
    source: Mapped[str] = mapped_column(String(40), server_default="footer")
    consent_text: Mapped[str] = mapped_column(String(300))
    confirmed_at: Mapped[datetime | None]
    unsubscribed_at: Mapped[datetime | None]


class NewsletterCampaign(UUIDPrimaryKey, Timestamps, Base):
    """A newsletter written in the admin (plain paragraphs, never HTML) and sent once to every
    confirmed subscriber. The worker queues it in batches, resuming after `cursor_id`."""

    __tablename__ = "newsletter_campaigns"
    __table_args__ = (
        CheckConstraint("char_length(subject) BETWEEN 1 AND 150", name="subject_length"),
        CheckConstraint("char_length(body) BETWEEN 1 AND 20000", name="body_length"),
        CheckConstraint("queued_count >= 0", name="queued_nonneg"),
        CheckConstraint(
            "status = 'draft' OR (sent_by_id IS NOT NULL AND sending_started_at IS NOT NULL)",
            name="sent_has_sender",
        ),
        CheckConstraint(
            "(status IN ('sent', 'cancelled')) = (finished_at IS NOT NULL)",
            name="finished_has_time",
        ),
        Index("ix_newsletter_campaigns_status", "status", "created_at"),
    )

    subject: Mapped[str] = mapped_column(String(150))
    body: Mapped[str] = mapped_column(String(20_000))
    status: Mapped[CampaignStatus] = mapped_column(
        str_enum(CampaignStatus, "campaign_status"),
        server_default=CampaignStatus.DRAFT.value,
    )
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    sent_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    sending_started_at: Mapped[datetime | None]
    finished_at: Mapped[datetime | None]
    # The last subscriber queued (ids are time-ordered UUIDv7), so a restart resumes there.
    cursor_id: Mapped[uuid.UUID | None]
    queued_count: Mapped[int] = mapped_column(Integer, server_default=text("0"))


class EmailSuppression(UUIDPrimaryKey, CreatedAt, Base):
    """Addresses marketing email must not go to: hard bounces, complaints, or added by staff.
    Transactional email (orders, accounts) still goes; the mail server decides about those."""

    __tablename__ = "email_suppressions"
    __table_args__ = (
        CheckConstraint("email = lower(email)", name="email_lowercase"),
        UniqueConstraint("email"),
    )

    email: Mapped[str] = mapped_column(String(254))
    reason: Mapped[SuppressionReason] = mapped_column(
        str_enum(SuppressionReason, "suppression_reason")
    )
    detail: Mapped[str] = mapped_column(String(200), server_default="")


class CustomerNote(UUIDPrimaryKey, CreatedAt, Base):
    """Internal notes staff keep about a customer. Append-only: corrections are new notes."""

    __tablename__ = "customer_notes"
    __table_args__ = (Index("ix_customer_notes_customer_created", "customer_id", "created_at"),)

    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    author_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    body: Mapped[str] = mapped_column(String(2000))
