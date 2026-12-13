"""Order operations end to end, against live Postgres and Redis: fulfilment moves, shipping and
gapless invoices, the customer's order page and email links, four-eyes refunds, the design
review loop with rendered proofs and print bundles, inventory, and account email."""

import io
import re
import secrets
import uuid
import zipfile
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import httpx2
import pytest
from botocore.exceptions import ClientError
from sqlalchemy import select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from commerce_api.auth.passwords import hash_password
from commerce_api.db.enums import EmailStatus, OrderStatus, RefundStatus, UserKind
from commerce_api.db.models import EmailOutbox, InventoryItem, Invoice, Order, Refund, User
from commerce_api.notifications.sender import (
    BAD_RECIPIENT,
    DeliveryError,
    SenderConfig,
    deliver_due,
    purge,
)
from commerce_api.orders import access, refunds
from commerce_api.production.jobs import Buckets, render_pending
from commerce_api.resources import Overrides
from commerce_api.settings import Settings
from tests.conftest import make_settings
from tests.shops import (
    GOLD,
    Caller,
    JsonDict,
    artwork_image,
    customizable_shop,
    design_spec,
    monogram_text,
    obj,
    rows,
    upload_image,
)
from tests.support import (
    GOOD_PHRASE,
    FakeRazorpay,
    MemoryPrivateStorage,
    MemoryStorage,
    Running,
    admin_headers,
    bearer,
    image_bytes,
    login,
    new_email,
)
from tests.test_checkout_api import Piece, bought, place, shopper, stocked_piece, totals

if TYPE_CHECKING:
    from email.message import EmailMessage

    Email = EmailMessage[str, str]

pytestmark = pytest.mark.usefixtures("store_settings")

INVOICE_NUMBER = re.compile(r"^INV/\d{2}-\d{2}/\d{5}$")


@pytest.fixture
def settings(database_url: str, redis_url: str) -> Settings:
    return make_settings(DATABASE_URL=database_url, REDIS_URL=redis_url)


@pytest.fixture
def gateway() -> FakeRazorpay:
    return FakeRazorpay()


@pytest.fixture
def media() -> MemoryStorage:
    return MemoryStorage()


@pytest.fixture
def uploads() -> MemoryPrivateStorage:
    return MemoryPrivateStorage()


@pytest.fixture
async def api(
    settings: Settings, gateway: FakeRazorpay, media: MemoryStorage, uploads: MemoryPrivateStorage
) -> AsyncIterator[httpx2.AsyncClient]:
    overrides = Overrides(storage=media, uploads=uploads, payments=gateway)
    async with Running(settings, overrides) as client:
        yield client


async def pay(who: Caller, gateway: FakeRazorpay, session: JsonDict) -> str:
    """Completes the payment the checkout opened; returns the order id."""
    order_id = str(session["order_id"])
    provider_order = str(obj(session["payment"])["provider_order_id"])
    attempt = gateway.pay(provider_order, state="captured")
    signed = {
        "provider_order_id": provider_order,
        "provider_payment_id": attempt.id,
        "signature": gateway.checkout_signature(provider_order, attempt.id),
    }
    await who.json("POST", f"/checkout/orders/{order_id}/confirm", json=signed)
    return order_id


async def paid_order(
    api: httpx2.AsyncClient, engine: AsyncEngine, gateway: FakeRazorpay, quantity: int = 2
) -> tuple[Caller, Piece, str]:
    piece = await stocked_piece(engine)
    me = shopper(api)
    return me, piece, await pay(me, gateway, await bought(me, piece, quantity))


async def as_staff(api: httpx2.AsyncClient, engine: AsyncEngine, role: str) -> Caller:
    return Caller(api, await admin_headers(api, engine, role))


async def stock(engine: AsyncEngine, piece: Piece) -> tuple[int, int]:
    async with engine.connect() as conn:
        row = (
            await conn.execute(
                select(InventoryItem.on_hand, InventoryItem.reserved).where(
                    InventoryItem.variant_id == uuid.UUID(piece.variant_id)
                )
            )
        ).one()
    return row.on_hand, row.reserved


async def emails_about(engine: AsyncEngine, order_id: str) -> list[str]:
    async with engine.connect() as conn:
        templates = await conn.scalars(
            select(EmailOutbox.template)
            .where(EmailOutbox.context["order_id"].astext == order_id)
            .order_by(EmailOutbox.created_at, EmailOutbox.id)
        )
        return list(templates.all())


