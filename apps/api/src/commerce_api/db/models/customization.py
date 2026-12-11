import uuid

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from commerce_api.db.base import (
    Base,
    SoftDelete,
    Timestamps,
    UUIDPrimaryKey,
    hex_color,
    non_negative,
    slug,
    str_enum,
)
from commerce_api.db.enums import CustomizationKind
from commerce_api.domain.json import JsonArray, JsonObject


class CustomizationTemplate(UUIDPrimaryKey, Timestamps, Base):
    """Per-product customisation setup: mockups for the live preview and print/embroidery zones.
    `zones` is validated by `commerce_api.domain.customization.Zone`."""

    __tablename__ = "customization_templates"
    __table_args__ = (
        CheckConstraint("jsonb_typeof(zones) = 'array'", name="zones_is_array"),
        CheckConstraint(
            "mockup_width > 0 AND mockup_height > 0", name="mockup_dimensions_positive"
        ),
        CheckConstraint("max_upload_bytes BETWEEN 1 AND 26214400", name="max_upload_bytes_range"),
        CheckConstraint("min_upload_dpi BETWEEN 72 AND 1200", name="min_upload_dpi_range"),
    )

    product_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), unique=True
    )
    is_enabled: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    mockup_front_key: Mapped[str] = mapped_column(String(512))
    mockup_back_key: Mapped[str | None] = mapped_column(String(512))
    mockup_width: Mapped[int] = mapped_column(Integer)
    mockup_height: Mapped[int] = mapped_column(Integer)
    zones: Mapped[JsonArray] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    allow_custom_hex: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    max_upload_bytes: Mapped[int] = mapped_column(Integer, server_default=text("10485760"))
    min_upload_dpi: Mapped[int] = mapped_column(Integer, server_default=text("150"))

    options: Mapped[list["CustomizationOption"]] = relationship(
        back_populates="template", lazy="raise", order_by="CustomizationOption.position"
    )


class CustomizationOption(UUIDPrimaryKey, Timestamps, Base):
    """One customisation step (colour, material, image, text, font). `config` holds kind-specific
    rules, validated by `commerce_api.domain.customization.OptionConfig`."""

    __tablename__ = "customization_options"
    __table_args__ = (
        slug("code"),
        *non_negative("price_modifier_minor", "lead_time_modifier_days", "position"),
        CheckConstraint("jsonb_typeof(config) = 'object'", name="config_is_object"),
        UniqueConstraint("template_id", "code"),
    )

    template_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("customization_templates.id", ondelete="CASCADE")
    )
    kind: Mapped[CustomizationKind] = mapped_column(
        str_enum(CustomizationKind, "customization_kind")
    )
    code: Mapped[str] = mapped_column(String(64))
    label: Mapped[str] = mapped_column(String(80))
    help_text: Mapped[str | None] = mapped_column(String(300))
    is_required: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    position: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    config: Mapped[JsonObject] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    # Applied when the option is used at all (e.g. "add a monogram"); values add their own.
    price_modifier_minor: Mapped[int] = mapped_column(BigInteger, server_default=text("0"))
    lead_time_modifier_days: Mapped[int] = mapped_column(Integer, server_default=text("0"))

    template: Mapped[CustomizationTemplate] = relationship(back_populates="options", lazy="raise")
    values: Mapped[list["CustomizationOptionValue"]] = relationship(
        back_populates="option", lazy="raise", order_by="CustomizationOptionValue.position"
    )


