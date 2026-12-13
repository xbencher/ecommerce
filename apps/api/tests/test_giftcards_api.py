"""Gift cards end to end (ADR 0020): issued by staff, spent at checkout as a payment, given
back when an unpaid order is cancelled, and refunded to the card only with two people."""

import re
import secrets
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

import httpx2
import pytest
from sqlalchemy import select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from commerce_api.checkout.orders import expire_unpaid
from commerce_api.db.enums import GiftCardEntryKind, OrderStatus
from commerce_api.db.models import AuditLog, EmailOutbox, GiftCard, GiftCardEntry, Order
from commerce_api.giftcards import codes
from commerce_api.giftcards.service import DISABLED, EMPTY, UNKNOWN
from commerce_api.notifications.messages import Template
from commerce_api.resources import Overrides
from commerce_api.settings import Settings
from tests.conftest import make_settings
from tests.shops import Caller, JsonDict, obj, rows
from tests.support import FakeRazorpay, MemoryStorage, Running, admin_headers, new_email
from tests.test_checkout_api import (
    PRICE,
    SHIPPING,
    add,
    checkout_body,
    key,
    order_row,
    shopper,
    stocked_piece,
    totals,
)
from tests.test_orders_api import pay

pytestmark = pytest.mark.usefixtures("store_settings")

CODE_SHAPE = re.compile(r"^[0-9A-Z]{4}(-[0-9A-Z]{4}){3}$")
# One stole and standard shipping, as the seeded store prices it.
BAG_TOTAL = PRICE + SHIPPING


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


async def admin(api: httpx2.AsyncClient, engine: AsyncEngine, role: str) -> Caller:
    return Caller(api, await admin_headers(api, engine, role))


async def issue(marketing: Caller, amount: int, **extra: object) -> JsonDict:
    return await marketing.json(
        "POST", "/admin/gift-cards", 201, json={"amount_minor": amount, **extra}
    )


async def card_row(engine: AsyncEngine, card_id: object) -> GiftCard:
    async with AsyncSession(engine) as session:
        card = await session.get(GiftCard, uuid.UUID(str(card_id)))
    assert card is not None
    return card


async def ledger(engine: AsyncEngine, card_id: object) -> list[tuple[GiftCardEntryKind, int]]:
    async with engine.connect() as conn:
        found = await conn.execute(
            select(GiftCardEntry.kind, GiftCardEntry.amount_minor)
            .where(GiftCardEntry.gift_card_id == uuid.UUID(str(card_id)))
            .order_by(GiftCardEntry.created_at, GiftCardEntry.id)
        )
        return [(kind, amount) for kind, amount in found.all()]


async def with_card(who: Caller, code: str) -> JsonDict:
    return await who.json("PUT", "/cart/gift-card", json={"code": code})


