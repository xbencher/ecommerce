"""Storefront reads: navigation, home, category listings (filters, facets, sorting), search,
product pages, sitemap data and redirect lookup.

Everything here is visible-only (published, or scheduled with its time come, in an active
category whose ancestors are all active) and cached in Redis under tags that the admin
services invalidate on every change. Every product change invalidates its category's tag, so
anything that lists products from many categories (home, search-free sitemaps) depends on the
tags of every shown category.
"""

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Final

from sqlalchemy import (
    ColumnElement,
    Select,
    UnaryExpression,
    and_,
    func,
    literal,
    or_,
    select,
    union,
)
from sqlalchemy.ext.asyncio import AsyncSession

from commerce_api.catalog.cache import cached
from commerce_api.catalog.common import (
    CATALOG_TAG,
    LISTINGS_TAG,
    NAV_TAG,
    REDIRECTS_TAG,
    category_path,
    category_tag,
    product_path,
    product_tag,
    visible_product,
)
from commerce_api.catalog.problems import (
    CATEGORY_NOT_FOUND,
    PRODUCT_NOT_FOUND,
    REDIRECT_NOT_FOUND,
)
from commerce_api.catalog.products import attributes_out, related_ids, variants_out
from commerce_api.catalog.public_schemas import (
    CardOption,
    CardOptionValue,
    CategoryPage,
    CategoryTile,
    Facet,
    FacetValue,
    HomePage,
    NavCategory,
    Navigation,
    PriceBounds,
    ProductCard,
    ProductPageOut,
    PublicAttribute,
    PublicImage,
    PublicVariant,
    Rating,
    RedirectOut,
    SearchPage,
    SitemapEntry,
    SitemapIndex,
    SitemapProducts,
)
from commerce_api.catalog.schemas import ListingQuery, ProductAttributeOut, SeoOut, Sort
from commerce_api.catalog.seo import get_seo
from commerce_api.catalog.text import rich_text
from commerce_api.db.enums import AttributeKind, MediaKind, ReviewStatus, SeoEntityType
from commerce_api.db.models import (
    Attribute,
    AttributeValue,
    Category,
    Product,
    ProductAttributeValue,
    ProductMedia,
    ProductVariant,
    Redirect,
    Review,
    VariantOption,
)
from commerce_api.media.storage import ObjectStorage
from commerce_api.resources import Resources

PAGE_SIZE: Final = 24
MAX_PAGE: Final = 500
SEARCH_MAX_PAGE: Final = 20
NEW_ARRIVALS: Final = 8
SITEMAP_PAGE_SIZE: Final = 5_000
# Trigram similarity needed for a name to match a misspelt query.
_FUZZY: Final = 0.3
# Catalog-wide pages: any product change (LISTINGS_TAG) or category change (NAV_TAG).
_WIDE: Final = [CATALOG_TAG, NAV_TAG, LISTINGS_TAG]
_VALUED: Final = (AttributeKind.SELECT, AttributeKind.MULTISELECT, AttributeKind.COLOR)


# ---------------------------------------------------------------- categories


@dataclass(frozen=True, slots=True)
class Shown:
    """Active categories reachable through active ancestors, in display order."""

    by_id: dict[uuid.UUID, Category]

    def by_slug(self, slug: str) -> Category | None:
        return next((c for c in self.by_id.values() if c.slug == slug), None)

    def trail(self, category: Category) -> list[Category]:
        """Root first, ending with `category`."""
        trail: list[Category] = []
        cursor: Category | None = category
        while cursor is not None:
            trail.append(cursor)
            cursor = self.by_id.get(cursor.parent_id) if cursor.parent_id else None
        return trail[::-1]

    def subtree(self, root: Category) -> set[uuid.UUID]:
        found = {root.id}
        changed = True
        while changed:
            more = {c.id for c in self.by_id.values() if c.parent_id in found} - found
            found |= more
            changed = bool(more)
        return found


@dataclass(slots=True)
class _Scope:
    """Categories a cached response depends on, collected while it is loaded (tags are only
    asked for after a load)."""

    categories: set[uuid.UUID] = field(default_factory=set)

    def add(self, *ids: uuid.UUID) -> None:
        self.categories.update(ids)

    def tags(self) -> list[str]:
        return [CATALOG_TAG, NAV_TAG, *(category_tag(i) for i in sorted(self.categories))]


