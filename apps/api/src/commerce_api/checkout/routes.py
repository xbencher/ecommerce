"""Bag, checkout and payment endpoints, called by the storefront server (BFF) only.

The payment webhook is the exception: the provider calls it (through the storefront's
forwarding route), and it is authenticated by its HMAC signature over the raw body.
"""

import uuid
from datetime import UTC, datetime
from enum import Enum
from typing import Annotated, Final

from fastapi import APIRouter, Depends, Header, Path, Request, Response, status
from sqlalchemy import select

from commerce_api import ops
from commerce_api.auth.deps import Db, Res
from commerce_api.auth.routes_common import ERROR, Responses
from commerce_api.auth.turnstile import verify_turnstile
from commerce_api.checkout import cart as bag
from commerce_api.checkout.deps import (
    Caller,
    CartReader,
    CartWriter,
    GiftCardEntrant,
    Payer,
    webhook_limit,
)
from commerce_api.checkout.orders import (
    CheckoutContext,
    amount_due,
    confirm,
    handle_webhook,
    latest_payment,
    owned_order,
    payment_for,
    place_order,
)
from commerce_api.checkout.pricing import PricedCart, PriceRequest, price_cart
from commerce_api.checkout.problems import (
    CHALLENGE_FAILED,
    COUPON_INVALID,
    ORDER_CLOSED,
    PAYMENTS_UNAVAILABLE,
    WEBHOOK_INVALID,
)
from commerce_api.checkout.schemas import (
    CartItemIn,
    CartItemUpdate,
    CartOut,
    CartSummaryOut,
    CheckoutIn,
    CheckoutOut,
    CheckoutQuoteIn,
    CheckoutQuoteOut,
    CouponIn,
    IdempotencyKey,
    OrderOut,
    PaymentConfirmIn,
    PaymentSessionOut,
)
from commerce_api.checkout.store import commerce_settings
from commerce_api.checkout.views import cart_out, order_out
from commerce_api.customization.context import atelier_today
from commerce_api.customization.owner import Owner
from commerce_api.db.models import Order, OrderItem, Payment
from commerce_api.errors import ApiError
from commerce_api.giftcards.problems import GIFT_CARD_INVALID
from commerce_api.giftcards.schemas import GiftCardCodeIn
from commerce_api.media.body import read_capped
from commerce_api.payments.gateway import PaymentGateway
from commerce_api.resources import Resources

router = APIRouter()

_CART: Final[list[str | Enum]] = ["cart"]
_CHECKOUT: Final[list[str | Enum]] = ["checkout"]
ERRORS: Final[Responses] = {
    status.HTTP_401_UNAUTHORIZED: ERROR,
    status.HTTP_404_NOT_FOUND: ERROR,
    status.HTTP_409_CONFLICT: ERROR,
    status.HTTP_422_UNPROCESSABLE_CONTENT: ERROR,
    status.HTTP_429_TOO_MANY_REQUESTS: ERROR,
    status.HTTP_503_SERVICE_UNAVAILABLE: ERROR,
}
CHECKOUT_ERRORS: Final[Responses] = {**ERRORS, status.HTTP_400_BAD_REQUEST: ERROR}
# Razorpay's header names; the event id makes retries and replays detectable.
SIGNATURE_HEADER: Final = "X-Razorpay-Signature"
EVENT_ID_HEADER: Final = "X-Razorpay-Event-Id"
_MAX_WEBHOOK_BYTES: Final = 256 * 1024

WEBHOOK_TOO_LARGE: Final = ApiError(
    status.HTTP_413_CONTENT_TOO_LARGE, "too_large", "Webhook body too large."
)

ItemId = Annotated[uuid.UUID, Path()]
OrderId = Annotated[uuid.UUID, Path()]


def _gateway(resources: Resources) -> PaymentGateway:
    if resources.payments is None:
        raise PAYMENTS_UNAVAILABLE.error()
    return resources.payments


async def _priced(
    db: Db,
    resources: Resources,
    owner: Owner,
    *,
    place_of_supply: str | None = None,
    email: str | None = None,
) -> tuple[PricedCart, str | None]:
    settings = await commerce_settings(db)
    cart = await bag.find_cart(db, owner)
    coupon = await bag.coupon_of(db, cart)
    card = await bag.gift_card_of(db, cart)
    priced = await price_cart(
        db,
        resources.storage,
        owner,
        PriceRequest(
            items=[] if cart is None else await bag.items_of(db, cart),
            coupon=coupon,
            currency="INR" if cart is None else cart.currency,
            settings=settings,
            place_of_supply=place_of_supply,
            email=email,
            today=atelier_today(),
            now=datetime.now(UTC),
            gift_card=card,
        ),
    )
    return priced, None if coupon is None else coupon.code


async def _cart(db: Db, resources: Resources, owner: Owner) -> CartOut:
    priced, code = await _priced(db, resources, owner)
    return cart_out(priced, code)


