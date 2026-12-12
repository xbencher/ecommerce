"""Admin inventory: stock per variant and per raw material, the movement ledger, receipts and
adjustments, low-stock thresholds and new raw materials (ADR 0016)."""

import uuid
from typing import TYPE_CHECKING, Final

from sqlalchemy import ColumnElement, Select, and_, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from commerce_api.catalog.common import Ctx
from commerce_api.db.enums import StockMovementReason
from commerce_api.db.ids import uuid7
from commerce_api.db.models import (
    InventoryItem,
    Product,
    ProductVariant,
    RawMaterial,
    StockMovement,
    User,
)
from commerce_api.inventory import stock
from commerce_api.inventory.schemas import (
    InventoryFilters,
    InventoryItemDetail,
    InventoryItemOut,
    InventoryPage,
    ItemKind,
    MaterialIn,
    MovementIn,
    MovementOut,
    ThresholdIn,
)
from commerce_api.inventory.stock import Reference
from commerce_api.orders.problems import ITEM_NOT_FOUND, NOTE_REQUIRED, SKU_TAKEN, STOCK_NEGATIVE
from commerce_api.orders.production import UNIT_LABELS

if TYPE_CHECKING:
    from commerce_api.domain.json import JsonObject

_MOVEMENTS_SHOWN: Final = 100
_REASONS: Final = {
    "receipt": StockMovementReason.RECEIPT,
    "adjustment": StockMovementReason.ADJUSTMENT,
    "damage": StockMovementReason.DAMAGE,
}


def _base() -> Select[InventoryItem, ProductVariant, Product, RawMaterial]:
    """Item with its variant and product, or its raw material (outer joins: either side may
    be None at run time, which `_out` handles)."""
    return (
        select(InventoryItem, ProductVariant, Product, RawMaterial)
        .outerjoin(ProductVariant, ProductVariant.id == InventoryItem.variant_id)
        .outerjoin(Product, Product.id == ProductVariant.product_id)
        .outerjoin(RawMaterial, RawMaterial.id == InventoryItem.raw_material_id)
    )


def _out(
    item: InventoryItem,
    variant: ProductVariant | None,
    product: Product | None,
    material: RawMaterial | None,
) -> InventoryItemOut:
    available = item.on_hand - item.reserved
    kind: ItemKind
    if material is not None:
        kind, name, code, detail, unit = (
            "material",
            material.name,
            material.code,
            None,
            UNIT_LABELS[material.unit],
        )
    else:
        kind = "variant"
        name = product.name if product is not None else "Retired product"
        code = variant.sku if variant is not None else ""
        detail = None
        unit = "pcs"
    return InventoryItemOut(
        id=item.id,
        kind=kind,
        name=name,
        code=code,
        detail=detail,
        unit=unit,
        on_hand=item.on_hand,
        reserved=item.reserved,
        available=available,
        low_stock_threshold=item.low_stock_threshold,
        low=item.low_stock_threshold > 0 and available <= item.low_stock_threshold,
    )


def _filters(filters: InventoryFilters) -> list[ColumnElement[bool]]:
    where: list[ColumnElement[bool]] = []
    if filters.kind == "variant":
        where.append(InventoryItem.variant_id.is_not(None))
    elif filters.kind == "material":
        where.append(InventoryItem.raw_material_id.is_not(None))
    if filters.low:
        where.append(
            and_(
                InventoryItem.low_stock_threshold > 0,
                InventoryItem.on_hand - InventoryItem.reserved <= InventoryItem.low_stock_threshold,
            )
        )
    if filters.q:
        pattern = f"%{filters.q.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')}%"
        where.append(
            or_(
                Product.name.ilike(pattern, escape="\\"),
                ProductVariant.sku.ilike(pattern, escape="\\"),
                RawMaterial.name.ilike(pattern, escape="\\"),
                RawMaterial.code.ilike(pattern, escape="\\"),
            )
        )
    return where


