"""Request and response models for the catalog API. Inputs are strict, bounded and reject
unknown fields; money is integer minor units (paise)."""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from commerce_api.catalog.text import MAX_SOURCE_LENGTH
from commerce_api.db.enums import AttributeKind, MediaKind, ProductStatus

Slug = Annotated[str, StringConstraints(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$", max_length=120)]
ProductSlug = Annotated[str, StringConstraints(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$", max_length=160)]
Code = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]*$", max_length=64)]
ValueCode = Annotated[str, StringConstraints(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$", max_length=64)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
ProductName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
Markdown = Annotated[str, StringConstraints(max_length=MAX_SOURCE_LENGTH)]
PlainText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]
HexColor = Annotated[str, StringConstraints(pattern=r"^#[0-9A-Fa-f]{6}$")]
Sku = Annotated[str, StringConstraints(pattern=r"^[A-Z0-9][A-Z0-9-]{1,63}$")]
Minor = Annotated[int, Field(ge=0, le=100_000_000_00)]
AltText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
Position = Annotated[int, Field(ge=0, le=100_000)]
IdList = Annotated[list[uuid.UUID], Field(max_length=500)]


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class _Out(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Versioned(_In):
    """Optimistic concurrency: the `updated_at` the editor loaded. A stale value means someone
    else saved in between, and the update is refused instead of silently overwriting."""

    expected_updated_at: datetime


# ---------------------------------------------------------------- categories


class CategoryCreate(_In):
    parent_id: uuid.UUID | None = None
    slug: Slug
    name: Name
    description: PlainText = ""
    is_active: bool = True


class CategoryUpdate(Versioned):
    parent_id: uuid.UUID | None = None
    slug: Slug | None = None
    name: Name | None = None
    description: PlainText | None = None
    is_active: bool | None = None


class CategoryOut(_Out):
    id: uuid.UUID
    parent_id: uuid.UUID | None
    slug: str
    name: str
    description: str
    position: int
    is_active: bool
    product_count: int
    updated_at: datetime


class Reorder(_In):
    """The complete ordered list of sibling ids."""

    ids: Annotated[list[uuid.UUID], Field(min_length=1, max_length=500)]


class CategoryAttributeLink(_In):
    attribute_id: uuid.UUID
    is_required: bool = False


class CategoryAttributesIn(_In):
    attributes: Annotated[list[CategoryAttributeLink], Field(max_length=100)]


class CategoryAttributeOut(_Out):
    attribute_id: uuid.UUID
    code: str
    name: str
    kind: AttributeKind
    is_variant_axis: bool
    is_required: bool
    position: int


# ---------------------------------------------------------------- attributes


class AttributeValueIn(_In):
    code: ValueCode
    label: Label
    hex_color: HexColor | None = None


class AttributeValueUpdate(_In):
    label: Label | None = None
    hex_color: HexColor | None = None


class AttributeValueOut(_Out):
    id: uuid.UUID
    code: str
    label: str
    hex_color: str | None
    position: int


class AttributeCreate(_In):
    code: Code
    name: Label
    kind: AttributeKind
    is_variant_axis: bool = False
    is_filterable: bool = False
    unit: Annotated[str, StringConstraints(max_length=16)] | None = None

    @model_validator(mode="after")
    def _axis_needs_values(self) -> "AttributeCreate":
        if self.is_variant_axis and self.kind not in {AttributeKind.SELECT, AttributeKind.COLOR}:
            msg = "only select and color attributes can define variants"
            raise ValueError(msg)
        return self


class AttributeUpdate(Versioned):
    name: Label | None = None
    is_filterable: bool | None = None
    unit: Annotated[str, StringConstraints(max_length=16)] | None = None


class AttributeOut(_Out):
    id: uuid.UUID
    code: str
    name: str
    kind: AttributeKind
    is_variant_axis: bool
    is_filterable: bool
    unit: str | None
    values: list[AttributeValueOut]
    updated_at: datetime


# ---------------------------------------------------------------- products


class ProductCreate(_In):
    category_id: uuid.UUID
    slug: ProductSlug
    name: ProductName
    subtitle: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] | None = None
    description: Markdown = ""
    care_instructions: Markdown = ""
    size_guide: Markdown = ""
    base_price_minor: Minor
    compare_at_price_minor: Minor | None = None
    is_ready_stock: bool = True
    is_customizable: bool = False
    lead_time_days: Annotated[int, Field(ge=0, le=365)] = 0
    hsn_code: Annotated[str, StringConstraints(pattern=r"^[0-9]{4,8}$")] | None = None
    gst_rate_bps: Annotated[int, Field(ge=0, le=10_000)] = 0

    @model_validator(mode="after")
    def _consistent(self) -> "ProductCreate":
        _check_prices(self.base_price_minor, self.compare_at_price_minor)
        if not (self.is_ready_stock or self.is_customizable):
            msg = "a product must be sold ready-made, customised, or both"
            raise ValueError(msg)
        return self


def _check_prices(price: int | None, compare_at: int | None) -> None:
    if price is not None and compare_at is not None and compare_at <= price:
        msg = "the compare-at price must be higher than the price"
        raise ValueError(msg)


class ProductUpdate(Versioned):
    category_id: uuid.UUID | None = None
    slug: ProductSlug | None = None
    name: ProductName | None = None
    subtitle: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] | None = None
    description: Markdown | None = None
    care_instructions: Markdown | None = None
    size_guide: Markdown | None = None
    base_price_minor: Minor | None = None
    compare_at_price_minor: Minor | None = None
    is_ready_stock: bool | None = None
    is_customizable: bool | None = None
    lead_time_days: Annotated[int, Field(ge=0, le=365)] | None = None
    hsn_code: Annotated[str, StringConstraints(pattern=r"^[0-9]{4,8}$")] | None = None
    gst_rate_bps: Annotated[int, Field(ge=0, le=10_000)] | None = None


class StatusChange(Versioned):
    status: ProductStatus
    publish_at: datetime | None = None

    @model_validator(mode="after")
    def _schedule_needs_time(self) -> "StatusChange":
        if (self.status is ProductStatus.SCHEDULED) != (self.publish_at is not None):
            msg = "publish_at is required for, and only for, scheduled products"
            raise ValueError(msg)
        return self


class VariantOptionIn(_In):
    attribute_id: uuid.UUID
    value_id: uuid.UUID


class VariantCreate(_In):
    sku: Sku
    price_minor: Minor | None = None
    compare_at_price_minor: Minor | None = None
    weight_grams: Annotated[int, Field(gt=0, le=100_000)] | None = None
    is_active: bool = True
    options: Annotated[list[VariantOptionIn], Field(max_length=10)]

    @model_validator(mode="after")
    def _prices(self) -> "VariantCreate":
        _check_prices(self.price_minor, self.compare_at_price_minor)
        return self


class VariantUpdate(Versioned):
    sku: Sku | None = None
    price_minor: Minor | None = None
    compare_at_price_minor: Minor | None = None
    weight_grams: Annotated[int, Field(gt=0, le=100_000)] | None = None
    is_active: bool | None = None


class VariantOptionOut(_Out):
    attribute_id: uuid.UUID
    attribute_code: str
    value_id: uuid.UUID
    value_code: str
    label: str
    hex_color: str | None


class VariantOut(_Out):
    id: uuid.UUID
    sku: str
    price_minor: int | None
    compare_at_price_minor: int | None
    weight_grams: int | None
    position: int
    is_active: bool
    options: list[VariantOptionOut]
    updated_at: datetime


class ProductAttributeIn(_In):
    """Exactly one kind of value, matching the attribute's kind."""

    attribute_id: uuid.UUID
    value_ids: Annotated[list[uuid.UUID], Field(max_length=50)] = []
    text: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = None
    number: Annotated[float, Field(ge=-1e9, le=1e9, allow_inf_nan=False)] | None = None
    boolean: bool | None = None


class ProductAttributesIn(_In):
    attributes: Annotated[list[ProductAttributeIn], Field(max_length=100)]


class ProductAttributeOut(_Out):
    attribute_id: uuid.UUID
    code: str
    name: str
    kind: AttributeKind
    value_ids: list[uuid.UUID]
    labels: list[str]
    text: str | None
    number: float | None
    boolean: bool | None


class MediaOut(_Out):
    id: uuid.UUID
    kind: MediaKind
    url: str
    alt_text: str
    width: int
    height: int
    position: int
    variant_id: uuid.UUID | None


class MediaUpdate(_In):
    alt_text: AltText | None = None
    variant_id: uuid.UUID | None = None
    clear_variant: bool = False


class RelatedIn(_In):
    product_ids: Annotated[list[uuid.UUID], Field(max_length=12)]


class SeoIn(_In):
    meta_title: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] | None = (
        None
    )
    meta_description: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=320)] | None
    ) = None
    canonical_url: (
        Annotated[str, StringConstraints(pattern=r"^(/[^/\s][^\s]*|/|https://[^\s]+)$")] | None
    ) = None
    noindex: bool = False
    og_image_media_id: uuid.UUID | None = None