async def test_cards_are_issued_with_a_code_shown_once(
    api: httpx2.AsyncClient, engine: AsyncEngine
) -> None:
    marketing = await admin(api, engine, "marketing_manager")
    recipient = new_email()
    issued = await issue(
        marketing,
        250_000,
        recipient_name="Meera",
        recipient_email=recipient,
        message="Happy birthday",
        note="Goodwill for order 1042",
        send_email=True,
    )
    code = str(issued["code"])
    card = obj(issued["card"])
    assert CODE_SHAPE.match(code)
    assert issued["emailed"] is True
    assert (card["balance_minor"], card["status"], card["expired"]) == (250_000, "active", False)
    assert card["code_last4"] == code[-4:]
    # Only the hash is kept, and the audit trail never sees the code.
    row = await card_row(engine, card["id"])
    normalised = codes.normalise(code)
    assert normalised is not None
    assert row.code_hash == codes.code_hash(normalised)
    async with engine.connect() as conn:
        audit = (
            await conn.scalars(select(AuditLog.after).where(AuditLog.entity_id == str(card["id"])))
        ).all()
        mail = (
            await conn.execute(
                select(EmailOutbox.template, EmailOutbox.context).where(
                    EmailOutbox.recipient == recipient
                )
            )
        ).all()
    assert audit
    assert all(code not in str(after) and normalised not in str(after) for after in audit)
    assert [template for template, _ in mail] == [Template.GIFT_CARD]
    assert mail[0][1]["code"] == code
    # Found by its last four characters or the recipient; the ledger opens with the issue.
    found = rows(
        (await marketing.json("GET", "/admin/gift-cards", params={"q": code[-4:]}))["cards"]
    )
    assert card["id"] in [c["id"] for c in found]
    by_email = rows(
        (await marketing.json("GET", "/admin/gift-cards", params={"q": recipient}))["cards"]
    )
    assert [c["id"] for c in by_email] == [card["id"]]
    detail = await marketing.json("GET", f"/admin/gift-cards/{card['id']}")
    assert [(e["kind"], e["amount_minor"]) for e in rows(detail["entries"])] == [
        ("issued", 250_000)
    ]
    # Mistakes are refused with the reason.
    assert (
        await marketing.error(
            "POST", "/admin/gift-cards", 422, json={"amount_minor": 5_000, "send_email": True}
        )
        == "recipient_required"
    )
    too_late = (datetime.now(UTC) + timedelta(days=5 * 365)).date().isoformat()
    assert (
        await marketing.error(
            "POST", "/admin/gift-cards", 422, json={"amount_minor": 5_000, "expires_on": too_late}
        )
        == "expiry_out_of_range"
    )
    # Staff without the permission cannot see or issue cards.
    support = await admin(api, engine, "customer_support")
    assert await support.error("GET", "/admin/gift-cards", 403) == "forbidden"
    assert (
        await support.error("POST", "/admin/gift-cards", 403, json={"amount_minor": 5_000})
        == "forbidden"
    )


async def test_a_card_pays_part_of_an_order(
    api: httpx2.AsyncClient, engine: AsyncEngine, gateway: FakeRazorpay
) -> None:
    marketing = await admin(api, engine, "marketing_manager")
    issued = await issue(marketing, 100_000)
    card_id = obj(issued["card"])["id"]
    piece = await stocked_piece(engine)
    me = shopper(api)
    before = totals(await add(me, piece))
    # Typed loosely: lower case, spaces, and the letters people confuse with digits.
    typed = str(issued["code"]).lower().replace("-", " ").replace("0", "o")
    cart = await with_card(me, typed)
    after = totals(cart)
    assert obj(cart["gift_card"])["code_last4"] == str(issued["code"])[-4:]
    # A payment, not a discount: the total and its GST are unchanged.
    assert after["total_minor"] == before["total_minor"] == BAG_TOTAL
    assert after["tax"] == before["tax"]
    assert (after["gift_card_minor"], after["amount_due_minor"]) == (100_000, BAG_TOTAL - 100_000)
    # The shopper must have agreed to what is left to pay.
    stale = checkout_body(BAG_TOTAL)
    assert await me.error("POST", "/checkout", 409, json=stale, headers=key()) == "price_changed"
    body = checkout_body(BAG_TOTAL, expected_amount_due_minor=BAG_TOTAL - 100_000)
    session = await me.json("POST", "/checkout", 201, json=body, headers=key())
    assert obj(session["payment"])["amount_minor"] == BAG_TOTAL - 100_000
    assert (await card_row(engine, card_id)).balance_minor == 0
    assert await ledger(engine, card_id) == [
        (GiftCardEntryKind.ISSUED, 100_000),
        (GiftCardEntryKind.REDEEMED, -100_000),
    ]
    # The provider collects the rest; the order records both parts.
    order_id = await pay(me, gateway, session)
    view = await me.json("GET", f"/checkout/orders/{order_id}")
    assert view["status"] == "paid"
    order_totals = obj(view["totals"])
    assert (order_totals["gift_card_minor"], order_totals["amount_due_minor"]) == (
        100_000,
        BAG_TOTAL - 100_000,
    )
    # The card has done its part: the next bag starts without it.
    assert (await me.json("GET", "/cart"))["gift_card"] is None


