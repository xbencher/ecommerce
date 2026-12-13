import uuid
from collections import defaultdict
from typing import Final

from sqlalchemy import ColumnElement, delete, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from commerce_api.catalog.cache import schedule_invalidation
from commerce_api.catalog.categories import live_category
from commerce_api.catalog.common import (
    LISTINGS_TAG,
    REDIRECTS_TAG,
    Ctx,
    add_redirect,
    category_path,
    category_tag,
    check_version,
    flush_unique,
    is_visible,
    now,
    product_path,
    product_tag,
    require_value,
    snapshot,
)
from commerce_api.catalog.problems import (
    CATEGORY_AXES_DIFFER,
    NOT_PUBLISHABLE,
    NOT_SELLABLE,
    PRICE_ORDER,
    PRICING_FORBIDDEN,
    PRODUCT_NOT_FOUND,
    PRODUCT_SLUG_TAKEN,
    PUBLISH_AT_PAST,
)
from commerce_api.catalog.schemas import (
    MediaOut,
    ProductAttributeOut,
    ProductCreate,
    ProductDetail,
    ProductFilters,
    ProductPage,
    ProductSummary,
    ProductUpdate,
    PublishProblem,
    StatusChange,
    VariantOptionOut,
    VariantOut,
)
from commerce_api.catalog.seo import drop_seo, get_seo
from commerce_api.db.enums import ProductStatus, SeoEntityType
from commerce_api.db.models import (
    Attribute,
    AttributeValue,
    Category,
    CategoryAttribute,
    Product,
    ProductAttributeValue,
    ProductMedia,
    ProductRelation,
    ProductVariant,
    VariantOption,
)
from commerce_api.domain.json import JsonObject
from commerce_api.errors import ApiError
from commerce_api.media.storage import ObjectStorage

_FIELDS: Final = [
    "category_id",
    "slug",
    "name",
    "subtitle",
    "status",
    "publish_at",
    "base_price_minor",
    "compare_at_price_minor",
    "is_ready_stock",
    "is_customizable",
    "lead_time_days",
    "hsn_code",
    "gst_rate_bps",
]
# Long text is audited by length only: the full before/after would bloat every audit row.
_TEXT_FIELDS: Final = ["description", "care_instructions", "size_guide"]


def _audit(product: Product) -> JsonObject:
    lengths: JsonObject = {f"{f}_length": len(getattr(product, f)) for f in _TEXT_FIELDS}
    return {**snapshot(product, _FIELDS), **lengths}


async def live_product(db: AsyncSession, product_id: uuid.UUID, *, lock: bool = False) -> Product:
    query = select(Product).where(Product.id == product_id, Product.deleted_at.is_(None))
    product = await db.scalar(query.with_for_update() if lock else query)
    if product is None:
        raise PRODUCT_NOT_FOUND.error()
    return product


def visibility_tags(product: Product, *category_ids: uuid.UUID) -> tuple[str, ...]:
    """Pages that show this product: its own, its categories' listings and catalog-wide
    listings."""
    return (
        product_tag(product.id),
        *(category_tag(c) for c in {*category_ids}),
        LISTINGS_TAG,
    )


# ---------------------------------------------------------------------------------------------
# Reads


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


async def summaries(
    db: AsyncSession,
    storage: ObjectStorage,
    where: list[ColumnElement[bool]],
    *,
    page: tuple[int, int] | None = None,
) -> list[ProductSummary]:
    """Summaries, most recently edited first. `page` is (offset, limit)."""
    variant_count = (
        select(func.count())
        .where(ProductVariant.product_id == Product.id, ProductVariant.deleted_at.is_(None))
        .correlate(Product)
        .scalar_subquery()
    )
    image = (
        select(ProductMedia.storage_key)
        .where(ProductMedia.product_id == Product.id)
        .order_by(ProductMedia.position)
        .limit(1)
        .correlate(Product)
        .scalar_subquery()
    )
    query = (
        select(Product, Category.name, variant_count, image)
        .join(Category, Category.id == Product.category_id)
        .where(Product.deleted_at.is_(None), *where)
        .order_by(Product.updated_at.desc(), Product.id)
    )
    if page is not None:
        query = query.offset(page[0]).limit(page[1])
    rows = await db.execute(query)
    return [
        ProductSummary(
            id=product.id,
            slug=product.slug,
            name=product.name,
            category_id=product.category_id,
            category_name=category_name,
            status=product.status,
            publish_at=product.publish_at,
            currency=product.currency,
            base_price_minor=product.base_price_minor,
            is_ready_stock=product.is_ready_stock,
            is_customizable=product.is_customizable,
            variant_count=int(count),
            image_url=storage.public_url(key) if isinstance(key, str) else None,
            updated_at=product.updated_at,
        )
        for product, category_name, count, key in rows
    ]


