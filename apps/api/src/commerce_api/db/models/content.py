import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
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
    non_negative,
    str_enum,
)
from commerce_api.db.enums import (
    BannerPlacement,
    PublishStatus,
    ReviewStatus,
    SeoEntityType,
    Theme,
)
from commerce_api.domain.json import JsonValue


class Review(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "reviews"
    __table_args__ = (
        CheckConstraint("rating BETWEEN 1 AND 5", name="rating_range"),
        UniqueConstraint("product_id", "user_id"),
        Index("ix_reviews_product_status", "product_id", "status"),
    )

    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"))
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    # Set when the reviewer bought the product ("verified purchase").
    order_item_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("order_items.id", ondelete="SET NULL"), index=True
    )
    rating: Mapped[int] = mapped_column(SmallInteger)
    title: Mapped[str] = mapped_column(String(120))
    body: Mapped[str] = mapped_column(String(5000))
    status: Mapped[ReviewStatus] = mapped_column(
        str_enum(ReviewStatus, "review_status"), server_default=ReviewStatus.PENDING.value
    )


class WishlistItem(CreatedAt, Base):
    __tablename__ = "wishlists"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), primary_key=True, index=True
    )


class CmsPage(UUIDPrimaryKey, Timestamps, SoftDelete, Base):
    """CMS pages and journal posts. `body` is Markdown source, served as typed rich-text nodes
    (raw HTML disabled, never sent as HTML: ADR 0017)."""

    __tablename__ = "cms_pages"
    __table_args__ = (
        CheckConstraint(
            "path ~ '^/[a-z0-9]+(-[a-z0-9]+)*(/[a-z0-9]+(-[a-z0-9]+)*)*$'", name="path_format"
        ),
        CheckConstraint(
            "status <> 'published' OR published_at IS NOT NULL", name="published_has_date"
        ),
        Index(
            "uq_cms_pages_path_live",
            "path",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    path: Mapped[str] = mapped_column(String(200))
    title: Mapped[str] = mapped_column(String(200))
    excerpt: Mapped[str] = mapped_column(String(500), server_default="")
    body: Mapped[str] = mapped_column(Text, server_default="")
    is_journal: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    status: Mapped[PublishStatus] = mapped_column(
        str_enum(PublishStatus, "publish_status"), server_default=PublishStatus.DRAFT.value
    )
    published_at: Mapped[datetime | None]


class Banner(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "banners"
    __table_args__ = (
        CheckConstraint(
            "ends_at IS NULL OR starts_at IS NULL OR ends_at > starts_at", name="window"
        ),
        CheckConstraint("image_key IS NULL OR image_alt IS NOT NULL", name="image_has_alt"),
        CheckConstraint("cta_url IS NULL OR cta_url ~ '^(/|https://)'", name="cta_url_safe_scheme"),
        *non_negative("position"),
        Index("ix_banners_placement_active", "placement", "is_active"),
    )

    placement: Mapped[BannerPlacement] = mapped_column(
        str_enum(BannerPlacement, "banner_placement")
    )
    title: Mapped[str] = mapped_column(String(160))
    subtitle: Mapped[str | None] = mapped_column(String(300))
    cta_label: Mapped[str | None] = mapped_column(String(40))
    cta_url: Mapped[str | None] = mapped_column(String(2048))
    image_key: Mapped[str | None] = mapped_column(String(512))
    image_alt: Mapped[str | None] = mapped_column(String(300))
    theme: Mapped[Theme] = mapped_column(str_enum(Theme, "theme"), server_default=Theme.IVORY.value)
    starts_at: Mapped[datetime | None]
    ends_at: Mapped[datetime | None]
    position: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))


class Redirect(UUIDPrimaryKey, Timestamps, Base):
    """Admin-managed redirects; also written automatically when a slug changes (CP-4)."""

    __tablename__ = "redirects"
    __table_args__ = (
        CheckConstraint("from_path ~ '^/[^/]'", name="from_path_relative"),
        # Same-site paths or https only: never javascript:, data: or protocol-relative URLs.
        CheckConstraint("to_path ~ '^(/[^/]|/$|https://)'", name="to_path_safe"),
        CheckConstraint("from_path <> to_path", name="not_self"),
        CheckConstraint("status_code IN (301, 302, 307, 308)", name="status_code_redirect"),
        *non_negative("hit_count"),
    )

    from_path: Mapped[str] = mapped_column(String(512), unique=True)
    to_path: Mapped[str] = mapped_column(String(2048))
    status_code: Mapped[int] = mapped_column(SmallInteger, server_default=text("301"))
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    hit_count: Mapped[int] = mapped_column(BigInteger, server_default=text("0"))


class SeoMeta(UUIDPrimaryKey, Timestamps, Base):
    """Per-entity SEO overrides. Polymorphic (entity_type, entity_id): no FK, so the API removes
    the row when the entity is deleted. `home` has no entity_id."""

    __tablename__ = "seo_meta"
    __table_args__ = (
        UniqueConstraint("entity_type", "entity_id", postgresql_nulls_not_distinct=True),
        CheckConstraint(
            "(entity_type = 'home') = (entity_id IS NULL)", name="entity_id_matches_type"
        ),
        CheckConstraint(
            "canonical_url IS NULL OR canonical_url ~ '^(/|https://)'", name="canonical_safe"
        ),
    )

    entity_type: Mapped[SeoEntityType] = mapped_column(str_enum(SeoEntityType, "seo_entity_type"))
    entity_id: Mapped[uuid.UUID | None]
    meta_title: Mapped[str | None] = mapped_column(String(120))
    meta_description: Mapped[str | None] = mapped_column(String(320))
    canonical_url: Mapped[str | None] = mapped_column(String(2048))
    og_image_key: Mapped[str | None] = mapped_column(String(512))
    noindex: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))


class Setting(Base):
    """Store settings (store info, shipping, tax). Secrets never live here: payment keys come
    from the secret store."""

    __tablename__ = "settings"
    __table_args__ = (CheckConstraint("key ~ '^[a-z][a-z0-9_.]*$'", name="key_format"),)

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[JsonValue] = mapped_column(JSONB)
    description: Mapped[str] = mapped_column(String(300), server_default="")
    updated_at: Mapped[datetime] = mapped_column(server_default=text("now()"))
    updated_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
