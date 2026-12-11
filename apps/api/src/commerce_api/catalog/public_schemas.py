"""Storefront response models. Only what a shopper may see: no draft state, cost, HSN or audit
fields, and rich text arrives as sanitised HTML rather than Markdown source."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from commerce_api.catalog.schemas import SeoOut, VariantOptionOut


class _Public(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class NavCategory(_Public):
    id: uuid.UUID
    parent_id: uuid.UUID | None
    slug: str
    name: str
    path: str


class Navigation(_Public):
    categories: list[NavCategory]


class PublicImage(_Public):
    url: str
    alt: str
    width: int
    height: int
    variant_id: uuid.UUID | None


class ProductCard(_Public):
    id: uuid.UUID
    slug: str
    path: str
    name: str
    subtitle: str | None
    currency: str
    price_minor: int
    compare_at_price_minor: int | None
    is_customizable: bool
    image: PublicImage | None


class CategoryPage(_Public):
    category: NavCategory
    description: str
    children: list[NavCategory]
    products: list[ProductCard]
    total: int
    page: int
    page_size: int
    seo: SeoOut


class PublicVariant(_Public):
    id: uuid.UUID
    sku: str
    price_minor: int
    compare_at_price_minor: int | None
    options: list[VariantOptionOut]


class PublicAttribute(_Public):
    code: str
    name: str
    values: list[str]


class ProductPageOut(_Public):
    id: uuid.UUID
    slug: str
    path: str
    category: NavCategory
    name: str
    subtitle: str | None
    description_html: str
    care_html: str
    size_guide_html: str
    currency: str
    price_minor: int
    compare_at_price_minor: int | None
    is_ready_stock: bool
    is_customizable: bool
    lead_time_days: int
    variants: list[PublicVariant]
    attributes: list[PublicAttribute]
    images: list[PublicImage]
    related: list[ProductCard]
    seo: SeoOut
    published_at: datetime | None
    updated_at: datetime


class RedirectOut(_Public):
    to_path: str
    status_code: int