async def list_products(db: AsyncSession, storage: ObjectStorage, q: ProductFilters) -> ProductPage:
    where: list[ColumnElement[bool]] = []
    if q.q:
        pattern = f"%{_escape_like(q.q)}%"
        where.append(
            or_(
                Product.name.ilike(pattern, escape="\\"),
                Product.slug.ilike(pattern, escape="\\"),
                exists().where(
                    ProductVariant.product_id == Product.id,
                    ProductVariant.sku.ilike(pattern, escape="\\"),
                ),
            )
        )
    if q.category_id is not None:
        where.append(Product.category_id == q.category_id)
    if q.status is not None:
        where.append(Product.status == ProductStatus(q.status))
    total = await db.scalar(
        select(func.count()).select_from(Product).where(Product.deleted_at.is_(None), *where)
    )
    offset = (q.page - 1) * q.page_size
    items = await summaries(db, storage, where, page=(offset, q.page_size))
    return ProductPage(items=items, total=total or 0, page=q.page, page_size=q.page_size)


async def variants_out(db: AsyncSession, product_id: uuid.UUID) -> list[VariantOut]:
    variants = list(
        await db.scalars(
            select(ProductVariant)
            .where(ProductVariant.product_id == product_id, ProductVariant.deleted_at.is_(None))
            .order_by(ProductVariant.position, ProductVariant.sku)
        )
    )
    rows = await db.execute(
        select(VariantOption.variant_id, Attribute, AttributeValue)
        .join(Attribute, Attribute.id == VariantOption.attribute_id)
        .join(AttributeValue, AttributeValue.id == VariantOption.attribute_value_id)
        .where(VariantOption.variant_id.in_([v.id for v in variants]))
        .order_by(Attribute.name)
    )
    options: defaultdict[uuid.UUID, list[VariantOptionOut]] = defaultdict(list)
    for variant_id, attribute, value in rows:
        options[variant_id].append(
            VariantOptionOut(
                attribute_id=attribute.id,
                attribute_code=attribute.code,
                attribute_name=attribute.name,
                value_id=value.id,
                value_code=value.code,
                label=value.label,
                hex_color=value.hex_color,
            )
        )
    return [
        VariantOut(
            id=v.id,
            sku=v.sku,
            price_minor=v.price_minor,
            compare_at_price_minor=v.compare_at_price_minor,
            weight_grams=v.weight_grams,
            position=v.position,
            is_active=v.is_active,
            options=options[v.id],
            updated_at=v.updated_at,
        )
        for v in variants
    ]


async def attributes_out(db: AsyncSession, product_id: uuid.UUID) -> list[ProductAttributeOut]:
    rows = await db.execute(
        select(ProductAttributeValue, Attribute, AttributeValue)
        .join(Attribute, Attribute.id == ProductAttributeValue.attribute_id)
        .outerjoin(AttributeValue, AttributeValue.id == ProductAttributeValue.attribute_value_id)
        .where(ProductAttributeValue.product_id == product_id)
        .order_by(Attribute.name, AttributeValue.position)
    )
    grouped: dict[uuid.UUID, ProductAttributeOut] = {}
    for row, attribute, value in rows:
        current = grouped.get(attribute.id) or ProductAttributeOut(
            attribute_id=attribute.id,
            code=attribute.code,
            name=attribute.name,
            kind=attribute.kind,
            value_ids=[],
            labels=[],
            text=row.text_value,
            number=row.number_value,
            boolean=row.boolean_value,
        )
        if value is not None:
            current = current.model_copy(
                update={
                    "value_ids": [*current.value_ids, value.id],
                    "labels": [*current.labels, value.label],
                }
            )
        grouped[attribute.id] = current
    return list(grouped.values())


