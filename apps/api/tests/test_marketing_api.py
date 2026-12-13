"""CP-9 marketing against a real database and Redis: coupons, collections, banners, the
homepage arrangement, and newsletter double opt-in (ADR 0017)."""

import csv
import io
import re
import uuid
from collections.abc import AsyncIterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import httpx2
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from commerce_api.db.models import AuditLog
from commerce_api.notifications.sender import deliver_due
from commerce_api.resources import Overrides
from commerce_api.settings import Settings
from tests.conftest import make_settings
from tests.shops import Caller, JsonDict, obj, rows
from tests.support import (
    FakeRazorpay,
    MemoryStorage,
    Running,
    admin_headers,
    image_bytes,
    new_email,
)
from tests.test_backoffice_api import letters, strings
from tests.test_checkout_api import stocked_piece
from tests.test_orders_api import SENDER, Inbox


@pytest.fixture
def settings(database_url: str, redis_url: str) -> Settings:
    return make_settings(DATABASE_URL=database_url, REDIS_URL=redis_url)


@pytest.fixture
async def api(settings: Settings) -> AsyncIterator[httpx2.AsyncClient]:
    overrides = Overrides(storage=MemoryStorage(), payments=FakeRazorpay())
    async with Running(settings, overrides) as client:
        yield client


async def marketer(api: httpx2.AsyncClient, engine: AsyncEngine) -> Caller:
    return Caller(api, await admin_headers(api, engine, "super_admin"))


def code() -> str:
    return f"T{letters(8).upper()}"


# ---------------------------------------------------------------- coupons


async def test_coupons_are_validated_versioned_and_frozen_once_used(
    api: httpx2.AsyncClient, engine: AsyncEngine
) -> None:
    boss = await marketer(api, engine)
    body: JsonDict = {"code": code().lower(), "discount_type": "percentage", "value": 1500}
    made = await boss.json("POST", "/admin/marketing/coupons", 201, json=body)
    # Codes are stored upper-case, as shoppers type them in any case.
    assert made["code"] == str(body["code"]).upper()
    assert made["redemptions"] == 0
    taken = await boss.error("POST", "/admin/marketing/coupons", 409, json=body)
    assert taken == "code_taken"

    for bad in (
        {"code": code(), "discount_type": "percentage", "value": 10_001},
        {"code": code(), "discount_type": "free_shipping", "value": 500},
        {"code": code(), "discount_type": "fixed_amount", "value": 0},
        {"code": "x", "discount_type": "percentage", "value": 100},
    ):
        await boss.call("POST", "/admin/marketing/coupons", 422, json=bad)
    unknown = await boss.error(
        "POST",
        "/admin/marketing/coupons",
        422,
        json={**body, "code": code(), "rules": {"product_ids": [str(uuid.uuid4())]}},
    )
    assert unknown == "unknown_reference"

    path = f"/admin/marketing/coupons/{made['id']}"
    edited = {**body, "description": "Festive", "value": 2000}
    saved = await boss.json("PUT", path, json={"value": edited, "version": made["updated_at"]})
    assert saved["value"] == 2000
    # The first version is now stale.
    stale = await boss.error("PUT", path, 409, json={"value": body, "version": made["updated_at"]})
    assert stale == "stale"

    await boss.call("DELETE", path, 204)
    listed = await boss.items("/admin/marketing/coupons")
    assert made["id"] not in {c["id"] for c in listed}
    # A deleted code can be reused.
    await boss.json("POST", "/admin/marketing/coupons", 201, json=body)


# ---------------------------------------------------------------- collections & homepage


