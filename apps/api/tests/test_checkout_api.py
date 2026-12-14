"""Bag, checkout and payments end to end, against live Postgres and Redis. Razorpay is an
in-memory fake whose signatures are made and checked by the real gateway code."""

import secrets
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta

import httpx2
import pytest
from sqlalchemy import func, insert, select, text, update
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from commerce_api.checkout.orders import expire_unpaid
from commerce_api.db.enums import DiscountType, OrderStatus, PaymentStatus, ProductStatus
from commerce_api.db.models import (
    AuditLog,
    Category,
    Coupon,
    CouponRedemption,
    InventoryItem,
    Order,
    OrderItem,
    OrderStatusHistory,
    Payment,
    Product,
    ProductVariant,
    StockMovement,
)
from commerce_api.resources import Overrides
from commerce_api.settings import Settings
from tests.conftest import make_settings
from tests.shops import (
    GOLD,
    Caller,
    JsonDict,
    customizable_shop,
    design_spec,
    guest,
    monogram_text,
    obj,
    rows,
    unique_slug,
)
from tests.support import FakeRazorpay, MemoryStorage, Running, customer_headers

pytestmark = pytest.mark.usefixtures("store_settings")

# The test store (tests/conftest.py, from seed/commerce.py): Maharashtra, ₹250 shipping, free
# from ₹10,000 (pinned in TEST_SHIPPING), gift wrap ₹350 a piece, 30 minutes to pay.
SHIPPING = 25_000
FREE_OVER = 1_000_000
GIFT_WRAP = 35_000
PRICE = 400_000
ADDRESS: JsonDict = {
    "full_name": "Asha Kapoor",
    "phone": "9876543210",
    "line1": "12 Marine Drive",
    "city": "Mumbai",
    "state_code": "27",
    "postal_code": "400020",
}


@pytest.fixture
def settings(database_url: str, redis_url: str) -> Settings:
    return make_settings(DATABASE_URL=database_url, REDIS_URL=redis_url)


@pytest.fixture
def gateway() -> FakeRazorpay:
    return FakeRazorpay()


@pytest.fixture
async def api(settings: Settings, gateway: FakeRazorpay) -> AsyncIterator[httpx2.AsyncClient]:
    async with Running(settings, Overrides(storage=MemoryStorage(), payments=gateway)) as client:
        yield client


@dataclass(frozen=True)
class Piece:
    product_id: str
    variant_id: str


async def stocked_piece(
    engine: AsyncEngine, *, price: int = PRICE, on_hand: int = 5, gst_bps: int = 1_200
) -> Piece:
    """A published, ready-stock product with one variant and stock."""
    async with engine.begin() as conn:
        category_id = await conn.scalar(
            insert(Category)
            .values(slug=unique_slug("stoles"), name="Stoles")
            .returning(Category.id)
        )
        product_id = await conn.scalar(
            insert(Product)
            .values(
                category_id=category_id,
                slug=unique_slug("silk-stole"),
                name="Silk stole",
                status=ProductStatus.PUBLISHED,
                base_price_minor=price,
                is_ready_stock=True,
                is_customizable=False,
                lead_time_days=1,
                gst_rate_bps=gst_bps,
                hsn_code="6214",
            )
            .returning(Product.id)
        )
        variant_id = await conn.scalar(
            insert(ProductVariant)
            .values(product_id=product_id, sku=f"STOLE-{secrets.token_hex(4).upper()}")
            .returning(ProductVariant.id)
        )
        await conn.execute(insert(InventoryItem).values(variant_id=variant_id, on_hand=on_hand))
    return Piece(str(product_id), str(variant_id))


async def coupon(engine: AsyncEngine, **values: object) -> str:
    code = f"T{secrets.token_hex(4).upper()}"
    async with engine.begin() as conn:
        await conn.execute(insert(Coupon).values(code=code, **values))
    return code


def shopper(api: httpx2.AsyncClient) -> Caller:
    return Caller(api, guest())


async def add(who: Caller, piece: Piece, quantity: int = 1, **extra: object) -> JsonDict:
    body: JsonDict = {"variant_id": piece.variant_id, "quantity": quantity, **extra}
    return await who.json("POST", "/cart/items", json=body)


def totals(cart: JsonDict) -> JsonDict:
    return obj(cart["totals"])