async def media_out(
    db: AsyncSession, storage: ObjectStorage, product_id: uuid.UUID
) -> list[MediaOut]:
    rows = await db.scalars(
        select(ProductMedia)
        .where(ProductMedia.product_id == product_id)
        .order_by(ProductMedia.position, ProductMedia.created_at)
    )
    return [
        MediaOut(
            id=m.id,
            kind=m.kind,
            url=storage.public_url(m.storage_key),
            alt_text=m.alt_text,
            width=m.width,
            height=m.height,
            position=m.position,
            variant_id=m.variant_id,
        )
        for m in rows
    ]


async def related_ids(db: AsyncSession, product_id: uuid.UUID) -> list[uuid.UUID]:
    return list(
        await db.scalars(
            select(ProductRelation.related_product_id)
            .where(ProductRelation.product_id == product_id)
            .order_by(ProductRelation.position)
        )
    )


async def related_out(
    db: AsyncSession,
    storage: ObjectStorage,
    product_id: uuid.UUID,
    *where: ColumnElement[bool],
) -> list[ProductSummary]:
    ids = await related_ids(db, product_id)
    found = {s.id: s for s in await summaries(db, storage, [Product.id.in_(ids), *where])}
    return [found[i] for i in ids if i in found]


async def get_product(
    db: AsyncSession, storage: ObjectStorage, product_id: uuid.UUID
) -> ProductDetail:
    product = await live_product(db, product_id)
    category = await live_category(db, product.category_id)
    return ProductDetail(
        id=product.id,
        category_id=product.category_id,
        slug=product.slug,
        path=product_path(category, product),
        name=product.name,
        subtitle=product.subtitle,
        description=product.description,
        care_instructions=product.care_instructions,
        size_guide=product.size_guide,
        status=product.status,
        publish_at=product.publish_at,
        published_at=product.published_at,
        currency=product.currency,
        base_price_minor=product.base_price_minor,
        compare_at_price_minor=product.compare_at_price_minor,
        is_ready_stock=product.is_ready_stock,
        is_customizable=product.is_customizable,
        lead_time_days=product.lead_time_days,
        hsn_code=product.hsn_code,
        gst_rate_bps=product.gst_rate_bps,
        variants=await variants_out(db, product.id),
        attributes=await attributes_out(db, product.id),
        media=await media_out(db, storage, product.id),
        related=await related_out(db, storage, product.id),
        seo=await get_seo(db, storage, SeoEntityType.PRODUCT, product.id),
        updated_at=product.updated_at,
    )


# ---------------------------------------------------------------------------------------------
# Writes


async def _check_slug(db: AsyncSession, slug: str, *, except_id: uuid.UUID | None = None) -> None:
    query = select(Product.id).where(Product.slug == slug, Product.deleted_at.is_(None))
    if except_id is not None:
        query = query.where(Product.id != except_id)
    if await db.scalar(query) is not None:
        raise PRODUCT_SLUG_TAKEN.error()


async def create_product(ctx: Ctx, body: ProductCreate) -> ProductDetail:
    """New products start as drafts: nothing is public until it passes the publish checks."""
    await live_category(ctx.db, body.category_id)
    await _check_slug(ctx.db, body.slug)
    product = Product(
        category_id=body.category_id,
        slug=body.slug,
        name=body.name,
        subtitle=body.subtitle,
        description=body.description,
        care_instructions=body.care_instructions,
        size_guide=body.size_guide,
        status=ProductStatus.DRAFT,
        base_price_minor=body.base_price_minor,
        compare_at_price_minor=body.compare_at_price_minor,
        is_ready_stock=body.is_ready_stock,
        is_customizable=body.is_customizable,
        lead_time_days=body.lead_time_days,
        hsn_code=body.hsn_code,
        gst_rate_bps=body.gst_rate_bps,
    )
    ctx.db.add(product)
    await flush_unique(ctx.db, PRODUCT_SLUG_TAKEN)
    ctx.record("catalog.product.created", "product", product.id, after=_audit(product))
    await ctx.commit_and_invalidate()
    return await get_product(ctx.db, ctx.resources.storage, product.id)


