"""Moving orders through fulfilment, with everything each step implies (ADR 0016).

Every change locks the order row, checks the move against the state machine and the actor's
permissions, applies its side effects, appends status history and an audit entry, and queues
the customer's email: one transaction, so all of it happens or none of it does.

Side effects by target state:
- design_review (system, on payment): one review row per customised line;
- in_production: raw material for every made-to-order line leaves stock (refused if short);
- shipped: held ready-stock units leave stock, the shipment is recorded and the GST invoice
  is numbered;
- delivered: the shipment's delivery time is recorded;
- returned: ready-stock units go back on hand;
- cancelled: held units are released and the coupon use given back.
"""

import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Final

import structlog
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from commerce_api.audit import AuditEvent, RequestMeta, record
from commerce_api.db.enums import (
    DesignReviewAction,
    DesignReviewStatus,
    OrderStatus,
    PaymentStatus,
    ReviewParty,
    StockMovementReason,
)
from commerce_api.db.ids import uuid7
from commerce_api.db.models import (
    CouponRedemption,
    DesignReview,
    DesignReviewEvent,
    Order,
    OrderItem,
    OrderStatusHistory,
    Payment,
    Shipment,
)
from commerce_api.inventory import stock
from commerce_api.inventory.stock import Reference, Shortage
from commerce_api.notifications import outbox
from commerce_api.notifications.messages import (
    OrderCancelled,
    OrderConfirmed,
    OrderDelivered,
    OrderLine,
    OrderRef,
    OrderShipped,
    ProductionStarted,
    Template,
)
from commerce_api.orders import invoices, production, states
from commerce_api.orders.problems import (
    FORBIDDEN,
    INVOICING_UNAVAILABLE,
    MATERIALS_SHORT,
    MOVE_NOT_ALLOWED,
    NOTE_REQUIRED,
    ORDER_NOT_FOUND,
    STALE,
)
from commerce_api.orders.production import UNIT_LABELS
from commerce_api.orders.states import OrderShape

log = structlog.get_logger(__name__)

SYSTEM: Final = RequestMeta(ip=None, user_agent=None, request_id=None)


@dataclass(frozen=True, slots=True)
class Actor:
    """A member of staff acting through the admin."""

    user_id: uuid.UUID
    permissions: frozenset[str]
    meta: RequestMeta


@dataclass(frozen=True, slots=True)
class Loaded:
    order: Order
    items: list[OrderItem]
    reviews: list[DesignReview]

    @property
    def shape(self) -> OrderShape:
        return shape_of(self.items, self.reviews)


def shape_of(items: list[OrderItem], reviews: list[DesignReview]) -> OrderShape:
    customised = any(item.design_spec is not None for item in items)
    return OrderShape(
        customised=customised,
        made_to_order=any(item.reserved_quantity < item.quantity for item in items),
        proofs_approved=customised
        and bool(reviews)
        and all(review.status is DesignReviewStatus.APPROVED for review in reviews),
    )


async def load(db: AsyncSession, order_id: uuid.UUID, *, lock: bool) -> Loaded:
    query = select(Order).where(Order.id == order_id)
    order = await db.scalar(query.with_for_update() if lock else query)
    if order is None:
        raise ORDER_NOT_FOUND.error()
    items = list(
        await db.scalars(
            select(OrderItem).where(OrderItem.order_id == order_id).order_by(OrderItem.id)
        )
    )
    reviews = list(
        await db.scalars(
            select(DesignReview)
            .where(DesignReview.order_id == order_id)
            .order_by(DesignReview.created_at, DesignReview.id)
        )
    )
    return Loaded(order=order, items=items, reviews=reviews)


def customer_name(order: Order) -> str:
    name = order.shipping_address.get("full_name")
    return name[:120] if isinstance(name, str) and name else "there"


def order_ref(order: Order) -> dict[str, object]:
    return {"order_id": order.id, "number": order.number, "customer_name": customer_name(order)}


def _enter(
    db: AsyncSession,
    order: Order,
    target: OrderStatus,
    actor_id: uuid.UUID | None,
    note: str | None,
) -> None:
    source = order.status
    order.status = target
    db.add(
        OrderStatusHistory(
            id=uuid7(),
            order_id=order.id,
            from_status=source,
            to_status=target,
            actor_user_id=actor_id,
            note=None if note is None else note[:500],
        )
    )


