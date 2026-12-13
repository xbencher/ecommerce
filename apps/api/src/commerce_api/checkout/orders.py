"""Placing orders and recording their payment (ADR 0014).

Placing an order is one transaction under the bag's row lock: re-price, check the coupon under
its own row lock, hold ready-stock units, and write the order with an immutable snapshot of
every line. The provider order is opened after that commit, so a slow provider never holds
locks; a retry with the same idempotency key finishes the job.

A payment counts only once the provider itself reports it captured for the right amount:
from the browser callback (after its signature is checked, the payment is read back from the
provider) or from a signed webhook (deduplicated by event id). Unpaid orders past their
deadline are cancelled by the worker, which first asks the provider whether money arrived.
"""

import hashlib
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Final

import structlog
from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from commerce_api.audit import AuditEvent, RequestMeta, record
from commerce_api.checkout.cart import find_cart, items_of
from commerce_api.checkout.pricing import PricedCart, PricedLine, PriceRequest, price_cart
from commerce_api.checkout.problems import (
    CART_CHANGED,
    CART_EMPTY,
    COUPON_INVALID,
    ORDER_CLOSED,
    ORDER_NOT_FOUND,
    PAYMENT_INVALID,
    PAYMENTS_UNAVAILABLE,
    PRICE_CHANGED,
    WEBHOOK_INVALID,
)
from commerce_api.checkout.schemas import CheckoutIn, PaymentConfirmIn
from commerce_api.checkout.store import CommerceSettings
from commerce_api.customization.context import atelier_today
from commerce_api.customization.owner import Owner
from commerce_api.db.enums import OrderStatus, PaymentStatus, StockMovementReason
from commerce_api.db.ids import uuid7
from commerce_api.db.models import (
    CartItem,
    Coupon,
    CouponRedemption,
    InventoryItem,
    Order,
    OrderItem,
    OrderStatusHistory,
    Payment,
    StockMovement,
    WebhookEvent,
)
from commerce_api.domain.json import JsonObject
from commerce_api.giftcards import service as giftcards
from commerce_api.giftcards.problems import GIFT_CARD_INVALID
from commerce_api.media.storage import ObjectStorage
from commerce_api.orders import operations, production, refunds
from commerce_api.orders.production import ProductionSpec
from commerce_api.payments.gateway import (
    GatewayError,
    PaymentGateway,
    ProviderPayment,
)

log = structlog.get_logger(__name__)

_NO_META: Final = RequestMeta(ip=None, user_agent=None, request_id=None)
_EXPIRY_BATCH: Final = 50
# Provider events that can move an order; anything else is acknowledged and ignored.
PAYMENT_EVENTS: Final = frozenset(
    {"payment.authorized", "payment.captured", "payment.failed", "order.paid"}
)
REFUND_EVENTS: Final = frozenset({"refund.created", "refund.processed", "refund.failed"})


def idempotency_key(owner: Owner, key: str) -> str:
    """Scoped to the owner, so one shopper's key can never return another shopper's order."""
    return hashlib.sha256(f"{owner.key}:{key}".encode()).hexdigest()


async def owned_order(
    db: AsyncSession, owner: Owner, order_id: uuid.UUID, *, lock: bool = False
) -> Order:
    query = select(Order).where(
        Order.id == order_id, owner.matches(Order.user_id, Order.guest_token_hash)
    )
    if lock:
        query = query.with_for_update()
    order = await db.scalar(query)
    if order is None:
        raise ORDER_NOT_FOUND.error()
    return order


async def latest_payment(db: AsyncSession, order: Order) -> Payment | None:
    return await db.scalar(
        select(Payment)
        .where(Payment.order_id == order.id)
        .order_by(Payment.created_at.desc(), Payment.id.desc())
        .limit(1)
    )


# ---------------------------------------------------------------- placing