async def _axis_ids(db: AsyncSession, category_id: uuid.UUID) -> set[uuid.UUID]:
    return set(
        await db.scalars(
            select(Attribute.id)
            .join(CategoryAttribute, CategoryAttribute.attribute_id == Attribute.id)
            .where(CategoryAttribute.category_id == category_id, Attribute.is_variant_axis)
        )
    )


async def _has_variants(db: AsyncSession, product_id: uuid.UUID) -> bool:
    found = exists().where(
        ProductVariant.product_id == product_id, ProductVariant.deleted_at.is_(None)
    )
    return bool(await db.scalar(select(found)))


async def _move_category(ctx: Ctx, product: Product, category_id: uuid.UUID) -> None:
    """Variants are identified by the category's variant options, so a product with variants
    only moves between categories with the same options. Descriptive attributes the new
    category does not use are dropped."""
    await live_category(ctx.db, category_id)
    if await _has_variants(ctx.db, product.id) and await _axis_ids(
        ctx.db, category_id
    ) != await _axis_ids(ctx.db, product.category_id):
        raise CATEGORY_AXES_DIFFER.error()
    linked = select(CategoryAttribute.attribute_id).where(
        CategoryAttribute.category_id == category_id
    )
    await ctx.db.execute(
        delete(ProductAttributeValue).where(
            ProductAttributeValue.product_id == product.id,
            ProductAttributeValue.attribute_id.not_in(linked),
        )
    )
    product.category_id = category_id


_SIMPLE: Final = (
    "name",
    "description",
    "care_instructions",
    "size_guide",
    "base_price_minor",
    "is_ready_stock",
    "is_customizable",
    "lead_time_days",
    "gst_rate_bps",
)
_NULLABLE: Final = ("subtitle", "compare_at_price_minor", "hsn_code")


PRICING: Final = "pricing:update"
_PRICE_FIELDS: Final = frozenset({"base_price_minor", "compare_at_price_minor"})


def _apply_fields(product: Product, body: ProductUpdate) -> None:
    """Copy plain fields, then check the rules that span several of them."""
    for field in _SIMPLE:
        if field in body.model_fields_set:
            setattr(product, field, require_value(field, getattr(body, field)))
    for field in _NULLABLE:
        if field in body.model_fields_set:
            setattr(product, field, getattr(body, field))
    if not (product.is_ready_stock or product.is_customizable):
        raise NOT_SELLABLE.error()
    compare_at = product.compare_at_price_minor
    if compare_at is not None and compare_at <= product.base_price_minor:
        raise PRICE_ORDER.error()


async def update_product(ctx: Ctx, product_id: uuid.UUID, body: ProductUpdate) -> ProductDetail:
    product = await live_product(ctx.db, product_id, lock=True)
    check_version(product.updated_at, body.expected_updated_at)
    before = _audit(product)
    was_visible = is_visible(product)
    old_category = await live_category(ctx.db, product.category_id)
    old_path = product_path(old_category, product)
    changes = body.model_fields_set
    if changes & _PRICE_FIELDS:
        ctx.require(PRICING, PRICING_FORBIDDEN)

    if "category_id" in changes:
        category_id = require_value("category_id", body.category_id)
        if category_id != product.category_id:
            await _move_category(ctx, product, category_id)
    if "slug" in changes:
        slug = require_value("slug", body.slug)
        await _check_slug(ctx.db, slug, except_id=product.id)
        product.slug = slug
    _apply_fields(product, body)

    tags = [*visibility_tags(product, old_category.id, product.category_id)]
    category = await live_category(ctx.db, product.category_id)
    new_path = product_path(category, product)
    if was_visible and new_path != old_path:
        await add_redirect(ctx.db, old_path, new_path)
        tags.append(REDIRECTS_TAG)
    await flush_unique(ctx.db, PRODUCT_SLUG_TAKEN)
    ctx.record(
        "catalog.product.updated", "product", product.id, before=before, after=_audit(product)
    )
    await ctx.commit_and_invalidate(*(tags if was_visible else ()))
    return await get_product(ctx.db, ctx.resources.storage, product.id)