class SeoOut(_Out):
    meta_title: str | None
    meta_description: str | None
    canonical_url: str | None
    noindex: bool
    og_image_url: str | None


class ProductSummary(_Out):
    id: uuid.UUID
    slug: str
    name: str
    category_id: uuid.UUID
    category_name: str
    status: ProductStatus
    publish_at: datetime | None
    currency: str
    base_price_minor: int
    is_ready_stock: bool
    is_customizable: bool
    variant_count: int
    image_url: str | None
    updated_at: datetime


class ProductDetail(_Out):
    id: uuid.UUID
    category_id: uuid.UUID
    slug: str
    path: str
    name: str
    subtitle: str | None
    description: str
    care_instructions: str
    size_guide: str
    status: ProductStatus
    publish_at: datetime | None
    published_at: datetime | None
    currency: str
    base_price_minor: int
    compare_at_price_minor: int | None
    is_ready_stock: bool
    is_customizable: bool
    lead_time_days: int
    hsn_code: str | None
    gst_rate_bps: int
    variants: list[VariantOut]
    attributes: list[ProductAttributeOut]
    media: list[MediaOut]
    related: list[ProductSummary]
    seo: SeoOut
    updated_at: datetime


class ProductPage(_Out):
    items: list[ProductSummary]
    total: int
    page: int
    page_size: int


class PublishProblem(_Out):
    code: str
    detail: str


StatusFilter = Literal["draft", "scheduled", "published", "archived"]


class ProductFilters(_In):
    """Query string of the product list."""

    q: Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] | None = None
    category_id: uuid.UUID | None = None
    status: StatusFilter | None = None
    page: Annotated[int, Field(ge=1, le=10_000)] = 1
    page_size: Annotated[int, Field(ge=1, le=100)] = 25


# ---------------------------------------------------------------- storefront queries

FilterParam = Annotated[
    str,
    StringConstraints(pattern=r"^[a-z][a-z0-9_]*:[a-z0-9]+(-[a-z0-9]+)*$", max_length=130),
]
Sort = Literal["newest", "price_asc", "price_desc"]


class ListingQuery(_In):
    """Query string of a storefront category listing. `f` holds `attribute:value` codes,
    e.g. `f=colour:noir&f=material:silk`."""

    page: Annotated[int, Field(ge=1, le=500)] = 1
    f: Annotated[list[FilterParam], Field(max_length=20)] = []
    price_min: Minor | None = None
    price_max: Minor | None = None
    customizable: bool | None = None
    sort: Sort = "newest"


SearchText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=100)]