async def test_a_card_can_pay_for_everything(
    api: httpx2.AsyncClient, engine: AsyncEngine, gateway: FakeRazorpay
) -> None:
    marketing = await admin(api, engine, "marketing_manager")
    issued = await issue(marketing, 1_000_000)
    piece = await stocked_piece(engine)
    me = shopper(api)
    await add(me, piece)
    cart = await with_card(me, str(issued["code"]))
    assert totals(cart)["amount_due_minor"] == 0
    body = checkout_body(BAG_TOTAL, expected_amount_due_minor=0)
    session = await me.json("POST", "/checkout", 201, json=body, headers=key())
    # Nothing for the provider: the order is paid at once and the bag emptied.
    assert session["payment"] is None
    assert gateway.orders == {}
    order = await order_row(engine, session["order_id"])
    assert order.status is OrderStatus.PAID
    assert (order.gift_card_minor, order.total_minor) == (BAG_TOTAL, BAG_TOTAL)
    assert (await me.json("GET", "/cart"))["lines"] == []
    card = await card_row(engine, obj(issued["card"])["id"])
    assert card.balance_minor == 1_000_000 - BAG_TOTAL
    reopen = f"/checkout/orders/{session['order_id']}/payment"
    assert await me.error("POST", reopen, 409) == "order_closed"


async def test_unusable_cards_are_refused_with_the_reason(
    api: httpx2.AsyncClient, engine: AsyncEngine
) -> None:
    marketing = await admin(api, engine, "marketing_manager")
    piece = await stocked_piece(engine)
    me = shopper(api)
    await add(me, piece)

    async def refused(code: str) -> str:
        found = await me.json("PUT", "/cart/gift-card", 422, json={"code": code})
        assert found["code"] == "gift_card_invalid"
        return str(found["detail"])

    assert await refused("NOPE-NOPE-NOPE-NOPE") == UNKNOWN
    assert await refused("not a code at all") == UNKNOWN
    cancelled = await issue(marketing, 50_000)
    card_id = obj(cancelled["card"])["id"]
    disabled = await marketing.json("POST", f"/admin/gift-cards/{card_id}/disable")
    assert obj(disabled["card"])["status"] == "disabled"
    assert (
        await marketing.error("POST", f"/admin/gift-cards/{card_id}/disable", 409)
        == "gift_card_state"
    )
    assert await refused(str(cancelled["code"])) == DISABLED
    expired = await issue(marketing, 50_000)
    async with engine.begin() as conn:
        await conn.execute(
            update(GiftCard)
            .where(GiftCard.id == uuid.UUID(str(obj(expired["card"])["id"])))
            .values(expires_at=datetime.now(UTC) - timedelta(days=1))
        )
    assert "expired" in await refused(str(expired["code"]))
    # Nothing was attached by the refusals; re-enabling makes the cancelled card usable.
    assert (await me.json("GET", "/cart"))["gift_card"] is None
    await marketing.json("POST", f"/admin/gift-cards/{card_id}/enable")
    cart = await with_card(me, str(cancelled["code"]))
    assert totals(cart)["gift_card_minor"] == 50_000
    removed = await me.json("DELETE", "/cart/gift-card")
    assert (removed["gift_card"], totals(removed)["gift_card_minor"]) == (None, 0)


async def test_guessing_codes_is_rate_limited(api: httpx2.AsyncClient) -> None:
    me = shopper(api)
    for _ in range(10):
        await me.call("PUT", "/cart/gift-card", 422, json={"code": secrets.token_hex(8)})
    assert (
        await me.error("PUT", "/cart/gift-card", 429, json={"code": secrets.token_hex(8)})
        == "rate_limited"
    )