async def list_items(db: AsyncSession, filters: InventoryFilters) -> InventoryPage:
    where = _filters(filters)
    total = await db.scalar(
        select(func.count())
        .select_from(InventoryItem)
        .outerjoin(ProductVariant, ProductVariant.id == InventoryItem.variant_id)
        .outerjoin(Product, Product.id == ProductVariant.product_id)
        .outerjoin(RawMaterial, RawMaterial.id == InventoryItem.raw_material_id)
        .where(*where)
    )
    rows = await db.execute(
        _base()
        .where(*where)
        .order_by(
            (InventoryItem.on_hand - InventoryItem.reserved - InventoryItem.low_stock_threshold),
            InventoryItem.id,
        )
        .offset((filters.page - 1) * filters.page_size)
        .limit(filters.page_size)
    )
    return InventoryPage(
        items=[_out(*row) for row in rows],
        total=total or 0,
        page=filters.page,
        page_size=filters.page_size,
    )


async def _one(db: AsyncSession, item_id: uuid.UUID) -> InventoryItemOut:
    row = (await db.execute(_base().where(InventoryItem.id == item_id))).first()
    if row is None:
        raise ITEM_NOT_FOUND.error()
    return _out(*row)


async def detail(db: AsyncSession, item_id: uuid.UUID) -> InventoryItemDetail:
    item = await _one(db, item_id)
    rows = await db.execute(
        select(StockMovement, User.full_name)
        .outerjoin(User, User.id == StockMovement.actor_user_id)
        .where(StockMovement.inventory_item_id == item_id)
        .order_by(StockMovement.created_at.desc(), StockMovement.id.desc())
        .limit(_MOVEMENTS_SHOWN)
    )
    return InventoryItemDetail(
        item=item,
        movements=[
            MovementOut(
                id=movement.id,
                delta=movement.delta,
                reason=movement.reason,
                reference_type=movement.reference_type,
                reference_id=movement.reference_id,
                note=movement.note,
                actor_name=name,
                created_at=movement.created_at,
            )
            for movement, name in rows
        ],
    )


async def _locked(db: AsyncSession, item_id: uuid.UUID) -> InventoryItem:
    item = await db.scalar(
        select(InventoryItem).where(InventoryItem.id == item_id).with_for_update()
    )
    if item is None:
        raise ITEM_NOT_FOUND.error()
    return item


async def record_movement(ctx: Ctx, item_id: uuid.UUID, body: MovementIn) -> InventoryItemDetail:
    if (
        body.delta == 0
        or (body.reason == "receipt" and body.delta < 0)
        or (body.reason == "damage" and body.delta > 0)
    ):
        raise NOTE_REQUIRED.error()
    item = await _locked(ctx.db, item_id)
    if item.on_hand + body.delta < item.reserved:
        raise STOCK_NEGATIVE.error()
    before: JsonObject = {"on_hand": item.on_hand, "reserved": item.reserved}
    stock.record(
        ctx.db,
        item,
        _REASONS[body.reason],
        body.delta,
        Reference("manual", item.id, ctx.actor_id, body.note),
    )
    await stock.check_low_stock(ctx.db, [item])
    ctx.record(
        "inventory.movement",
        "inventory_item",
        item.id,
        before=before,
        after={"on_hand": item.on_hand, "reason": body.reason, "delta": body.delta},
    )
    await ctx.db.commit()
    return await detail(ctx.db, item_id)


async def set_threshold(ctx: Ctx, item_id: uuid.UUID, body: ThresholdIn) -> InventoryItemOut:
    item = await _locked(ctx.db, item_id)
    before: JsonObject = {"low_stock_threshold": item.low_stock_threshold}
    item.low_stock_threshold = body.low_stock_threshold
    await stock.check_low_stock(ctx.db, [item])
    ctx.record(
        "inventory.threshold",
        "inventory_item",
        item.id,
        before=before,
        after={"low_stock_threshold": item.low_stock_threshold},
    )
    await ctx.db.commit()
    return await _one(ctx.db, item_id)


async def create_material(ctx: Ctx, body: MaterialIn) -> InventoryItemOut:
    material = RawMaterial(id=uuid7(), code=body.code, name=body.name, unit=body.unit)
    item = InventoryItem(
        id=uuid7(),
        raw_material_id=material.id,
        on_hand=0,
        reserved=0,
        low_stock_threshold=body.low_stock_threshold,
    )
    ctx.db.add(material)
    try:
        await ctx.db.flush()
    except IntegrityError as exc:
        await ctx.db.rollback()
        raise SKU_TAKEN.error() from exc
    ctx.db.add(item)
    ctx.record(
        "inventory.material_created",
        "raw_material",
        material.id,
        after={"code": material.code, "unit": material.unit.value},
    )
    await ctx.db.commit()
    return await _one(ctx.db, item.id)
