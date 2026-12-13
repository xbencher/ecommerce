"""CP-10 customer account against a real database and Redis: order history, saved addresses,
the wishlist, and reviews with moderation (ADR 0018)."""

from collections.abc import AsyncIterator

import httpx2
import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from commerce_api.account import orders as order_history
from commerce_api.account.reviews import display_name
from commerce_api.db.enums import OrderStatus, ProductStatus
from commerce_api.db.models import AuditLog, Order, Product
from commerce_api.resources import Overrides
from commerce_api.settings import Settings
from tests.conftest import make_settings
from tests.shops import Caller, JsonDict, obj, rows
from tests.support import FakeRazorpay, MemoryStorage, Running, admin_headers, customer_headers
from tests.test_checkout_api import ADDRESS, Piece, bought, stocked_piece
from tests.test_orders_api import pay


@pytest.fixture
def settings(database_url: str, redis_url: str) -> Settings:
    return make_settings(DATABASE_URL=database_url, REDIS_URL=redis_url)


@pytest.fixture
def gateway() -> FakeRazorpay:
    return FakeRazorpay()


@pytest.fixture
async def api(settings: Settings, gateway: FakeRazorpay) -> AsyncIterator[httpx2.AsyncClient]:
    overrides = Overrides(storage=MemoryStorage(), payments=gateway)
    async with Running(settings, overrides) as client:
        yield client


async def customer(api: httpx2.AsyncClient) -> Caller:
    return Caller(api, await customer_headers(api))


async def order_for(who: Caller, gateway: FakeRazorpay, piece: Piece) -> str:
    return await pay(who, gateway, await bought(who, piece))


async def deliver(engine: AsyncEngine, order_id: str) -> None:
    """Fulfilment itself is tested with the order state machine (CP-8); here only the outcome
    matters."""
    async with engine.begin() as conn:
        await conn.execute(
            update(Order).where(Order.id == order_id).values(status=OrderStatus.DELIVERED)
        )


def saved(**overrides: object) -> JsonDict:
    return {**ADDRESS, "label": "Home", **overrides}


# ---------------------------------------------------------------- orders