async def readiness(db: AsyncSession, product: Product) -> list[PublishProblem]:
    """What stands between this product and the storefront. Empty means publishable."""
    problems: list[PublishProblem] = []
    category = await live_category(db, product.category_id)
    if not category.is_active:
        problems.append(
            PublishProblem(code="category_inactive", detail=f"{category.name} is hidden.")
        )
    has_image = exists().where(ProductMedia.product_id == product.id)
    if not await db.scalar(select(has_image)):
        problems.append(PublishProblem(code="no_image", detail="Add at least one image."))
    if product.is_ready_stock:
        active = exists().where(
            ProductVariant.product_id == product.id,
            ProductVariant.deleted_at.is_(None),
            ProductVariant.is_active,
        )
        if not await db.scalar(select(active)):
            problems.append(
                PublishProblem(
                    code="no_variant",
                    detail="Ready-made products need at least one active variant.",
                )
            )
    missing = await db.scalars(
        select(Attribute.name)
        .join(CategoryAttribute, CategoryAttribute.attribute_id == Attribute.id)
        .where(
            CategoryAttribute.category_id == product.category_id,
            CategoryAttribute.is_required,
            Attribute.is_variant_axis.is_(False),
            ~exists().where(
                ProductAttributeValue.product_id == product.id,
                ProductAttributeValue.attribute_id == Attribute.id,
            ),
        )
        .order_by(CategoryAttribute.position)
    )
    problems.extend(
        PublishProblem(code="attribute_missing", detail=f"Set {name}.") for name in missing
    )
    return problems


async def product_readiness(db: AsyncSession, product_id: uuid.UUID) -> list[PublishProblem]:
    return await readiness(db, await live_product(db, product_id))


async def set_status(ctx: Ctx, product_id: uuid.UUID, body: StatusChange) -> ProductDetail:
    product = await live_product(ctx.db, product_id, lock=True)
    check_version(product.updated_at, body.expected_updated_at)
    before = _audit(product)
    was_visible = is_visible(product)
    going_live = body.status in {ProductStatus.PUBLISHED, ProductStatus.SCHEDULED}
    if body.publish_at is not None and body.publish_at <= now():
        raise PUBLISH_AT_PAST.error()
    if going_live:
        problems = await readiness(ctx.db, product)
        if problems:
            raise _not_publishable(problems)

    product.status = body.status
    product.publish_at = body.publish_at
    if body.status is ProductStatus.PUBLISHED and product.published_at is None:
        product.published_at = now()
    if body.status is ProductStatus.SCHEDULED and body.publish_at is not None:
        product.published_at = product.published_at or body.publish_at
    await ctx.db.flush()
    ctx.record(
        "catalog.product.status_changed",
        "product",
        product.id,
        before=before,
        after=_audit(product),
    )
    tags = visibility_tags(product, product.category_id)
    await ctx.commit_and_invalidate(*(tags if was_visible or is_visible(product) else ()))
    if body.status is ProductStatus.SCHEDULED and body.publish_at is not None:
        await schedule_invalidation(ctx.resources.redis, set(tags), body.publish_at)
    return await get_product(ctx.db, ctx.resources.storage, product.id)


def _not_publishable(problems: list[PublishProblem]) -> ApiError:
    return NOT_PUBLISHABLE.error(problems=" ".join(p.detail for p in problems))


async def delete_product(ctx: Ctx, product_id: uuid.UUID) -> None:
    """Soft delete: orders keep pointing at the row. A visible product's URL redirects to its
    category so links and search results do not dead-end."""
    product = await live_product(ctx.db, product_id, lock=True)
    category = await live_category(ctx.db, product.category_id)
    was_visible = is_visible(product)
    tags = [*visibility_tags(product, category.id)]
    if was_visible:
        await add_redirect(ctx.db, product_path(category, product), category_path(category))
        tags.append(REDIRECTS_TAG)
    product.deleted_at = now()
    await drop_seo(ctx.db, SeoEntityType.PRODUCT, product.id)
    await ctx.db.execute(
        delete(ProductRelation).where(
            or_(
                ProductRelation.product_id == product.id,
                ProductRelation.related_product_id == product.id,
            )
        )
    )
    ctx.record("catalog.product.deleted", "product", product.id, before=_audit(product))
    await ctx.commit_and_invalidate(*(tags if was_visible else ()))