def checkout_body(total: object, **overrides: object) -> JsonDict:
    return {
        "email": "asha@example.com",
        "shipping_address": ADDRESS,
        "expected_total_minor": total,
        "turnstile_token": "test-token",
        **overrides,
    }


def key() -> dict[str, str]:
    return {"Idempotency-Key": secrets.token_urlsafe(16)}


async def place(who: Caller, total: object, **overrides: object) -> JsonDict:
    return await who.json(
        "POST", "/checkout", 201, json=checkout_body(total, **overrides), headers=key()
    )


async def bought(who: Caller, piece: Piece, quantity: int = 1) -> JsonDict:
    """A bag with `quantity` of `piece`, checked out (order placed, payment opened)."""
    cart = await add(who, piece, quantity)
    return await place(who, totals(cart)["total_minor"])


async def reserved(engine: AsyncEngine, piece: Piece) -> int:
    async with engine.connect() as conn:
        value = await conn.scalar(
            select(InventoryItem.reserved).where(
                InventoryItem.variant_id == uuid.UUID(piece.variant_id)
            )
        )
    assert isinstance(value, int)
    return value


async def order_row(engine: AsyncEngine, order_id: object) -> Order:
    async with AsyncSession(engine) as session:
        order = await session.get(Order, uuid.UUID(str(order_id)))
    assert order is not None
    return order


# ---------------------------------------------------------------- bag


async def test_bag_is_priced_by_the_server(api: httpx2.AsyncClient, engine: AsyncEngine) -> None:
    piece = await stocked_piece(engine)
    me = shopper(api)
    empty = await me.json("GET", "/cart")
    assert empty["lines"] == []
    assert empty["ready"] is False
    assert empty["delivery"] is None
    assert totals(empty)["total_minor"] == 0

    cart = await add(me, piece, 2)
    line = rows(cart["lines"])[0]
    assert (line["unit_price_minor"], line["line_total_minor"]) == (PRICE, 2 * PRICE)
    assert line["product_name"] == "Silk stole"
    assert line["issue"] is None
    t = totals(cart)
    assert t["subtotal_minor"] == 2 * PRICE
    assert t["shipping_minor"] == SHIPPING
    assert t["total_minor"] == 2 * PRICE + SHIPPING
    assert t["free_shipping_gap_minor"] == FREE_OVER - 2 * PRICE
    # GST inside the total: 12% of the goods, shipping at the same (highest) rate.
    tax = obj(t["tax"])
    assert tax["total_minor"] == 85_714 + 2_679
    assert tax["cgst_minor"] is None  # split only once the delivery state is known
    assert cart["ready"] is True
    assert (await me.json("GET", "/cart/summary"))["item_count"] == 2

    # Adding the same piece again raises the quantity; gift wrap is priced per piece.
    cart = await add(me, piece, 1, gift_wrap=True, gift_message="For Meera")
    line = rows(cart["lines"])[0]
    assert (line["quantity"], line["gift_wrap"], line["gift_message"]) == (3, True, "For Meera")
    assert totals(cart)["gift_wrap_minor"] == 3 * GIFT_WRAP
    # ₹12,000 of goods: free shipping.
    assert totals(cart)["shipping_minor"] == 0
    assert totals(cart)["free_shipping_gap_minor"] is None
    assert (await me.json("GET", "/cart/summary"))["item_count"] == 3

    item = f"/cart/items/{line['id']}"
    body = {"quantity": 1, "gift_wrap": False, "gift_message": None}
    cart = await me.json("PUT", item, json=body)
    assert totals(cart)["total_minor"] == PRICE + SHIPPING
    # Another shopper cannot see or change it.
    assert await shopper(api).error("PUT", item, 404, json=body) == "not_found"
    assert await shopper(api).error("DELETE", item, 404) == "not_found"
    cart = await me.json("DELETE", item)
    assert cart["lines"] == []
    assert (await me.json("GET", "/cart/summary"))["item_count"] == 0


