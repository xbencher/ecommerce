"""Stock changes for order operations, through the append-only ledger (ADR 0016).

Rows are always locked in id order (no deadlocks between concurrent orders), and the table's
CHECKs (`on_hand >= 0`, `reserved <= on_hand`) back every rule here. What each movement's
`delta` counts depends on its reason:
- `reservation` / `release`: units held for an order (`reserved`);
- `sale`: held units leaving with a shipment (`on_hand` and `reserved` both fall);
- `receipt`, `adjustment`, `return`, `production`, `damage`: units on hand.
"""

import uuid
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Final

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from commerce_api.db.enums import StockMovementReason, UserKind
from commerce_api.db.ids import uuid7
from commerce_api.db.models import (
    InventoryItem,
    Permission,
    ProductVariant,
    RawMaterial,
    RolePermission,
    StockMovement,
    User,
    UserRole,
)
from commerce_api.notifications import outbox
from commerce_api.notifications.messages import LowStock, StockLine, Template
from commerce_api.orders.production import UNIT_LABELS

log = structlog.get_logger(__name__)

ALERT_PERMISSION: Final = "inventory:adjust"


@dataclass(frozen=True, slots=True)
class Shortage:
    name: str
    needed: int
    available: int
    unit: str


async def lock_for_variants(
    db: AsyncSession, variant_ids: Iterable[uuid.UUID]
) -> dict[uuid.UUID, InventoryItem]:
    ids = set(variant_ids)
    if not ids:
        return {}
    rows = await db.scalars(
        select(InventoryItem)
        .where(InventoryItem.variant_id.in_(ids))
        .order_by(InventoryItem.id)
        .with_for_update()
    )
    return {row.variant_id: row for row in rows if row.variant_id is not None}


async def lock_for_materials(
    db: AsyncSession, material_ids: Iterable[uuid.UUID]
) -> dict[uuid.UUID, InventoryItem]:
    ids = set(material_ids)
    if not ids:
        return {}
    rows = await db.scalars(
        select(InventoryItem)
        .where(InventoryItem.raw_material_id.in_(ids))
        .order_by(InventoryItem.id)
        .with_for_update()
    )
    return {row.raw_material_id: row for row in rows if row.raw_material_id is not None}


@dataclass(frozen=True, slots=True)
class Reference:
    """What caused a movement, and who."""

    kind: str
    id: uuid.UUID
    actor_id: uuid.UUID | None
    note: str


def record(
    db: AsyncSession,
    item: InventoryItem,
    reason: StockMovementReason,
    delta: int,
    ref: Reference,
) -> None:
    """Applies a movement to a locked item and writes it to the ledger. Does not commit."""
    match reason:
        case StockMovementReason.RESERVATION | StockMovementReason.RELEASE:
            item.reserved += delta
        case StockMovementReason.SALE:
            item.on_hand += delta
            item.reserved += delta
        case _:
            item.on_hand += delta
    db.add(
        StockMovement(
            id=uuid7(),
            inventory_item_id=item.id,
            delta=delta,
            reason=reason,
            reference_type=ref.kind,
            reference_id=ref.id,
            note=ref.note[:500],
            actor_user_id=ref.actor_id,
        )
    )


def consume_materials(
    db: AsyncSession,
    stock: Mapping[uuid.UUID, InventoryItem],
    needed: Mapping[uuid.UUID, tuple[str, str, int]],
    ref: Reference,
) -> list[Shortage]:
    """Takes raw material for production. `needed` maps material id to (name, unit label,
    quantity). Returns the shortages and changes nothing if there are any."""
    shortages = []
    for material_id, (name, unit, quantity) in needed.items():
        item = stock.get(material_id)
        available = 0 if item is None else item.on_hand - item.reserved
        if available < quantity:
            shortages.append(Shortage(name=name, needed=quantity, available=available, unit=unit))
    if shortages:
        return shortages
    for material_id, (_, _, quantity) in needed.items():
        record(db, stock[material_id], StockMovementReason.PRODUCTION, -quantity, ref)
    return []


# ---------------------------------------------------------------- low-stock alerts


async def _labels(db: AsyncSession, items: list[InventoryItem]) -> dict[uuid.UUID, tuple[str, str]]:
    """Item id -> (name, unit label) for the alert email."""
    labels: dict[uuid.UUID, tuple[str, str]] = {}
    variant_ids = [i.variant_id for i in items if i.variant_id is not None]
    material_ids = [i.raw_material_id for i in items if i.raw_material_id is not None]
    variants = {
        v.id: v
        for v in await db.scalars(select(ProductVariant).where(ProductVariant.id.in_(variant_ids)))
    }
    materials = {
        m.id: m
        for m in await db.scalars(select(RawMaterial).where(RawMaterial.id.in_(material_ids)))
    }
    for item in items:
        if item.variant_id is not None and item.variant_id in variants:
            labels[item.id] = (f"SKU {variants[item.variant_id].sku}", "pcs")
        elif item.raw_material_id is not None and item.raw_material_id in materials:
            material = materials[item.raw_material_id]
            labels[item.id] = (material.name, UNIT_LABELS[material.unit])
    return labels


async def alert_recipients(db: AsyncSession) -> list[str]:
    """Active staff whose roles grant `inventory:adjust`."""
    rows = await db.scalars(
        select(User.email)
        .join(UserRole, UserRole.user_id == User.id)
        .join(RolePermission, RolePermission.role_id == UserRole.role_id)
        .join(Permission, Permission.id == RolePermission.permission_id)
        .where(
            Permission.key == ALERT_PERMISSION,
            User.kind == UserKind.STAFF,
            User.is_active.is_(True),
            User.deleted_at.is_(None),
            User.blocked_at.is_(None),
        )
        .distinct()
    )
    return sorted(rows)


async def check_low_stock(db: AsyncSession, items: Iterable[InventoryItem]) -> None:
    """Alerts once per dip: when an item falls to its threshold, and again only after it has
    been restocked above it. Items must be locked by the caller. Does not commit."""
    now = datetime.now(UTC)
    newly_low: list[InventoryItem] = []
    for item in items:
        available = item.on_hand - item.reserved
        if item.low_stock_threshold <= 0:
            continue
        if available <= item.low_stock_threshold and item.low_stock_alerted_at is None:
            item.low_stock_alerted_at = now
            newly_low.append(item)
        elif available > item.low_stock_threshold and item.low_stock_alerted_at is not None:
            item.low_stock_alerted_at = None
    if not newly_low:
        return
    labels = await _labels(db, newly_low)
    lines = [
        StockLine(
            name=labels.get(item.id, ("Inventory item", ""))[0],
            available=item.on_hand - item.reserved,
            threshold=item.low_stock_threshold,
            unit=labels.get(item.id, ("", ""))[1],
        )
        for item in newly_low
    ]
    stamp = int(now.timestamp())
    for recipient in await alert_recipients(db):
        await outbox.enqueue(
            db,
            Template.LOW_STOCK,
            recipient,
            LowStock(lines=lines),
            dedupe_key=f"low_stock:{newly_low[0].id}:{stamp}:{recipient}",
        )
    log.info("inventory.low_stock_alerted", items=len(newly_low))
