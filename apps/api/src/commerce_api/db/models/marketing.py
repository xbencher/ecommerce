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
from commerce_api.db.enums import HomepageSectionKind, PublishStatus, SubscriberStatus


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


class CustomerNote(UUIDPrimaryKey, CreatedAt, Base):
    """Internal notes staff keep about a customer. Append-only: corrections are new notes."""

    __tablename__ = "customer_notes"
    __table_args__ = (Index("ix_customer_notes_customer_created", "customer_id", "created_at"),)

    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    author_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    body: Mapped[str] = mapped_column(String(2000))
