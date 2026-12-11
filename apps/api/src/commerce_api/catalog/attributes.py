import uuid
from typing import Final

from sqlalchemy import exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from commerce_api.catalog.common import CATALOG_TAG, Ctx, check_version, require_value, snapshot
from commerce_api.catalog.problems import (
    ATTRIBUTE_CODE_TAKEN,
    ATTRIBUTE_IN_USE,
    ATTRIBUTE_NOT_FOUND,
    HEX_NOT_ALLOWED,
    HEX_REQUIRED,
    ORDER_MISMATCH,
    VALUE_CODE_TAKEN,
    VALUE_IN_USE,
    VALUE_NOT_FOUND,
    VALUES_NOT_ALLOWED,
)
from commerce_api.catalog.schemas import (
    AttributeCreate,
    AttributeOut,
    AttributeUpdate,
    AttributeValueIn,
    AttributeValueOut,
    AttributeValueUpdate,
)
from commerce_api.db.enums import AttributeKind
from commerce_api.db.models import (
    Attribute,
    AttributeValue,
    ProductAttributeValue,
    VariantOption,
)

_FIELDS: Final = ["code", "name", "kind", "is_variant_axis", "is_filterable", "unit"]
_VALUE_FIELDS: Final = ["code", "label", "hex_color", "position"]
VALUED_KINDS: Final = frozenset(
    {AttributeKind.SELECT, AttributeKind.MULTISELECT, AttributeKind.COLOR}
)


async def _attribute(db: AsyncSession, attribute_id: uuid.UUID, *, lock: bool = False) -> Attribute:
    query = select(Attribute).where(Attribute.id == attribute_id)
    attribute = await db.scalar(query.with_for_update() if lock else query)
    if attribute is None:
        raise ATTRIBUTE_NOT_FOUND.error()
    return attribute


async def _values(
    db: AsyncSession, attribute_ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[AttributeValueOut]]:
    rows = await db.scalars(
        select(AttributeValue)
        .where(AttributeValue.attribute_id.in_(attribute_ids))
        .order_by(AttributeValue.position, AttributeValue.label)
    )
    grouped: dict[uuid.UUID, list[AttributeValueOut]] = {i: [] for i in attribute_ids}
    for value in rows:
        grouped[value.attribute_id].append(
            AttributeValueOut(
                id=value.id,
                code=value.code,
                label=value.label,
                hex_color=value.hex_color,
                position=value.position,
            )
        )
    return grouped


def _out(attribute: Attribute, values: list[AttributeValueOut]) -> AttributeOut:
    return AttributeOut(
        id=attribute.id,
        code=attribute.code,
        name=attribute.name,
        kind=attribute.kind,
        is_variant_axis=attribute.is_variant_axis,
        is_filterable=attribute.is_filterable,
        unit=attribute.unit,
        values=values,
        updated_at=attribute.updated_at,
    )


async def list_attributes(db: AsyncSession) -> list[AttributeOut]:
    attributes = list(await db.scalars(select(Attribute).order_by(Attribute.name)))
    values = await _values(db, [a.id for a in attributes])
    return [_out(a, values[a.id]) for a in attributes]


async def get_attribute(db: AsyncSession, attribute_id: uuid.UUID) -> AttributeOut:
    attribute = await _attribute(db, attribute_id)
    return _out(attribute, (await _values(db, [attribute.id]))[attribute.id])


async def create_attribute(ctx: Ctx, body: AttributeCreate) -> AttributeOut:
    if await ctx.db.scalar(select(Attribute.id).where(Attribute.code == body.code)):
        raise ATTRIBUTE_CODE_TAKEN.error()
    attribute = Attribute(
        code=body.code,
        name=body.name,
        kind=body.kind,
        is_variant_axis=body.is_variant_axis,
        is_filterable=body.is_filterable,
        unit=body.unit,
    )
    ctx.db.add(attribute)
    await ctx.db.flush()
    ctx.record(
        "catalog.attribute.created",
        "attribute",
        attribute.id,
        after=snapshot(attribute, _FIELDS),
    )
    await ctx.commit_and_invalidate()
    return await get_attribute(ctx.db, attribute.id)


async def update_attribute(
    ctx: Ctx, attribute_id: uuid.UUID, body: AttributeUpdate
) -> AttributeOut:
    """Code, kind and variant-axis are fixed once created: products and variants already
    reference the attribute by them."""
    attribute = await _attribute(ctx.db, attribute_id, lock=True)
    check_version(attribute.updated_at, body.expected_updated_at)
    before = snapshot(attribute, _FIELDS)
    if "name" in body.model_fields_set:
        attribute.name = require_value("name", body.name)
    if "is_filterable" in body.model_fields_set:
        attribute.is_filterable = require_value("is_filterable", body.is_filterable)
    if "unit" in body.model_fields_set:
        attribute.unit = body.unit
    await ctx.db.flush()
    ctx.record(
        "catalog.attribute.updated",
        "attribute",
        attribute.id,
        before=before,
        after=snapshot(attribute, _FIELDS),
    )
    await ctx.commit_and_invalidate(CATALOG_TAG)
    return await get_attribute(ctx.db, attribute.id)