def _audit_move(
    db: AsyncSession, meta: RequestMeta, order: Order, source: OrderStatus, actor: uuid.UUID | None
) -> None:
    record(
        db,
        meta,
        AuditEvent(
            action="order.status_changed",
            entity_type="order",
            entity_id=order.id,
            actor_user_id=actor,
            before={"status": source.value},
            after={"status": order.status.value},
        ),
    )


# ---------------------------------------------------------------- payment


async def after_payment(db: AsyncSession, order: Order) -> None:
    """A just-paid order: confirmation email, and design review if it holds customised pieces.
    Called inside the payment transaction. Does not commit."""
    items = list(
        await db.scalars(
            select(OrderItem).where(OrderItem.order_id == order.id).order_by(OrderItem.id)
        )
    )
    shape = shape_of(items, [])
    await outbox.enqueue(
        db,
        Template.ORDER_CONFIRMED,
        order.email,
        OrderConfirmed(
            **OrderRef.model_validate(order_ref(order)).model_dump(),
            lines=[
                OrderLine(
                    name=item.product_name[:120],
                    detail=item.variant_label[:300],
                    quantity=item.quantity,
                    total_minor=item.line_total_minor,
                )
                for item in items[:50]
            ],
            currency=order.currency,
            total_minor=order.total_minor,
            tax_minor=order.tax_minor,
            customised=shape.customised,
        ),
        dedupe_key=f"order_confirmed:{order.id}",
    )
    held = await stock.lock_for_variants(
        db, (i.variant_id for i in items if i.reserved_quantity and i.variant_id is not None)
    )
    await stock.check_low_stock(db, held.values())
    target = states.after_payment(shape)
    if target is None:
        return
    _enter(db, order, target, None, None)
    for item in items:
        if item.design_spec is None:
            continue
        review = DesignReview(id=uuid7(), order_id=order.id, order_item_id=item.id)
        db.add(review)
        await db.flush()
        db.add(
            DesignReviewEvent(
                id=uuid7(),
                review_id=review.id,
                party=ReviewParty.SYSTEM,
                action=DesignReviewAction.MESSAGE,
                message="Waiting for the atelier to review the design.",
            )
        )


# ---------------------------------------------------------------- production


def _materials_needed(items: list[OrderItem]) -> dict[uuid.UUID, tuple[str, str, int]]:
    needed: dict[uuid.UUID, tuple[str, str, int]] = {}
    totals: dict[uuid.UUID, int] = defaultdict(int)
    for item in items:
        spec = production.parse(item.snapshot)
        if spec is None:
            continue
        for use in spec.materials:
            totals[use.raw_material_id] += use.per_piece * item.quantity
            needed[use.raw_material_id] = (use.name, UNIT_LABELS[use.unit], 0)
    return {key: (name, unit, totals[key]) for key, (name, unit, _) in needed.items()}


async def _start_production(
    db: AsyncSession, loaded: Loaded, actor_id: uuid.UUID | None
) -> list[Shortage]:
    """Takes the raw material and queues the customer's email. Returns shortages (and then
    changes nothing)."""
    order = loaded.order
    needed = _materials_needed(loaded.items)
    held = await stock.lock_for_materials(db, needed)
    shortages = stock.consume_materials(
        db,
        held,
        needed,
        Reference("order", order.id, actor_id, f"Production of order {order.number}"),
    )
    if shortages:
        return shortages
    await stock.check_low_stock(db, held.values())
    await outbox.enqueue(
        db,
        Template.PRODUCTION_STARTED,
        order.email,
        ProductionStarted.model_validate(order_ref(order)),
        dedupe_key=f"production_started:{order.id}",
    )
    return []


def describe(shortages: list[Shortage]) -> str:
    return "; ".join(
        f"{s.name} needs {s.needed} {s.unit}, {s.available} {s.unit} available" for s in shortages
    )


