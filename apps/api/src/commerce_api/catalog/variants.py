"""Variants: the sellable SKUs of a ready-made product, identified by one value for each of the
category's variant options (colour, size…). Options are fixed once created; a different
combination is a different variant."""

import uuid
from typing import Final

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from commerce_api.catalog.common import (
    Ctx,
    check_version,
    flush_unique,
    is_visible,
    now,
    require_value,
    snapshot,
)
from commerce_api.catalog.problems import (
    ORDER_MISMATCH,
    PRICE_ORDER,
    PRICING_FORBIDDEN,
    SKU_TAKEN,
    VARIANT_AXES,
    VARIANT_DUPLICATE,
    VARIANT_NOT_FOUND,
)
from commerce_api.catalog.products import PRICING, live_product, variants_out, visibility_tags
from commerce_api.catalog.schemas import VariantCreate, VariantOptionIn, VariantOut, VariantUpdate
from commerce_api.db.models import (
    Attribute,
    AttributeValue,
    CategoryAttribute,
    Product,
    ProductMedia,
    ProductVariant,
    VariantOption,
)

_FIELDS: Final = [
    "sku",
    "price_minor",
    "compare_at_price_minor",
    "weight_grams",
    "position",
    "is_active",
]


async def _variant(
    db: AsyncSession, product_id: uuid.UUID, variant_id: uuid.UUID
) -> ProductVariant:
    variant = await db.scalar(
        select(ProductVariant)
        .where(
            ProductVariant.id == variant_id,
            ProductVariant.product_id == product_id,
            ProductVariant.deleted_at.is_(None),
        )
        .with_for_update()
    )
    if variant is None:
        raise VARIANT_NOT_FOUND.error()
    return variant


def _check_price(product: Product, variant: ProductVariant) -> None:
    price = product.base_price_minor if variant.price_minor is None else variant.price_minor
    compare_at = variant.compare_at_price_minor
    if compare_at is not None and compare_at <= price:
        raise PRICE_ORDER.error()


async def _check_options(
    db: AsyncSession, product: Product, options: list[VariantOptionIn]
) -> None:
    """Exactly one valid value per variant option of the category, in a combination no live
    variant of this product already has. A category without variant options allows one
    variant (the empty combination)."""
    axes = set(
        await db.scalars(
            select(Attribute.id)
            .join(CategoryAttribute, CategoryAttribute.attribute_id == Attribute.id)
            .where(CategoryAttribute.category_id == product.category_id, Attribute.is_variant_axis)
        )
    )
    chosen = {o.attribute_id: o.value_id for o in options}
    if len(chosen) != len(options) or set(chosen) != axes:
        raise VARIANT_AXES.error()
    if chosen:
        valid = await db.execute(
            select(AttributeValue.attribute_id, AttributeValue.id).where(
                AttributeValue.id.in_(chosen.values())
            )
        )
        if set(valid) != set(chosen.items()):
            raise VARIANT_AXES.error()
    live = await db.scalars(
        select(ProductVariant.id).where(
            ProductVariant.product_id == product.id, ProductVariant.deleted_at.is_(None)
        )
    )
    # A variant without options still holds the empty combination.
    combos: dict[uuid.UUID, dict[uuid.UUID, uuid.UUID]] = {variant_id: {} for variant_id in live}
    options_held = await db.execute(
        select(
            VariantOption.variant_id, VariantOption.attribute_id, VariantOption.attribute_value_id
        ).where(VariantOption.variant_id.in_(combos))
    )
    for variant_id, attribute_id, value_id in options_held:
        combos[variant_id][attribute_id] = value_id
    if chosen in combos.values():
        raise VARIANT_DUPLICATE.error()


async def _check_sku(db: AsyncSession, sku: str, *, except_id: uuid.UUID | None = None) -> None:
    """SKUs are never reused, not even a deleted variant's: orders and stock history keep
    referring to them."""
    query = select(ProductVariant.id).where(ProductVariant.sku == sku)
    if except_id is not None:
        query = query.where(ProductVariant.id != except_id)
    if await db.scalar(query) is not None:
        raise SKU_TAKEN.error()


async def _done(ctx: Ctx, product: Product) -> list[VariantOut]:
    tags = visibility_tags(product, product.category_id) if is_visible(product) else ()
    await ctx.commit_and_invalidate(*tags)
    return await variants_out(ctx.db, product.id)