def move(target: str, expected: str, note: str | None = None) -> JsonDict:
    body: JsonDict = {"target": target, "expected_status": expected}
    if note is not None:
        body["note"] = note
    return body


async def to_quality_check(ops: Caller, order_id: str) -> JsonDict:
    return await ops.json(
        "POST", f"/admin/orders/{order_id}/status", json=move("quality_check", "paid")
    )


DISPATCH: JsonDict = {
    "expected_status": "quality_check",
    "carrier": "Blue Dart",
    "tracking_number": "BD-1234567",
    "tracking_url": "https://track.example.com/BD-1234567",
}


# ---------------------------------------------------------------- fulfilment and invoices


async def test_ready_stock_order_ships_with_a_gapless_invoice(
    api: httpx2.AsyncClient, engine: AsyncEngine, gateway: FakeRazorpay
) -> None:
    me, piece, order_id = await paid_order(api, engine, gateway)
    page = await me.json("GET", f"/orders/{order_id}")
    assert obj(page["order"])["status"] == "paid"
    assert [t["status"] for t in rows(page["timeline"])] == ["pending_payment", "paid"]
    assert page["designs"] == []
    assert page["invoice"] is None
    assert await me.error("GET", f"/orders/{order_id}/invoice", 404) == "not_issued"

    ops = await as_staff(api, engine, "order_manager")
    listed = await ops.json("GET", "/admin/orders", params={"status": "paid"})
    assert order_id in [str(o["id"]) for o in rows(listed["items"])]
    detail = await ops.json("GET", f"/admin/orders/{order_id}")
    # Ready stock skips production: it is picked and checked, then shipped.
    assert detail["can_ship"] is False
    assert [a["target"] for a in rows(detail["actions"])] == ["quality_check", "cancelled"]
    checked = await to_quality_check(ops, order_id)
    assert checked["can_ship"] is True
    assert [a["target"] for a in rows(checked["actions"])] == ["in_production", "cancelled"]

    shipped = await ops.json("POST", f"/admin/orders/{order_id}/ship", json=DISPATCH)
    assert shipped["status"] == "shipped"
    invoice = obj(shipped["invoice"])
    assert INVOICE_NUMBER.fullmatch(str(invoice["number"]))
    assert obj(shipped["shipment"])["tracking_number"] == "BD-1234567"
    # Shipping again is refused: the order has moved on.
    assert await ops.error("POST", f"/admin/orders/{order_id}/ship", 409, json=DISPATCH) == "stale"

    # The sale is booked: stock leaves the shelf and the hold is released.
    assert await stock(engine, piece) == (3, 0)

    pdf = await ops.call("GET", f"/admin/orders/{order_id}/invoice")
    assert pdf.headers["content-type"] == "application/pdf"
    assert pdf.content.startswith(b"%PDF")
    assert "no-store" in pdf.headers["cache-control"]
    mine = await me.call("GET", f"/orders/{order_id}/invoice")
    assert mine.content.startswith(b"%PDF")

    delivered = await ops.json(
        "POST", f"/admin/orders/{order_id}/status", json=move("delivered", "shipped")
    )
    assert delivered["status"] == "delivered"
    assert await emails_about(engine, order_id) == [
        "order_confirmed",
        "order_shipped",
        "order_delivered",
    ]

    # Invoices are append-only in the database itself.
    async with engine.connect() as conn:
        with pytest.raises(DBAPIError):
            await conn.execute(
                update(Invoice)
                .where(Invoice.order_id == uuid.UUID(order_id))
                .values(number="INV/00-01/99999")
            )


async def test_invoice_numbers_have_no_gaps(
    api: httpx2.AsyncClient, engine: AsyncEngine, gateway: FakeRazorpay
) -> None:
    ops = await as_staff(api, engine, "order_manager")
    numbers: list[int] = []
    for _ in range(3):
        _, _, order_id = await paid_order(api, engine, gateway, quantity=1)
        await to_quality_check(ops, order_id)
        shipped = await ops.json("POST", f"/admin/orders/{order_id}/ship", json=DISPATCH)
        numbers.append(int(str(obj(shipped["invoice"])["number"]).rsplit("/", 1)[1]))
    assert numbers == list(range(numbers[0], numbers[0] + 3))


