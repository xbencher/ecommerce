import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Computed,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql.naming import conv

from commerce_api.db.base import (
    Base,
    SoftDelete,
    Timestamps,
    UUIDPrimaryKey,
    currency_code,
    hex_color,
    non_negative,
    slug,
    str_enum,
)
from commerce_api.db.enums import AttributeKind, MaterialUnit, MediaKind, ProductStatus


class Category(UUIDPrimaryKey, Timestamps, SoftDelete, Base):
    """Nested categories (adjacency list). New categories are rows, never code changes."""

    __tablename__ = "categories"
    __table_args__ = (
        slug(),
        CheckConstraint("parent_id IS NULL OR parent_id <> id", name="not_own_parent"),
        Index(
            "uq_categories_slug_live",
            "slug",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("categories.id", ondelete="RESTRICT"), index=True
    )
    slug: Mapped[str] = mapped_column(String(120))
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, server_default="")
    position: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))


class Attribute(UUIDPrimaryKey, Timestamps, Base):
    """Admin-defined attribute (colour, size, material…). `is_variant_axis` attributes define
    sellable variants; the rest describe the product."""

    __tablename__ = "attributes"
    __table_args__ = (CheckConstraint("code ~ '^[a-z][a-z0-9_]*$'", name="code_format"),)

    code: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(80))
    kind: Mapped[AttributeKind] = mapped_column(str_enum(AttributeKind, "attribute_kind"))
    is_variant_axis: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    is_filterable: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    unit: Mapped[str | None] = mapped_column(String(16))


class AttributeValue(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "attribute_values"
    __table_args__ = (
        slug("code"),
        hex_color("hex_color"),
        UniqueConstraint("attribute_id", "code"),
        # Target of the composite FKs that pin a value to its attribute.
        UniqueConstraint("attribute_id", "id", name="uq_attribute_values_attribute_id_id"),
    )

    attribute_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("attributes.id", ondelete="CASCADE"))
    code: Mapped[str] = mapped_column(String(64))
    label: Mapped[str] = mapped_column(String(80))
    hex_color: Mapped[str | None] = mapped_column(String(7))
    position: Mapped[int] = mapped_column(Integer, server_default=text("0"))


class CategoryAttribute(Base):
    __tablename__ = "category_attributes"

    category_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("categories.id", ondelete="CASCADE"), primary_key=True
    )
    attribute_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("attributes.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    is_required: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    position: Mapped[int] = mapped_column(Integer, server_default=text("0"))


class Product(UUIDPrimaryKey, Timestamps, SoftDelete, Base):
    """A product sold ready-made (variants + stock), customised, or both. Prices are
    integer minor units, GST-inclusive (ADR 0009)."""

    __tablename__ = "products"
    __table_args__ = (
        slug(),
        currency_code(),
        *non_negative("base_price_minor", "lead_time_days"),
        CheckConstraint(
            "compare_at_price_minor IS NULL OR compare_at_price_minor > base_price_minor",
            name="compare_at_above_price",
        ),
        CheckConstraint("gst_rate_bps BETWEEN 0 AND 10000", name="gst_rate_bps_range"),
        CheckConstraint("hsn_code IS NULL OR hsn_code ~ '^[0-9]{4,8}$'", name="hsn_code_format"),
        CheckConstraint(
            "status <> 'scheduled' OR publish_at IS NOT NULL", name="scheduled_has_publish_at"
        ),
        CheckConstraint("is_ready_stock OR is_customizable", name="sellable_somehow"),
        Index(
            "uq_products_slug_live",
            "slug",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index("ix_products_category_status", "category_id", "status"),
        Index("ix_products_search_vector", "search_vector", postgresql_using="gin"),
        Index(
            "ix_products_name_trgm",
            "name",
            postgresql_using="gin",
            postgresql_ops={"name": "extensions.gin_trgm_ops"},
        ),
    )

    category_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("categories.id", ondelete="RESTRICT"))
    slug: Mapped[str] = mapped_column(String(160))
    name: Mapped[str] = mapped_column(String(200))
    subtitle: Mapped[str | None] = mapped_column(String(200))
    # Sanitised rich text (allowlist HTML, CP-4).
    description: Mapped[str] = mapped_column(Text, server_default="")
    care_instructions: Mapped[str] = mapped_column(Text, server_default="")
    size_guide: Mapped[str] = mapped_column(Text, server_default="")
    status: Mapped[ProductStatus] = mapped_column(
        str_enum(ProductStatus, "product_status"), server_default=ProductStatus.DRAFT.value
    )
    publish_at: Mapped[datetime | None]
    published_at: Mapped[datetime | None]
    currency: Mapped[str] = mapped_column(String(3), server_default="INR")
    base_price_minor: Mapped[int] = mapped_column(BigInteger)
    compare_at_price_minor: Mapped[int | None] = mapped_column(BigInteger)
    is_ready_stock: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    is_customizable: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    # Production time for made-to-order pieces before option modifiers.
    lead_time_days: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    hsn_code: Mapped[str | None] = mapped_column(String(8))
    gst_rate_bps: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    # Maintained by Postgres (migration 0004); never loaded unless a query asks for it.
    search_vector: Mapped[str] = mapped_column(
        TSVECTOR,
        Computed(
            "setweight(to_tsvector('english'::regconfig, name), 'A') || "
            "setweight(to_tsvector('english'::regconfig, coalesce(subtitle, '')), 'B') || "
            "setweight(to_tsvector('english'::regconfig, description), 'C')",
            persisted=True,
        ),
        deferred=True,
    )

    variants: Mapped[list["ProductVariant"]] = relationship(
        back_populates="product", lazy="raise", order_by="ProductVariant.position"
    )


class ProductAttributeValue(UUIDPrimaryKey, Base):
    """Descriptive (non-variant) attribute values of a product: material, hardware, origin…"""

    __tablename__ = "product_attribute_values"
    __table_args__ = (
        CheckConstraint(
            "num_nonnulls(attribute_value_id, text_value, number_value, boolean_value) = 1",
            name="exactly_one_value",
        ),
        ForeignKeyConstraint(
            ["attribute_id", "attribute_value_id"],
            ["attribute_values.attribute_id", "attribute_values.id"],
            ondelete="CASCADE",
            # Explicit: the generated name exceeds Postgres's 63-character limit.
            name=conv("fk_product_attribute_values_attribute_value"),
        ),
        # One free-form value per (product, attribute); multi-select repeats with distinct values.
        UniqueConstraint(
            "product_id",
            "attribute_id",
            "attribute_value_id",
            postgresql_nulls_not_distinct=True,
            name=conv("uq_product_attribute_values_value"),
        ),
    )

    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"))
    attribute_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("attributes.id", ondelete="CASCADE"), index=True
    )
    attribute_value_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    text_value: Mapped[str | None] = mapped_column(String(500))
    number_value: Mapped[float | None] = mapped_column(Numeric(12, 3, asdecimal=False))
    boolean_value: Mapped[bool | None] = mapped_column(Boolean)