async def _hold_stock(db: AsyncSession, order_id: uuid.UUID, lines: Sequence[PricedLine]) -> None:
    """Holds ready-stock units for the order; refuses the bag if any are gone meanwhile.
    Rows are locked in id order so concurrent checkouts cannot deadlock."""
    needed: dict[uuid.UUID, int] = {}
    for line in lines:
        if line.stock_needed and line.variant is not None:
            needed[line.variant.id] = needed.get(line.variant.id, 0) + line.stock_needed
    if not needed:
        return
    items = list(
        await db.scalars(
            select(InventoryItem)
            .where(InventoryItem.variant_id.in_(needed))
            .order_by(InventoryItem.id)
            .with_for_update()
        )
    )
    by_variant = {item.variant_id: item for item in items}
    for variant_id, quantity in needed.items():
        item = by_variant.get(variant_id)
        if item is None or item.on_hand - item.reserved < quantity:
            raise CART_CHANGED.error()
        item.reserved += quantity
        db.add(
            StockMovement(
                id=uuid7(),
                inventory_item_id=item.id,
                delta=quantity,
                reason=StockMovementReason.RESERVATION,
                reference_type="order",
                reference_id=order_id,
                note="Held for an unpaid order",
            )
        )


def _line_snapshot(
    line: PricedLine, share: int, tax: int, production: ProductionSpec | None
) -> JsonObject:
    info = line.info
    return {
        "production": None if production is None else production.model_dump(mode="json"),
        "cart_item_id": str(line.item.id),
        "product_slug": None if info is None else info.product.slug,
        "product_path": None if info is None else info.path,
        "category_id": None if info is None else str(info.product.category_id),
        "design_name": None if line.design is None else line.design.name,
        "design_lines": list(line.design_lines),
        "unit_price_minor": line.unit_minor,
        "discount_share_minor": share,
        "taxable_minor": line.total_minor - share,
        "tax_minor": tax,
        "gift_message": line.item.gift_message,
    }


def _order_items(
    order: Order, priced: PricedCart, productions: list[ProductionSpec | None]
) -> list[OrderItem]:
    items: list[OrderItem] = []
    for line, share, tax, made in zip(
        priced.lines, priced.line_discounts, priced.line_taxes, productions, strict=True
    ):
        if line.info is None or line.variant is None:
            raise CART_CHANGED.error()
        product = line.info.product
        items.append(
            OrderItem(
                id=uuid7(),
                order_id=order.id,
                product_id=product.id,
                variant_id=line.variant.id,
                design_id=None if line.design is None else line.design.id,
                sku=line.variant.sku,
                product_name=product.name,
                variant_label=line.variant_label,
                unit_price_minor=line.unit_minor,
                quantity=line.item.quantity,
                line_total_minor=line.total_minor,
                gst_rate_bps=product.gst_rate_bps,
                hsn_code=product.hsn_code,
                lead_time_days=line.lead_time_days,
                gift_wrap=line.item.gift_wrap,
                reserved_quantity=line.stock_needed,
                snapshot=_line_snapshot(line, share, tax, made),
                design_spec=None
                if line.design_spec is None
                else line.design_spec.model_dump(mode="json"),
            )
        )
    return items


def _check_priced(priced: PricedCart, body: CheckoutIn, coupon: Coupon | None) -> None:
    if not priced.lines:
        raise CART_EMPTY.error()
    if not priced.ready:
        raise CART_CHANGED.error()
    if coupon is not None and priced.coupon_issue is not None:
        raise COUPON_INVALID.error(reason=priced.coupon_issue)
    if priced.gift_card_issue is not None:
        raise GIFT_CARD_INVALID.error(reason=priced.gift_card_issue)
    expected_due = (
        body.expected_total_minor
        if body.expected_amount_due_minor is None
        else body.expected_amount_due_minor
    )
    if priced.total_minor != body.expected_total_minor or priced.amount_due_minor != expected_due:
        raise PRICE_CHANGED.error()