async def create_variant(ctx: Ctx, product_id: uuid.UUID, body: VariantCreate) -> list[VariantOut]:
    if body.price_minor is not None or body.compare_at_price_minor is not None:
        ctx.require(PRICING, PRICING_FORBIDDEN)
    product = await live_product(ctx.db, product_id, lock=True)
    await _check_sku(ctx.db, body.sku)
    await _check_options(ctx.db, product, body.options)
    count = len(await variants_out(ctx.db, product.id))
    variant = ProductVariant(
        product_id=product.id,
        sku=body.sku,
        price_minor=body.price_minor,
        compare_at_price_minor=body.compare_at_price_minor,
        weight_grams=body.weight_grams,
        is_active=body.is_active,
        position=count,
    )
    _check_price(product, variant)
    ctx.db.add(variant)
    await flush_unique(ctx.db, SKU_TAKEN)
    ctx.db.add_all(
        VariantOption(
            variant_id=variant.id, attribute_id=o.attribute_id, attribute_value_id=o.value_id
        )
        for o in body.options
    )
    await ctx.db.flush()
    ctx.record(
        "catalog.variant.created",
        "product_variant",
        variant.id,
        after={
            **snapshot(variant, _FIELDS),
            "product_id": str(product.id),
            "options": {str(o.attribute_id): str(o.value_id) for o in body.options},
        },
    )
    return await _done(ctx, product)


async def update_variant(
    ctx: Ctx, product_id: uuid.UUID, variant_id: uuid.UUID, body: VariantUpdate
) -> list[VariantOut]:
    product = await live_product(ctx.db, product_id)
    variant = await _variant(ctx.db, product.id, variant_id)
    check_version(variant.updated_at, body.expected_updated_at)
    before = snapshot(variant, _FIELDS)
    changes = body.model_fields_set
    if changes & {"price_minor", "compare_at_price_minor"}:
        ctx.require(PRICING, PRICING_FORBIDDEN)
    if "sku" in changes:
        sku = require_value("sku", body.sku)
        await _check_sku(ctx.db, sku, except_id=variant.id)
        variant.sku = sku
    if "is_active" in changes:
        variant.is_active = require_value("is_active", body.is_active)
    for field in ("price_minor", "compare_at_price_minor", "weight_grams"):
        if field in changes:
            setattr(variant, field, getattr(body, field))
    _check_price(product, variant)
    await flush_unique(ctx.db, SKU_TAKEN)
    ctx.record(
        "catalog.variant.updated",
        "product_variant",
        variant.id,
        before=before,
        after=snapshot(variant, _FIELDS),
    )
    return await _done(ctx, product)


async def delete_variant(
    ctx: Ctx, product_id: uuid.UUID, variant_id: uuid.UUID
) -> list[VariantOut]:
    """Soft delete: orders and stock movements keep their reference. Images that showed only
    this variant go back to showing for the whole product."""
    product = await live_product(ctx.db, product_id)
    variant = await _variant(ctx.db, product.id, variant_id)
    variant.deleted_at = now()
    await ctx.db.execute(
        update(ProductMedia).where(ProductMedia.variant_id == variant.id).values(variant_id=None)
    )
    ctx.record(
        "catalog.variant.deleted", "product_variant", variant.id, before=snapshot(variant, _FIELDS)
    )
    return await _done(ctx, product)


async def reorder_variants(
    ctx: Ctx, product_id: uuid.UUID, ids: list[uuid.UUID]
) -> list[VariantOut]:
    product = await live_product(ctx.db, product_id, lock=True)
    variants = list(
        await ctx.db.scalars(
            select(ProductVariant).where(
                ProductVariant.product_id == product.id, ProductVariant.deleted_at.is_(None)
            )
        )
    )
    if len(ids) != len(set(ids)) or set(ids) != {v.id for v in variants}:
        raise ORDER_MISMATCH.error()
    position = {variant_id: index for index, variant_id in enumerate(ids)}
    for variant in variants:
        variant.position = position[variant.id]
    ctx.record(
        "catalog.variant.reordered",
        "product",
        product.id,
        after={"order": [str(i) for i in ids]},
    )
    return await _done(ctx, product)