# ---------------------------------------------------------------- bag


@router.get("/cart", tags=_CART, responses=ERRORS, summary="The bag, priced by the server")
async def get_cart(owner: CartReader, db: Db, resources: Res) -> CartOut:
    return await _cart(db, resources, owner)


@router.get(
    "/cart/summary", tags=_CART, responses=ERRORS, summary="Number of pieces in the bag (badge)"
)
async def cart_summary(owner: CartReader, db: Db, resources: Res) -> CartSummaryOut:
    return CartSummaryOut(item_count=await bag.item_count(db, resources.redis, owner))


@router.post(
    "/cart/items",
    tags=_CART,
    responses=ERRORS,
    summary="Add a piece (or more of one already in the bag)",
)
async def add_to_cart(body: CartItemIn, owner: CartWriter, db: Db, resources: Res) -> CartOut:
    await bag.add_item(db, resources.storage, resources.redis, owner, body)
    return await _cart(db, resources, owner)


@router.put(
    "/cart/items/{item_id}", tags=_CART, responses=ERRORS, summary="Change quantity or gift wrap"
)
async def update_cart_item(
    item_id: ItemId, body: CartItemUpdate, owner: CartWriter, db: Db, resources: Res
) -> CartOut:
    await bag.update_item(db, resources.redis, owner, item_id, body)
    return await _cart(db, resources, owner)


@router.delete("/cart/items/{item_id}", tags=_CART, responses=ERRORS, summary="Remove a piece")
async def remove_cart_item(item_id: ItemId, owner: CartWriter, db: Db, resources: Res) -> CartOut:
    await bag.remove_item(db, resources.redis, owner, item_id)
    return await _cart(db, resources, owner)


@router.put(
    "/cart/coupon",
    tags=_CART,
    responses=ERRORS,
    summary="Apply a coupon code (refused with the reason if it does not apply)",
)
async def apply_coupon(body: CouponIn, owner: CartWriter, db: Db, resources: Res) -> CartOut:
    await bag.attach_coupon(db, owner, body.code)
    priced, code = await _priced(db, resources, owner)
    if priced.coupon_issue is not None:
        await db.rollback()
        raise COUPON_INVALID.error(reason=priced.coupon_issue)
    await db.commit()
    return cart_out(priced, code)


@router.delete("/cart/coupon", tags=_CART, responses=ERRORS, summary="Remove the coupon")
async def remove_coupon(owner: CartWriter, db: Db, resources: Res) -> CartOut:
    await bag.detach_coupon(db, owner)
    return await _cart(db, resources, owner)


@router.put(
    "/cart/gift-card",
    tags=_CART,
    responses=ERRORS,
    summary="Pay with a gift card (refused with the reason if it cannot pay); rate-limited",
)
async def apply_gift_card(
    body: GiftCardCodeIn, owner: GiftCardEntrant, db: Db, resources: Res
) -> CartOut:
    await bag.attach_gift_card(db, owner, body.code)
    priced, code = await _priced(db, resources, owner)
    if priced.gift_card_issue is not None:
        await db.rollback()
        raise GIFT_CARD_INVALID.error(reason=priced.gift_card_issue)
    await db.commit()
    return cart_out(priced, code)


@router.delete("/cart/gift-card", tags=_CART, responses=ERRORS, summary="Remove the gift card")
async def remove_gift_card(owner: CartWriter, db: Db, resources: Res) -> CartOut:
    await bag.detach_gift_card(db, owner)
    return await _cart(db, resources, owner)


# ---------------------------------------------------------------- checkout


@router.post(
    "/checkout/quote",
    tags=_CHECKOUT,
    responses=ERRORS,
    summary="The bag priced for a delivery state (GST split) and customer email (coupon caps)",
)
async def checkout_quote(
    body: CheckoutQuoteIn, owner: CartReader, db: Db, resources: Res
) -> CheckoutQuoteOut:
    priced, code = await _priced(
        db, resources, owner, place_of_supply=body.state_code, email=body.email
    )
    return CheckoutQuoteOut(cart=cart_out(priced, code), place_of_supply=body.state_code)


async def _session(db: Db, resources: Resources, order: Order) -> CheckoutOut:
    if amount_due(order) == 0:
        # A gift card paid for all of it: the order is already paid.
        return CheckoutOut(order_id=order.id, order_number=order.number, payment=None)
    gateway = _gateway(resources)
    payment = await payment_for(db, gateway, order)
    name = order.shipping_address.get("full_name")
    return CheckoutOut(
        order_id=order.id,
        order_number=order.number,
        payment=PaymentSessionOut(
            provider="razorpay",
            key_id=gateway.public_key,
            provider_order_id=payment.provider_order_id,
            amount_minor=payment.amount_minor,
            currency=payment.currency,
            name=resources.settings.BRAND_NAME,
            description=f"Order {order.number}",
            prefill_name=name if isinstance(name, str) else "",
            prefill_email=order.email,
            prefill_contact=order.phone or "",
        ),
    )