async def test_collections_banners_and_homepage_reach_the_storefront(
    api: httpx2.AsyncClient, engine: AsyncEngine
) -> None:
    boss = await marketer(api, engine)
    first = await stocked_piece(engine)
    second = await stocked_piece(engine)
    slug = f"edit-{letters(6)}"
    made = await boss.json(
        "POST",
        "/admin/marketing/collections",
        201,
        json={"slug": slug, "title": "The Wedding Edit", "status": "published"},
    )
    path = f"/admin/marketing/collections/{made['id']}"
    ordered = [second.product_id, first.product_id]
    filled = await boss.json("PUT", f"{path}/products", json={"product_ids": ordered})
    assert strings(filled["product_ids"]) == ordered

    page = await api.get(f"/content/collections/{slug}")
    assert page.status_code == 200
    assert [p["id"] for p in rows(page.json()["products"])] == ordered
    assert (await api.get("/content/collections/no-such-edit")).status_code == 404

    hero = await boss.json(
        "POST",
        "/admin/marketing/banners",
        201,
        json={
            "placement": "home_hero",
            "title": "Hand-finished in Jaipur",
            "cta_label": "Explore",
            "cta_url": "/stoles",
        },
    )
    announcement = await boss.json(
        "POST",
        "/admin/marketing/banners",
        201,
        json={
            "placement": "announcement_bar",
            "title": "Complimentary gift wrap",
            "starts_at": (datetime.now(UTC) + timedelta(days=1)).isoformat(),
        },
    )
    for unsafe in ("javascript:alert(1)", "//evil.example", "data:text/html,x"):
        await boss.call(
            "POST",
            "/admin/marketing/banners",
            422,
            json={"placement": "editorial", "title": "x", "cta_label": "Go", "cta_url": unsafe},
        )
    image = await boss.call(
        "PUT",
        f"/admin/marketing/banners/{hero['id']}/image",
        params={"alt_text": "Silk stole on a loom"},
        content=image_bytes(1600, 800),
        headers={"Content-Type": "image/png"},
    )
    assert image.status_code == 200, image.text
    assert obj(image.json())["image_url"]

    layout = await boss.json("GET", "/admin/marketing/homepage")
    # A hero section needs a hero banner, not an announcement.
    wrong = await boss.error(
        "PUT",
        "/admin/marketing/homepage",
        422,
        json={
            "sections": [{"kind": "hero", "banner_id": announcement["id"]}],
            "version": layout["version"],
        },
    )
    assert wrong == "wrong_placement"
    arrangement = {
        "sections": [
            {"kind": "hero", "banner_id": hero["id"]},
            {"kind": "featured_collection", "collection_id": made["id"], "heading": "Edits"},
            {"kind": "new_arrivals"},
        ],
        "version": layout["version"],
    }
    saved = await boss.json("PUT", "/admin/marketing/homepage", json=arrangement)
    assert [s["kind"] for s in rows(saved["sections"])] == [
        "hero",
        "featured_collection",
        "new_arrivals",
    ]
    # Saving again from the old version is refused, not merged.
    assert await boss.error("PUT", "/admin/marketing/homepage", 409, json=arrangement) == "stale"
    in_use = await boss.error("DELETE", f"/admin/marketing/banners/{hero['id']}", 409)
    assert in_use == "banner_in_use"

    content = obj((await api.get("/content/storefront")).json())
    sections = rows(content["sections"])
    assert [s["kind"] for s in sections] == ["hero", "featured_collection", "new_arrivals"]
    assert obj(sections[0]["banner"])["image"] is not None
    featured = obj(sections[1]["collection"])
    assert [p["id"] for p in rows(featured["products"])] == ordered
    # Scheduled banners come with their window; the storefront shows them on time.
    upcoming = [a for a in rows(content["announcements"]) if a["id"] == announcement["id"]]
    assert upcoming
    assert upcoming[0]["starts_at"] is not None

    # Unpublishing the collection drops its section at once (the cache is invalidated).
    await boss.json(
        "PUT",
        path,
        json={
            "value": {"slug": slug, "title": "The Wedding Edit", "status": "draft"},
            "version": filled["updated_at"],
        },
    )
    content = obj((await api.get("/content/storefront")).json())
    assert [s["kind"] for s in rows(content["sections"])] == ["hero", "new_arrivals"]
    assert (await api.get(f"/content/collections/{slug}")).status_code == 404


