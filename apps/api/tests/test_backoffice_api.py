"""CP-9 admin modules against a real database and Redis: audit log, settings, customers,
dashboard, marketing and content (ADR 0017)."""

import csv
import io
import secrets
import string
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

import httpx2
import pytest
from sqlalchemy import insert
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from commerce_api.db.enums import ActorType
from commerce_api.db.models import AuditLog
from commerce_api.domain.moderation import is_blocked
from commerce_api.notifications.messages import Template
from commerce_api.resources import Overrides
from commerce_api.settings import Settings
from commerce_api.store_settings.service import extra_blocked_terms
from tests.conftest import make_settings
from tests.shops import Caller, obj, rows
from tests.support import (
    GOOD_PHRASE,
    FakeRazorpay,
    MemoryStorage,
    Running,
    admin_headers,
    bearer,
    login,
    new_email,
)
from tests.test_checkout_api import bought, shopper, stocked_piece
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


def strings(value: object) -> list[str]:
    assert isinstance(value, list)
    return [str(v) for v in value]


def letters(n: int = 10) -> str:
    return "".join(secrets.choice(string.ascii_lowercase) for _ in range(n))


async def as_role(api: httpx2.AsyncClient, engine: AsyncEngine, role: str) -> Caller:
    return Caller(api, await admin_headers(api, engine, role))


# ---------------------------------------------------------------- audit log