async def test_staff_moves_check_permission_freshness_and_notes(
    api: httpx2.AsyncClient, engine: AsyncEngine, gateway: FakeRazorpay
) -> None:
    _, piece, order_id = await paid_order(api, engine, gateway)
    path = f"/admin/orders/{order_id}/status"
    reviewer = await as_staff(api, engine, "design_reviewer")
    assert (
        await reviewer.error("POST", path, 403, json=move("cancelled", "paid", "x")) == "forbidden"
    )
    ops = await as_staff(api, engine, "order_manager")
    assert await ops.error(
        "POST", path, 409, json=move("cancelled", "quality_check", "Out of stock")
    ) == ("stale")
    assert await ops.error("POST", path, 422, json=move("cancelled", "paid")) == ("note_required")
    assert await ops.error("POST", path, 409, json=move("delivered", "paid")) == (
        "move_not_allowed"
    )
    cancelled = await ops.json(
        "POST", path, json=move("cancelled", "paid", "Customer asked to cancel")
    )
    assert cancelled["status"] == "cancelled"
    # The hold is released; nothing was sold.
    assert await stock(engine, piece) == (5, 0)
    # Viewers without orders:read see nothing.
    viewer = await as_staff(api, engine, "marketing_manager")
    assert await viewer.error("GET", f"/admin/orders/{order_id}", 403) == "forbidden"


# ---------------------------------------------------------------- the customer's order page


async def test_order_page_opens_for_its_owner_or_a_signed_link(
    api: httpx2.AsyncClient, engine: AsyncEngine, gateway: FakeRazorpay, settings: Settings
) -> None:
    _, _, order_id = await paid_order(api, engine, gateway)
    _, _, other_id = await paid_order(api, engine, gateway)
    path = f"/orders/{order_id}"
    assert await shopper(api).error("GET", path, 404) == "not_found"
    assert await Caller(api, {}).error("GET", path, 401) == "unauthenticated"

    secret = settings.ORDER_LINK_SECRET.get_secret_value().encode()
    now = datetime.now(UTC)
    link = access.sign(secret, uuid.UUID(order_id), now)
    # The link alone opens this order (no session needed), and only this order.
    by_link = Caller(api, {"X-Order-Access": link})
    assert str(obj((await by_link.json("GET", path))["order"])["id"]) == order_id
    assert await by_link.error("GET", f"/orders/{other_id}", 404) == "not_found"
    expired = access.sign(secret, uuid.UUID(order_id), now - timedelta(days=31))
    assert await Caller(api, {"X-Order-Access": expired}).error("GET", path, 404) == "not_found"
    forged = access.sign(b"x" * 32, uuid.UUID(order_id), now)
    assert await Caller(api, {"X-Order-Access": forged}).error("GET", path, 404) == "not_found"

    opened = await Caller(api, {}).json("POST", "/orders/link", json={"token": link})
    assert opened == {"order_id": order_id}
    assert (
        await Caller(api, {}).error("POST", "/orders/link", 404, json={"token": forged})
        == "not_found"
    )
    await Caller(api, {}).call("POST", "/orders/link", 422, json={"token": "short"})


# ---------------------------------------------------------------- refunds