async def _attribute_in_use(db: AsyncSession, attribute_id: uuid.UUID) -> bool:
    used = or_(
        exists().where(VariantOption.attribute_id == attribute_id),
        exists().where(ProductAttributeValue.attribute_id == attribute_id),
    )
    return bool(await db.scalar(select(used)))


async def _value_in_use(db: AsyncSession, value_id: uuid.UUID) -> bool:
    used = or_(
        exists().where(VariantOption.attribute_value_id == value_id),
        exists().where(ProductAttributeValue.attribute_value_id == value_id),
    )
    return bool(await db.scalar(select(used)))


async def delete_attribute(ctx: Ctx, attribute_id: uuid.UUID) -> None:
    attribute = await _attribute(ctx.db, attribute_id, lock=True)
    if await _attribute_in_use(ctx.db, attribute.id):
        raise ATTRIBUTE_IN_USE.error()
    ctx.record(
        "catalog.attribute.deleted",
        "attribute",
        attribute.id,
        before=snapshot(attribute, _FIELDS),
    )
    await ctx.db.delete(attribute)
    await ctx.commit_and_invalidate(CATALOG_TAG)


def _check_color(attribute: Attribute, hex_color: str | None) -> str | None:
    if attribute.kind is AttributeKind.COLOR:
        if hex_color is None:
            raise HEX_REQUIRED.error()
        return hex_color.upper()
    if hex_color is not None:
        raise HEX_NOT_ALLOWED.error()
    return None


async def add_value(ctx: Ctx, attribute_id: uuid.UUID, body: AttributeValueIn) -> AttributeOut:
    attribute = await _attribute(ctx.db, attribute_id, lock=True)
    if attribute.kind not in VALUED_KINDS:
        raise VALUES_NOT_ALLOWED.error()
    hex_color = _check_color(attribute, body.hex_color)
    taken = await ctx.db.scalar(
        select(AttributeValue.id).where(
            AttributeValue.attribute_id == attribute.id, AttributeValue.code == body.code
        )
    )
    if taken is not None:
        raise VALUE_CODE_TAKEN.error()
    position = await ctx.db.scalar(
        select(func.coalesce(func.max(AttributeValue.position) + 1, 0)).where(
            AttributeValue.attribute_id == attribute.id
        )
    )
    value = AttributeValue(
        attribute_id=attribute.id,
        code=body.code,
        label=body.label,
        hex_color=hex_color,
        position=position or 0,
    )
    ctx.db.add(value)
    await ctx.db.flush()
    ctx.record(
        "catalog.attribute_value.created",
        "attribute_value",
        value.id,
        after=snapshot(value, _VALUE_FIELDS),
    )
    await ctx.commit_and_invalidate()
    return await get_attribute(ctx.db, attribute.id)


async def _value(db: AsyncSession, attribute_id: uuid.UUID, value_id: uuid.UUID) -> AttributeValue:
    value = await db.scalar(
        select(AttributeValue)
        .where(AttributeValue.id == value_id, AttributeValue.attribute_id == attribute_id)
        .with_for_update()
    )
    if value is None:
        raise VALUE_NOT_FOUND.error()
    return value


async def update_value(
    ctx: Ctx, attribute_id: uuid.UUID, value_id: uuid.UUID, body: AttributeValueUpdate
) -> AttributeOut:
    attribute = await _attribute(ctx.db, attribute_id)
    value = await _value(ctx.db, attribute.id, value_id)
    before = snapshot(value, _VALUE_FIELDS)
    if "label" in body.model_fields_set:
        value.label = require_value("label", body.label)
    if "hex_color" in body.model_fields_set:
        value.hex_color = _check_color(attribute, body.hex_color)
    await ctx.db.flush()
    ctx.record(
        "catalog.attribute_value.updated",
        "attribute_value",
        value.id,
        before=before,
        after=snapshot(value, _VALUE_FIELDS),
    )
    await ctx.commit_and_invalidate(CATALOG_TAG)
    return await get_attribute(ctx.db, attribute.id)


async def delete_value(ctx: Ctx, attribute_id: uuid.UUID, value_id: uuid.UUID) -> AttributeOut:
    value = await _value(ctx.db, attribute_id, value_id)
    if await _value_in_use(ctx.db, value.id):
        raise VALUE_IN_USE.error()
    ctx.record(
        "catalog.attribute_value.deleted",
        "attribute_value",
        value.id,
        before=snapshot(value, _VALUE_FIELDS),
    )
    await ctx.db.delete(value)
    await ctx.commit_and_invalidate()
    return await get_attribute(ctx.db, attribute_id)


async def reorder_values(ctx: Ctx, attribute_id: uuid.UUID, ids: list[uuid.UUID]) -> AttributeOut:
    attribute = await _attribute(ctx.db, attribute_id, lock=True)
    values = list(
        await ctx.db.scalars(
            select(AttributeValue).where(AttributeValue.attribute_id == attribute.id)
        )
    )
    if len(ids) != len(set(ids)) or set(ids) != {v.id for v in values}:
        raise ORDER_MISMATCH.error()
    position = {value_id: index for index, value_id in enumerate(ids)}
    for value in values:
        value.position = position[value.id]
    ctx.record(
        "catalog.attribute_value.reordered",
        "attribute",
        attribute.id,
        after={"order": [str(i) for i in ids]},
    )
    await ctx.commit_and_invalidate(CATALOG_TAG)
    return await get_attribute(ctx.db, attribute.id)