async def _productions(
    db: AsyncSession, owner: Owner, priced: PricedCart
) -> list[ProductionSpec | None]:
    """Freezes what the atelier needs for every customised line (ADR 0016)."""
    specs: list[ProductionSpec | None] = []
    for line in priced.lines:
        if line.design_spec is None or line.info is None:
            specs.append(None)
            continue
        sources = await production.load_sources(db, owner, line.info.product, line.design_spec)
        try:
            specs.append(production.build(sources, line.design_spec))
        except ValueError as exc:
            log.warning("checkout.production_unresolved", reason=str(exc))
            raise CART_CHANGED.error() from exc
    return specs


@dataclass(frozen=True, slots=True)
class CheckoutContext:
    owner: Owner
    settings: CommerceSettings
    storage: ObjectStorage
    meta: RequestMeta


async def place_order(db: AsyncSession, ctx: CheckoutContext, body: CheckoutIn, key: str) -> Order:
    """Writes the order (or returns the one this key already placed). Commits."""
    scoped = idempotency_key(ctx.owner, key)
    existing = await db.scalar(select(Order).where(Order.idempotency_key == scoped))
    if existing is not None:
        return existing
    cart = await find_cart(db, ctx.owner, lock=True)
    if cart is None:
        raise CART_EMPTY.error()
    coupon = None
    if cart.coupon_id is not None:
        # Serialises redemptions of this code: usage limits hold under concurrent checkouts.
        coupon = await db.scalar(
            select(Coupon).where(Coupon.id == cart.coupon_id).with_for_update()
        )
    # Locked after the coupon (always in this order): concurrent orders cannot overspend it.
    card = None if cart.gift_card_id is None else await giftcards.lock_card(db, cart.gift_card_id)
    now = datetime.now(UTC)
    priced = await price_cart(
        db,
        ctx.storage,
        ctx.owner,
        PriceRequest(
            items=await items_of(db, cart),
            coupon=coupon,
            currency=cart.currency,
            settings=ctx.settings,
            place_of_supply=body.shipping_address.state_code,
            email=body.email,
            today=atelier_today(),
            now=now,
            gift_card=card,
        ),
    )
    _check_priced(priced, body, coupon)
    productions = await _productions(db, ctx.owner, priced)
    split = priced.split
    if split is None:
        msg = "a checkout price always has a place of supply"
        raise RuntimeError(msg)
    order = Order(
        id=uuid7(),
        user_id=ctx.owner.user_id,
        guest_token_hash=ctx.owner.guest_hash,
        email=body.email,
        phone=body.shipping_address.e164_phone,
        status=OrderStatus.PENDING_PAYMENT,
        currency=priced.currency,
        subtotal_minor=priced.subtotal_minor,
        discount_minor=priced.discount_minor,
        shipping_minor=priced.shipping_minor,
        gift_wrap_minor=priced.gift_wrap_minor,
        tax_minor=priced.tax_minor,
        cgst_minor=split.cgst_minor,
        sgst_minor=split.sgst_minor,
        igst_minor=split.igst_minor,
        place_of_supply=body.shipping_address.state_code,
        total_minor=priced.total_minor,
        coupon_code=None if priced.coupon is None else priced.coupon.code,
        gift_card_id=None if priced.gift_card_minor == 0 or card is None else card.id,
        gift_card_minor=priced.gift_card_minor,
        shipping_address=body.shipping_address.snapshot(),
        billing_address=None if body.billing_address is None else body.billing_address.snapshot(),
        idempotency_key=scoped,
        payment_due_at=now + timedelta(minutes=ctx.settings.payment_window_minutes),
    )
    db.add(order)
    await db.flush()
    await _hold_stock(db, order.id, priced.lines)
    db.add_all(_order_items(order, priced, productions))
    db.add(
        OrderStatusHistory(
            id=uuid7(),
            order_id=order.id,
            from_status=None,
            to_status=OrderStatus.PENDING_PAYMENT,
            actor_user_id=ctx.owner.user_id,
        )
    )
    if priced.coupon is not None:
        db.add(
            CouponRedemption(
                id=uuid7(),
                coupon_id=priced.coupon.id,
                order_id=order.id,
                user_id=ctx.owner.user_id,
                email=body.email,
                discount_minor=priced.discount_minor,
            )
        )
    if card is not None and priced.gift_card_minor > 0:
        giftcards.redeem(db, card, order, priced.gift_card_minor)
        # The card has done its part; a later bag starts without it.
        cart.gift_card_id = None
    record(
        db,
        ctx.meta,
        AuditEvent(
            action="order.placed",
            entity_type="order",
            entity_id=order.id,
            actor_user_id=ctx.owner.user_id,
            after={
                "total_minor": order.total_minor,
                "gift_card_minor": order.gift_card_minor,
                "items": len(priced.lines),
            },
        ),
    )
    if amount_due(order) == 0:
        # Paid in full by gift card: nothing for the payment provider to collect.
        await db.flush()
        await _settle_paid(db, order, now)
    await db.commit()
    return order


