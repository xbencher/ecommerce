"""Read side of order operations: admin lists and details, the design queue, refunds."""

import uuid
from collections.abc import Sequence
from typing import Final

from sqlalchemy import ColumnElement, String, cast, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from commerce_api.checkout.orders import latest_payment
from commerce_api.checkout.store import commerce_settings
from commerce_api.checkout.views import order_out
from commerce_api.db.enums import DesignReviewStatus, OrderStatus, RefundStatus, ReviewParty
from commerce_api.db.models import (
    DesignReview,
    DesignReviewEvent,
    Invoice,
    Order,
    OrderItem,
    OrderStatusHistory,
    Payment,
    Refund,
    Shipment,
    User,
)
from commerce_api.media.storage import PrivateStorage
from commerce_api.orders import production, states
from commerce_api.orders.operations import Loaded, captured_payment, customer_name, load
from commerce_api.orders.refunds import refundable
from commerce_api.orders.schemas import (
    ActionOut,
    AdminItemOut,
    ChoiceOut,
    CustomerOrderOut,
    HistoryOut,
    InvoiceOut,
    OrderDetail,
    OrderFilters,
    OrderListItem,
    OrderPage,
    PaymentOut,
    RefundFilters,
    RefundOut,
    RefundPage,
    ReviewEventOut,
    ReviewFilters,
    ReviewOut,
    ReviewPage,
    ShipmentOut,
    TimelineOut,
)

ATELIER: Final = "The atelier"
WAITING: Final = (DesignReviewStatus.AWAITING_REVIEW, DesignReviewStatus.CHANGES_REQUESTED)
_DIGITS: Final = 12


def _address(value: object) -> dict[str, str | None]:
    if not isinstance(value, dict):
        return {}
    return {str(k): v if isinstance(v, str) or v is None else str(v) for k, v in value.items()}


def _text(value: object) -> str | None:
    return value if isinstance(value, str) else None


def _labels(value: object) -> list[str]:
    return [str(v) for v in value] if isinstance(value, list) else []


async def _names(db: AsyncSession, ids: set[uuid.UUID | None]) -> dict[uuid.UUID, str]:
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    rows = await db.execute(select(User.id, User.full_name).where(User.id.in_(wanted)))
    return dict(rows.all())


# ---------------------------------------------------------------- reviews


async def reviews_out(
    db: AsyncSession,
    storage: PrivateStorage,
    reviews: Sequence[DesignReview],
    *,
    staff: bool,
) -> list[ReviewOut]:
    if not reviews:
        return []
    ids = [r.id for r in reviews]
    events = list(
        await db.scalars(
            select(DesignReviewEvent)
            .where(DesignReviewEvent.review_id.in_(ids))
            .order_by(DesignReviewEvent.created_at, DesignReviewEvent.id)
        )
    )
    names = await _names(db, {e.actor_user_id for e in events}) if staff else {}
    items = {
        i.id: i
        for i in await db.scalars(
            select(OrderItem).where(OrderItem.id.in_([r.order_item_id for r in reviews]))
        )
    }
    numbers = dict(
        (
            await db.execute(
                select(Order.id, Order.number).where(Order.id.in_({r.order_id for r in reviews}))
            )
        ).all()
    )
    out: list[ReviewOut] = []
    for review in reviews:
        item = items[review.order_item_id]
        spec = production.parse(item.snapshot)
        choices = (
            []
            if spec is None
            else [ChoiceOut(label=c.option_label, value=c.value_label) for c in spec.choices]
        )
        if spec is not None:
            choices += [
                ChoiceOut(label=f"Lettering ({t.zone})", value=" / ".join(t.lines))
                for t in spec.lettering
            ]
            choices += [
                ChoiceOut(label=f"Artwork ({a.zone})", value=f"{a.width} x {a.height} px")
                for a in spec.artworks
            ]
        # The customer sees the proof only once it has been sent to them.
        visible = staff or review.proof_revision > 0
        out.append(
            ReviewOut(
                id=review.id,
                order_id=review.order_id,
                order_number=numbers[review.order_id],
                order_item_id=item.id,
                product_name=item.product_name,
                variant_label=item.variant_label,
                quantity=item.quantity,
                status=review.status,
                proof_revision=review.proof_revision,
                proof_url=storage.signed_url(review.proof_key)
                if review.proof_key is not None and visible
                else None,
                print_file_ready=staff and review.print_file_key is not None,
                files_purged=review.proof_purged_at is not None
                or review.print_file_purged_at is not None,
                render_error=review.render_error if staff else None,
                choices=choices,
                events=[
                    ReviewEventOut(
                        party=e.party,
                        action=e.action,
                        message=e.message,
                        proof_revision=e.proof_revision,
                        author=(names.get(e.actor_user_id) if e.actor_user_id else None)
                        if staff
                        else (ATELIER if e.party is ReviewParty.ATELIER else None),
                        created_at=e.created_at,
                    )
                    for e in events
                    if e.review_id == review.id
                ],
                created_at=review.created_at,
                updated_at=review.updated_at,
            )
        )
    return out


