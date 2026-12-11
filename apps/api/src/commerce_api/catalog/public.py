"""Storefront reads: navigation, category listings, product pages and redirect lookup.

Everything here is visible-only (published, or scheduled with its time come, in an active
category whose ancestors are all active) and cached in Redis under tags that the admin
services invalidate on every change.
"""

import uuid
from typing import Final

from sqlalchemy import ColumnElement, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from commerce_api.catalog.cache import cached
from commerce_api.catalog.common import (
    CATALOG_TAG,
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
    CategoryPage,
    NavCategory,
    Navigation,
    ProductCard,
    ProductPageOut,
    PublicAttribute,
    PublicImage,
    PublicVariant,
    RedirectOut,
)
from commerce_api.catalog.schemas import ProductAttributeOut
from commerce_api.catalog.seo import get_seo
from commerce_api.catalog.text import render_markdown
from commerce_api.db.enums import SeoEntityType
from commerce_api.db.models import Category, Product, ProductMedia, Redirect
from commerce_api.media.storage import ObjectStorage
from commerce_api.resources import Resources

PAGE_SIZE: Final = 24
MAX_PAGE: Final = 500


def _nav(category: Category) -> NavCategory:
    return NavCategory(
        id=category.id,
        parent_id=category.parent_id,
        slug=category.slug,
        name=category.name,
        path=category_path(category),
    )


async def _shown_categories(db: AsyncSession) -> dict[uuid.UUID, Category]:
    """Active categories whose every ancestor is active too: hiding a parent hides its
    whole branch."""
    rows = list(
        await db.scalars(
            select(Category)
            .where(Category.deleted_at.is_(None), Category.is_active)
            .order_by(Category.position, Category.name)
        )
    )
    by_id = {c.id: c for c in rows}
    shown: dict[uuid.UUID, Category] = {}

    def reachable(category: Category) -> bool:
        cursor: Category | None = category
        while cursor is not None and cursor.parent_id is not None:
            cursor = by_id.get(cursor.parent_id)
        return cursor is not None

    for category in rows:
        if reachable(category):
            shown[category.id] = category
    return shown


async def navigation(db: AsyncSession, resources: Resources) -> Navigation:
    async def load() -> Navigation:
        shown = await _shown_categories(db)
        return Navigation(categories=[_nav(c) for c in shown.values()])

    return await cached(resources.redis, "nav", Navigation, load, lambda _: [NAV_TAG])


async def _cards(
    db: AsyncSession, storage: ObjectStorage, products: list[tuple[Product, Category]]
) -> list[ProductCard]:
    covers: dict[uuid.UUID, ProductMedia] = {}
    media = await db.scalars(
        select(ProductMedia)
        .where(ProductMedia.product_id.in_([p.id for p, _ in products]))
        .order_by(ProductMedia.product_id, ProductMedia.position)
    )
    for m in media:
        covers.setdefault(m.product_id, m)
    return [
        ProductCard(
            id=product.id,
            slug=product.slug,
            path=product_path(category, product),
            name=product.name,
            subtitle=product.subtitle,
            currency=product.currency,
            price_minor=product.base_price_minor,
            compare_at_price_minor=product.compare_at_price_minor,
            is_customizable=product.is_customizable,
            image=_image(storage, covers.get(product.id)),
        )
        for product, category in products
    ]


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


def _visible_in(shown: dict[uuid.UUID, Category]) -> list[ColumnElement[bool]]:
    return [visible_product(), Product.category_id.in_(shown)]


async def _visible(
    db: AsyncSession,
    shown: dict[uuid.UUID, Category],
    *where: ColumnElement[bool],
    window: tuple[int, int] | None = None,
) -> list[tuple[Product, Category]]:
    """Visible products, newest first. `window` is (offset, limit)."""
    query = (
        select(Product)
        .where(*_visible_in(shown), *where)
        .order_by(func.coalesce(Product.published_at, Product.created_at).desc(), Product.id)
    )
    if window is not None:
        query = query.offset(window[0]).limit(window[1])
    return [(p, shown[p.category_id]) for p in await db.scalars(query)]


