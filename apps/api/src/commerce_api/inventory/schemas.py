"""Admin inventory API shapes."""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from commerce_api.db.enums import MaterialUnit, StockMovementReason

Note = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]
MaterialCode = Annotated[
    str, StringConstraints(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$", min_length=2, max_length=64)
]
Quantity = Annotated[int, Field(ge=-1_000_000, le=1_000_000)]
Threshold = Annotated[int, Field(ge=0, le=1_000_000)]


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class _Out(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


ItemKind = Literal["variant", "material"]


class InventoryFilters(_In):
    kind: ItemKind | None = None
    low: bool = False
    q: Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] | None = None
    page: Annotated[int, Field(ge=1, le=10_000)] = 1
    page_size: Annotated[int, Field(ge=1, le=100)] = 50


class InventoryItemOut(_Out):
    id: uuid.UUID
    kind: ItemKind
    name: str
    # SKU for a variant, the material code for a raw material.
    code: str
    detail: str | None
    unit: str
    on_hand: int
    reserved: int
    available: int
    low_stock_threshold: int
    low: bool


class InventoryPage(_Out):
    items: list[InventoryItemOut]
    total: int
    page: int
    page_size: int


class MovementOut(_Out):
    id: uuid.UUID
    delta: int
    reason: StockMovementReason
    reference_type: str | None
    reference_id: uuid.UUID | None
    note: str | None
    actor_name: str | None
    created_at: datetime


class InventoryItemDetail(_Out):
    item: InventoryItemOut
    movements: list[MovementOut]


ManualReason = Literal["receipt", "adjustment", "damage"]


class MovementIn(_In):
    """A receipt adds stock, damage removes it, an adjustment corrects a count either way."""

    reason: ManualReason
    delta: Quantity
    note: Note


class ThresholdIn(_In):
    low_stock_threshold: Threshold


class MaterialIn(_In):
    code: MaterialCode
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=120)]
    unit: MaterialUnit
    low_stock_threshold: Threshold = 0