def amount_due(order: Order) -> int:
    """What the payment provider collects: the total less the part paid by gift card."""
    return order.total_minor - order.gift_card_minor


async def payment_for(db: AsyncSession, gateway: PaymentGateway, order: Order) -> Payment:
    """The provider order to pay this order with, opened on first use. Commits."""
    if order.status is not OrderStatus.PENDING_PAYMENT:
        raise ORDER_CLOSED.error()
    if order.payment_due_at is not None and order.payment_due_at <= datetime.now(UTC):
        raise ORDER_CLOSED.error()
    payment = await latest_payment(db, order)
    if payment is not None and payment.status is not PaymentStatus.FAILED:
        return payment
    try:
        provider_order = await gateway.create_order(
            amount_minor=amount_due(order),
            currency=order.currency,
            receipt=f"order-{order.number}",
            notes={"order_id": str(order.id), "order_number": str(order.number)},
        )
    except GatewayError as exc:
        raise PAYMENTS_UNAVAILABLE.error() from exc
    payment = Payment(
        id=uuid7(),
        order_id=order.id,
        provider=gateway.provider,
        provider_order_id=provider_order.id,
        status=PaymentStatus.CREATED,
        amount_minor=amount_due(order),
        currency=order.currency,
    )
    db.add(payment)
    await db.commit()
    return payment


# ---------------------------------------------------------------- payment results


def _matches(order: Order, paid: ProviderPayment) -> bool:
    return paid.amount_minor == amount_due(order) and paid.currency == order.currency


async def _mark_paid(
    db: AsyncSession, order: Order, payment: Payment, paid: ProviderPayment, now: datetime
) -> bool:
    """Records a captured payment. Returns whether the order changed to paid."""
    payment.status = PaymentStatus.CAPTURED
    payment.provider_payment_id = paid.id
    payment.method = paid.method
    payment.failure_code = None
    payment.failure_reason = None
    if order.status is not OrderStatus.PENDING_PAYMENT:
        if order.status is OrderStatus.CANCELLED:
            # Money arrived after the order was given up on: support refunds it from the
            # order page (refunds, ADR 0016); the audit entry flags it.
            log.error("checkout.payment_after_cancellation", order=str(order.id))
            record(
                db,
                _NO_META,
                AuditEvent(
                    action="payment.after_cancellation",
                    entity_type="order",
                    entity_id=order.id,
                    actor_user_id=None,
                    after={"provider_payment_id": paid.id, "amount_minor": paid.amount_minor},
                ),
            )
        return False
    await _settle_paid(db, order, now)
    return True


async def _settle_paid(db: AsyncSession, order: Order, now: datetime) -> None:
    """A pending order is now fully paid: it moves on, and what it bought leaves the bag."""
    order.status = OrderStatus.PAID
    order.placed_at = now
    order.payment_due_at = None
    db.add(
        OrderStatusHistory(
            id=uuid7(),
            order_id=order.id,
            from_status=OrderStatus.PENDING_PAYMENT,
            to_status=OrderStatus.PAID,
            actor_user_id=None,
        )
    )
    # The pieces bought leave the bag (anything added since stays).
    bought = await db.scalars(select(OrderItem.snapshot).where(OrderItem.order_id == order.id))
    ids = [uuid.UUID(str(s["cart_item_id"])) for s in bought if "cart_item_id" in s]
    if ids:
        await db.execute(delete(CartItem).where(CartItem.id.in_(ids)))
    await operations.after_payment(db, order)