async def test_bag_refuses_what_cannot_be_bought(
    api: httpx2.AsyncClient, engine: AsyncEngine
) -> None:
    piece = await stocked_piece(engine, on_hand=2)
    me = shopper(api)
    # No guest token and no session: there is no bag to add to.
    await Caller(api, {}).call("POST", "/cart/items", 401, json={"variant_id": piece.variant_id})
    gone = {"variant_id": str(uuid.uuid4())}
    assert await me.error("POST", "/cart/items", 422, json=gone) == "not_purchasable"
    message = {"variant_id": piece.variant_id, "gift_message": "Hi"}
    assert (await me.call("POST", "/cart/items", 422, json=message)).status_code == 422
    await add(me, piece, 20)
    assert await me.error("POST", "/cart/items", 422, json={"variant_id": piece.variant_id}) == (
        "not_purchasable"
    )
    # Only 2 in stock: the line says so and checkout is refused.
    cart = await me.json("GET", "/cart")
    assert rows(cart["lines"])[0]["issue"] == "Only 2 left."
    assert cart["ready"] is False
    assert await me.error("POST", "/checkout", 409, json=checkout_body(0), headers=key()) == (
        "cart_changed"
    )
    # A product taken off sale stays in the bag, marked.
    async with engine.begin() as conn:
        await conn.execute(
            update(Product)
            .where(Product.id == uuid.UUID(piece.product_id))
            .values(status=ProductStatus.DRAFT)
        )
    line = rows((await me.json("GET", "/cart"))["lines"])[0]
    assert line["issue"] == "This piece is no longer available."
    assert line["product_name"] == "Silk stole"
    assert line["product_path"] is None


async def test_made_to_order_pieces_need_a_design(
    api: httpx2.AsyncClient, engine: AsyncEngine
) -> None:
    shop = await customizable_shop(api, engine, with_artwork=False)
    async with engine.begin() as conn:
        made = await conn.scalar(
            insert(ProductVariant)
            .values(
                product_id=uuid.UUID(shop.product_id), sku=f"SHAWL-{secrets.token_hex(4).upper()}"
            )
            .returning(ProductVariant.id)
        )
    me = shopper(api)
    customizer = await me.json("GET", shop.path)
    variant = str(rows(customizer["variants"])[0]["id"])
    assert variant == str(made)
    assert await me.error("POST", "/cart/items", 422, json={"variant_id": variant}) == (
        "design_required"
    )
    design = await me.json(
        "POST",
        "/customization/designs",
        201,
        json={
            "product_id": shop.product_id,
            "variant_id": variant,
            "spec": design_spec(GOLD, monogram_text("ak")),
        },
    )
    quote = obj(design["quote"])
    # Someone else's design cannot be bought by another shopper.
    stranger = {"variant_id": variant, "design_id": str(design["id"])}
    assert await shopper(api).error("POST", "/cart/items", 404, json=stranger) == "not_found"
    cart = await me.json("POST", "/cart/items", json=stranger)
    line = rows(cart["lines"])[0]
    assert line["unit_price_minor"] == quote["total_minor"]
    assert line["design_lines"] == [str(x["label"]) for x in rows(quote["lines"])]
    assert line["lead_time_days"] == quote["production_days"]
    order = await place(me, totals(cart)["total_minor"])
    async with AsyncSession(engine) as session:
        item = await session.scalar(
            select(OrderItem).where(OrderItem.order_id == uuid.UUID(str(order["order_id"])))
        )
    assert item is not None
    assert item.reserved_quantity == 0  # made to order: no stock held
    assert item.design_spec is not None
    assert "AK" in str(item.design_spec)


# ---------------------------------------------------------------- coupons