async def test_two_bags_cannot_spend_one_card_twice(
    api: httpx2.AsyncClient, engine: AsyncEngine
) -> None:
    marketing = await admin(api, engine, "marketing_manager")
    issued = await issue(marketing, 100_000)
    code = str(issued["code"])
    piece = await stocked_piece(engine)
    first, second = shopper(api), shopper(api)
    for who in (first, second):
        await add(who, piece)
        await with_card(who, code)
    agreed = checkout_body(BAG_TOTAL, expected_amount_due_minor=BAG_TOTAL - 100_000)
    await first.json("POST", "/checkout", 201, json=agreed, headers=key())
    found = await second.json("POST", "/checkout", 422, json=agreed, headers=key())
    assert (found["code"], found["detail"]) == ("gift_card_invalid", EMPTY)
    assert (await card_row(engine, obj(issued["card"])["id"])).balance_minor == 0


async def test_cancelled_unpaid_orders_give_the_card_back(
    api: httpx2.AsyncClient, engine: AsyncEngine, gateway: FakeRazorpay
) -> None:
    marketing = await admin(api, engine, "marketing_manager")
    issued = await issue(marketing, 100_000)
    card_id = obj(issued["card"])["id"]
    piece = await stocked_piece(engine)
    me = shopper(api)
    await add(me, piece)
    await with_card(me, str(issued["code"]))
    body = checkout_body(BAG_TOTAL, expected_amount_due_minor=BAG_TOTAL - 100_000)
    session = await me.json("POST", "/checkout", 201, json=body, headers=key())
    async with engine.begin() as conn:
        await conn.execute(
            update(Order)
            .where(Order.id == uuid.UUID(str(session["order_id"])))
            .values(payment_due_at=datetime.now(UTC) - timedelta(minutes=1))
        )
    async with AsyncSession(engine, expire_on_commit=False) as db:
        await expire_unpaid(db, gateway, datetime.now(UTC))
    assert (await order_row(engine, session["order_id"])).status is OrderStatus.CANCELLED
    assert (await card_row(engine, card_id)).balance_minor == 100_000
    assert [kind for kind, _ in await ledger(engine, card_id)] == [
        GiftCardEntryKind.ISSUED,
        GiftCardEntryKind.REDEEMED,
        GiftCardEntryKind.RELEASED,
    ]


async def test_refunds_to_a_card_need_two_people(
    api: httpx2.AsyncClient, engine: AsyncEngine, gateway: FakeRazorpay
) -> None:
    marketing = await admin(api, engine, "marketing_manager")
    issued = await issue(marketing, 100_000)
    card_id = obj(issued["card"])["id"]
    piece = await stocked_piece(engine)
    me = shopper(api)
    await add(me, piece)
    await with_card(me, str(issued["code"]))
    body = checkout_body(BAG_TOTAL, expected_amount_due_minor=BAG_TOTAL - 100_000)
    session = await me.json("POST", "/checkout", 201, json=body, headers=key())
    order_id = str(session["order_id"])
    view = f"/admin/orders/{order_id}/gift-card"
    ask = f"{view}/restores"
    support = await admin(api, engine, "customer_support")
    finance = await admin(api, engine, "finance")
    owner = await admin(api, engine, "super_admin")
    # Not before the order is paid: cancelling it would give the amount back anyway.
    reason = {"amount_minor": 40_000, "reason": "Late delivery"}
    assert await support.error("POST", ask, 409, json=reason) == "order_unpaid"
    await pay(me, gateway, session)
    side = await support.json("GET", view)
    assert (side["paid_minor"], side["restorable_minor"]) == (100_000, 100_000)
    assert (
        await support.error("POST", ask, 422, json={**reason, "amount_minor": 100_001})
        == "restore_too_large"
    )
    asked = await support.json("POST", ask, 201, json=reason)
    assert asked["restorable_minor"] == 60_000
    restore = rows(asked["restores"])[0]
    assert (restore["status"], restore["can_decide"]) == ("requested", False)
    decide = f"/admin/gift-card-restores/{restore['id']}"
    # Support cannot approve; nobody approves their own request.
    assert await support.error("POST", f"{decide}/approve", 403, json={}) == "forbidden"
    own = await owner.json("POST", ask, 201, json={**reason, "amount_minor": 10_000})
    own_id = next(r["id"] for r in rows(own["restores"]) if r["amount_minor"] == 10_000)
    own_decide = f"/admin/gift-card-restores/{own_id}"
    assert await owner.error("POST", f"{own_decide}/approve", 403, json={}) == "four_eyes"
    assert (
        await owner.error("POST", f"{own_decide}/reject", 403, json={"note": "My own request"})
        == "four_eyes"
    )
    rejected = await finance.json("POST", f"{own_decide}/reject", json={"note": "Not needed"})
    assert rejected["restorable_minor"] == 60_000
    approved = await finance.json("POST", f"{decide}/approve", json={"note": "Agreed"})
    assert approved["restorable_minor"] == 60_000
    assert [r["status"] for r in rows(approved["restores"])] == ["rejected", "approved"]
    assert await finance.error("POST", f"{decide}/approve", 409, json={}) == "restore_state"
    card = await card_row(engine, card_id)
    assert card.balance_minor == 40_000
    assert card.expires_at > datetime.now(UTC) + timedelta(days=89)
    assert (await ledger(engine, card_id))[-1] == (GiftCardEntryKind.RESTORED, 40_000)
    # The card's page shows the order it was spent on.
    detail = await marketing.json("GET", f"/admin/gift-cards/{card_id}")
    spent = [e for e in rows(detail["entries"]) if e["kind"] == "redeemed"]
    assert spent[0]["order_id"] == order_id
    assert isinstance(spent[0]["order_number"], int)


