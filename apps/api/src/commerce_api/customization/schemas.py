"""Request and response models for customisation. Prices are integer paise; every input is
bounded and rejects unknown fields."""

import uuid
from datetime import date, datetime
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from commerce_api.catalog.public_schemas import PublicVariant
from commerce_api.catalog.schemas import HexColor, Label, Versioned
from commerce_api.db.enums import CustomizationKind
from commerce_api.domain.customization import (
    ColorConfig,
    DesignSpec,
    FontFamily,
    ImageConfig,
    TextConfig,
    Zone,
)

Code = Annotated[str, StringConstraints(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$", max_length=64)]
HelpText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
DesignName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
LeadDays = Annotated[int, Field(ge=0, le=365)]
# A design option can add at most ₹1,00,000; keeps a typo from pricing a scarf like a car.
Modifier = Annotated[int, Field(ge=0, le=100_000_00)]


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class _Out(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


# ---------------------------------------------------------------- shared option shape


class OptionRules(_Out):
    """The kind-specific rules of an option; only the one matching `kind` is set."""

    color: ColorConfig | None = None
    image: ImageConfig | None = None
    text: TextConfig | None = None


class Mockup(_Out):
    url: str
    width: int
    height: int


# ---------------------------------------------------------------- storefront: customizer


class PublicOptionValue(_Out):
    code: str
    label: str
    hex_color: str | None
    swatch_url: str | None
    font_family: str | None
    price_modifier_minor: int
    lead_time_modifier_days: int


class PublicOption(_Out):
    code: str
    kind: CustomizationKind
    label: str
    help_text: str | None
    is_required: bool
    rules: OptionRules
    price_modifier_minor: int
    lead_time_modifier_days: int
    values: list[PublicOptionValue]


class CustomizerOut(_Out):
    """Everything the storefront customizer needs for one product."""

    product_id: uuid.UUID
    name: str
    path: str
    currency: str
    price_minor: int
    lead_time_days: int
    variants: list[PublicVariant]
    front: Mockup
    back: Mockup | None
    zones: list[Zone]
    allow_custom_hex: bool
    min_upload_dpi: int
    max_upload_bytes: int
    options: list[PublicOption]


# ---------------------------------------------------------------- quotes


class QuoteIn(_In):
    product_id: uuid.UUID
    variant_id: uuid.UUID | None = None
    spec: DesignSpec


class QuoteLine(_Out):
    label: str
    amount_minor: int
    lead_time_days: int


class QuoteNote(_Out):
    """An issue (blocks saving and ordering) or a warning (shown, not blocking)."""

    option: str | None
    message: str


class QuoteOut(_Out):
    valid: bool
    currency: str
    base_minor: int
    lines: list[QuoteLine]
    total_minor: int
    production_days: int
    ships_by: date
    delivery_from: date
    delivery_to: date
    issues: list[QuoteNote]
    warnings: list[QuoteNote]


# ---------------------------------------------------------------- uploads and designs


class UploadOut(_Out):
    id: uuid.UUID
    # Short-lived signed URL of the screen-size rendition.
    preview_url: str
    width: int
    height: int
    format: str
    created_at: datetime


class DesignSave(_In):
    variant_id: uuid.UUID | None = None
    name: DesignName | None = None
    spec: DesignSpec


class DesignCreate(DesignSave):
    product_id: uuid.UUID


class DesignImage(_Out):
    upload_id: uuid.UUID
    preview_url: str
    width: int
    height: int


class DesignProduct(_Out):
    id: uuid.UUID
    name: str
    path: str


class DesignOut(_Out):
    id: uuid.UUID
    product: DesignProduct
    variant_id: uuid.UUID | None
    name: str | None
    spec: DesignSpec
    quote: QuoteOut
    images: list[DesignImage]
    share_token: str | None
    created_at: datetime
    updated_at: datetime


class DesignSummary(_Out):
    id: uuid.UUID
    product: DesignProduct
    name: str | None
    shared: bool
    updated_at: datetime


class SharedDesignOut(_Out):
    """A design opened from its share link: no owner, no ids beyond what the preview needs."""

    product: DesignProduct
    variant_id: uuid.UUID | None
    name: str | None
    spec: DesignSpec
    images: list[DesignImage]
    total_minor: int
    currency: str


class ShareOut(_Out):
    share_token: str | None


# ---------------------------------------------------------------- admin builder


class ValueAdminOut(_Out):
    id: uuid.UUID
    code: str
    label: str
    hex_color: str | None
    swatch_url: str | None
    font_family: str | None
    raw_material_id: uuid.UUID | None
    raw_material_quantity: int | None
    price_modifier_minor: int
    lead_time_modifier_days: int
    is_active: bool
    position: int
    updated_at: datetime


class OptionAdminOut(_Out):
    id: uuid.UUID
    kind: CustomizationKind
    code: str
    label: str
    help_text: str | None
    is_required: bool
    position: int
    rules: OptionRules
    price_modifier_minor: int
    lead_time_modifier_days: int
    values: list[ValueAdminOut]
    updated_at: datetime


class TemplateAdminOut(_Out):
    id: uuid.UUID
    product_id: uuid.UUID
    is_enabled: bool
    front: Mockup
    back: Mockup | None
    zones: list[Zone]
    allow_custom_hex: bool
    max_upload_bytes: int
    min_upload_dpi: int
    options: list[OptionAdminOut]
    updated_at: datetime


class CustomizationAdminOut(_Out):
    """The product's customisation, or `template: null` before its first mockup upload."""

    template: TemplateAdminOut | None


class TemplateUpdate(Versioned):
    is_enabled: bool | None = None
    zones: Annotated[list[Zone], Field(max_length=12)] | None = None
    allow_custom_hex: bool | None = None
    max_upload_bytes: Annotated[int, Field(ge=1024 * 1024, le=25 * 1024 * 1024)] | None = None
    min_upload_dpi: Annotated[int, Field(ge=72, le=1200)] | None = None
    remove_back: bool = False


def check_rules(kind: CustomizationKind, rules: OptionRules) -> None:
    given = {name for name in ("color", "image", "text") if getattr(rules, name) is not None}
    needed = {CustomizationKind.IMAGE: {"image"}, CustomizationKind.TEXT: {"text"}}.get(kind)
    allowed = needed or ({"color"} if kind is CustomizationKind.COLOR else set())
    if needed is not None and given != needed:
        msg = f"{kind.value} options need their `{next(iter(needed))}` rules"
        raise ValueError(msg)
    if not given <= allowed:
        msg = f"rules do not match a {kind.value} option"
        raise ValueError(msg)


class OptionCreate(_In):
    kind: CustomizationKind
    code: Code
    label: Label
    help_text: HelpText | None = None
    is_required: bool = False
    rules: OptionRules = OptionRules()
    price_modifier_minor: Modifier = 0
    lead_time_modifier_days: LeadDays = 0

    @model_validator(mode="after")
    def _rules_match_kind(self) -> Self:
        check_rules(self.kind, self.rules)
        return self


class OptionUpdate(Versioned):
    """`code` and `kind` are fixed once created: saved designs refer to them."""

    label: Label | None = None
    help_text: HelpText | None = None
    is_required: bool | None = None
    rules: OptionRules | None = None
    price_modifier_minor: Modifier | None = None
    lead_time_modifier_days: LeadDays | None = None


class ValueCreate(_In):
    code: Code
    label: Label
    hex_color: HexColor | None = None
    font_family: FontFamily | None = None
    raw_material_id: uuid.UUID | None = None
    raw_material_quantity: Annotated[int, Field(ge=1, le=100_000)] | None = None
    price_modifier_minor: Modifier = 0
    lead_time_modifier_days: LeadDays = 0
    is_active: bool = True

    @model_validator(mode="after")
    def _material_pair(self) -> Self:
        if (self.raw_material_id is None) != (self.raw_material_quantity is None):
            msg = "raw material and quantity go together"
            raise ValueError(msg)
        return self


class ValueUpdate(Versioned):
    label: Label | None = None
    hex_color: HexColor | None = None
    font_family: FontFamily | None = None
    raw_material_id: uuid.UUID | None = None
    raw_material_quantity: Annotated[int, Field(ge=1, le=100_000)] | None = None
    price_modifier_minor: Modifier | None = None
    lead_time_modifier_days: LeadDays | None = None
    is_active: bool | None = None


class Reorder(_In):
    ids: Annotated[list[uuid.UUID], Field(min_length=1, max_length=200)]