async def test_coupons_apply_with_their_rules(api: httpx2.AsyncClient, engine: AsyncEngine) -> None:
    piece = await stocked_piece(engine)
    now = datetime.now(UTC)
    window = {"starts_at": now - timedelta(days=1), "ends_at": now + timedelta(days=1)}
    tenth = await coupon(
        engine,
        discount_type=DiscountType.PERCENTAGE,
        value=1_000,
        max_discount_minor=50_000,
        **window,
    )
    big_spender = await coupon(
        engine,
        discount_type=DiscountType.FIXED_AMOUNT,
        value=100_000,
        currency="INR",
        min_subtotal_minor=1_500_000,
        **window,
    )
    free = await coupon(engine, discount_type=DiscountType.FREE_SHIPPING, value=0, **window)
    expired = await coupon(
        engine,
        discount_type=DiscountType.PERCENTAGE,
        value=500,
        starts_at=now - timedelta(days=2),
        ends_at=now - timedelta(days=1),
    )
    other_product = await coupon(
        engine,
        discount_type=DiscountType.PERCENTAGE,
        value=500,
        rules={"product_ids": [str(uuid.uuid4())]},
        **window,
    )
    odd_rules = await coupon(
        engine, discount_type=DiscountType.PERCENTAGE, value=500, rules={"vip_only": True}
    )
    me = shopper(api)
    await add(me, piece, 2)

    async def refused(code: str) -> str:
        return str((await me.json("PUT", "/cart/coupon", 422, json={"code": code}))["detail"])

    assert await refused("NOSUCHCODE") == "This code is not valid."
    assert await refused(big_spender) == "Spend ₹15,000 to use this code."
    assert await refused(expired) == "This code has expired."
    assert await refused(other_product) == "This code does not apply to the pieces in your bag."
    assert await refused(odd_rules) == "This code is not valid."
    assert (await me.json("GET", "/cart"))["coupon_code"] is None

    cart = await me.json("PUT", "/cart/coupon", json={"code": tenth.lower()})
    assert cart["coupon_code"] == tenth
    # 10% of ₹8,000 is ₹800, capped at ₹500.
    assert totals(cart)["discount_minor"] == 50_000
    assert totals(cart)["total_minor"] == 2 * PRICE - 50_000 + SHIPPING

    cart = await me.json("PUT", "/cart/coupon", json={"code": free})
    assert (totals(cart)["discount_minor"], totals(cart)["shipping_minor"]) == (0, 0)
    cart = await me.json("DELETE", "/cart/coupon")
    assert cart["coupon_code"] is None
    assert totals(cart)["shipping_minor"] == SHIPPING


async def test_coupon_limits_are_held_at_checkout(
    api: httpx2.AsyncClient, engine: AsyncEngine
) -> None:
    piece = await stocked_piece(engine, on_hand=10)
    once = await coupon(
        engine, discount_type=DiscountType.PERCENTAGE, value=1_000, per_customer_limit=1
    )
    first = await coupon(
        engine,
        discount_type=DiscountType.PERCENTAGE,
        value=1_000,
        rules={"first_order_only": True},
        usage_limit=1,
    )
    me = shopper(api)
    await add(me, piece)
    cart = await me.json("PUT", "/cart/coupon", json={"code": once})
    order = await place(me, totals(cart)["total_minor"])
    async with engine.connect() as conn:
        redemptions = await conn.scalar(
            select(func.count())
            .select_from(CouponRedemption)
            .where(CouponRedemption.order_id == uuid.UUID(str(order["order_id"])))
        )
    assert redemptions == 1
    # The same customer (by email), from another session: already used.
    again = shopper(api)
    await add(again, piece)
    cart = await again.json("PUT", "/cart/coupon", json={"code": once})  # email unknown yet
    quote = await again.json(
        "POST", "/checkout/quote", json={"state_code": "27", "email": "ASHA@example.com"}
    )
    assert obj(quote["cart"])["coupon_issue"] == "You have already used this code."
    body = checkout_body(totals(cart)["total_minor"])
    assert await again.error("POST", "/checkout", 422, json=body, headers=key()) == (
        "coupon_invalid"
    )
    # Usage limit: one redemption in all.
    third = shopper(api)
    await add(third, piece)
    cart = await third.json("PUT", "/cart/coupon", json={"code": first})
    await place(third, totals(cart)["total_minor"], email="first@example.com")
    fourth = shopper(api)
    await add(fourth, piece)
    assert (await fourth.json("PUT", "/cart/coupon", 422, json={"code": first}))["detail"] == (
        "This code has reached its limit."
    )


# ---------------------------------------------------------------- GST


async def test_gst_splits_by_place_of_supply(api: httpx2.AsyncClient, engine: AsyncEngine) -> None:
    piece = await stocked_piece(engine)
    me = shopper(api)
    await add(me, piece, 2)
    within = obj(
        totals(obj((await me.json("POST", "/checkout/quote", json={"state_code": "27"}))["cart"]))[
            "tax"
        ]
    )
    across = obj(
        totals(obj((await me.json("POST", "/checkout/quote", json={"state_code": "29"}))["cart"]))[
            "tax"
        ]
    )
    assert (within["cgst_minor"], within["sgst_minor"], within["igst_minor"]) == (44_196, 44_197, 0)
    assert (across["cgst_minor"], across["sgst_minor"], across["igst_minor"]) == (0, 0, 88_393)
    unknown = await me.call("POST", "/checkout/quote", 422, json={"state_code": "99"})
    assert unknown.status_code == 422