async def review_queue(
    db: AsyncSession, storage: PrivateStorage, filters: ReviewFilters
) -> ReviewPage:
    where: ColumnElement[bool] = (
        DesignReview.status == filters.status
        if filters.status is not None
        else DesignReview.status.in_(WAITING)
    )
    total = await db.scalar(select(func.count()).select_from(DesignReview).where(where))
    rows = list(
        await db.scalars(
            select(DesignReview)
            .where(where)
            .order_by(DesignReview.updated_at, DesignReview.id)
            .offset((filters.page - 1) * filters.page_size)
            .limit(filters.page_size)
        )
    )
    return ReviewPage(
        items=await reviews_out(db, storage, rows, staff=True),
        total=total or 0,
        page=filters.page,
        page_size=filters.page_size,
    )


# ---------------------------------------------------------------- refunds


async def refunds_out(
    db: AsyncSession, refunds: Sequence[Refund], viewer: uuid.UUID, *, may_approve: bool
) -> list[RefundOut]:
    people: set[uuid.UUID | None] = {r.requested_by_id for r in refunds}
    people |= {r.approved_by_id for r in refunds}
    names = await _names(db, people)
    numbers = dict(
        (
            await db.execute(
                select(Order.id, Order.number).where(Order.id.in_({r.order_id for r in refunds}))
            )
        ).all()
    )
    return [
        RefundOut(
            id=r.id,
            order_id=r.order_id,
            order_number=numbers.get(r.order_id, 0),
            status=r.status,
            amount_minor=r.amount_minor,
            currency=r.currency,
            reason=r.reason,
            requested_by=names.get(r.requested_by_id, "Former staff"),
            approved_by=names.get(r.approved_by_id) if r.approved_by_id else None,
            decision_note=r.decision_note,
            failure_reason=r.failure_reason,
            created_at=r.created_at,
            decided_at=r.decided_at,
            can_decide=may_approve
            and r.status is RefundStatus.REQUESTED
            and r.requested_by_id != viewer,
        )
        for r in refunds
    ]


async def refund_page(
    db: AsyncSession, filters: RefundFilters, viewer: uuid.UUID, *, may_approve: bool
) -> RefundPage:
    where = [] if filters.status is None else [Refund.status == filters.status]
    total = await db.scalar(select(func.count()).select_from(Refund).where(*where))
    rows = list(
        await db.scalars(
            select(Refund)
            .where(*where)
            .order_by(Refund.created_at.desc(), Refund.id.desc())
            .offset((filters.page - 1) * filters.page_size)
            .limit(filters.page_size)
        )
    )
    return RefundPage(
        items=await refunds_out(db, rows, viewer, may_approve=may_approve),
        total=total or 0,
        page=filters.page,
        page_size=filters.page_size,
    )


# ---------------------------------------------------------------- orders