async def _shown(db: AsyncSession) -> Shown:
    rows = list(
        await db.scalars(
            select(Category)
            .where(Category.deleted_at.is_(None), Category.is_active)
            .order_by(Category.position, Category.name)
        )
    )
    by_id = {c.id: c for c in rows}

    def reachable(category: Category) -> bool:
        cursor: Category | None = category
        while cursor is not None and cursor.parent_id is not None:
            cursor = by_id.get(cursor.parent_id)
        return cursor is not None

    return Shown({c.id: c for c in rows if reachable(c)})


def _nav(category: Category) -> NavCategory:
    return NavCategory(
        id=category.id,
        parent_id=category.parent_id,
        slug=category.slug,
        name=category.name,
        path=category_path(category),
    )


async def navigation(db: AsyncSession, resources: Resources) -> Navigation:
    async def load() -> Navigation:
        shown = await _shown(db)
        return Navigation(categories=[_nav(c) for c in shown.by_id.values()])

    return await cached(resources.redis, "nav", Navigation, load, lambda _: [NAV_TAG])


# ---------------------------------------------------------------- product cards


def _live_variant() -> ColumnElement[bool]:
    return and_(ProductVariant.deleted_at.is_(None), ProductVariant.is_active)


def from_price() -> ColumnElement[int]:
    """The lowest price an available variant sells at (the product price when it has none)."""
    lowest = (
        select(func.min(func.coalesce(ProductVariant.price_minor, Product.base_price_minor)))
        .where(ProductVariant.product_id == Product.id, _live_variant())
        .correlate(Product)
        .scalar_subquery()
    )
    return func.coalesce(lowest, Product.base_price_minor)


def _card_image(storage: ObjectStorage, media: list[ProductMedia], seo: SeoOut) -> str | None:
    """The share-card photo: the one SEO chose (else the first), as JPEG or PNG. A WebP photo
    uses its JPEG copy; until the worker has made one, the card is typographic."""
    chosen = next(
        (m for m in media if storage.public_url(m.storage_key) == seo.og_image_url),
        media[0] if media else None,
    )
    if chosen is None:
        return None
    if chosen.card_key is not None:
        return storage.public_url(chosen.card_key)
    if chosen.storage_key.endswith((".jpg", ".png")):
        return storage.public_url(chosen.storage_key)
    return None


def _image(storage: ObjectStorage, media: ProductMedia | None) -> PublicImage | None:
    if media is None:
        return None
    return PublicImage(
        url=storage.public_url(media.storage_key),
        alt=media.alt_text,
        width=media.width,
        height=media.height,
        variant_id=media.variant_id,
    )


async def _covers(db: AsyncSession, product_ids: list[uuid.UUID]) -> dict[uuid.UUID, ProductMedia]:
    covers: dict[uuid.UUID, ProductMedia] = {}
    media = await db.scalars(
        select(ProductMedia)
        .where(ProductMedia.product_id.in_(product_ids))
        .order_by(ProductMedia.product_id, ProductMedia.position)
    )
    for m in media:
        covers.setdefault(m.product_id, m)
    return covers


async def _hover_images(
    db: AsyncSession, covers: dict[uuid.UUID, ProductMedia]
) -> dict[uuid.UUID, ProductMedia]:
    """Each product's first photo after its cover (videos never play on a card)."""
    hovers: dict[uuid.UUID, ProductMedia] = {}
    if not covers:
        return hovers
    media = await db.scalars(
        select(ProductMedia)
        .where(ProductMedia.product_id.in_(covers), ProductMedia.kind == MediaKind.IMAGE)
        .order_by(ProductMedia.product_id, ProductMedia.position)
    )
    for m in media:
        if m.id != covers[m.product_id].id:
            hovers.setdefault(m.product_id, m)
    return hovers