@router.post(
    "/checkout",
    tags=_CHECKOUT,
    responses=CHECKOUT_ERRORS,
    status_code=status.HTTP_201_CREATED,
    summary="Place the order and open its payment (idempotent per Idempotency-Key)",
)
async def checkout(
    body: CheckoutIn,
    caller: Caller,
    db: Db,
    resources: Res,
    idempotency_key: Annotated[IdempotencyKey, Header(alias="Idempotency-Key")],
) -> CheckoutOut:
    if resources.payments is None:
        # Without a payment provider only an order a gift card pays for in full can be placed;
        # refusing the rest here keeps unpayable orders (and their reserved stock) from existing.
        priced, _ = await _priced(
            db,
            resources,
            caller.owner,
            place_of_supply=body.shipping_address.state_code,
            email=body.email,
        )
        if priced.amount_due_minor > 0:
            raise PAYMENTS_UNAVAILABLE.error()
    passed = await verify_turnstile(
        resources.http,
        secret=resources.settings.TURNSTILE_SECRET_KEY.get_secret_value(),
        token=body.turnstile_token,
        remote_ip=caller.meta.ip,
        action="checkout",
    )
    if not passed:
        raise CHALLENGE_FAILED.error()
    settings = await commerce_settings(db)
    context = CheckoutContext(
        owner=caller.owner, settings=settings, storage=resources.storage, meta=caller.meta
    )
    order = await place_order(db, context, body, idempotency_key)
    await bag.forget_summary(resources.redis, caller.owner)
    return await _session(db, resources, order)


@router.post(
    "/checkout/orders/{order_id}/payment",
    tags=_CHECKOUT,
    responses=ERRORS,
    summary="Reopen the payment of an unpaid order (after a failed or abandoned attempt)",
)
async def reopen_payment(order_id: OrderId, owner: Payer, db: Db, resources: Res) -> CheckoutOut:
    order = await owned_order(db, owner, order_id)
    if amount_due(order) == 0:
        # Paid in full by gift card when it was placed: nothing to reopen.
        raise ORDER_CLOSED.error()
    return await _session(db, resources, order)


async def _order(db: Db, order: Order) -> OrderOut:
    items = list(
        await db.scalars(
            select(OrderItem).where(OrderItem.order_id == order.id).order_by(OrderItem.id)
        )
    )
    payment: Payment | None = await latest_payment(db, order)
    settings = await commerce_settings(db)
    return order_out(order, items, payment, settings)


@router.post(
    "/checkout/orders/{order_id}/confirm",
    tags=_CHECKOUT,
    responses=ERRORS,
    summary="The browser's payment callback: verified, then checked with the provider",
)
async def confirm_payment(
    order_id: OrderId, body: PaymentConfirmIn, owner: Payer, db: Db, resources: Res
) -> OrderOut:
    gateway = _gateway(resources)
    order = await owned_order(db, owner, order_id)
    await confirm(db, gateway, order, body)
    await bag.forget_summary(resources.redis, owner)
    await db.refresh(order)
    return await _order(db, order)


@router.get(
    "/checkout/orders/{order_id}",
    tags=_CHECKOUT,
    responses=ERRORS,
    summary="An order of the caller's, with its payment status",
)
async def get_order(order_id: OrderId, owner: CartReader, db: Db) -> OrderOut:
    return await _order(db, await owned_order(db, owner, order_id))


@router.post(
    "/payments/razorpay/webhook",
    tags=_CHECKOUT,
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        status.HTTP_400_BAD_REQUEST: ERROR,
        status.HTTP_401_UNAUTHORIZED: ERROR,
        status.HTTP_413_CONTENT_TOO_LARGE: ERROR,
        status.HTTP_429_TOO_MANY_REQUESTS: ERROR,
        status.HTTP_503_SERVICE_UNAVAILABLE: ERROR,
    },
    dependencies=[Depends(webhook_limit)],
    summary="Razorpay events (HMAC-signed); duplicates are acknowledged and ignored",
)
async def razorpay_webhook(
    request: Request,
    db: Db,
    resources: Res,
    signature: Annotated[str, Header(alias=SIGNATURE_HEADER, max_length=128)] = "",
    event_id: Annotated[str | None, Header(alias=EVENT_ID_HEADER, max_length=100)] = None,
) -> Response:
    gateway = _gateway(resources)
    body = await read_capped(request, _MAX_WEBHOOK_BYTES, WEBHOOK_TOO_LARGE)
    try:
        await handle_webhook(db, gateway, body, signature, event_id)
    except ApiError as exc:
        # A run of these means a wrong webhook secret (or someone probing): alert on it.
        if exc.code == WEBHOOK_INVALID.code:
            await ops.count(resources.redis, ops.Signal.WEBHOOK_REJECTED, datetime.now(UTC))
        raise
    return Response(status_code=status.HTTP_204_NO_CONTENT)