# ---------------------------------------------------------------- checkout and payment


async def test_checkout_places_an_order_once_and_holds_stock(
    api: httpx2.AsyncClient, engine: AsyncEngine, gateway: FakeRazorpay
) -> None:
    piece = await stocked_piece(engine, on_hand=3)
    me = shopper(api)
    cart = await add(me, piece, 2)
    total = totals(cart)["total_minor"]
    assert await me.error("POST", "/checkout", 409, json=checkout_body(1), headers=key()) == (
        "price_changed"
    )
    retry = key()
    first = await me.json("POST", "/checkout", 201, json=checkout_body(total), headers=retry)
    again = await me.json("POST", "/checkout", 201, json=checkout_body(total), headers=retry)
    assert first["order_id"] == again["order_id"]
    payment = obj(first["payment"])
    assert payment["amount_minor"] == total
    assert payment["key_id"] == "rzp_test_FAKEKEY000001"
    assert payment["prefill_contact"] == "+919876543210"
    assert str(payment["provider_order_id"]) in gateway.orders
    assert len(gateway.orders) == 1
    assert await reserved(engine, piece) == 2

    order = await order_row(engine, first["order_id"])
    assert order.status is OrderStatus.PENDING_PAYMENT
    assert (order.cgst_minor, order.sgst_minor, order.igst_minor) == (44_196, 44_197, 0)
    assert order.place_of_supply == "27"
    assert order.shipping_address["state"] == "Maharashtra"
    assert order.payment_due_at is not None
    # The order belongs to its session only; the same key from someone else is theirs alone.
    view = f"/checkout/orders/{first['order_id']}"
    assert await shopper(api).error("GET", view, 404) == "not_found"
    mine = await me.json("GET", view)
    assert mine["status"] == "pending_payment"
    assert mine["payment_status"] == "created"
    item = rows(mine["items"])[0]
    assert (item["product_name"], item["quantity"]) == ("Silk stole", 2)
    # Only one left: another shopper cannot hold more than is free.
    other = shopper(api)
    cart = await add(other, piece, 2)
    assert rows(cart["lines"])[0]["issue"] == "Only 1 left."


async def test_payment_is_confirmed_only_by_the_provider(
    api: httpx2.AsyncClient, engine: AsyncEngine, gateway: FakeRazorpay
) -> None:
    piece = await stocked_piece(engine)
    me = shopper(api)
    session = await bought(me, piece, 2)
    order_id = session["order_id"]
    provider_order = str(obj(session["payment"])["provider_order_id"])
    confirm = f"/checkout/orders/{order_id}/confirm"
    attempt = gateway.pay(provider_order, state="authorized")
    forged = {
        "provider_order_id": provider_order,
        "provider_payment_id": attempt.id,
        "signature": "0" * 64,
    }
    assert await me.error("POST", confirm, 422, json=forged) == "payment_invalid"
    signed = {**forged, "signature": gateway.checkout_signature(provider_order, attempt.id)}
    assert await shopper(api).error("POST", confirm, 404, json=signed) == "not_found"
    paid = await me.json("POST", confirm, json=signed)
    # Authorised then captured by us; the order is paid and the bag emptied.
    assert paid["status"] == "paid"
    assert paid["payment_status"] == "captured"
    assert gateway.attempts[provider_order][0].state == "captured"
    assert (await me.json("GET", "/cart"))["lines"] == []
    assert (await me.json("GET", "/cart/summary"))["item_count"] == 0
    # Confirming again changes nothing.
    assert (await me.json("POST", confirm, json=signed))["status"] == "paid"
    async with engine.connect() as conn:
        history = (
            await conn.scalars(
                select(OrderStatusHistory.to_status)
                .where(OrderStatusHistory.order_id == uuid.UUID(str(order_id)))
                .order_by(OrderStatusHistory.created_at)
            )
        ).all()
    assert list(history) == [OrderStatus.PENDING_PAYMENT, OrderStatus.PAID]
    # A paid order cannot be paid again.
    reopen = f"/checkout/orders/{order_id}/payment"
    assert await me.error("POST", reopen, 409) == "order_closed"


