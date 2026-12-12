import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, Integer, String, text
from sqlalchemy.orm import Mapped, mapped_column

from commerce_api.db.base import Base, CreatedAt, Timestamps, UUIDPrimaryKey, non_negative, str_enum
from commerce_api.db.enums import StockMovementReason


class InventoryItem(UUIDPrimaryKey, Timestamps, Base):
    """Stock for exactly one variant or raw material. Changes go through stock_movements under a
    row lock (SELECT … FOR UPDATE); the CHECKs make overselling impossible even if code is wrong."""

    __tablename__ = "inventory_items"
    __table_args__ = (
        *non_negative("on_hand", "reserved", "low_stock_threshold"),
        CheckConstraint("reserved <= on_hand", name="reserved_within_on_hand"),
        CheckConstraint("num_nonnulls(variant_id, raw_material_id) = 1", name="exactly_one_target"),
    )

    variant_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("product_variants.id", ondelete="RESTRICT"), unique=True
    )
    raw_material_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("raw_materials.id", ondelete="RESTRICT"), unique=True
    )
    on_hand: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    reserved: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    low_stock_threshold: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    # Set when a low-stock alert went out; cleared once stock is back above the threshold, so
    # each dip alerts once (CP-8).
    low_stock_alerted_at: Mapped[datetime | None]


class StockMovement(UUIDPrimaryKey, CreatedAt, Base):
    """Append-only stock ledger (UPDATE/DELETE blocked by trigger and grants)."""

    __tablename__ = "stock_movements"
    __table_args__ = (CheckConstraint("delta <> 0", name="delta_non_zero"),)

    inventory_item_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("inventory_items.id", ondelete="RESTRICT"), index=True
    )
    delta: Mapped[int] = mapped_column(Integer)
    reason: Mapped[StockMovementReason] = mapped_column(
        str_enum(StockMovementReason, "stock_movement_reason")
    )
    # What caused it, e.g. ("order", <order id>); polymorphic, so no FK.
    reference_type: Mapped[str | None] = mapped_column(String(40))
    reference_id: Mapped[uuid.UUID | None]
    note: Mapped[str | None] = mapped_column(String(500))
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