class CustomizationOptionValue(UUIDPrimaryKey, Timestamps, Base):
    """A choice within an option: a colour, a material swatch, a font."""

    __tablename__ = "customization_option_values"
    __table_args__ = (
        slug("code"),
        hex_color("hex_color"),
        *non_negative("price_modifier_minor", "lead_time_modifier_days", "position"),
        CheckConstraint(
            "raw_material_quantity IS NULL OR raw_material_quantity > 0",
            name="raw_material_quantity_positive",
        ),
        CheckConstraint(
            "(raw_material_id IS NULL) = (raw_material_quantity IS NULL)",
            name="raw_material_with_quantity",
        ),
        UniqueConstraint("option_id", "code"),
    )

    option_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("customization_options.id", ondelete="CASCADE")
    )
    code: Mapped[str] = mapped_column(String(64))
    label: Mapped[str] = mapped_column(String(80))
    hex_color: Mapped[str | None] = mapped_column(String(7))
    swatch_image_key: Mapped[str | None] = mapped_column(String(512))
    font_family: Mapped[str | None] = mapped_column(String(100))
    # Raw material consumed per unit when this value is chosen (CP-8 deducts it).
    raw_material_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("raw_materials.id", ondelete="RESTRICT"), index=True
    )
    raw_material_quantity: Mapped[int | None] = mapped_column(Integer)
    price_modifier_minor: Mapped[int] = mapped_column(BigInteger, server_default=text("0"))
    lead_time_modifier_days: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    position: Mapped[int] = mapped_column(Integer, server_default=text("0"))

    option: Mapped[CustomizationOption] = relationship(back_populates="values", lazy="raise")


class Design(UUIDPrimaryKey, Timestamps, SoftDelete, Base):
    """A customer's design. `spec` is validated by `commerce_api.domain.customization.DesignSpec`
    and is copied into the order item snapshot at purchase."""

    __tablename__ = "designs"
    __table_args__ = (
        CheckConstraint("jsonb_typeof(spec) = 'object'", name="spec_is_object"),
        CheckConstraint("spec_version > 0", name="spec_version_positive"),
        CheckConstraint("user_id IS NOT NULL OR guest_token_hash IS NOT NULL", name="has_owner"),
        CheckConstraint(
            "guest_token_hash IS NULL OR octet_length(guest_token_hash) = 32",
            name="guest_token_hash_sha256",
        ),
    )

    # Owner: an account, or a guest session (SHA-256 of the guest cookie token).
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    guest_token_hash: Mapped[bytes | None] = mapped_column(LargeBinary, index=True)
    product_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("products.id", ondelete="RESTRICT"), index=True
    )
    template_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("customization_templates.id", ondelete="RESTRICT"), index=True
    )
    # The base the design is made on (size, colourway), when the product has variants.
    variant_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("product_variants.id", ondelete="RESTRICT"), index=True
    )
    name: Mapped[str | None] = mapped_column(String(120))
    spec: Mapped[JsonObject] = mapped_column(JSONB)
    spec_version: Mapped[int] = mapped_column(Integer, server_default=text("1"))
    preview_key: Mapped[str | None] = mapped_column(String(512))
    # Random, unguessable token for read-only share links; null = not shared.
    share_token: Mapped[str | None] = mapped_column(String(43), unique=True)


class CustomerUpload(UUIDPrimaryKey, Timestamps, SoftDelete, Base):
    """An image a customer uploaded for a design: scanned by ClamAV, then re-encoded, stored in
    the private uploads bucket under random keys and only ever served through signed URLs."""

    __tablename__ = "customer_uploads"
    __table_args__ = (
        CheckConstraint("user_id IS NOT NULL OR guest_token_hash IS NOT NULL", name="has_owner"),
        CheckConstraint(
            "guest_token_hash IS NULL OR octet_length(guest_token_hash) = 32",
            name="guest_token_hash_sha256",
        ),
        CheckConstraint("format IN ('jpeg', 'png', 'webp')", name="format_allowed"),
        CheckConstraint("width > 0 AND height > 0 AND byte_size > 0", name="dimensions_positive"),
        CheckConstraint("octet_length(sha256) = 32", name="sha256_length"),
    )

    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    guest_token_hash: Mapped[bytes | None] = mapped_column(LargeBinary, index=True)
    # Full resolution (print) and a screen-size rendition for the live preview.
    storage_key: Mapped[str] = mapped_column(String(512), unique=True)
    preview_key: Mapped[str] = mapped_column(String(512), unique=True)
    format: Mapped[str] = mapped_column(String(8))
    width: Mapped[int] = mapped_column(Integer)
    height: Mapped[int] = mapped_column(Integer)
    byte_size: Mapped[int] = mapped_column(Integer)
    # Of the stored (re-encoded) bytes; lets support match a file a customer sends again.
    sha256: Mapped[bytes] = mapped_column(LargeBinary)