class ProductVariant(UUIDPrimaryKey, Timestamps, SoftDelete, Base):
    __tablename__ = "product_variants"
    __table_args__ = (
        *non_negative("position"),
        CheckConstraint("price_minor IS NULL OR price_minor >= 0", name="price_minor_nonneg"),
        CheckConstraint(
            "compare_at_price_minor IS NULL OR compare_at_price_minor >= 0",
            name="compare_at_price_minor_nonneg",
        ),
        CheckConstraint("weight_grams IS NULL OR weight_grams > 0", name="weight_grams_positive"),
        CheckConstraint("sku ~ '^[A-Z0-9][A-Z0-9-]{1,63}$'", name="sku_format"),
    )

    product_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), index=True
    )
    sku: Mapped[str] = mapped_column(String(64), unique=True)
    # Null = inherit the product's base price.
    price_minor: Mapped[int | None] = mapped_column(BigInteger)
    compare_at_price_minor: Mapped[int | None] = mapped_column(BigInteger)
    weight_grams: Mapped[int | None] = mapped_column(Integer)
    position: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))

    product: Mapped[Product] = relationship(back_populates="variants", lazy="raise")


class VariantOption(Base):
    """The variant-axis values (colour = Noir, size = 90 cm) that identify a variant.
    The composite FK guarantees the value belongs to the attribute, and the PK allows one
    value per attribute per variant."""

    __tablename__ = "variant_options"
    __table_args__ = (
        ForeignKeyConstraint(
            ["attribute_id", "attribute_value_id"],
            ["attribute_values.attribute_id", "attribute_values.id"],
            ondelete="RESTRICT",
            name=conv("fk_variant_options_attribute_value"),
        ),
    )

    variant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("product_variants.id", ondelete="CASCADE"), primary_key=True
    )
    attribute_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("attributes.id", ondelete="RESTRICT"), primary_key=True, index=True
    )
    attribute_value_id: Mapped[uuid.UUID] = mapped_column(index=True)


class ProductMedia(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "product_media"
    __table_args__ = (
        CheckConstraint("width > 0 AND height > 0", name="dimensions_positive"),
        *non_negative("position"),
        Index("ix_product_media_product_position", "product_id", "position"),
    )

    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"))
    variant_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("product_variants.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[MediaKind] = mapped_column(str_enum(MediaKind, "media_kind"))
    # Object key in the public media bucket (R2, CP-4); never a client-supplied URL.
    storage_key: Mapped[str] = mapped_column(String(512), unique=True)
    # JPEG copy of a WebP photo for social share cards (null for JPEG and PNG photos).
    card_key: Mapped[str | None] = mapped_column(String(512), unique=True)
    # Required: every product image needs a text alternative.
    alt_text: Mapped[str] = mapped_column(String(300))
    width: Mapped[int] = mapped_column(Integer)
    height: Mapped[int] = mapped_column(Integer)
    position: Mapped[int] = mapped_column(Integer, server_default=text("0"))


class ProductRelation(Base):
    """Curated "you may also like" links."""

    __tablename__ = "product_relations"
    __table_args__ = (
        CheckConstraint("product_id <> related_product_id", name="not_self"),
        *non_negative("position"),
    )

    product_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), primary_key=True
    )
    related_product_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    position: Mapped[int] = mapped_column(Integer, server_default=text("0"))


class RawMaterial(UUIDPrimaryKey, Timestamps, SoftDelete, Base):
    """Materials consumed by made-to-order production (silk twill by the metre, leather hides…)."""

    __tablename__ = "raw_materials"
    __table_args__ = (slug("code"),)

    code: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    unit: Mapped[MaterialUnit] = mapped_column(str_enum(MaterialUnit, "material_unit"))