async def test_webhooks_are_verified_and_applied_once(
    api: httpx2.AsyncClient, engine: AsyncEngine, gateway: FakeRazorpay
) -> None:
    piece = await stocked_piece(engine)
    me = shopper(api)
    session = await bought(me, piece)
    provider_order = str(obj(session["payment"])["provider_order_id"])
    hook = "/payments/razorpay/webhook"

    failed = gateway.pay(provider_order, state="failed")
    body, signature = gateway.webhook("payment.failed", failed)
    bad = await api.post(hook, content=body, headers={"X-Razorpay-Signature": "f" * 64})
    assert bad.status_code == 401
    assert bad.json()["code"] == "invalid_signature"
    headers = {
        "X-Razorpay-Signature": signature,
        "X-Razorpay-Event-Id": f"evt_failed_1_{secrets.token_hex(4)}",
    }
    assert (await api.post(hook, content=body, headers=headers)).status_code == 204
    order = await me.json("GET", f"/checkout/orders/{session['order_id']}")
    assert (order["status"], order["payment_status"]) == ("pending_payment", "failed")

    # A wrong amount is never accepted as payment.
    short = gateway.pay(provider_order, amount=100)
    body, signature = gateway.webhook("payment.captured", short)
    headers = {
        "X-Razorpay-Signature": signature,
        "X-Razorpay-Event-Id": f"evt_short_{secrets.token_hex(4)}",
    }
    assert (await api.post(hook, content=body, headers=headers)).status_code == 204
    assert (await order_row(engine, session["order_id"])).status is OrderStatus.PENDING_PAYMENT

    # A retry after a failure opens a new provider order; its capture pays the order.
    reopened = await me.json("POST", f"/checkout/orders/{session['order_id']}/payment")
    retry_order = str(obj(reopened["payment"])["provider_order_id"])
    assert retry_order != provider_order
    good = gateway.pay(retry_order)
    body, signature = gateway.webhook("payment.captured", good)
    headers = {
        "X-Razorpay-Signature": signature,
        "X-Razorpay-Event-Id": f"evt_paid_{secrets.token_hex(4)}",
    }
    assert (await api.post(hook, content=body, headers=headers)).status_code == 204
    assert (await order_row(engine, session["order_id"])).status is OrderStatus.PAID
    # The same delivery replayed is acknowledged and ignored.
    assert (await api.post(hook, content=body, headers=headers)).status_code == 204
    async with engine.connect() as conn:
        events = await conn.scalar(text("SELECT count(*) FROM webhook_events"))
        payments = (
            await conn.scalars(
                select(Payment.status).where(
                    Payment.order_id == uuid.UUID(str(session["order_id"]))
                )
            )
        ).all()
    assert isinstance(events, int)
    assert events >= 3
    assert sorted(payments) == sorted([PaymentStatus.FAILED, PaymentStatus.CAPTURED])
    # An event for an order that is not ours is acknowledged.
    stray = gateway.pay(provider_order)
    stray = replace(stray, order_id="order_notours0001")
    body, signature = gateway.webhook("payment.captured", stray)
    assert (
        await api.post(hook, content=body, headers={"X-Razorpay-Signature": signature})
    ).status_code == 204