async def _card_options(
    db: AsyncSession, product_ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[CardOption]]:
    """The variant axes of each product, with the values its available variants come in."""
    rows = await db.execute(
        select(
            ProductVariant.product_id,
            Attribute.id,
            Attribute.name,
            Attribute.kind,
            AttributeValue.id,
            AttributeValue.label,
            AttributeValue.hex_color,
        )
        .join(VariantOption, VariantOption.variant_id == ProductVariant.id)
        .join(Attribute, Attribute.id == VariantOption.attribute_id)
        .join(AttributeValue, AttributeValue.id == VariantOption.attribute_value_id)
        .where(ProductVariant.product_id.in_(product_ids), _live_variant())
        .order_by(
            ProductVariant.product_id,
            # Colour first, then the other axes by name; values in their admin order.
            Attribute.kind != AttributeKind.COLOR,
            Attribute.name,
            Attribute.id,
            AttributeValue.position,
            AttributeValue.label,
        )
    )
    # product -> attribute -> (name, kind, values); several variants share a value.
    axes: dict[uuid.UUID, dict[uuid.UUID, tuple[str, AttributeKind, list[CardOptionValue]]]] = {}
    seen: set[tuple[uuid.UUID, uuid.UUID]] = set()
    for product_id, attribute_id, name, kind, value_id, label, hex_color in rows:
        if (product_id, value_id) in seen:
            continue
        seen.add((product_id, value_id))
        axis = axes.setdefault(product_id, {}).setdefault(attribute_id, (name, kind, []))
        axis[2].append(CardOptionValue(label=label, hex_color=hex_color))
    return {
        product_id: [
            CardOption(name=name, kind=kind.value, values=values)
            for name, kind, values in by_attribute.values()
        ]
        for product_id, by_attribute in axes.items()
    }


async def _price_ranges(
    db: AsyncSession, products: list[Product]
) -> dict[uuid.UUID, tuple[int, int]]:
    base = {p.id: p.base_price_minor for p in products}
    ranges: dict[uuid.UUID, tuple[int, int]] = {}
    rows = await db.execute(
        select(ProductVariant.product_id, ProductVariant.price_minor).where(
            ProductVariant.product_id.in_(base), _live_variant()
        )
    )
    for product_id, price in rows:
        value = base[product_id] if price is None else price
        low, high = ranges.get(product_id, (value, value))
        ranges[product_id] = (min(low, value), max(high, value))
    return ranges


async def _cards(
    db: AsyncSession, storage: ObjectStorage, shown: Shown, products: list[Product]
) -> list[ProductCard]:
    if not products:
        return []
    ids = [p.id for p in products]
    covers = await _covers(db, ids)
    hovers = await _hover_images(db, covers)
    options = await _card_options(db, ids)
    ranges = await _price_ranges(db, products)
    cards: list[ProductCard] = []
    for product in products:
        low, high = ranges.get(product.id, (product.base_price_minor, product.base_price_minor))
        cards.append(
            ProductCard(
                id=product.id,
                category_id=product.category_id,
                slug=product.slug,
                path=product_path(shown.by_id[product.category_id], product),
                name=product.name,
                subtitle=product.subtitle,
                currency=product.currency,
                price_minor=low,
                price_varies=low != high,
                compare_at_price_minor=product.compare_at_price_minor,
                is_customizable=product.is_customizable,
                image=_image(storage, covers.get(product.id)),
                hover_image=_image(storage, hovers.get(product.id)),
                options=options.get(product.id, []),
            )
        )
    return cards


def _visible_in(
    shown: Shown, categories: set[uuid.UUID] | None = None
) -> list[ColumnElement[bool]]:
    return [visible_product(), Product.category_id.in_(categories or set(shown.by_id))]


async def cards_in_order(
    db: AsyncSession, storage: ObjectStorage, product_ids: list[uuid.UUID]
) -> list[ProductCard]:
    """Cards for the visible products among these ids, in the order given (curated lists)."""
    if not product_ids:
        return []
    shown = await _shown(db)
    visible = {
        p.id: p
        for p in await db.scalars(
            select(Product).where(Product.id.in_(product_ids), *_visible_in(shown))
        )
    }
    ordered = [visible[i] for i in product_ids if i in visible]
    return await _cards(db, storage, shown, ordered)


Order = UnaryExpression[datetime] | UnaryExpression[int] | UnaryExpression[uuid.UUID]


def _newest() -> list[Order]:
    return [func.coalesce(Product.published_at, Product.created_at).desc(), Product.id.asc()]


# ---------------------------------------------------------------- listing filters