async def test_order_history_is_mine_newest_first_and_paged(
    api: httpx2.AsyncClient,
    engine: AsyncEngine,
    gateway: FakeRazorpay,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    me, someone = await customer(api), await customer(api)
    piece = await stocked_piece(engine)
    first = await order_for(me, gateway, piece)
    second = await order_for(me, gateway, piece)
    await order_for(someone, gateway, piece)

    history = await me.json("GET", "/account/orders")
    listed = rows(history["orders"])
    assert [o["id"] for o in listed] == [second, first]
    assert listed[0]["status"] == "paid"
    assert listed[0]["item_count"] == 1
    assert listed[0]["item_names"] == ["Silk stole"]
    assert history["next_cursor"] is None

    monkeypatch.setattr(order_history, "PAGE_SIZE", 1)
    page_one = await me.json("GET", "/account/orders")
    assert [o["id"] for o in rows(page_one["orders"])] == [second]
    page_two = await me.json(
        "GET", "/account/orders", params={"cursor": str(page_one["next_cursor"])}
    )
    assert [o["id"] for o in rows(page_two["orders"])] == [first]
    assert await me.error("GET", "/account/orders", 422, params={"cursor": "nonsense"}) == (
        "bad_cursor"
    )
    # Signed-out callers get nothing.
    await Caller(api, {}).call("GET", "/account/orders", 401)


# ---------------------------------------------------------------- addresses


async def test_addresses_validate_like_checkout_and_stay_private(
    api: httpx2.AsyncClient, engine: AsyncEngine
) -> None:
    me, someone = await customer(api), await customer(api)
    home = await me.json("POST", "/account/addresses", 201, json=saved())
    # The first address becomes the default for both.
    assert home["default_shipping"] is True
    assert home["default_billing"] is True
    assert home["state_code"] == ADDRESS["state_code"]
    assert str(home["phone"]).startswith("+91")

    office = await me.json(
        "POST",
        "/account/addresses",
        201,
        json=saved(label="Office", line1="2 Market Road", default_shipping=True),
    )
    listed = await me.items("/account/addresses")
    assert [a["id"] for a in listed] == [office["id"], home["id"]]
    assert [a["default_shipping"] for a in listed] == [True, False]
    # Billing default stayed with home.
    assert [a["default_billing"] for a in listed] == [False, True]

    # Checkout's rules: a bad PIN code or unknown state is refused.
    await me.call("POST", "/account/addresses", 422, json=saved(postal_code="012345"))
    await me.call("POST", "/account/addresses", 422, json=saved(state_code="99"))

    # Someone else's address does not exist for you.
    assert (
        await someone.error("PUT", f"/account/addresses/{home['id']}", 404, json=saved())
        == "not_found"
    )
    await someone.call("DELETE", f"/account/addresses/{home['id']}", 404)

    edited = await me.json(
        "PUT", f"/account/addresses/{home['id']}", json=saved(city="Pune", default_shipping=True)
    )
    assert edited["city"] == "Pune"
    assert [a["default_shipping"] for a in await me.items("/account/addresses")].count(True) == 1

    await me.call("DELETE", f"/account/addresses/{office['id']}", 204)
    assert [a["id"] for a in await me.items("/account/addresses")] == [home["id"]]

    # The audit trail says an address changed, never where.
    async with engine.connect() as conn:
        logged = list(
            await conn.execute(
                select(AuditLog.action, AuditLog.after).where(
                    AuditLog.entity_id.in_([str(home["id"]), str(office["id"])])
                )
            )
        )
    assert {action for action, _ in logged} == {
        "account.address_added",
        "account.address_changed",
        "account.address_removed",
    }
    assert all(after is None for _, after in logged)


async def test_addresses_are_capped(api: httpx2.AsyncClient) -> None:
    me = await customer(api)
    for n in range(20):
        await me.call("POST", "/account/addresses", 201, json=saved(label=f"Place {n}"))
    assert await me.error("POST", "/account/addresses", 422, json=saved()) == "address_limit"


# ---------------------------------------------------------------- wishlist


async def test_wishlist_holds_pieces_on_sale(api: httpx2.AsyncClient, engine: AsyncEngine) -> None:
    me = await customer(api)
    stole, scarf = await stocked_piece(engine), await stocked_piece(engine)
    await me.call("PUT", f"/account/wishlist/{stole.product_id}", 204)
    await me.call("PUT", f"/account/wishlist/{stole.product_id}", 204)  # twice is fine
    await me.call("PUT", f"/account/wishlist/{scarf.product_id}", 204)
    assert (await me.json("GET", f"/account/wishlist/{stole.product_id}"))["saved"] is True

    products = rows((await me.json("GET", "/account/wishlist"))["products"])
    assert [p["id"] for p in products] == [scarf.product_id, stole.product_id]

    # A piece taken off sale cannot be added, and drops out of the list.
    async with engine.begin() as conn:
        await conn.execute(
            update(Product)
            .where(Product.id == scarf.product_id)
            .values(status=ProductStatus.ARCHIVED)
        )
    assert await me.error("PUT", f"/account/wishlist/{scarf.product_id}", 404) == "not_found"
    products = rows((await me.json("GET", "/account/wishlist"))["products"])
    assert [p["id"] for p in products] == [stole.product_id]

    await me.call("DELETE", f"/account/wishlist/{stole.product_id}", 204)
    await me.call("DELETE", f"/account/wishlist/{stole.product_id}", 204)
    assert (await me.json("GET", f"/account/wishlist/{stole.product_id}"))["saved"] is False


# ---------------------------------------------------------------- reviews


def review(product_id: str, **overrides: object) -> JsonDict:
    return {
        "product_id": product_id,
        "rating": 5,
        "title": "Beautifully made",
        "body": "Soft, well finished and exactly as pictured.",
        **overrides,
    }


async def test_reviews_need_a_delivery_and_a_moderator(
    api: httpx2.AsyncClient, engine: AsyncEngine, gateway: FakeRazorpay
) -> None:
    me = await customer(api)
    moderator = Caller(api, await admin_headers(api, engine, "marketing_manager"))
    catalog = Caller(api, await admin_headers(api, engine, "catalog_manager"))
    piece = await stocked_piece(engine)
    public = f"/catalog/product-reviews/{piece.product_id}"

    order_id = await order_for(me, gateway, piece)
    # Paid is not received.
    assert (
        await me.error("POST", "/account/reviews", 403, json=review(piece.product_id))
        == "review_not_eligible"
    )
    await deliver(engine, order_id)
    overview = await me.json("GET", "/account/reviews")
    assert [p["id"] for p in rows(overview["to_review"])] == [piece.product_id]

    assert (
        await me.error(
            "POST",
            "/account/reviews",
            422,
            json=review(piece.product_id, body="what a fucking joke"),
        )
        == "text_refused"
    )
    await me.call("POST", "/account/reviews", 204, json=review(piece.product_id))
    assert (
        await me.error("POST", "/account/reviews", 409, json=review(piece.product_id))
        == "review_exists"
    )
    overview = await me.json("GET", "/account/reviews")
    mine = obj(rows(overview["reviews"])[0])
    assert mine["status"] == "pending"
    assert rows(overview["to_review"]) == []

    # Nothing is public until a moderator approves it.
    assert (await Caller(api, {}).json("GET", public))["summary"] is None

    await catalog.call("GET", "/admin/reviews", 403)
    queue = rows((await moderator.json("GET", "/admin/reviews"))["reviews"])
    pending = next(r for r in queue if r["id"] == mine["id"])
    assert pending["verified_purchase"] is True
    decision = {"status": "approved", "expected_updated_at": pending["updated_at"]}
    await moderator.call("PUT", f"/admin/reviews/{mine['id']}/status", 204, json=decision)

    shown = await Caller(api, {}).json("GET", public)
    assert obj(shown["summary"]) == {"average": 5.0, "count": 1, "stars": [0, 0, 0, 0, 1]}
    entry = obj(rows(shown["reviews"])[0])
    assert entry["author"] == "Customer"
    assert "email" not in entry
    # An edit goes back to the queue and leaves the public page; a stale decision is refused.
    await me.call(
        "PUT",
        f"/account/reviews/{mine['id']}",
        204,
        json={"rating": 3, "title": "Good", "body": "Nice, but the colour is darker than shown."},
    )
    assert (await Caller(api, {}).json("GET", public))["summary"] is None
    assert (
        await moderator.error("PUT", f"/admin/reviews/{mine['id']}/status", 409, json=decision)
        == "stale"
    )

    # Only the author can change or delete it.
    stranger = await customer(api)
    await stranger.call("DELETE", f"/account/reviews/{mine['id']}", 404)
    await me.call("DELETE", f"/account/reviews/{mine['id']}", 204)
    assert rows((await me.json("GET", "/account/reviews"))["reviews"]) == []


async def test_reviews_of_hidden_products_are_not_served(
    api: httpx2.AsyncClient, engine: AsyncEngine
) -> None:
    piece = await stocked_piece(engine)
    async with engine.begin() as conn:
        await conn.execute(
            update(Product).where(Product.id == piece.product_id).values(status=ProductStatus.DRAFT)
        )
    await Caller(api, {}).call("GET", f"/catalog/product-reviews/{piece.product_id}", 404)


@pytest.mark.parametrize(
    ("full_name", "shown"),
    [
        ("Asha Rao", "Asha R."),
        ("asha k rao", "asha R."),
        ("Madonna", "Madonna"),
        ("  ", "A customer"),
    ],
)
def test_reviewers_are_shown_by_first_name_and_initial(full_name: str, shown: str) -> None:
    assert display_name(full_name) == shown