async def test_unpaid_orders_expire_and_give_stock_back(
    api: httpx2.AsyncClient, engine: AsyncEngine, gateway: FakeRazorpay
) -> None:
    piece = await stocked_piece(engine, on_hand=4)
    code = await coupon(engine, discount_type=DiscountType.PERCENTAGE, value=500)
    abandoned, late, unsure = shopper(api), shopper(api), shopper(api)
    await add(abandoned, piece)
    cart = await abandoned.json("PUT", "/cart/coupon", json={"code": code})
    left = await place(abandoned, totals(cart)["total_minor"])
    paid_late = await bought(late, piece)
    unknown = await bought(unsure, piece)
    assert await reserved(engine, piece) == 3
    # The provider has a capture for one of them that never reached us.
    gateway.pay(str(obj(paid_late["payment"])["provider_order_id"]))
    async with engine.begin() as conn:
        await conn.execute(
            update(Order)
            .where(Order.id.in_([uuid.UUID(str(o["order_id"])) for o in (left, paid_late)]))
            .values(payment_due_at=datetime.now(UTC) - timedelta(minutes=1))
        )
    async with AsyncSession(engine, expire_on_commit=False) as session:
        await expire_unpaid(session, gateway, datetime.now(UTC))
    assert (await order_row(engine, left["order_id"])).status is OrderStatus.CANCELLED
    assert (await order_row(engine, paid_late["order_id"])).status is OrderStatus.PAID
    assert (await order_row(engine, unknown["order_id"])).status is OrderStatus.PENDING_PAYMENT
    # The cancelled order's unit and coupon use are given back; the ledger shows both moves.
    assert await reserved(engine, piece) == 2
    async with engine.connect() as conn:
        redemptions = await conn.scalar(
            select(func.count())
            .select_from(CouponRedemption)
            .where(CouponRedemption.order_id == uuid.UUID(str(left["order_id"])))
        )
        moves = (
            await conn.scalars(
                select(StockMovement.delta)
                .where(StockMovement.reference_id == uuid.UUID(str(left["order_id"])))
                .order_by(StockMovement.created_at)
            )
        ).all()
    assert redemptions == 0
    assert list(moves) == [1, -1]
    # While the provider cannot be asked, an order with a payment is not given up on.
    async with engine.begin() as conn:
        await conn.execute(
            update(Order)
            .where(Order.id == uuid.UUID(str(unknown["order_id"])))
            .values(payment_due_at=datetime.now(UTC) - timedelta(minutes=1))
        )
    gateway.down = True
    async with AsyncSession(engine, expire_on_commit=False) as session:
        await expire_unpaid(session, gateway, datetime.now(UTC))
    assert (await order_row(engine, unknown["order_id"])).status is OrderStatus.PENDING_PAYMENT
    reopen = f"/checkout/orders/{left['order_id']}/payment"
    assert await abandoned.error("POST", reopen, 409) == "order_closed"


async def test_money_after_cancellation_is_flagged_not_lost(
    api: httpx2.AsyncClient, engine: AsyncEngine, gateway: FakeRazorpay
) -> None:
    piece = await stocked_piece(engine)
    me = shopper(api)
    session = await bought(me, piece)
    async with engine.begin() as conn:
        await conn.execute(
            update(Order)
            .where(Order.id == uuid.UUID(str(session["order_id"])))
            .values(payment_due_at=datetime.now(UTC) - timedelta(minutes=1))
        )
    gateway.down = True
    async with AsyncSession(engine, expire_on_commit=False) as db:
        await expire_unpaid(db, gateway, datetime.now(UTC))
    gateway.down = False
    assert (await order_row(engine, session["order_id"])).status is OrderStatus.PENDING_PAYMENT
    # No payment attempt yet: nothing to ask the provider about, so it is cancelled...
    async with engine.begin() as conn:
        await conn.execute(
            text("DELETE FROM payments WHERE order_id = :id"), {"id": session["order_id"]}
        )
    async with AsyncSession(engine, expire_on_commit=False) as db:
        await expire_unpaid(db, gateway, datetime.now(UTC))
    assert (await order_row(engine, session["order_id"])).status is OrderStatus.CANCELLED
    # ...and money arriving later (an old checkout tab) is recorded and flagged for refund.
    reopened_order = next(iter(gateway.orders))
    late = gateway.pay(reopened_order)
    async with engine.begin() as conn:
        await conn.execute(
            insert(Payment).values(
                order_id=uuid.UUID(str(session["order_id"])),
                provider="razorpay",
                provider_order_id=reopened_order,
                amount_minor=late.amount_minor,
                currency="INR",
            )
        )
    body, signature = gateway.webhook("payment.captured", late)
    response = await api.post(
        "/payments/razorpay/webhook", content=body, headers={"X-Razorpay-Signature": signature}
    )
    assert response.status_code == 204
    assert (await order_row(engine, session["order_id"])).status is OrderStatus.CANCELLED
    async with engine.connect() as conn:
        flagged = await conn.scalar(
            select(func.count())
            .select_from(AuditLog)
            .where(
                AuditLog.action == "payment.after_cancellation",
                AuditLog.entity_id == str(session["order_id"]),
            )
        )
    assert flagged == 1