@dataclass(frozen=True, slots=True)
class Listing:
    """A category listing request. `filters` are (attribute code, value code) pairs: values
    of one attribute are alternatives (OR), different attributes all apply (AND)."""

    filters: frozenset[tuple[str, str]] = frozenset()
    price_min: int | None = None
    price_max: int | None = None
    customizable: bool | None = None
    sort: Sort = "newest"
    page: int = 1

    @classmethod
    def of(cls, query: ListingQuery) -> "Listing":
        return cls(
            filters=frozenset(
                (attribute, value)
                for attribute, _, value in (item.partition(":") for item in query.f)
            ),
            price_min=query.price_min,
            price_max=query.price_max,
            customizable=query.customizable,
            sort=query.sort,
            page=query.page,
        )

    def cache_key(self) -> str:
        parts = [
            ",".join(f"{a}:{v}" for a, v in sorted(self.filters)),
            str(self.price_min),
            str(self.price_max),
            str(self.customizable),
            self.sort,
            str(self.page),
        ]
        return "|".join(parts)


async def _filter_conditions(db: AsyncSession, listing: Listing) -> list[ColumnElement[bool]]:
    """Unknown or non-filterable codes are ignored, so a stale bookmarked URL still lists."""
    conditions: list[ColumnElement[bool]] = []
    if listing.filters:
        wanted = {f"{a}:{v}" for a, v in listing.filters}
        rows = await db.execute(
            select(AttributeValue.attribute_id, AttributeValue.id)
            .join(Attribute, Attribute.id == AttributeValue.attribute_id)
            .where(
                Attribute.is_filterable,
                (Attribute.code + literal(":") + AttributeValue.code).in_(wanted),
            )
        )
        by_attribute: dict[uuid.UUID, set[uuid.UUID]] = {}
        for attribute_id, value_id in rows:
            by_attribute.setdefault(attribute_id, set()).add(value_id)
        for value_ids in by_attribute.values():
            described = select(ProductAttributeValue.product_id).where(
                ProductAttributeValue.attribute_value_id.in_(value_ids)
            )
            offered = (
                select(ProductVariant.product_id)
                .join(VariantOption, VariantOption.variant_id == ProductVariant.id)
                .where(VariantOption.attribute_value_id.in_(value_ids), _live_variant())
            )
            conditions.append(Product.id.in_(union(described, offered)))
    price = from_price()
    if listing.price_min is not None:
        conditions.append(price >= listing.price_min)
    if listing.price_max is not None:
        conditions.append(price <= listing.price_max)
    if listing.customizable is not None:
        conditions.append(Product.is_customizable.is_(listing.customizable))
    return conditions


def _ordering(sort: Sort) -> list[Order]:
    match sort:
        case "price_asc":
            return [from_price().asc(), *_newest()]
        case "price_desc":
            return [from_price().desc(), *_newest()]
        case "newest":
            return _newest()


async def _facets(db: AsyncSession, products: Select[uuid.UUID]) -> list[Facet]:
    """Filterable values present on the listed products (descriptive attributes and variant
    options), with how many products carry each."""
    described = select(
        ProductAttributeValue.attribute_value_id.label("value_id"), ProductAttributeValue.product_id
    ).where(ProductAttributeValue.product_id.in_(products))
    offered = (
        select(VariantOption.attribute_value_id.label("value_id"), ProductVariant.product_id)
        .join(ProductVariant, ProductVariant.id == VariantOption.variant_id)
        .where(ProductVariant.product_id.in_(products), _live_variant())
    )
    pairs = union(described, offered).subquery()
    rows = await db.execute(
        select(Attribute, AttributeValue, func.count(func.distinct(pairs.c.product_id)))
        .join(AttributeValue, AttributeValue.id == pairs.c.value_id)
        .join(Attribute, Attribute.id == AttributeValue.attribute_id)
        .where(Attribute.is_filterable, Attribute.kind.in_(_VALUED))
        .group_by(Attribute.id, AttributeValue.id)
        .order_by(Attribute.name, AttributeValue.position, AttributeValue.label)
    )
    facets: dict[uuid.UUID, tuple[Attribute, list[FacetValue]]] = {}
    for attribute, value, count in rows:
        _, values = facets.setdefault(attribute.id, (attribute, []))
        values.append(
            FacetValue(code=value.code, label=value.label, hex_color=value.hex_color, count=count)
        )
    return [
        Facet(code=a.code, name=a.name, kind=a.kind.value, values=values)
        for a, values in facets.values()
    ]