async def test_refunds_need_two_people_and_settle_with_the_provider(
    api: httpx2.AsyncClient, engine: AsyncEngine, gateway: FakeRazorpay
) -> None:
    _, _, order_id = await paid_order(api, engine, gateway)
    ops = await as_staff(api, engine, "order_manager")
    await ops.json(
        "POST",
        f"/admin/orders/{order_id}/status",
        json=move("cancelled", "paid", "Customer asked to cancel"),
    )
    support = await as_staff(api, engine, "customer_support")
    detail = await support.json("GET", f"/admin/orders/{order_id}")
    due = int(str(detail["refundable_minor"]))
    assert due == int(str(detail["total_minor"]))
    path = f"/admin/orders/{order_id}/refunds"
    too_much = {"amount_minor": due + 1, "reason": "Cancelled before dispatch"}
    assert await support.error("POST", path, 422, json=too_much) == "refund_too_large"
    asked = await support.json(
        "POST", path, 201, json={"amount_minor": due, "reason": "Cancelled before dispatch"}
    )
    refund = rows(asked["refunds"])[0]
    assert refund["status"] == "requested"
    assert refund["can_decide"] is False
    assert asked["refundable_minor"] == 0
    refund_id = str(refund["id"])

    # Support cannot approve; the person who asked can never approve their own request.
    note = {"note": "Checked"}
    approve = f"/admin/refunds/{refund_id}/approve"
    assert await support.error("POST", approve, 403, json=note) == "forbidden"
    # Nothing is left to refund once the whole amount is requested.
    again = {"amount_minor": 1, "reason": "A second refund"}
    assert await support.error("POST", path, 422, json=again) == "refund_too_large"
    finance = await as_staff(api, engine, "finance")
    queue = await finance.json("GET", "/admin/refunds")
    assert refund_id in [str(r["id"]) for r in rows(queue["items"]) if r["can_decide"]]

    decided = await finance.json("POST", approve, json=note)
    assert decided["status"] == "processing"
    assert decided["approved_by"]
    assert await finance.error("POST", approve, 409, json=note) == "refund_state"
    assert len(gateway.refunds) == 1

    gateway.settle_refunds()
    async with AsyncSession(engine, expire_on_commit=False) as session:
        assert await refunds.sync(session, gateway, datetime.now(UTC)) == 1
    async with AsyncSession(engine) as session:
        row = await session.get_one(Refund, uuid.UUID(refund_id))
        order = await session.get_one(Order, uuid.UUID(order_id))
    assert row.status is RefundStatus.SUCCEEDED
    assert order.status is OrderStatus.REFUNDED
    assert "refund_processed" in await emails_about(engine, order_id)


async def test_a_refund_cannot_be_approved_by_whoever_asked_for_it(
    api: httpx2.AsyncClient, engine: AsyncEngine, gateway: FakeRazorpay
) -> None:
    _, _, order_id = await paid_order(api, engine, gateway)
    owner = await as_staff(api, engine, "super_admin")
    asked = await owner.json(
        "POST",
        f"/admin/orders/{order_id}/refunds",
        201,
        json={"amount_minor": 10_000, "reason": "Goodwill for a late dispatch"},
    )
    refund_id = str(rows(asked["refunds"])[0]["id"])
    approve = f"/admin/refunds/{refund_id}/approve"
    assert await owner.error("POST", approve, 403, json={}) == "four_eyes"
    rejected = await (await as_staff(api, engine, "finance")).json(
        "POST", f"/admin/refunds/{refund_id}/reject", json={"note": "Not eligible here"}
    )
    assert rejected["status"] == "rejected"
    assert gateway.refunds == {}


# ---------------------------------------------------------------- design review


@dataclass
class MemoryBucket:
    objects: dict[str, tuple[bytes, str]]

    async def get(self, key: str, max_bytes: int) -> bytes:
        if key not in self.objects:
            # What S3 answers (a design left by another test points at another store).
            raise ClientError({"Error": {"Code": "NoSuchKey", "Message": key}}, "GetObject")
        body = self.objects[key][0]
        assert len(body) <= max_bytes
        return body

    async def put(self, key: str, body: bytes, content_type: str) -> None:
        self.objects[key] = (body, content_type)


async def customised_order(
    api: httpx2.AsyncClient, engine: AsyncEngine, gateway: FakeRazorpay
) -> tuple[Caller, str]:
    """A paid order for one customised piece (thread colour, monogram and artwork)."""
    shop = await customizable_shop(api, engine)
    async with engine.begin() as conn:
        await conn.execute(
            text(
                "INSERT INTO product_variants (id, product_id, sku) "
                "VALUES (gen_random_uuid(), :product, :sku)"
            ),
            {"product": shop.product_id, "sku": f"SHAWL-{secrets.token_hex(4).upper()}"},
        )
    me = shopper(api)
    variant = str(rows((await me.json("GET", shop.path))["variants"])[0]["id"])
    upload = await upload_image(me, shop, image_bytes(1200, 900))
    design = await me.json(
        "POST",
        "/customization/designs",
        201,
        json={
            "product_id": shop.product_id,
            "variant_id": variant,
            "spec": design_spec(GOLD, monogram_text("ak"), artwork_image(str(upload["id"]))),
        },
    )
    cart = await me.json(
        "POST", "/cart/items", json={"variant_id": variant, "design_id": str(design["id"])}
    )
    return me, await pay(me, gateway, await place(me, totals(cart)["total_minor"]))