async def test_checkout_needs_payments_and_a_human(settings: Settings, engine: AsyncEngine) -> None:
    piece = await stocked_piece(engine)
    async with Running(settings, Overrides(storage=MemoryStorage())) as api:
        me = shopper(api)
        cart = await add(me, piece)
        body = checkout_body(totals(cart)["total_minor"])
        assert await me.error("POST", "/checkout", 503, json=body, headers=key()) == (
            "payments_unavailable"
        )
    refuse = httpx2.MockTransport(lambda _: httpx2.Response(200, json={"success": False}))
    overrides = Overrides(storage=MemoryStorage(), payments=FakeRazorpay(), http_transport=refuse)
    async with Running(settings, overrides) as api:
        me = shopper(api)
        cart = await add(me, piece)
        body = checkout_body(totals(cart)["total_minor"])
        assert await me.error("POST", "/checkout", 400, json=body, headers=key()) == (
            "challenge_failed"
        )
        missing_key = await me.call("POST", "/checkout", 422, json=body)
        assert missing_key.status_code == 422


async def test_sign_in_brings_the_guest_bag_and_orders(
    api: httpx2.AsyncClient, engine: AsyncEngine
) -> None:
    piece = await stocked_piece(engine, on_hand=20)
    visitor = shopper(api)
    session = await bought(visitor, piece)
    # The guest bag keeps the checked-out line until payment, so it now holds 3.
    await add(visitor, piece, 2)
    account = await customer_headers(api)
    member = Caller(api, account)
    await add(member, piece, 1)
    claimed = await api.post("/customization/claim", headers={**account, **visitor.headers})
    assert claimed.status_code == 200
    assert claimed.json()["moved"] >= 2
    cart = await member.json("GET", "/cart")
    assert rows(cart["lines"])[0]["quantity"] == 4
    assert (await member.json("GET", f"/checkout/orders/{session['order_id']}"))["id"] == (
        session["order_id"]
    )
    assert await visitor.error("GET", f"/checkout/orders/{session['order_id']}", 404) == (
        "not_found"
    )


# ---------------------------------------------------------------- database guarantees


async def test_orders_keep_the_gst_split_balanced(engine: AsyncEngine) -> None:
    base = (
        "INSERT INTO orders (email, currency, subtotal_minor, total_minor, shipping_address, "
        "place_of_supply, payment_due_at, tax_minor, cgst_minor, sgst_minor, igst_minor) "
        "VALUES ('a@example.com', 'INR', 1000, 1000, '{}'::jsonb, '27', now(), TAXES)"
    )
    async with engine.connect() as conn:
        with pytest.raises(IntegrityError, match="ck_orders_tax_split_balances"):
            await conn.execute(text(base.replace("TAXES", "100, 50, 40, 0")))
    async with engine.connect() as conn:
        with pytest.raises(IntegrityError, match="ck_orders_tax_split_kind"):
            await conn.execute(text(base.replace("TAXES", "100, 25, 25, 50")))
    async with engine.connect() as conn:
        with pytest.raises(IntegrityError, match="ck_orders_pending_has_deadline"):
            await conn.execute(
                text(
                    "INSERT INTO orders (email, currency, subtotal_minor, total_minor, "
                    "shipping_address, place_of_supply) VALUES "
                    "('a@example.com', 'INR', 1, 1, '{}'::jsonb, '27')"
                )
            )


async def test_webhook_log_is_append_only(engine: AsyncEngine) -> None:
    async with engine.begin() as conn:
        await conn.execute(
            text(
                "INSERT INTO webhook_events (provider, event_id, event_type, body_sha256) "
                "VALUES ('razorpay', :id, 'payment.captured', decode(repeat('ab', 32), 'hex'))"
            ),
            {"id": f"evt_{secrets.token_hex(6)}"},
        )
    async with engine.connect() as conn:
        with pytest.raises(DBAPIError):
            await conn.execute(text("UPDATE webhook_events SET event_type = 'x'"))
    async with engine.connect() as conn:
        with pytest.raises(DBAPIError):
            await conn.execute(text("DELETE FROM webhook_events"))