def _order_filters(filters: OrderFilters) -> list[ColumnElement[bool]]:
    where: list[ColumnElement[bool]] = [Order.status != OrderStatus.PENDING_PAYMENT]
    if filters.status is not None:
        where = [Order.status == filters.status]
    if filters.q:
        term = filters.q.strip().lower()
        escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        conditions: list[ColumnElement[bool]] = [Order.email.like(f"%{escaped}%", escape="\\")]
        if term.isdigit() and len(term) <= _DIGITS:
            conditions.append(cast(Order.number, String).like(f"{term}%"))
        where.append(or_(*conditions))
    return where


async def order_page(db: AsyncSession, filters: OrderFilters) -> OrderPage:
    where = _order_filters(filters)
    total = await db.scalar(select(func.count()).select_from(Order).where(*where))
    orders = list(
        await db.scalars(
            select(Order)
            .where(*where)
            .order_by(Order.created_at.desc(), Order.id.desc())
            .offset((filters.page - 1) * filters.page_size)
            .limit(filters.page_size)
        )
    )
    ids = [o.id for o in orders]
    counts_rows = await db.execute(
        select(OrderItem.order_id, func.count(), func.bool_or(OrderItem.design_spec.is_not(None)))
        .where(OrderItem.order_id.in_(ids))
        .group_by(OrderItem.order_id)
    )
    per_order = {order_id: (count, bool(customised)) for order_id, count, customised in counts_rows}
    status_counts = dict(
        (
            await db.execute(
                select(Order.status, func.count())
                .where(Order.status.in_(states.OPEN))
                .group_by(Order.status)
            )
        ).all()
    )
    return OrderPage(
        items=[
            OrderListItem(
                id=o.id,
                number=o.number,
                status=o.status,
                email=o.email,
                customer_name=customer_name(o),
                total_minor=o.total_minor,
                currency=o.currency,
                items=per_order.get(o.id, (0, False))[0],
                customised=per_order.get(o.id, (0, False))[1],
                created_at=o.created_at,
                placed_at=o.placed_at,
            )
            for o in orders
        ],
        total=total or 0,
        page=filters.page,
        page_size=filters.page_size,
        counts=status_counts,
    )


def _items(loaded: Loaded) -> list[AdminItemOut]:
    return [
        AdminItemOut(
            id=i.id,
            product_name=i.product_name,
            variant_label=i.variant_label,
            sku=i.sku,
            quantity=i.quantity,
            unit_price_minor=i.unit_price_minor,
            line_total_minor=i.line_total_minor,
            gst_rate_bps=i.gst_rate_bps,
            hsn_code=i.hsn_code,
            ready_stock_units=i.reserved_quantity,
            gift_wrap=i.gift_wrap,
            gift_message=_text(i.snapshot.get("gift_message")),
            design_lines=_labels(i.snapshot.get("design_lines")),
        )
        for i in loaded.items
    ]