async def apply_payment(
    db: AsyncSession, gateway: PaymentGateway, payment: Payment, paid: ProviderPayment
) -> bool:
    """Applies what the provider reports for one payment attempt. Locks the order. Returns
    whether the order became paid. Does not commit."""
    order = await db.scalar(select(Order).where(Order.id == payment.order_id).with_for_update())
    if order is None or payment.status is PaymentStatus.CAPTURED:
        return False
    if paid.order_id != payment.provider_order_id or not _matches(order, paid):
        log.error("checkout.payment_mismatch", order=str(order.id), payment=paid.id)
        payment.failure_code = "amount_mismatch"
        payment.failure_reason = "Provider amount or order did not match"
        return False
    if paid.state == "authorized":
        paid = await gateway.capture(paid)
    if paid.state == "captured":
        return await _mark_paid(db, order, payment, paid, datetime.now(UTC))
    if paid.state == "failed":
        payment.status = PaymentStatus.FAILED
        payment.provider_payment_id = paid.id
        payment.failure_code = (paid.error_code or "failed")[:100]
        payment.failure_reason = (paid.error_description or "")[:300] or None
    return False


async def sync_payment(db: AsyncSession, gateway: PaymentGateway, payment: Payment) -> bool:
    """Reads every attempt on the provider order back from the provider and applies them;
    a captured one wins. Returns whether the order became paid. Does not commit."""
    attempts = await gateway.payments_of(payment.provider_order_id)
    attempts.sort(key=lambda p: p.state != "captured")
    became_paid = False
    for attempt in attempts:
        became_paid = await apply_payment(db, gateway, payment, attempt) or became_paid
        if payment.status is PaymentStatus.CAPTURED:
            break
    return became_paid


async def confirm(
    db: AsyncSession,
    gateway: PaymentGateway,
    order: Order,
    body: PaymentConfirmIn,
) -> None:
    """The browser's "payment done" callback. Its signature only proves the provider issued
    it; the payment itself is read back from the provider before anything changes."""
    payment = await db.scalar(
        select(Payment).where(
            Payment.order_id == order.id, Payment.provider_order_id == body.provider_order_id
        )
    )
    if payment is None or not gateway.checkout_signature_valid(
        body.provider_order_id, body.provider_payment_id, body.signature
    ):
        raise PAYMENT_INVALID.error()
    try:
        await sync_payment(db, gateway, payment)
    except GatewayError as exc:
        # The webhook will still arrive; the order page keeps polling meanwhile.
        log.warning("checkout.confirm_deferred", order=str(order.id))
        raise PAYMENTS_UNAVAILABLE.error() from exc
    await db.commit()


async def handle_webhook(
    db: AsyncSession, gateway: PaymentGateway, body: bytes, signature: str, event_id: str | None
) -> bool:
    """A provider webhook. Returns False for a duplicate (already processed). Commits."""
    if not signature or not gateway.webhook_signature_valid(body, signature):
        raise WEBHOOK_INVALID.error()
    digest = hashlib.sha256(body).digest()
    event = gateway.parse_webhook(body)
    inserted = await db.scalar(
        insert(WebhookEvent)
        .values(
            id=uuid7(),
            provider=gateway.provider,
            event_id=(event_id or digest.hex())[:100],
            event_type=event.event_type[:100],
            body_sha256=digest,
        )
        .on_conflict_do_nothing()
        .returning(WebhookEvent.id)
    )
    if inserted is None:
        return False
    paid = event.payment
    if event.event_type in PAYMENT_EVENTS and paid is not None:
        payment = await db.scalar(
            select(Payment).where(
                Payment.provider == gateway.provider,
                Payment.provider_order_id == paid.order_id,
            )
        )
        if payment is None:
            log.warning("checkout.webhook_unknown_order", provider_order=paid.order_id)
        else:
            await apply_payment(db, gateway, payment, paid)
    if event.event_type in REFUND_EVENTS and event.refund is not None:
        await refunds.apply_provider_refund(db, event.refund)
    await db.commit()
    return True