async def test_designs_go_from_proof_to_approval_to_a_print_bundle(
    api: httpx2.AsyncClient,
    engine: AsyncEngine,
    gateway: FakeRazorpay,
    media: MemoryStorage,
    uploads: MemoryPrivateStorage,
) -> None:
    me, order_id = await customised_order(api, engine, gateway)
    page = await me.json("GET", f"/orders/{order_id}")
    assert obj(page["order"])["status"] == "design_review"
    review = rows(page["designs"])[0]
    review_id = str(review["id"])
    assert review["status"] == "awaiting_review"
    assert review["proof_url"] is None

    atelier = await as_staff(api, engine, "design_reviewer")
    queue = await atelier.json("GET", "/admin/designs", params={"status": "awaiting_review"})
    assert review_id in [str(r["id"]) for r in rows(queue["items"])]
    send = f"/admin/designs/{review_id}/proof"
    ready = {"expected_status": "awaiting_review", "message": "Monogram centred, as asked."}
    assert await atelier.error("POST", send, 409, json=ready) == "proof_not_ready"

    buckets = Buckets(media=MemoryBucket(media.objects), uploads=MemoryBucket(uploads.objects))
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    assert await render_pending(sessions, buckets) >= 1
    drawn = await atelier.json("GET", f"/admin/designs/{review_id}")
    assert drawn["proof_url"]
    assert drawn["render_error"] is None

    sent = await atelier.json("POST", send, json=ready)
    assert (sent["status"], sent["proof_revision"]) == ("proof_sent", 1)
    mine = rows((await me.json("GET", f"/orders/{order_id}"))["designs"])[0]
    assert mine["status"] == "proof_sent"
    assert mine["proof_url"]
    assert mine["render_error"] is None
    # Staff names never reach the customer.
    assert {e["author"] for e in rows(mine["events"]) if e["party"] == "atelier"} == {"The atelier"}

    decide = f"/orders/{order_id}/designs/{review_id}"
    assert await me.error("POST", f"{decide}/approve", 409, json={"revision": 2}) == (
        "review_state"
    )
    assert await me.error("POST", f"{decide}/changes", 422, json={"revision": 1}) == (
        "note_required"
    )
    assert await shopper(api).error("POST", f"{decide}/approve", 404, json={"revision": 1}) == (
        "not_found"
    )
    approved = await me.json("POST", f"{decide}/approve", json={"revision": 1})
    assert obj(approved["order"])["status"] == "in_production"
    assert "proof_ready" in await emails_about(engine, order_id)

    link = f"/admin/designs/{review_id}/print-file"
    assert await (await as_staff(api, engine, "order_manager")).error("POST", link, 404) == (
        "not_ready"
    )
    assert await render_pending(sessions, buckets) >= 1
    assert await atelier.error("POST", link, 403) == "forbidden"
    download = await (await as_staff(api, engine, "order_manager")).json("POST", link)
    assert "download=order-" in str(download["url"])
    bundle_key = next(k for k in uploads.objects if k.startswith(f"print/{order_id}/"))
    with zipfile.ZipFile(io.BytesIO(uploads.objects[bundle_key][0])) as archive:
        assert sorted(archive.namelist()) == ["artwork-chest.png", "proof.jpg", "spec-sheet.pdf"]
        assert archive.read("spec-sheet.pdf").startswith(b"%PDF")


# ---------------------------------------------------------------- inventory


async def test_inventory_records_movements_and_thresholds(
    api: httpx2.AsyncClient, engine: AsyncEngine
) -> None:
    piece = await stocked_piece(engine)
    keeper = await as_staff(api, engine, "inventory_manager")
    async with engine.connect() as conn:
        item_id = await conn.scalar(
            select(InventoryItem.id).where(InventoryItem.variant_id == uuid.UUID(piece.variant_id))
        )
    path = f"/admin/inventory/{item_id}"
    received = await keeper.json(
        "POST",
        f"{path}/movements",
        201,
        json={"reason": "receipt", "delta": 10, "note": "Weaver delivery"},
    )
    assert obj(received["item"])["on_hand"] == 15
    assert rows(received["movements"])[0]["reason"] == "receipt"
    short = {"reason": "adjustment", "delta": -100, "note": "Count"}
    assert await keeper.error("POST", f"{path}/movements", 422, json=short) == "stock_negative"
    level = await keeper.json("PUT", f"{path}/threshold", json={"low_stock_threshold": 4})
    assert level["low_stock_threshold"] == 4
    code = f"silk-{secrets.token_hex(3)}"
    material = await keeper.json(
        "POST",
        "/admin/inventory/materials",
        201,
        json={"code": code, "name": "Silk twill", "unit": "meter", "low_stock_threshold": 20},
    )
    assert material["kind"] == "material"
    duplicate = {"code": code, "name": "Silk twill", "unit": "meter"}
    assert await keeper.error("POST", "/admin/inventory/materials", 409, json=duplicate) == (
        "code_taken"
    )
    listed = await keeper.json("GET", "/admin/inventory", params={"q": "Silk"})
    assert {str(i["id"]) for i in rows(listed["items"])} >= {str(item_id)}
    support = await as_staff(api, engine, "customer_support")
    assert await support.error("POST", f"{path}/movements", 403, json=short) == "forbidden"


