"""A product's descriptive attributes (material, origin…) and its curated related products."""

import uuid

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from commerce_api.catalog.common import Ctx, is_visible
from commerce_api.catalog.problems import (
    ATTRIBUTE_NOT_IN_CATEGORY,
    ATTRIBUTE_VALUE_MISMATCH,
    DUPLICATE_ATTRIBUTE,
    RELATED_INVALID,
)
from commerce_api.catalog.products import (
    attributes_out,
    live_product,
    related_ids,
    related_out,
    visibility_tags,
)
from commerce_api.catalog.schemas import (
    ProductAttributeIn,
    ProductAttributeOut,
    ProductAttributesIn,
    ProductSummary,
    RelatedIn,
)
from commerce_api.db.enums import AttributeKind
from commerce_api.db.models import (
    Attribute,
    AttributeValue,
    CategoryAttribute,
    Product,
    ProductAttributeValue,
    ProductRelation,
)
from commerce_api.domain.json import JsonObject, JsonValue


def _fits(kind: AttributeKind, given: ProductAttributeIn) -> bool:
    """`given` holds exactly the kind of value the attribute takes: one choice, several
    choices, text, a number or yes/no, and nothing else."""
    choices = len(given.value_ids)
    if choices != len(set(given.value_ids)):
        return False
    filled = {
        name
        for name, present in (
            ("text", bool(given.text)),
            ("number", given.number is not None),
            ("boolean", given.boolean is not None),
        )
        if present
    }
    match kind:
        case AttributeKind.SELECT | AttributeKind.COLOR:
            return choices == 1 and not filled
        case AttributeKind.MULTISELECT:
            return choices >= 1 and not filled
        case AttributeKind.TEXT | AttributeKind.NUMBER | AttributeKind.BOOLEAN:
            return choices == 0 and filled == {kind.value}


def _rows(
    product_id: uuid.UUID, attribute: Attribute, given: ProductAttributeIn
) -> list[ProductAttributeValue]:
    if not _fits(attribute.kind, given):
        raise ATTRIBUTE_VALUE_MISMATCH.error()
    if given.value_ids:
        return [
            ProductAttributeValue(
                product_id=product_id, attribute_id=attribute.id, attribute_value_id=value_id
            )
            for value_id in given.value_ids
        ]
    kind = attribute.kind
    return [
        ProductAttributeValue(
            product_id=product_id,
            attribute_id=attribute.id,
            text_value=given.text if kind is AttributeKind.TEXT else None,
            number_value=given.number if kind is AttributeKind.NUMBER else None,
            boolean_value=given.boolean if kind is AttributeKind.BOOLEAN else None,
        )
    ]


def _audit(attributes: list[ProductAttributeOut]) -> JsonObject:
    summary: JsonObject = {}
    for a in attributes:
        labels: list[JsonValue] = [*a.labels]
        scalar: JsonValue = a.text if a.text is not None else a.number
        summary[a.code] = labels or (a.boolean if scalar is None else scalar)
    return summary


async def _allowed(db: AsyncSession, product: Product) -> dict[uuid.UUID, Attribute]:
    """Descriptive attributes of the product's category (variant options live on variants)."""
    rows = await db.scalars(
        select(Attribute)
        .join(CategoryAttribute, CategoryAttribute.attribute_id == Attribute.id)
        .where(
            CategoryAttribute.category_id == product.category_id,
            Attribute.is_variant_axis.is_(False),
        )
    )
    return {a.id: a for a in rows}


async def set_attributes(
    ctx: Ctx, product_id: uuid.UUID, body: ProductAttributesIn
) -> list[ProductAttributeOut]:
    product = await live_product(ctx.db, product_id, lock=True)
    ids = [a.attribute_id for a in body.attributes]
    if len(ids) != len(set(ids)):
        raise DUPLICATE_ATTRIBUTE.error()
    allowed = await _allowed(ctx.db, product)
    rows: list[ProductAttributeValue] = []
    for given in body.attributes:
        attribute = allowed.get(given.attribute_id)
        if attribute is None:
            raise ATTRIBUTE_NOT_IN_CATEGORY.error()
        rows.extend(_rows(product.id, attribute, given))
    value_pairs = {(r.attribute_id, r.attribute_value_id) for r in rows if r.attribute_value_id}
    if value_pairs:
        found = await ctx.db.execute(
            select(AttributeValue.attribute_id, AttributeValue.id).where(
                AttributeValue.id.in_([v for _, v in value_pairs])
            )
        )
        if set(found) != value_pairs:
            raise ATTRIBUTE_VALUE_MISMATCH.error()
    before = _audit(await attributes_out(ctx.db, product.id))
    await ctx.db.execute(
        delete(ProductAttributeValue).where(ProductAttributeValue.product_id == product.id)
    )
    ctx.db.add_all(rows)
    await ctx.db.flush()
    after = await attributes_out(ctx.db, product.id)
    ctx.record(
        "catalog.product.attributes_set",
        "product",
        product.id,
        before=before,
        after=_audit(after),
    )
    tags = visibility_tags(product, product.category_id) if is_visible(product) else ()
    await ctx.commit_and_invalidate(*tags)
    return after


async def set_related(ctx: Ctx, product_id: uuid.UUID, body: RelatedIn) -> list[ProductSummary]:
    """Replace the curated list. Drafts may be linked: the storefront only shows the ones that
    are visible, so a related product appears there the moment it is published."""
    product = await live_product(ctx.db, product_id, lock=True)
    ids = body.product_ids
    if len(ids) != len(set(ids)) or product.id in ids:
        raise RELATED_INVALID.error()
    found = set(
        await ctx.db.scalars(
            select(Product.id).where(Product.id.in_(ids), Product.deleted_at.is_(None))
        )
    )
    if found != set(ids):
        raise RELATED_INVALID.error()
    before = [str(i) for i in await related_ids(ctx.db, product.id)]
    await ctx.db.execute(delete(ProductRelation).where(ProductRelation.product_id == product.id))
    ctx.db.add_all(
        ProductRelation(product_id=product.id, related_product_id=related, position=position)
        for position, related in enumerate(ids)
    )
    ctx.record(
        "catalog.product.related_set",
        "product",
        product.id,
        before={"related": list(before)},
        after={"related": [str(i) for i in ids]},
    )
    tags = visibility_tags(product, product.category_id) if is_visible(product) else ()
    await ctx.commit_and_invalidate(*tags)
    return await related_out(ctx.db, ctx.resources.storage, product.id)