async def test_the_audit_log_pages_without_gaps_and_filters(
    api: httpx2.AsyncClient, engine: AsyncEngine
) -> None:
    kind = f"paging_{letters()}"
    start = datetime.now(UTC) - timedelta(hours=1)
    async with engine.begin() as conn:
        # Several rows share a timestamp: the id breaks the tie, so none is skipped or repeated.
        await conn.execute(
            insert(AuditLog),
            [
                {
                    "id": uuid.uuid4(),
                    "occurred_at": start + timedelta(seconds=i // 3),
                    "actor_type": ActorType.SYSTEM,
                    "action": "test.row" if i % 2 else "test.other",
                    "entity_type": kind,
                    "entity_id": str(i),
                }
                for i in range(130)
            ],
        )
    boss = await as_role(api, engine, "super_admin")
    seen: list[str] = []
    cursor: str | None = None
    while True:
        params = {"entity_type": kind, **({"cursor": cursor} if cursor else {})}
        page = await boss.json("GET", "/admin/audit", params=params)
        seen += [str(e["entity_id"]) for e in rows(page["entries"])]
        cursor = None if page["next_cursor"] is None else str(page["next_cursor"])
        if cursor is None:
            break
    assert sorted(seen, key=int) == [str(i) for i in range(130)]
    assert len(set(seen)) == 130
    # Newest first.
    assert int(seen[0]) >= int(seen[-1])

    exact = await boss.json(
        "GET", "/admin/audit", params={"entity_type": kind, "action": "test.row"}
    )
    assert {e["action"] for e in rows(exact["entries"])} == {"test.row"}
    prefix = await boss.json("GET", "/admin/audit", params={"entity_type": kind, "action": "test."})
    assert len(rows(prefix["entries"])) == 50
    bad = await boss.error("GET", "/admin/audit", 422, params={"cursor": "not-a-cursor"})
    assert bad == "bad_cursor"
    since, until = start.isoformat(), (start - timedelta(minutes=1)).isoformat()
    backwards = await boss.error(
        "GET", "/admin/audit", 422, params={"since": since, "until": until}
    )
    assert backwards == "bad_range"


async def test_audit_exports_are_spreadsheet_safe_and_audited(
    api: httpx2.AsyncClient, engine: AsyncEngine
) -> None:
    kind = f"export_{letters()}"
    async with engine.begin() as conn:
        await conn.execute(
            insert(AuditLog).values(
                id=uuid.uuid4(),
                actor_type=ActorType.SYSTEM,
                action="test.export",
                entity_type=kind,
                entity_id='=HYPERLINK("https://evil.example","x")',
                after={"note": "+cmd"},
            )
        )
    boss = await as_role(api, engine, "super_admin")
    response = await boss.call("GET", "/admin/audit/export", params={"entity_type": kind})
    assert response.headers["content-type"].startswith("text/csv")
    assert response.headers["cache-control"] == "no-store"
    assert "attachment" in response.headers["content-disposition"]
    table = list(csv.DictReader(io.StringIO(response.content.decode("utf-8-sig"))))
    assert len(table) == 1
    assert table[0]["entity_id"].startswith("'=")
    assert table[0]["after"] == '{"note": "+cmd"}'

    me = await boss.json("GET", "/admin/auth/me")
    logged = await boss.json(
        "GET", "/admin/audit", params={"action": "audit_log.exported", "actor_id": str(me["id"])}
    )
    assert rows(logged["entries"])

    support = await as_role(api, engine, "customer_support")
    await support.call("GET", "/admin/audit", 403)
    await support.call("GET", "/admin/audit/export", 403)


# ---------------------------------------------------------------- settings


@pytest.mark.usefixtures("store_settings")
async def test_settings_save_by_section_with_versions_and_validation(
    api: httpx2.AsyncClient, engine: AsyncEngine
) -> None:
    boss = await as_role(api, engine, "super_admin")
    current = await boss.json("GET", "/admin/settings")
    assert current["currency"] == "INR"
    assert obj(current["payments"])["configured"] is False
    shipping = obj(current["shipping"])
    original = obj(shipping["value"])
    version = shipping["version"]

    cheaper = {**original, "flat_rate_minor": 19_900}
    await boss.call(
        "PUT", "/admin/settings/shipping", 204, json={"value": cheaper, "version": version}
    )
    # The editor's copy is now out of date: a second save from it is refused, not merged.
    stale = await boss.error(
        "PUT", "/admin/settings/shipping", 409, json={"value": original, "version": version}
    )
    assert stale == "stale"
    fresh = obj((await boss.json("GET", "/admin/settings"))["shipping"])
    assert obj(fresh["value"])["flat_rate_minor"] == 19_900
    backwards = {**original, "transit_days_min": 9, "transit_days_max": 3}
    await boss.call(
        "PUT",
        "/admin/settings/shipping",
        422,
        json={"value": backwards, "version": fresh["version"]},
    )
    await boss.call(
        "PUT",
        "/admin/settings/shipping",
        204,
        json={"value": original, "version": fresh["version"]},
    )

    entity = obj(current["legal_entity"])
    seller = obj(entity["value"])
    wrong_digit = {**seller, "gstin": "27AAACM0000Q1ZQ"}
    await boss.call(
        "PUT",
        "/admin/settings/legal-entity",
        422,
        json={"value": wrong_digit, "version": entity["version"]},
    )
    other_state = {**seller, "state_code": "29"}
    await boss.call(
        "PUT",
        "/admin/settings/legal-entity",
        422,
        json={"value": other_state, "version": entity["version"]},
    )
    await boss.call(
        "PUT",
        "/admin/settings/legal-entity",
        204,
        json={"value": seller, "version": entity["version"]},
    )
    changes = await boss.json("GET", "/admin/audit", params={"entity_type": "settings"})
    actions = {e["action"] for e in rows(changes["entries"])}
    assert {"settings.shipping_changed", "settings.legal_entity_changed"} <= actions

    support = await as_role(api, engine, "customer_support")
    await support.call(
        "PUT", "/admin/settings/shipping", 403, json={"value": original, "version": None}
    )


NORTH_EAST = {
    "name": "North-east",
    "states": ["12", "13", "14", "15", "16", "17", "18"],
    "flat_rate_minor": 49_900,
    "free_over_minor": None,
    "transit_days_min": 5,
    "transit_days_max": 9,
}


@pytest.mark.usefixtures("store_settings")
async def test_shipping_zones_price_by_delivery_state(
    api: httpx2.AsyncClient, engine: AsyncEngine
) -> None:
    boss = await as_role(api, engine, "super_admin")
    zones = obj((await boss.json("GET", "/admin/settings"))["shipping_zones"])
    assert zones == {"value": None, "version": None}

    for broken in (
        [NORTH_EAST, {**NORTH_EAST, "name": "Assam", "states": ["18"]}],  # a state twice
        [NORTH_EAST, {**NORTH_EAST, "name": "north-EAST", "states": ["35"]}],  # a name twice
        [{**NORTH_EAST, "states": ["99"]}],  # not a state
        [{**NORTH_EAST, "states": []}],
        [{**NORTH_EAST, "transit_days_min": 9, "transit_days_max": 5}],
    ):
        await boss.call(
            "PUT",
            "/admin/settings/shipping-zones",
            422,
            json={"value": {"zones": broken}, "version": None},
        )
    await boss.call(
        "PUT",
        "/admin/settings/shipping-zones",
        204,
        json={"value": {"zones": [NORTH_EAST]}, "version": None},
    )
    saved = obj((await boss.json("GET", "/admin/settings"))["shipping_zones"])
    assert obj(saved["value"])["zones"] == [NORTH_EAST]

    piece = await stocked_piece(engine)
    me = shopper(api)
    await me.json("POST", "/cart/items", json={"variant_id": piece.variant_id, "quantity": 1})
    assam = obj(obj((await me.json("POST", "/checkout/quote", json={"state_code": "18"}))["cart"]))
    assam_totals = obj(assam["totals"])
    assert (assam_totals["shipping_minor"], assam_totals["shipping_zone"]) == (49_900, "North-east")
    # No free-over threshold in the zone, whatever the domestic rates say.
    assert assam_totals["free_shipping_gap_minor"] is None
    delivery = obj(assam["delivery"])
    ships_by = datetime.fromisoformat(str(delivery["ships_by"]))
    assert datetime.fromisoformat(str(delivery["delivery_to"])) - ships_by == timedelta(days=9)

    mumbai = obj(obj((await me.json("POST", "/checkout/quote", json={"state_code": "27"}))["cart"]))
    mumbai_totals = obj(mumbai["totals"])
    assert (mumbai_totals["shipping_minor"], mumbai_totals["shipping_zone"]) == (25_000, None)

    stale = await boss.error(
        "PUT",
        "/admin/settings/shipping-zones",
        409,
        json={"value": {"zones": []}, "version": None},
    )
    assert stale == "stale"
    changes = await boss.json("GET", "/admin/audit", params={"entity_type": "settings"})
    assert "settings.shipping_zones_changed" in {e["action"] for e in rows(changes["entries"])}
    support = await as_role(api, engine, "customer_support")
    await support.call(
        "PUT",
        "/admin/settings/shipping-zones",
        403,
        json={"value": {"zones": []}, "version": saved["version"]},
    )


async def test_store_banned_words_add_to_the_built_in_list(
    api: httpx2.AsyncClient, engine: AsyncEngine
) -> None:
    boss = await as_role(api, engine, "super_admin")
    moderation = obj((await boss.json("GET", "/admin/settings"))["moderation"])
    word = letters(9)
    body = {"value": {"extra_terms": [word, word]}, "version": moderation["version"]}
    await boss.call("PUT", "/admin/settings/moderation", 204, json=body)
    async with AsyncSession(engine) as session:
        terms = await extra_blocked_terms(session)
    assert word in terms
    assert is_blocked(f"Love, {word.upper()}", terms)
    # The built-in list cannot be switched off by an empty store list.
    assert is_blocked("you bastard", frozenset())
    bad = {"value": {"extra_terms": ["Not A Word"]}, "version": None}
    await boss.call("PUT", "/admin/settings/moderation", 422, json=bad)


async def test_every_email_template_previews_with_inert_links(
    api: httpx2.AsyncClient, engine: AsyncEngine
) -> None:
    viewer = await as_role(api, engine, "super_admin")
    for template in Template:
        shown = await viewer.json("GET", f"/admin/settings/email-templates/{template.value}")
        assert shown["subject"]
        assert "token=" not in str(shown["text"])
        assert "https://store.example" in str(shown["text"]) or template is Template.LOW_STOCK


# ---------------------------------------------------------------- customers


async def signed_up(api: httpx2.AsyncClient) -> tuple[str, Caller]:
    email = new_email()
    joined = await api.post(
        "/auth/signup",
        json={
            "email": email,
            "password": GOOD_PHRASE,
            "full_name": "Asha K",
            "turnstile_token": "ok",
        },
    )
    assert joined.status_code == 202
    session = (await login(api, "/auth/login", email, GOOD_PHRASE)).json()
    return email, Caller(api, bearer(session["tokens"]["access_token"]))


@pytest.mark.usefixtures("store_settings")
async def test_customers_show_spend_segments_notes_and_can_be_blocked(
    api: httpx2.AsyncClient, engine: AsyncEngine, gateway: FakeRazorpay
) -> None:
    email, member = await signed_up(api)
    piece = await stocked_piece(engine)
    await pay(member, gateway, await bought(member, piece, 1))

    care = await as_role(api, engine, "super_admin")
    found = rows((await care.json("GET", "/admin/customers", params={"q": email}))["customers"])
    assert len(found) == 1
    customer = found[0]
    assert customer["orders"] == 1
    assert int(str(customer["net_spend_minor"])) > 0
    assert "first_order" in strings(customer["segments"])
    first = await care.json(
        "GET", "/admin/customers", params={"q": email, "segment": "first_order"}
    )
    assert len(rows(first["customers"])) == 1
    repeat = await care.json("GET", "/admin/customers", params={"q": email, "segment": "repeat"})
    assert rows(repeat["customers"]) == []
    # Search text is literal: a lone % is not a wildcard matching everyone.
    wild = await care.json("GET", "/admin/customers", params={"q": "%"})
    assert rows(wild["customers"]) == []

    path = f"/admin/customers/{customer['id']}"
    await care.json("POST", f"{path}/notes", 201, json={"body": "Prefers WhatsApp updates."})
    shown = await care.json("GET", path)
    assert [n["body"] for n in rows(shown["notes"])] == ["Prefers WhatsApp updates."]
    assert len(rows(shown["recent_orders"])) == 1
    await care.json("PATCH", path, json={"phone": "+91 98765 43210"})
    # The email address is not editable by staff.
    await care.call("PATCH", path, 422, json={"email": new_email()})

    await care.json("POST", f"{path}/block", json={"blocked": True, "reason": "Chargeback fraud"})
    await member.call("GET", "/auth/me", 401)
    assert (await login(api, "/auth/login", email, GOOD_PHRASE)).status_code == 401
    blocked = await care.json("GET", path)
    assert blocked["blocked"] is True
    assert "blocked" in strings(blocked["segments"])
    assert rows(blocked["notes"])[0]["body"] == "Blocked: Chargeback fraud"
    await care.json("POST", f"{path}/block", json={"blocked": False, "reason": "Resolved"})
    assert (await login(api, "/auth/login", email, GOOD_PHRASE)).status_code == 200

    viewer = await as_role(api, engine, "viewer")
    await viewer.call("POST", f"{path}/notes", 403, json={"body": "x"})
    await viewer.call("POST", f"{path}/block", 403, json={"blocked": True, "reason": "x"})


# ---------------------------------------------------------------- dashboard


@pytest.mark.usefixtures("store_settings")
async def test_the_dashboard_counts_paid_orders_in_its_window(
    api: httpx2.AsyncClient, engine: AsyncEngine, gateway: FakeRazorpay
) -> None:
    viewer = await as_role(api, engine, "viewer")
    before = await viewer.json("GET", "/admin/dashboard", params={"days": "7"})
    _, member = await signed_up(api)
    piece = await stocked_piece(engine)
    await pay(member, gateway, await bought(member, piece, 2))
    after = await viewer.json("GET", "/admin/dashboard", params={"days": "7"})

    def value(page: dict[str, object], name: str) -> int:
        return int(str(obj(page[name])["value"]))

    assert value(after, "orders") == value(before, "orders") + 1
    assert value(after, "revenue_minor") > value(before, "revenue_minor")
    assert value(after, "average_order_minor") > 0
    series = rows(after["series"])
    assert len(series) in {7, 8}
    assert sum(int(str(p["orders"])) for p in series) == value(after, "orders")
    assert any(int(str(p["units"])) >= 2 for p in rows(after["top_products"]))
    await viewer.call("GET", "/admin/dashboard", 422, params={"days": "5"})