async def category_page(
    db: AsyncSession, resources: Resources, slug: str, listing: Listing
) -> CategoryPage:
    scope = _Scope()

    async def load() -> CategoryPage:
        shown = await _shown(db)
        category = shown.by_slug(slug)
        if category is None:
            raise CATEGORY_NOT_FOUND.error()
        subtree = shown.subtree(category)
        # The page lists products of every subcategory, and every product change expires its
        # own category's tag; ancestors appear in the breadcrumbs.
        scope.add(*subtree, *(c.id for c in shown.trail(category)))
        in_category = _visible_in(shown, subtree)
        filtered = [*in_category, *await _filter_conditions(db, listing)]
        total = await db.scalar(select(func.count()).select_from(Product).where(*filtered))
        products = list(
            await db.scalars(
                select(Product)
                .where(*filtered)
                .order_by(*_ordering(listing.sort))
                .offset((listing.page - 1) * PAGE_SIZE)
                .limit(PAGE_SIZE)
            )
        )
        price = from_price()
        row = (await db.execute(select(func.min(price), func.max(price)).where(*in_category))).one()
        # min()/max() are NULL for an empty category, whatever the column type says.
        low: int | None = row[0]
        high: int | None = row[1]
        return CategoryPage(
            category=_nav(category),
            breadcrumbs=[_nav(c) for c in shown.trail(category)],
            description=category.description,
            children=[_nav(c) for c in shown.by_id.values() if c.parent_id == category.id],
            products=await _cards(db, resources.storage, shown, products),
            total=total or 0,
            page=listing.page,
            page_size=PAGE_SIZE,
            facets=await _facets(db, select(Product.id).where(*in_category)),
            price_bounds=None
            if low is None or high is None
            else PriceBounds(min_minor=low, max_minor=high),
            seo=await get_seo(db, resources.storage, SeoEntityType.CATEGORY, category.id),
        )

    return await cached(
        resources.redis,
        f"category:{slug}:{listing.cache_key()}",
        CategoryPage,
        load,
        lambda _: scope.tags(),
    )


# ---------------------------------------------------------------- search


async def search(db: AsyncSession, resources: Resources, query: str, page: int) -> SearchPage:
    """Full-text match (weighted name > subtitle > description, English stemming) or a
    trigram-similar name for typos; best matches first."""

    async def load() -> SearchPage:
        shown = await _shown(db)
        ts_query = func.websearch_to_tsquery("english", query)
        similarity = func.extensions.similarity(Product.name, query)
        matches = or_(Product.search_vector.op("@@")(ts_query), similarity >= _FUZZY)
        where = [*_visible_in(shown), matches]
        total = await db.scalar(select(func.count()).select_from(Product).where(*where))
        rank = func.ts_rank_cd(Product.search_vector, ts_query) + similarity
        products = list(
            await db.scalars(
                select(Product)
                .where(*where)
                .order_by(rank.desc(), *_newest())
                .offset((page - 1) * PAGE_SIZE)
                .limit(PAGE_SIZE)
            )
        )
        return SearchPage(
            query=query,
            products=await _cards(db, resources.storage, shown, products),
            total=total or 0,
            page=page,
            page_size=PAGE_SIZE,
        )

    # Any product change can add, drop or reorder results.
    return await cached(
        resources.redis, f"search:{query.casefold()}:{page}", SearchPage, load, lambda _: _WIDE
    )


# ---------------------------------------------------------------- home and sitemap


async def home(db: AsyncSession, resources: Resources) -> HomePage:
    async def load() -> HomePage:
        shown = await _shown(db)
        newest = list(
            await db.scalars(
                select(Product).where(*_visible_in(shown)).order_by(*_newest()).limit(NEW_ARRIVALS)
            )
        )
        tiles: list[CategoryTile] = []
        for category in (c for c in shown.by_id.values() if c.parent_id is None):
            listed = _visible_in(shown, shown.subtree(category))
            count = await db.scalar(select(func.count()).select_from(Product).where(*listed))
            cover_product = await db.scalar(
                select(Product.id).where(*listed).order_by(*_newest()).limit(1)
            )
            covers = await _covers(db, [] if cover_product is None else [cover_product])
            tiles.append(
                CategoryTile(
                    category=_nav(category),
                    image=None
                    if cover_product is None
                    else _image(resources.storage, covers.get(cover_product)),
                    product_count=count or 0,
                )
            )
        return HomePage(
            categories=tiles,
            new_arrivals=await _cards(db, resources.storage, shown, newest),
        )

    return await cached(resources.redis, "home", HomePage, load, lambda _: _WIDE)