async def order_detail(
    db: AsyncSession,
    storage: PrivateStorage,
    order_id: uuid.UUID,
    *,
    viewer: uuid.UUID,
    permissions: frozenset[str],
) -> OrderDetail:
    loaded = await load(db, order_id, lock=False)
    order = loaded.order
    history = list(
        await db.scalars(
            select(OrderStatusHistory)
            .where(OrderStatusHistory.order_id == order.id)
            .order_by(OrderStatusHistory.created_at, OrderStatusHistory.id)
        )
    )
    payments = list(
        await db.scalars(
            select(Payment).where(Payment.order_id == order.id).order_by(Payment.created_at)
        )
    )
    refunds = list(
        await db.scalars(
            select(Refund).where(Refund.order_id == order.id).order_by(Refund.created_at)
        )
    )
    shipment = await db.scalar(select(Shipment).where(Shipment.order_id == order.id))
    invoice = await db.scalar(select(Invoice).where(Invoice.order_id == order.id))
    names = await _names(db, {h.actor_user_id for h in history})
    paid = await captured_payment(db, order.id)
    shape = loaded.shape
    actions = [
        ActionOut(target=move.target, note_required=move.note_required)
        for move in states.staff_moves(order.status, shape, permissions)
        if move.target is not OrderStatus.SHIPPED
    ]
    ship_move = states.find(order.status, OrderStatus.SHIPPED, "staff")
    return OrderDetail(
        id=order.id,
        number=order.number,
        status=order.status,
        email=order.email,
        phone=order.phone,
        customer_name=customer_name(order),
        user_id=order.user_id,
        currency=order.currency,
        subtotal_minor=order.subtotal_minor,
        discount_minor=order.discount_minor,
        shipping_minor=order.shipping_minor,
        gift_wrap_minor=order.gift_wrap_minor,
        tax_minor=order.tax_minor,
        cgst_minor=order.cgst_minor,
        sgst_minor=order.sgst_minor,
        igst_minor=order.igst_minor,
        total_minor=order.total_minor,
        gift_card_minor=order.gift_card_minor,
        coupon_code=order.coupon_code,
        place_of_supply=order.place_of_supply,
        shipping_address=_address(order.shipping_address),
        billing_address=None if order.billing_address is None else _address(order.billing_address),
        created_at=order.created_at,
        placed_at=order.placed_at,
        items=_items(loaded),
        history=[
            HistoryOut(
                from_status=h.from_status,
                to_status=h.to_status,
                note=h.note,
                actor_name=names.get(h.actor_user_id) if h.actor_user_id else None,
                created_at=h.created_at,
            )
            for h in history
        ],
        reviews=await reviews_out(db, storage, loaded.reviews, staff=True),
        payments=[
            PaymentOut(
                id=p.id,
                status=p.status,
                amount_minor=p.amount_minor,
                method=p.method,
                provider_payment_id=p.provider_payment_id,
                created_at=p.created_at,
            )
            for p in payments
        ],
        refunds=await refunds_out(
            db, refunds, viewer, may_approve="refunds:approve" in permissions
        ),
        refundable_minor=0 if paid is None else max(0, await refundable(db, paid)),
        shipment=None
        if shipment is None
        else ShipmentOut(
            carrier=shipment.carrier,
            tracking_number=shipment.tracking_number,
            tracking_url=shipment.tracking_url,
            shipped_at=shipment.shipped_at,
            delivered_at=shipment.delivered_at,
        ),
        invoice=None
        if invoice is None
        else InvoiceOut(number=invoice.number, issued_at=invoice.issued_at),
        actions=actions,
        can_ship=ship_move is not None and "shipping:manage" in permissions,
    )


async def customer_order(
    db: AsyncSession, storage: PrivateStorage, order: Order
) -> CustomerOrderOut:
    """What the customer sees: no staff notes, names or internal render errors."""
    items = list(
        await db.scalars(
            select(OrderItem).where(OrderItem.order_id == order.id).order_by(OrderItem.id)
        )
    )
    reviews = list(
        await db.scalars(
            select(DesignReview)
            .where(DesignReview.order_id == order.id)
            .order_by(DesignReview.created_at, DesignReview.id)
        )
    )
    history = list(
        await db.scalars(
            select(OrderStatusHistory)
            .where(OrderStatusHistory.order_id == order.id)
            .order_by(OrderStatusHistory.created_at, OrderStatusHistory.id)
        )
    )
    shipment = await db.scalar(select(Shipment).where(Shipment.order_id == order.id))
    invoice = await db.scalar(select(Invoice).where(Invoice.order_id == order.id))
    settings = await commerce_settings(db)
    return CustomerOrderOut(
        order=order_out(order, items, await latest_payment(db, order), settings),
        timeline=[TimelineOut(status=h.to_status, at=h.created_at) for h in history],
        designs=await reviews_out(db, storage, reviews, staff=False),
        shipment=None
        if shipment is None
        else ShipmentOut(
            carrier=shipment.carrier,
            tracking_number=shipment.tracking_number,
            tracking_url=shipment.tracking_url,
            shipped_at=shipment.shipped_at,
            delivered_at=shipment.delivered_at,
        ),
        invoice=None
        if invoice is None
        else InvoiceOut(number=invoice.number, issued_at=invoice.issued_at),
    )