async def start_production_if_ready(db: AsyncSession, order_id: uuid.UUID) -> bool:
    """After the customer approves the last proof: production starts by itself if the
    material is there. Otherwise the order waits for staff (logged). Does not commit."""
    loaded = await load(db, order_id, lock=True)
    order = loaded.order
    if order.status is not OrderStatus.DESIGN_REVIEW or not loaded.shape.proofs_approved:
        return False
    shortages = await _start_production(db, loaded, None)
    if shortages:
        log.warning("orders.production_waiting_for_material", order=str(order.id))
        return False
    _enter(db, order, OrderStatus.IN_PRODUCTION, None, "Every proof approved by the customer")
    _audit_move(db, SYSTEM, order, OrderStatus.DESIGN_REVIEW, None)
    return True


# ---------------------------------------------------------------- staff moves


def _check(loaded: Loaded, target: OrderStatus, actor: Actor, note: str | None) -> states.Move:
    order = loaded.order
    move = states.find(order.status, target, "staff")
    if move is None or not states.fits(move, loaded.shape):
        raise MOVE_NOT_ALLOWED.error(source=order.status.value, target=target.value)
    if move.permission not in actor.permissions:
        log.warning(
            "security.permission_denied", user_id=str(actor.user_id), missing=[move.permission]
        )
        raise FORBIDDEN.error()
    if move.note_required and not (note and note.strip()):
        raise NOTE_REQUIRED.error()
    return move


async def _release_holds(db: AsyncSession, loaded: Loaded, actor_id: uuid.UUID, note: str) -> None:
    held = await stock.lock_for_variants(
        db, (i.variant_id for i in loaded.items if i.reserved_quantity and i.variant_id)
    )
    ref = Reference("order", loaded.order.id, actor_id, note)
    for item in loaded.items:
        if item.reserved_quantity and item.variant_id in held:
            stock_item = held[item.variant_id]
            quantity = min(item.reserved_quantity, stock_item.reserved)
            if quantity:
                stock.record(db, stock_item, StockMovementReason.RELEASE, -quantity, ref)
    await stock.check_low_stock(db, held.values())


async def captured_payment(db: AsyncSession, order_id: uuid.UUID) -> Payment | None:
    return await db.scalar(
        select(Payment)
        .where(
            Payment.order_id == order_id,
            Payment.status.in_(
                [PaymentStatus.CAPTURED, PaymentStatus.PARTIALLY_REFUNDED, PaymentStatus.REFUNDED]
            ),
        )
        .order_by(Payment.created_at.desc())
        .limit(1)
    )


async def _cancel(db: AsyncSession, loaded: Loaded, actor_id: uuid.UUID, note: str) -> None:
    order = loaded.order
    await _release_holds(db, loaded, actor_id, f"Order {order.number} cancelled")
    await db.execute(delete(CouponRedemption).where(CouponRedemption.order_id == order.id))
    paid = await captured_payment(db, order.id)
    await outbox.enqueue(
        db,
        Template.ORDER_CANCELLED,
        order.email,
        OrderCancelled(
            **OrderRef.model_validate(order_ref(order)).model_dump(),
            reason=note[:1000],
            refund_due=paid is not None,
        ),
        dedupe_key=f"order_cancelled:{order.id}",
    )


async def _restock_return(db: AsyncSession, loaded: Loaded, actor_id: uuid.UUID) -> None:
    held = await stock.lock_for_variants(
        db, (i.variant_id for i in loaded.items if i.reserved_quantity and i.variant_id)
    )
    ref = Reference("order", loaded.order.id, actor_id, f"Return of order {loaded.order.number}")
    for item in loaded.items:
        if item.reserved_quantity and item.variant_id in held:
            stock.record(
                db, held[item.variant_id], StockMovementReason.RETURN, item.reserved_quantity, ref
            )
    await stock.check_low_stock(db, held.values())


@dataclass(frozen=True, slots=True)
class Change:
    """A requested move: where to, from which state the requester saw, and why."""

    target: OrderStatus
    expected: OrderStatus
    note: str | None = None