# ---------------------------------------------------------------- expiry


async def _release(db: AsyncSession, order: Order) -> None:
    items = list(
        await db.scalars(
            select(OrderItem).where(OrderItem.order_id == order.id, OrderItem.reserved_quantity > 0)
        )
    )
    variants = {i.variant_id: i.reserved_quantity for i in items if i.variant_id is not None}
    if variants:
        stock = await db.scalars(
            select(InventoryItem)
            .where(InventoryItem.variant_id.in_(variants))
            .order_by(InventoryItem.id)
            .with_for_update()
        )
        for item in stock:
            if item.variant_id is None:
                continue
            quantity = variants[item.variant_id]
            item.reserved = max(0, item.reserved - quantity)
            db.add(
                StockMovement(
                    id=uuid7(),
                    inventory_item_id=item.id,
                    delta=-quantity,
                    reason=StockMovementReason.RELEASE,
                    reference_type="order",
                    reference_id=order.id,
                    note="Unpaid order cancelled",
                )
            )
    await db.execute(delete(CouponRedemption).where(CouponRedemption.order_id == order.id))
    await giftcards.release(db, order)


async def cancel_unpaid(db: AsyncSession, order: Order, note: str) -> None:
    """Cancels a pending order: stock, coupon use and any gift card amount are given back.
    Does not commit."""
    order.status = OrderStatus.CANCELLED
    order.payment_due_at = None
    db.add(
        OrderStatusHistory(
            id=uuid7(),
            order_id=order.id,
            from_status=OrderStatus.PENDING_PAYMENT,
            to_status=OrderStatus.CANCELLED,
            actor_user_id=None,
            note=note,
        )
    )
    await _release(db, order)


async def expire_unpaid(db: AsyncSession, gateway: PaymentGateway | None, now: datetime) -> int:
    """Cancels unpaid orders past their deadline (oldest first, a batch at a time), unless the
    provider reports a payment, which is applied instead. An order whose payment status cannot
    be read is left for the next run. Returns how many orders were settled. Commits each."""
    due = list(
        await db.scalars(
            select(Order.id)
            .where(Order.status == OrderStatus.PENDING_PAYMENT, Order.payment_due_at <= now)
            .order_by(Order.payment_due_at)
            .limit(_EXPIRY_BATCH)
        )
    )
    settled = 0
    for order_id in due:
        order = await db.scalar(
            select(Order)
            .where(Order.id == order_id, Order.status == OrderStatus.PENDING_PAYMENT)
            .with_for_update(skip_locked=True)
        )
        if order is None:
            continue
        payment = await latest_payment(db, order)
        if payment is not None:
            if gateway is None:
                await db.rollback()
                continue
            try:
                if await sync_payment(db, gateway, payment):
                    await db.commit()
                    settled += 1
                    continue
            except GatewayError:
                await db.rollback()
                continue
        await cancel_unpaid(db, order, "Payment window expired")
        await db.commit()
        settled += 1
    return settled


async def claim_guest_orders(db: AsyncSession, user_id: uuid.UUID, guest: bytes) -> int:
    """After sign-in: orders placed in this guest session join the account. Commits."""
    moved = (
        update(Order)
        .where(Order.guest_token_hash == guest, Order.user_id.is_(None))
        .values(user_id=user_id, guest_token_hash=None)
        .returning(Order.id)
        .cte("moved")
    )
    count = await db.scalar(select(func.count()).select_from(moved))
    await db.commit()
    return count or 0
