"""Admin inventory: stock per variant and raw material, the movement ledger, low-stock
thresholds and raw materials. Sales, reservations and production use are recorded by the order
flow itself; staff record receipts, counted adjustments and damage."""

import uuid
from enum import Enum
from typing import Annotated, Final

from fastapi import APIRouter, Depends, Query, status

from commerce_api.auth.deps import admin_ip_allowed
from commerce_api.auth.routes_common import ERROR, Responses
from commerce_api.inventory import admin
from commerce_api.inventory.schemas import (
    InventoryFilters,
    InventoryItemDetail,
    InventoryItemOut,
    InventoryPage,
    MaterialIn,
    MovementIn,
    ThresholdIn,
)
from commerce_api.orders.deps import InventoryAdjust, InventoryConfigure, InventoryRead

router = APIRouter(prefix="/admin/inventory", dependencies=[Depends(admin_ip_allowed)])

_TAGS: Final[list[str | Enum]] = ["admin-inventory"]
ERRORS: Final[Responses] = {
    status.HTTP_401_UNAUTHORIZED: ERROR,
    status.HTTP_403_FORBIDDEN: ERROR,
    status.HTTP_404_NOT_FOUND: ERROR,
    status.HTTP_409_CONFLICT: ERROR,
    status.HTTP_422_UNPROCESSABLE_CONTENT: ERROR,
    status.HTTP_429_TOO_MANY_REQUESTS: ERROR,
}


@router.get("", tags=_TAGS, responses=ERRORS, summary="Stock levels, lowest cover first")
async def list_items(
    ctx: InventoryRead, filters: Annotated[InventoryFilters, Query()]
) -> InventoryPage:
    return await admin.list_items(ctx.db, filters)


@router.get(
    "/{item_id:uuid}", tags=_TAGS, responses=ERRORS, summary="One item and its recent movements"
)
async def get_item(item_id: uuid.UUID, ctx: InventoryRead) -> InventoryItemDetail:
    return await admin.detail(ctx.db, item_id)


@router.post(
    "/{item_id:uuid}/movements",
    tags=_TAGS,
    responses=ERRORS,
    status_code=status.HTTP_201_CREATED,
    summary="Record a receipt, a counted adjustment or damage",
)
async def record_movement(
    item_id: uuid.UUID, body: MovementIn, ctx: InventoryAdjust
) -> InventoryItemDetail:
    return await admin.record_movement(ctx, item_id, body)


@router.put(
    "/{item_id:uuid}/threshold", tags=_TAGS, responses=ERRORS, summary="Set the low-stock level"
)
async def set_threshold(
    item_id: uuid.UUID, body: ThresholdIn, ctx: InventoryConfigure
) -> InventoryItemOut:
    return await admin.set_threshold(ctx, item_id, body)


@router.post(
    "/materials",
    tags=_TAGS,
    responses=ERRORS,
    status_code=status.HTTP_201_CREATED,
    summary="Add a raw material to track",
)
async def create_material(body: MaterialIn, ctx: InventoryConfigure) -> InventoryItemOut:
    return await admin.create_material(ctx, body)