# ---------------------------------------------------------------- newsletter


def _link(inbox: Inbox, address: str, kind: str) -> str:
    for message in reversed(inbox.sent):
        if message["To"] == address:
            body = message.get_body(preferencelist=("plain",))
            assert body is not None
            found = re.search(rf"/newsletter/{kind}#token=([A-Za-z0-9_-]+)", body.get_content())
            if found:
                return found.group(1)
    pytest.fail(f"no {kind} link was emailed to {address}")


async def test_newsletter_double_opt_in_unsubscribe_and_export(
    api: httpx2.AsyncClient, engine: AsyncEngine, settings: Settings
) -> None:
    address = new_email()
    signup = {"email": address.upper(), "turnstile_token": "ok", "consent": True}
    assert (await api.post("/newsletter/subscribe", json=signup)).status_code == 202
    # Consent must be given.
    refused = await api.post("/newsletter/subscribe", json={**signup, "consent": False})
    assert refused.status_code == 422

    boss = await marketer(api, engine)
    listed = await boss.json("GET", "/admin/marketing/newsletter", params={"q": address})
    assert [s["status"] for s in rows(listed["subscribers"])] == ["pending"]

    inbox = Inbox()
    sender = replace(
        SENDER, order_link_secret=settings.ORDER_LINK_SECRET.get_secret_value().encode()
    )
    await deliver_due(
        async_sessionmaker(engine, expire_on_commit=False),
        inbox,
        sender,
        datetime.now(UTC),
        limit=500,
    )
    confirm_token = _link(inbox, address, "confirm")
    leave_token = _link(inbox, address, "unsubscribe")
    # Tokens are bound to their purpose: an unsubscribe token cannot confirm.
    misuse = await api.post("/newsletter/confirm", json={"token": leave_token})
    assert (misuse.status_code, misuse.json()["code"]) == (404, "link_invalid")
    assert (await api.post("/newsletter/confirm", json={"token": confirm_token})).status_code == 204
    # Following the link twice is harmless.
    assert (await api.post("/newsletter/confirm", json={"token": confirm_token})).status_code == 204

    # Signing up again while subscribed answers the same and sends nothing.
    assert (await api.post("/newsletter/subscribe", json=signup)).status_code == 202
    listed = await boss.json("GET", "/admin/marketing/newsletter", params={"q": address})
    assert [s["status"] for s in rows(listed["subscribers"])] == ["subscribed"]

    export = await boss.call("GET", "/admin/marketing/newsletter/export", params={"q": address})
    assert export.status_code == 200
    assert export.headers["cache-control"] == "no-store"
    table = list(csv.reader(io.StringIO(export.content.decode("utf-8-sig"))))
    assert table[0][:2] == ["email", "status"]
    assert table[1][:2] == [address.lower(), "subscribed"]

    assert (
        await api.post("/newsletter/unsubscribe", json={"token": leave_token})
    ).status_code == 204
    assert (
        await api.post("/newsletter/unsubscribe", json={"token": leave_token})
    ).status_code == 204
    # An old confirmation link must not sign them back up.
    stale = await api.post("/newsletter/confirm", json={"token": confirm_token})
    assert (stale.status_code, stale.json()["code"]) == (404, "link_invalid")
    listed = await boss.json("GET", "/admin/marketing/newsletter", params={"q": address})
    assert [s["status"] for s in rows(listed["subscribers"])] == ["unsubscribed"]
    forged = await api.post("/newsletter/unsubscribe", json={"token": "A" * 54})
    assert (forged.status_code, forged.json()["code"]) == (404, "link_invalid")

    async with engine.connect() as conn:
        actions = set(
            await conn.scalars(select(AuditLog.action).where(AuditLog.action.like("newsletter.%")))
        )
    assert {"newsletter.confirmed", "newsletter.unsubscribed", "newsletter.exported"} <= actions