async def sitemap_index(db: AsyncSession, resources: Resources) -> SitemapIndex:
    async def load() -> SitemapIndex:
        shown = await _shown(db)
        count = await db.scalar(
            select(func.count()).select_from(Product).where(*_visible_in(shown))
        )
        rows = await db.execute(
            select(Product.category_id, func.max(Product.updated_at))
            .where(*_visible_in(shown))
            .group_by(Product.category_id)
        )
        newest = {row[0]: row[1] for row in rows}
        entries = [
            SitemapEntry(
                path=category_path(c),
                updated_at=max(c.updated_at, newest.get(c.id, c.updated_at)),
                images=[],
            )
            for c in shown.by_id.values()
        ]
        return SitemapIndex(
            categories=entries, product_pages=max(1, -(-(count or 0) // SITEMAP_PAGE_SIZE))
        )

    return await cached(resources.redis, "sitemap", SitemapIndex, load, lambda _: _WIDE)


async def sitemap_products(db: AsyncSession, resources: Resources, page: int) -> SitemapProducts:
    async def load() -> SitemapProducts:
        shown = await _shown(db)
        products = list(
            await db.scalars(
                select(Product)
                .where(*_visible_in(shown))
                .order_by(Product.id)
                .offset((page - 1) * SITEMAP_PAGE_SIZE)
                .limit(SITEMAP_PAGE_SIZE)
            )
        )
        images: dict[uuid.UUID, list[str]] = {}
        media = await db.scalars(
            select(ProductMedia)
            .where(ProductMedia.product_id.in_([p.id for p in products]))
            .order_by(ProductMedia.product_id, ProductMedia.position)
        )
        for m in media:
            images.setdefault(m.product_id, []).append(resources.storage.public_url(m.storage_key))
        return SitemapProducts(
            entries=[
                SitemapEntry(
                    path=product_path(shown.by_id[p.category_id], p),
                    updated_at=p.updated_at,
                    images=images.get(p.id, []),
                )
                for p in products
            ]
        )

    return await cached(
        resources.redis,
        f"sitemap:products:{page}",
        SitemapProducts,
        load,
        lambda _: _WIDE,
    )


# ---------------------------------------------------------------- product page


async def _rating(db: AsyncSession, product_id: uuid.UUID) -> Rating | None:
    average, count = (
        await db.execute(
            select(func.avg(Review.rating), func.count()).where(
                Review.product_id == product_id, Review.status == ReviewStatus.APPROVED
            )
        )
    ).one()
    if not count or average is None:
        return None
    return Rating(average=round(float(average), 1), count=count)


def _attribute_values(attribute: ProductAttributeOut) -> list[str]:
    if attribute.labels:
        return attribute.labels
    if attribute.text is not None:
        return [attribute.text]
    if attribute.number is not None:
        return [f"{attribute.number:g}"]
    return ["Yes" if attribute.boolean else "No"]


async def product_page(
    db: AsyncSession, resources: Resources, category_slug: str, slug: str
) -> ProductPageOut:
    async def load() -> ProductPageOut:
        shown = await _shown(db)
        product = await db.scalar(select(Product).where(*_visible_in(shown), Product.slug == slug))
        if product is None or shown.by_id[product.category_id].slug != category_slug:
            raise PRODUCT_NOT_FOUND.error()
        category = shown.by_id[product.category_id]
        storage = resources.storage
        media = list(
            await db.scalars(
                select(ProductMedia)
                .where(ProductMedia.product_id == product.id)
                .order_by(ProductMedia.position)
            )
        )
        seo = await get_seo(db, storage, SeoEntityType.PRODUCT, product.id)
        related_order = await related_ids(db, product.id)
        related = {
            p.id: p
            for p in await db.scalars(
                select(Product).where(*_visible_in(shown), Product.id.in_(related_order))
            )
        }
        return ProductPageOut(
            id=product.id,
            slug=product.slug,
            path=product_path(category, product),
            category=_nav(category),
            breadcrumbs=[_nav(c) for c in shown.trail(category)],
            name=product.name,
            subtitle=product.subtitle,
            description=rich_text(product.description),
            care=rich_text(product.care_instructions),
            size_guide=rich_text(product.size_guide),
            currency=product.currency,
            price_minor=product.base_price_minor,
            compare_at_price_minor=product.compare_at_price_minor,
            is_ready_stock=product.is_ready_stock,
            is_customizable=product.is_customizable,
            lead_time_days=product.lead_time_days,
            variants=await public_variants(db, product),
            attributes=[
                PublicAttribute(code=a.code, name=a.name, values=_attribute_values(a))
                for a in await attributes_out(db, product.id)
            ],
            images=[i for m in media if (i := _image(storage, m)) is not None],
            card_image_url=_card_image(storage, media, seo),
            related=await _cards(
                db, storage, shown, [related[i] for i in related_order if i in related]
            ),
            rating=await _rating(db, product.id),
            seo=seo,
            published_at=product.published_at,
            updated_at=product.updated_at,
        )

    def tags(value: ProductPageOut) -> list[str]:
        # Related cards go stale when those products change, so depend on them too; the
        # breadcrumb names come from the navigation.
        return [
            CATALOG_TAG,
            NAV_TAG,
            product_tag(value.id),
            category_tag(value.category.id),
            *(product_tag(r.id) for r in value.related),
        ]

    return await cached(
        resources.redis, f"product:{category_slug}/{slug}", ProductPageOut, load, tags
    )


async def public_variants(db: AsyncSession, product: Product) -> list[PublicVariant]:
    """Active variants with their effective price."""
    return [
        PublicVariant(
            id=v.id,
            sku=v.sku,
            price_minor=product.base_price_minor if v.price_minor is None else v.price_minor,
            compare_at_price_minor=v.compare_at_price_minor,
            options=v.options,
        )
        for v in await variants_out(db, product.id)
        if v.is_active
    ]


async def category_exists(db: AsyncSession, slug: str) -> bool:
    """Whether shoppers can see the category at /<slug>."""
    return (await _shown(db)).by_slug(slug) is not None


async def shown_product(db: AsyncSession, product_id: uuid.UUID) -> tuple[Product, Category]:
    """A product shoppers can see (published, in a reachable active category), or 404."""
    shown = await _shown(db)
    product = await db.scalar(select(Product).where(*_visible_in(shown), Product.id == product_id))
    if product is None:
        raise PRODUCT_NOT_FOUND.error()
    return product, shown.by_id[product.category_id]


async def shown_product_at(
    db: AsyncSession, category_slug: str, slug: str
) -> tuple[Product, Category]:
    """The same, addressed by its storefront path."""
    shown = await _shown(db)
    product = await db.scalar(select(Product).where(*_visible_in(shown), Product.slug == slug))
    if product is None or shown.by_id[product.category_id].slug != category_slug:
        raise PRODUCT_NOT_FOUND.error()
    return product, shown.by_id[product.category_id]


def live_variant() -> ColumnElement[bool]:
    return _live_variant()


async def resolve_redirect(db: AsyncSession, resources: Resources, path: str) -> RedirectOut:
    async def load() -> RedirectOut:
        row = await db.scalar(
            select(Redirect).where(Redirect.from_path == path, Redirect.is_active)
        )
        if row is None:
            raise REDIRECT_NOT_FOUND.error()
        return RedirectOut(to_path=row.to_path, status_code=row.status_code)

    return await cached(
        resources.redis, f"redirect:{path}", RedirectOut, load, lambda _: [REDIRECTS_TAG]
    )


@dataclass(frozen=True, slots=True)
class Purchasable:
    """A product shoppers can see, as the cart and checkout need it."""

    product: Product
    category: Category
    path: str
    image: PublicImage | None


async def purchasable(
    db: AsyncSession, storage: ObjectStorage, product_ids: set[uuid.UUID]
) -> dict[uuid.UUID, Purchasable]:
    """The visible ones among `product_ids` (hidden, deleted or orphaned products are absent)."""
    if not product_ids:
        return {}
    shown = await _shown(db)
    products = list(
        await db.scalars(select(Product).where(*_visible_in(shown), Product.id.in_(product_ids)))
    )
    covers = await _covers(db, [p.id for p in products])
    return {
        p.id: Purchasable(
            product=p,
            category=shown.by_id[p.category_id],
            path=product_path(shown.by_id[p.category_id], p),
            image=_image(storage, covers.get(p.id)),
        )
        for p in products
    }