# ---------------------------------------------------------------- account email


@dataclass
class Inbox:
    """A mailer that keeps what it is given."""

    sent: list["Email"] = field(default_factory=list)

    async def send(self, message: "Email") -> None:
        self.sent.append(message)

    def token_for(self, address: str) -> str:
        for message in reversed(self.sent):
            if message["To"] == address:
                body = message.get_body(preferencelist=("plain",))
                assert body is not None
                found = re.search(r"#token=([A-Za-z0-9_-]{43})", body.get_content())
                if found:
                    return found.group(1)
        pytest.fail(f"no link was emailed to {address}")


SENDER = SenderConfig(
    brand="Maison Test",
    from_address="orders@example.com",
    storefront_url="http://localhost:3000",
    admin_url="http://localhost:3001",
    order_link_secret=b"o" * 40,
)


async def deliver(engine: AsyncEngine, inbox: Inbox) -> None:
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    await deliver_due(sessions, inbox, SENDER, datetime.now(UTC), limit=500)


async def test_email_verification_and_password_reset(
    api: httpx2.AsyncClient, engine: AsyncEngine
) -> None:
    address = new_email()
    signup = {
        "email": address,
        "password": GOOD_PHRASE,
        "full_name": "Asha Kapoor",
        "turnstile_token": "ok",
    }
    assert (await api.post("/auth/signup", json=signup)).status_code == 202
    inbox = Inbox()
    await deliver(engine, inbox)
    token = inbox.token_for(address)
    session = (await login(api, "/auth/login", address, GOOD_PHRASE)).json()
    me = Caller(api, bearer(session["tokens"]["access_token"]))
    assert (await me.json("GET", "/auth/me"))["email_verified"] is False
    assert (await api.post("/auth/email/verify", json={"token": token})).status_code == 204
    assert (await me.json("GET", "/auth/me"))["email_verified"] is True
    again = await api.post("/auth/email/verify", json={"token": token})
    assert (again.status_code, again.json()["code"]) == (404, "link_invalid")

    # Signing up again with the address tells its owner, not the caller.
    assert (await api.post("/auth/signup", json=signup)).status_code == 202
    ask = {"email": address, "turnstile_token": "ok"}
    assert (await api.post("/auth/password/recovery", json=ask)).status_code == 202
    stranger = {"email": new_email(), "turnstile_token": "ok"}
    assert (await api.post("/auth/password/recovery", json=stranger)).status_code == 202
    await deliver(engine, inbox)
    subjects = [str(m["Subject"]) for m in inbox.sent if m["To"] == address]
    assert len(subjects) == 3
    assert all(m["To"] != stranger["email"] for m in inbox.sent)
    reset = inbox.token_for(address)

    weak = await api.post("/auth/password/reset", json={"token": reset, "new_password": "short"})
    assert weak.status_code == 422
    # A rejected password does not spend the link.
    fresh = "a quieter horse staples batteries"
    done = await api.post("/auth/password/reset", json={"token": reset, "new_password": fresh})
    assert done.status_code == 204, done.text
    assert (await me.call("GET", "/auth/me", 401)).status_code == 401
    assert (await login(api, "/auth/login", address, GOOD_PHRASE)).status_code == 401
    assert (await login(api, "/auth/login", address, fresh)).status_code == 200
    reused = await api.post("/auth/password/reset", json={"token": reset, "new_password": fresh})
    assert reused.json()["code"] == "link_invalid"
    async with engine.connect() as conn:
        changed = await conn.scalar(
            select(EmailOutbox.status).where(
                EmailOutbox.recipient == address, EmailOutbox.template == "password_changed"
            )
        )
    assert changed is EmailStatus.PENDING


