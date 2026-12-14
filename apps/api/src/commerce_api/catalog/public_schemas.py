"""Storefront response models. Only what a shopper may see: no draft state, cost, HSN or audit
fields, and rich text arrives as a typed node tree rather than Markdown source."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

from commerce_api.catalog.schemas import SeoOut, VariantOptionOut
from commerce_api.catalog.text import RichNode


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


class CardOptionValue(_Public):
    label: str
    hex_color: str | None


class CardOption(_Public):
    """A variant axis (colour, size) and the values its available variants come in."""

    name: str
    kind: str
    values: list[CardOptionValue]


class ProductCard(_Public):
    id: uuid.UUID
    category_id: uuid.UUID
    slug: str
    path: str
    name: str
    subtitle: str | None
    currency: str
    # The lowest price of an available variant ("from ₹…" when `price_varies`).
    price_minor: int
    price_varies: bool
    compare_at_price_minor: int | None
    is_customizable: bool
    image: PublicImage | None
    # The next photo after the cover, shown on hover; None when there is only one.
    hover_image: PublicImage | None
    # Colour axes first, then the rest; values in their admin order.
    options: list[CardOption]


class FacetValue(_Public):
    code: str
    label: str
    hex_color: str | None
    count: int


class Facet(_Public):
    """A filterable attribute and the values present in a category, with product counts."""

    code: str
    name: str
    kind: str
    values: list[FacetValue]


class PriceBounds(_Public):
    min_minor: int
    max_minor: int


class CategoryPage(_Public):
    category: NavCategory
    # Root first, ending with the category itself.
    breadcrumbs: list[NavCategory]
    description: str
    children: list[NavCategory]
    products: list[ProductCard]
    total: int
    page: int
    page_size: int
    # Computed over the whole category (and its subcategories), before filters.
    facets: list[Facet]
    price_bounds: PriceBounds | None
    seo: SeoOut


class SearchPage(_Public):
    query: str
    products: list[ProductCard]
    total: int
    page: int
    page_size: int


class CategoryTile(_Public):
    category: NavCategory
    image: PublicImage | None
    product_count: int


class HomePage(_Public):
    categories: list[CategoryTile]
    new_arrivals: list[ProductCard]


class SitemapEntry(_Public):
    path: str
    updated_at: datetime
    images: list[str]


class SitemapIndex(_Public):
    categories: list[SitemapEntry]
    # Number of `/catalog/sitemap/products?page=` pages.
    product_pages: int


class SitemapProducts(_Public):
    entries: list[SitemapEntry]


class Rating(_Public):
    """Approved reviews only. Absent when there are none (no empty AggregateRating)."""

    average: float
    count: int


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
    breadcrumbs: list[NavCategory]
    name: str
    subtitle: str | None
    description: list[RichNode]
    care: list[RichNode]
    size_guide: list[RichNode]
    currency: str
    price_minor: int
    compare_at_price_minor: int | None
    is_ready_stock: bool
    is_customizable: bool
    lead_time_days: int
    variants: list[PublicVariant]
    attributes: list[PublicAttribute]
    images: list[PublicImage]
    # The photo for social share cards, as JPEG or PNG: the SEO-chosen photo, else the first.
    card_image_url: str | None
    related: list[ProductCard]
    rating: Rating | None
    seo: SeoOut
    published_at: datetime | None
    updated_at: datetime


class RedirectOut(_Public):
    to_path: str
    status_code: int


class PathStatus(_Public):
    """What the storefront should answer for a path before rendering it (ADR 0019)."""

    kind: Literal["page", "redirect", "missing"]
    # Redirects only: the site-relative target and the status the admin chose for it.
    location: str | None = None
    status_code: Literal[301, 302, 307, 308] | None = None