async def test_the_card_ledger_is_append_only(api: httpx2.AsyncClient, engine: AsyncEngine) -> None:
    marketing = await admin(api, engine, "marketing_manager")
    await issue(marketing, 10_000)
    async with engine.connect() as conn:
        with pytest.raises(DBAPIError):
            await conn.execute(text("UPDATE gift_card_entries SET amount_minor = 1"))
    async with engine.connect() as conn:
        with pytest.raises(DBAPIError):
            await conn.execute(text("DELETE FROM gift_card_entries"))
    # The balance can never go below zero or above what was issued.
    async with engine.connect() as conn:
        with pytest.raises(DBAPIError):
            await conn.execute(text("UPDATE gift_cards SET balance_minor = initial_minor + 1"))


async def test_a_card_paid_order_needs_no_payment_provider(
    settings: Settings, engine: AsyncEngine
) -> None:
    # No Razorpay keys: an order the card pays for in full is still placed and paid, while an
    # order that leaves anything to pay is refused before it exists (so no stock is held).
    unconfigured = settings.model_copy(
        update={
            "RAZORPAY_KEY_ID": None,
            "RAZORPAY_KEY_SECRET": None,
            "RAZORPAY_WEBHOOK_SECRET": None,
        }
    )
    async with Running(unconfigured, Overrides(storage=MemoryStorage())) as client:
        marketing = await admin(client, engine, "marketing_manager")
        small = await issue(marketing, 1_000)
        large = await issue(marketing, 1_000_000)
        piece = await stocked_piece(engine)
        me = shopper(client)
        await add(me, piece)

        await with_card(me, str(small["code"]))
        partial = checkout_body(BAG_TOTAL, expected_amount_due_minor=BAG_TOTAL - 1_000)
        refused = await me.error("POST", "/checkout", 503, json=partial, headers=key())
        assert refused == "payments_unavailable"
        assert (await card_row(engine, obj(small["card"])["id"])).balance_minor == 1_000

        await with_card(me, str(large["code"]))
        body = checkout_body(BAG_TOTAL, expected_amount_due_minor=0)
        session = await me.json("POST", "/checkout", 201, json=body, headers=key())
        assert session["payment"] is None
        assert (await order_row(engine, session["order_id"])).status is OrderStatus.PAID