async def category_page(
    db: AsyncSession, resources: Resources, slug: str, page: int
) -> CategoryPage:
    async def load() -> CategoryPage:
        shown = await _shown_categories(db)
        category = next((c for c in shown.values() if c.slug == slug), None)
        if category is None:
            raise CATEGORY_NOT_FOUND.error()
        in_category = Product.category_id == category.id
        total = await db.scalar(
            select(func.count()).select_from(Product).where(*_visible_in(shown), in_category)
        )
        window = ((page - 1) * PAGE_SIZE, PAGE_SIZE)
        products = await _visible(db, shown, in_category, window=window)
        return CategoryPage(
            category=_nav(category),
            description=category.description,
            children=[_nav(c) for c in shown.values() if c.parent_id == category.id],
            products=await _cards(db, resources.storage, products),
            total=total or 0,
            page=page,
            page_size=PAGE_SIZE,
            seo=await get_seo(db, resources.storage, SeoEntityType.CATEGORY, category.id),
        )

    return await cached(
        resources.redis,
        f"category:{slug}:{page}",
        CategoryPage,
        load,
        lambda value: [CATALOG_TAG, NAV_TAG, category_tag(value.category.id)],
    )


async def product_page(
    db: AsyncSession, resources: Resources, category_slug: str, slug: str
) -> ProductPageOut:
    async def load() -> ProductPageOut:
        shown = await _shown_categories(db)
        found = await _visible(db, shown, Product.slug == slug)
        if not found or found[0][1].slug != category_slug:
            raise PRODUCT_NOT_FOUND.error()
        product, category = found[0]
        storage = resources.storage
        media = await db.scalars(
            select(ProductMedia)
            .where(ProductMedia.product_id == product.id)
            .order_by(ProductMedia.position)
        )
        related_order = await related_ids(db, product.id)
        related = {
            p.id: (p, c) for p, c in await _visible(db, shown, Product.id.in_(related_order))
        }
        return ProductPageOut(
            id=product.id,
            slug=product.slug,
            path=product_path(category, product),
            category=_nav(category),
            name=product.name,
            subtitle=product.subtitle,
            description_html=render_markdown(product.description),
            care_html=render_markdown(product.care_instructions),
            size_guide_html=render_markdown(product.size_guide),
            currency=product.currency,
            price_minor=product.base_price_minor,
            compare_at_price_minor=product.compare_at_price_minor,
            is_ready_stock=product.is_ready_stock,
            is_customizable=product.is_customizable,
            lead_time_days=product.lead_time_days,
            variants=[
                PublicVariant(
                    id=v.id,
                    sku=v.sku,
                    price_minor=product.base_price_minor
                    if v.price_minor is None
                    else v.price_minor,
                    compare_at_price_minor=v.compare_at_price_minor,
                    options=v.options,
                )
                for v in await variants_out(db, product.id)
                if v.is_active
            ],
            attributes=[
                PublicAttribute(
                    code=a.code,
                    name=a.name,
                    values=_attribute_values(a),
                )
                for a in await attributes_out(db, product.id)
            ],
            images=[i for m in media if (i := _image(storage, m)) is not None],
            related=await _cards(db, storage, [related[i] for i in related_order if i in related]),
            seo=await get_seo(db, storage, SeoEntityType.PRODUCT, product.id),
            published_at=product.published_at,
            updated_at=product.updated_at,
        )

    def tags(value: ProductPageOut) -> list[str]:
        # Related cards go stale when those products change, so depend on them too.
        return [
            CATALOG_TAG,
            product_tag(value.id),
            category_tag(value.category.id),
            *(product_tag(r.id) for r in value.related),
        ]

    return await cached(
        resources.redis, f"product:{category_slug}/{slug}", ProductPageOut, load, tags
    )


def _attribute_values(attribute: ProductAttributeOut) -> list[str]:
    if attribute.labels:
        return attribute.labels
    if attribute.text is not None:
        return [attribute.text]
    if attribute.number is not None:
        return [f"{attribute.number:g}"]
    return ["Yes" if attribute.boolean else "No"]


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