async def test_failed_sends_back_off_and_mint_no_tokens(engine: AsyncEngine) -> None:
    @dataclass
    class Down:
        async def send(self, message: "Email") -> None:
            reason = f"refused {message['To']}"
            raise DeliveryError(reason, permanent=False)

    address = new_email()
    async with AsyncSession(engine) as session:
        user_id = await session.scalar(
            text(
                "INSERT INTO users (id, email, full_name, kind) "
                "VALUES (gen_random_uuid(), :email, 'Asha', 'customer') RETURNING id"
            ),
            {"email": address},
        )
        session.add(
            EmailOutbox(
                id=uuid.uuid4(),
                recipient=address,
                template="verify_email",
                context={"user_id": str(user_id), "customer_name": "Asha"},
                dedupe_key=f"test:{secrets.token_hex(8)}",
            )
        )
        await session.commit()
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    await deliver_due(sessions, Down(), SENDER, datetime.now(UTC), limit=500)
    async with engine.connect() as conn:
        row = (
            await conn.execute(
                select(EmailOutbox.status, EmailOutbox.attempts, EmailOutbox.next_attempt_at).where(
                    EmailOutbox.recipient == address
                )
            )
        ).one()
        tokens = await conn.scalar(
            text("SELECT count(*) FROM user_tokens WHERE user_id = :id"), {"id": user_id}
        )
    assert row.status is EmailStatus.PENDING
    assert row.attempts == 1
    assert row.next_attempt_at > datetime.now(UTC)
    assert tokens == 0


async def test_an_unsendable_address_fails_alone(engine: AsyncEngine) -> None:
    """A recipient no mail header can carry must not block the email queued behind it."""
    now = datetime.now(UTC)
    good = new_email()
    async with AsyncSession(engine, expire_on_commit=False) as session:
        user = User(
            email=good,
            full_name="Asha",
            password_hash=await hash_password(GOOD_PHRASE),
            kind=UserKind.CUSTOMER,
        )
        session.add(user)
        await session.flush()
        bad, comma, ok = (
            EmailOutbox(
                recipient=recipient,
                template="account_exists",
                context={"user_id": str(user.id), "customer_name": "Asha"},
                next_attempt_at=now - timedelta(minutes=minutes),
            )
            for recipient, minutes in (("x<y@example.com", 30), ("a,-0@x.y", 20), (good, 1))
        )
        session.add_all([bad, comma, ok])
        await session.commit()
    inbox = Inbox()
    await deliver(engine, inbox)
    async with AsyncSession(engine) as session:
        failed = [await session.get_one(EmailOutbox, row.id) for row in (bad, comma)]
        sent = await session.get_one(EmailOutbox, ok.id)
    for row in failed:
        assert (row.status, row.last_error) == (EmailStatus.FAILED, BAD_RECIPIENT)
    assert sent.status is EmailStatus.SENT
    assert good in [str(m["To"]) for m in inbox.sent]


async def test_old_sent_and_failed_email_is_purged(engine: AsyncEngine) -> None:
    now = datetime.now(UTC)
    rows = {
        status: EmailOutbox(
            recipient=new_email(),
            template="account_exists",
            context={},
            status=status,
            sent_at=now if status is EmailStatus.SENT else None,
        )
        for status in (EmailStatus.SENT, EmailStatus.FAILED, EmailStatus.PENDING)
    }
    async with AsyncSession(engine, expire_on_commit=False) as session:
        session.add_all(rows.values())
        await session.commit()

    async def left() -> set[EmailStatus]:
        async with AsyncSession(engine) as session:
            found = await session.scalars(
                select(EmailOutbox.status).where(
                    EmailOutbox.id.in_([row.id for row in rows.values()])
                )
            )
            return set(found)

    async with AsyncSession(engine) as session:
        # Sent mail goes after 30 days; failed mail is kept 90 days for investigation.
        assert await purge(session, now + timedelta(days=31)) >= 1
    assert await left() == {EmailStatus.FAILED, EmailStatus.PENDING}
    async with AsyncSession(engine) as session:
        assert await purge(session, now + timedelta(days=91)) >= 1
    # Mail that has not been sent yet is never purged.
    assert await left() == {EmailStatus.PENDING}