async def staff_move(db: AsyncSession, order_id: uuid.UUID, change: Change, actor: Actor) -> Order:
    """Any staff move except shipping (see `ship`). Commits."""
    target, expected, note = change.target, change.expected, change.note
    loaded = await load(db, order_id, lock=True)
    order = loaded.order
    if order.status is not expected:
        raise STALE.error()
    if target is OrderStatus.SHIPPED:
        raise MOVE_NOT_ALLOWED.error(source=order.status.value, target=target.value)
    _check(loaded, target, actor, note)
    source = order.status
    clean_note = note.strip() if note else None
    match target:
        case OrderStatus.IN_PRODUCTION if source is not OrderStatus.QUALITY_CHECK:
            shortages = await _start_production(db, loaded, actor.user_id)
            if shortages:
                raise MATERIALS_SHORT.error(details=describe(shortages))
        case OrderStatus.CANCELLED:
            await _cancel(db, loaded, actor.user_id, clean_note or "")
        case OrderStatus.DELIVERED:
            shipment = await db.scalar(select(Shipment).where(Shipment.order_id == order.id))
            if shipment is not None:
                shipment.delivered_at = max(datetime.now(UTC), shipment.shipped_at)
            await outbox.enqueue(
                db,
                Template.ORDER_DELIVERED,
                order.email,
                OrderDelivered.model_validate(order_ref(order)),
                dedupe_key=f"order_delivered:{order.id}",
            )
        case OrderStatus.RETURNED:
            await _restock_return(db, loaded, actor.user_id)
        case _:
            pass
    _enter(db, order, target, actor.user_id, clean_note)
    _audit_move(db, actor.meta, order, source, actor.user_id)
    await db.commit()
    return order


@dataclass(frozen=True, slots=True)
class Dispatch:
    carrier: str
    tracking_number: str
    tracking_url: str | None


async def ship(
    db: AsyncSession,
    order_id: uuid.UUID,
    dispatch: Dispatch,
    *,
    actor: Actor,
    expected: OrderStatus,
) -> Order:
    """Quality-checked order leaves: stock, shipment, invoice, email. Commits."""
    loaded = await load(db, order_id, lock=True)
    order = loaded.order
    if order.status is not expected:
        raise STALE.error()
    _check(loaded, OrderStatus.SHIPPED, actor, None)
    seller = await invoices.legal_entity(db)
    if seller is None:
        raise INVOICING_UNAVAILABLE.error()
    now = datetime.now(UTC)
    held = await stock.lock_for_variants(
        db, (i.variant_id for i in loaded.items if i.reserved_quantity and i.variant_id)
    )
    ref = Reference("order", order.id, actor.user_id, f"Shipped with order {order.number}")
    for item in loaded.items:
        if item.reserved_quantity and item.variant_id in held:
            stock.record(
                db, held[item.variant_id], StockMovementReason.SALE, -item.reserved_quantity, ref
            )
    db.add(
        Shipment(
            id=uuid7(),
            order_id=order.id,
            carrier=dispatch.carrier,
            tracking_number=dispatch.tracking_number,
            tracking_url=dispatch.tracking_url,
            shipped_at=now,
            created_by_id=actor.user_id,
        )
    )
    invoice = await invoices.issue(db, order, seller, now)
    source = order.status
    _enter(db, order, OrderStatus.SHIPPED, actor.user_id, f"Invoice {invoice.number}")
    await outbox.enqueue(
        db,
        Template.ORDER_SHIPPED,
        order.email,
        OrderShipped(
            **OrderRef.model_validate(order_ref(order)).model_dump(),
            carrier=dispatch.carrier,
            tracking_number=dispatch.tracking_number,
            tracking_url=dispatch.tracking_url,
        ),
        dedupe_key=f"order_shipped:{order.id}",
    )
    _audit_move(db, actor.meta, order, source, actor.user_id)
    await db.commit()
    return order


async def mark_refunded(db: AsyncSession, order: Order, refunded_minor: int) -> None:
    """System move once refunds cover the whole payment of a cancelled or returned order.
    The order must be locked. Does not commit."""
    if order.status not in {OrderStatus.CANCELLED, OrderStatus.RETURNED}:
        return
    if refunded_minor < order.total_minor:
        return
    source = order.status
    _enter(db, order, OrderStatus.REFUNDED, None, "Payment refunded in full")
    _audit_move(db, SYSTEM, order, source, None)


async def count_by_status(db: AsyncSession) -> dict[OrderStatus, int]:
    rows = await db.execute(select(Order.status, func.count()).group_by(Order.status))
    return dict(rows.all())
