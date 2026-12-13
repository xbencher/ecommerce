"""Customisation engine end to end, against live Postgres and Redis: the admin builder, the
storefront customizer, the upload pipeline (scan, re-encode, private storage), server-side quotes
and saved designs. Object storage, the private bucket and ClamAV are in-memory fakes."""

import secrets
import string
from collections.abc import AsyncIterator
from datetime import timedelta

import httpx2
import pytest
from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncEngine

from commerce_api.customization.context import atelier_today
from commerce_api.customization.owner import GUEST_HEADER
from commerce_api.db.models import Permission, Role, RolePermission
from commerce_api.resources import Overrides
from commerce_api.settings import Settings
from tests.conftest import make_settings
from tests.shops import (
    ARTWORK_PRICE,
    BASE_PRICE,
    CHEST,
    GOLD,
    GOLD_EXTRA,
    LEAD_DAYS,
    MONOGRAM_DAYS,
    MONOGRAM_PRICE,
    Caller,
    JsonDict,
    artwork_image,
    bare_shop,
    customizable_shop,
    design_spec,
    guest,
    monogram_text,
    obj,
    option_of,
    rows,
    stamp_of,
    unique_slug,
    upload_image,
)
from tests.support import (
    EICAR,
    FakeScanner,
    MemoryPrivateStorage,
    MemoryStorage,
    Running,
    admin_headers,
    customer_headers,
    image_bytes,
)

pytestmark = pytest.mark.usefixtures("store_settings")


@pytest.fixture
def settings(database_url: str, redis_url: str) -> Settings:
    return make_settings(DATABASE_URL=database_url, REDIS_URL=redis_url)


@pytest.fixture
def storage() -> MemoryStorage:
    return MemoryStorage()


@pytest.fixture
def uploads() -> MemoryPrivateStorage:
    return MemoryPrivateStorage()


@pytest.fixture
def scanner() -> FakeScanner:
    return FakeScanner()


@pytest.fixture
async def api(
    settings: Settings,
    storage: MemoryStorage,
    uploads: MemoryPrivateStorage,
    scanner: FakeScanner,
) -> AsyncIterator[httpx2.AsyncClient]:
    async with Running(
        settings, Overrides(storage=storage, uploads=uploads, scanner=scanner)
    ) as client:
        yield client


# ---------------------------------------------------------------- admin builder


async def test_builder_creates_template_on_first_mockup(
    api: httpx2.AsyncClient, engine: AsyncEngine, storage: MemoryStorage
) -> None:
    shop = await bare_shop(api, engine)
    b = shop.builder
    assert (await b.json("GET", ""))["template"] is None
    assert await b.error("PUT", "", 404, json={"expected_updated_at": "2026-01-01T00:00:00Z"}) == (
        "not_found"
    )
    assert await b.error("POST", "/mockups/back", 404, content=image_bytes()) == "not_found"
    option = {"kind": "color", "code": "thread", "label": "Thread"}
    assert await b.error("POST", "/options", 404, json=option) == "not_found"

    state = await b.json("POST", "/mockups/front", content=image_bytes(800, 1000))
    template = obj(state["template"])
    assert template["is_enabled"] is False
    front = obj(template["front"])
    assert (front["width"], front["height"]) == (800, 1000)
    assert str(front["url"]).startswith("https://media.test/customization/")
    assert len(storage.objects) == 1

    # Replacing the front mockup deletes the old object.
    state = await b.json("POST", "/mockups/front", content=image_bytes(800, 1000))
    assert len(storage.objects) == 1
    # A back mockup must match the front's shape.
    assert await b.error("POST", "/mockups/back", 422, content=image_bytes(1000, 800)) == (
        "mockup_shape"
    )
    state = await b.json("POST", "/mockups/back", content=image_bytes(400, 500))
    # Same shape at another resolution is fine; zones are fractions of either side.
    assert str(obj(obj(state["template"])["back"])["url"]).startswith("https://media.test/")
    assert len(storage.objects) == 2


async def test_builder_guards_zones_options_and_values(
    api: httpx2.AsyncClient, engine: AsyncEngine
) -> None:
    shop = await bare_shop(api, engine)
    b = shop.builder
    state = await b.json("POST", "/mockups/front", content=image_bytes(800, 1000))
    back_zone = {**CHEST, "id": "back", "side": "back"}
    code = await b.error(
        "PUT", "", 422, json={"zones": [back_zone], "expected_updated_at": stamp_of(state)}
    )
    assert code == "back_mockup_missing"
    stale = await b.error(
        "PUT", "", 409, json={"zones": [CHEST], "expected_updated_at": "2020-01-01T00:00:00Z"}
    )
    assert stale == "stale"
    state = await b.json("PUT", "", json={"zones": [CHEST], "expected_updated_at": stamp_of(state)})

    elsewhere = {"image": {"zone_ids": ["sleeve"]}}
    code = await b.error(
        "POST",
        "/options",
        422,
        json={"kind": "image", "code": "art", "label": "Art", "rules": elsewhere},
    )
    assert code == "unknown_zone"
    state = await b.json(
        "POST",
        "/options",
        json={
            "kind": "image",
            "code": "art",
            "label": "Art",
            "rules": {"image": {"zone_ids": ["chest"]}},
        },
    )
    duplicate = {"kind": "color", "code": "art", "label": "Again"}
    assert await b.error("POST", "/options", 409, json=duplicate) == "code_taken"

    # A zone an option prints into cannot be removed from under it.
    code = await b.error("PUT", "", 422, json={"zones": [], "expected_updated_at": stamp_of(state)})
    assert code == "zone_in_use"

    art = str(option_of(state, "art")["id"])
    value = {"code": "x", "label": "X"}
    assert await b.error("POST", f"/options/{art}/values", 422, json=value) == "values_not_allowed"
    state = await b.json("POST", "/options", json={"kind": "font", "code": "font", "label": "Font"})
    font = str(option_of(state, "font")["id"])
    assert await b.error("POST", f"/options/{font}/values", 422, json=value) == "font_required"
    with_family = {**value, "font_family": "Cinzel"}
    state = await b.json("POST", f"/options/{font}/values", json=with_family)
    assert rows(option_of(state, "font")["values"])[0]["font_family"] == "Cinzel"
    not_allowed = {**value, "code": "y", "font_family": "Comic Sans MS"}
    await b.call("POST", f"/options/{font}/values", 422, json=not_allowed)

    # Options reorder as a whole; a partial list is refused.
    state = await b.json("PUT", "/options/order", json={"ids": [font, art]})
    assert [o["code"] for o in rows(obj(state["template"])["options"])] == ["font", "art"]
    assert await b.error("PUT", "/options/order", 422, json={"ids": [font]}) == "order_mismatch"

    # Swatches are stored as public catalogue media.
    state = await b.json(
        "POST", "/options", json={"kind": "material", "code": "silk", "label": "Silk"}
    )
    silk = str(option_of(state, "silk")["id"])
    state = await b.json(
        "POST", f"/options/{silk}/values", json={"code": "mulberry", "label": "Mulberry"}
    )
    mulberry = rows(option_of(state, "silk")["values"])[0]
    assert mulberry["swatch_url"] is None
    state = await b.json("POST", f"/values/{mulberry['id']}/swatch", content=image_bytes(200, 200))
    swatch = rows(option_of(state, "silk")["values"])[0]["swatch_url"]
    assert str(swatch).startswith("https://media.test/customization/")

    state = await b.json("DELETE", f"/options/{art}")
    state = await b.json("PUT", "", json={"zones": [], "expected_updated_at": stamp_of(state)})
    assert obj(state["template"])["zones"] == []


async def _role(engine: AsyncEngine, *keys: str) -> str:
    # Role keys are lower-case letters and underscores only.
    role_key = "custom_" + "".join(secrets.choice(string.ascii_lowercase) for _ in range(10))
    async with engine.begin() as conn:
        role_id = await conn.scalar(
            insert(Role)
            .values(key=role_key, name="Customisation test", description="Test role")
            .returning(Role.id)
        )
        permission_ids = await conn.scalars(select(Permission.id).where(Permission.key.in_(keys)))
        await conn.execute(
            insert(RolePermission),
            [{"role_id": role_id, "permission_id": p} for p in permission_ids],
        )
    return role_key


async def test_builder_permissions(api: httpx2.AsyncClient, engine: AsyncEngine) -> None:
    shop = await customizable_shop(api, engine)
    prefix = shop.builder.prefix
    anonymous = Caller(api, {}, prefix)
    assert await anonymous.error("GET", "", 401) == "unauthenticated"
    customer = Caller(api, await customer_headers(api), prefix)
    # Customer tokens are not admin tokens at all.
    assert await customer.error("GET", "", 401) == "unauthenticated"

    reader = Caller(
        api, await admin_headers(api, engine, await _role(engine, "customization:read")), prefix
    )
    state = await reader.json("GET", "")
    option = {"kind": "color", "code": "trim", "label": "Trim"}
    assert await reader.error("POST", "/options", 403, json=option) == "forbidden"

    # Managing customisation without pricing rights: free options yes, surcharges no.
    designer_role = await _role(engine, "customization:read", "customization:manage")
    designer = Caller(api, await admin_headers(api, engine, designer_role), prefix)
    state = await designer.json("POST", "/options", json=option)
    trim = option_of(state, "trim")
    priced = {"price_modifier_minor": 1, "expected_updated_at": trim["updated_at"]}
    assert await designer.error("PATCH", f"/options/{trim['id']}", 403, json=priced) == "forbidden"
    gold = rows(option_of(state, "thread")["values"])[0]
    cheaper = {"price_modifier_minor": 0, "expected_updated_at": gold["updated_at"]}
    assert await designer.error("PATCH", f"/values/{gold['id']}", 403, json=cheaper) == "forbidden"
    renamed = {"label": "Antique gold", "expected_updated_at": gold["updated_at"]}
    state = await designer.json("PATCH", f"/values/{gold['id']}", json=renamed)
    assert rows(option_of(state, "thread")["values"])[0]["label"] == "Antique gold"


# ---------------------------------------------------------------- storefront customizer


async def test_customizer_only_for_enabled_templates(
    api: httpx2.AsyncClient, engine: AsyncEngine
) -> None:
    shop = await bare_shop(api, engine)
    shopper = Caller(api, guest())
    assert await shopper.error("GET", shop.path, 404) == "not_found"
    state = await shop.builder.json("POST", "/mockups/front", content=image_bytes(800, 1000))
    assert await shopper.error("GET", shop.path, 404) == "not_found"
    quote = {"product_id": shop.product_id, "spec": design_spec()}
    assert await shopper.error("POST", "/customization/quote", 404, json=quote) == "not_found"
    await shop.builder.json(
        "PUT", "", json={"is_enabled": True, "expected_updated_at": stamp_of(state)}
    )
    assert (await shopper.json("GET", shop.path))["product_id"] == shop.product_id
    wrong_category = f"/customization/products/{unique_slug('other')}/{shop.slug}"
    assert await shopper.error("GET", wrong_category, 404) == "not_found"


async def test_customizer_lists_options_in_order(
    api: httpx2.AsyncClient, engine: AsyncEngine
) -> None:
    shop = await customizable_shop(api, engine)
    data = await Caller(api, {}).json("GET", shop.path)
    assert data["price_minor"] == BASE_PRICE
    assert data["lead_time_days"] == LEAD_DAYS
    assert data["back"] is None
    assert [z["id"] for z in rows(data["zones"])] == ["chest"]
    options = rows(data["options"])
    assert [o["code"] for o in options] == ["thread", "monogram", "artwork"]
    thread = options[0]
    assert [v["code"] for v in rows(thread["values"])] == ["gold", "ivory"]
    assert obj(obj(options[1]["rules"])["text"])["charset"] == "monogram"


# ---------------------------------------------------------------- quotes


async def test_quote_prices_and_dates_on_the_server(
    api: httpx2.AsyncClient, engine: AsyncEngine
) -> None:
    shop = await customizable_shop(api, engine)
    shopper = Caller(api, guest())
    body = {"product_id": shop.product_id, "spec": design_spec(GOLD, monogram_text("ak"))}
    quote = await shopper.json("POST", "/customization/quote", json=body)
    assert quote["valid"] is True
    assert quote["total_minor"] == BASE_PRICE + GOLD_EXTRA + MONOGRAM_PRICE
    assert quote["production_days"] == LEAD_DAYS + MONOGRAM_DAYS
    ships_by = atelier_today() + timedelta(days=LEAD_DAYS + MONOGRAM_DAYS)
    assert quote["ships_by"] == ships_by.isoformat()
    assert quote["delivery_from"] == (ships_by + timedelta(days=2)).isoformat()
    assert quote["delivery_to"] == (ships_by + timedelta(days=6)).isoformat()

    missing = {"product_id": shop.product_id, "spec": design_spec(monogram_text("A1"))}
    quote = await shopper.json("POST", "/customization/quote", json=missing)
    assert quote["valid"] is False
    assert {obj(i)["option"] for i in rows(quote["issues"])} == {"thread", "monogram"}

    custom: JsonDict = {"kind": "color", "option": "thread", "custom_hex": "#123456"}
    quote = await shopper.json(
        "POST",
        "/customization/quote",
        json={"product_id": shop.product_id, "spec": design_spec(custom)},
    )
    assert quote["valid"] is False


async def test_quote_needs_an_owner(api: httpx2.AsyncClient, engine: AsyncEngine) -> None:
    shop = await customizable_shop(api, engine)
    body = {"product_id": shop.product_id, "spec": design_spec(GOLD)}
    assert await Caller(api, {}).error("POST", "/customization/quote", 401, json=body) == (
        "unauthenticated"
    )
    malformed = Caller(api, {GUEST_HEADER: "short"})
    assert (
        await malformed.error("POST", "/customization/quote", 401, json=body) == "unauthenticated"
    )
    # An expired or forged session is an error, never a silent fall-back to the guest.
    forged = Caller(api, {"authorization": "Bearer nope", **guest()})
    assert await forged.error("POST", "/customization/quote", 401, json=body) == "unauthenticated"


# ---------------------------------------------------------------- uploads


async def test_upload_is_scanned_reencoded_and_private(
    api: httpx2.AsyncClient,
    engine: AsyncEngine,
    uploads: MemoryPrivateStorage,
    scanner: FakeScanner,
) -> None:
    shop = await customizable_shop(api, engine)
    owner = Caller(api, guest())
    upload = await upload_image(owner, shop, image_bytes(1200, 900))
    assert (upload["width"], upload["height"], upload["format"]) == (1200, 900, "png")
    assert str(upload["preview_url"]).startswith("https://uploads.test/uploads/")
    assert "X-Amz-Signature" in str(upload["preview_url"])
    assert scanner.scanned == 1
    assert len(uploads.objects) == 2
    assert all(key.startswith(f"uploads/{upload['id']}/") for key in uploads.objects)
    assert [u["id"] for u in await owner.items("/customization/uploads")] == [upload["id"]]

    # Someone else's upload is invisible, and deleting it is a 404.
    stranger = Caller(api, guest())
    assert await stranger.items("/customization/uploads") == []
    path = f"/customization/uploads/{upload['id']}"
    assert await stranger.error("DELETE", path, 404) == "not_found"
    await owner.call("DELETE", path, 204)
    assert uploads.objects == {}
    assert await owner.items("/customization/uploads") == []


async def test_upload_rejections(
    api: httpx2.AsyncClient,
    engine: AsyncEngine,
    uploads: MemoryPrivateStorage,
    scanner: FakeScanner,
) -> None:
    shop = await customizable_shop(api, engine)
    owner = Caller(api, guest())
    # The raw bytes are scanned before anything decodes them: the malware message, not the
    # "not an image" one, proves the order.
    infected = await upload_image(owner, shop, EICAR, 422)
    assert infected["code"] == "upload_rejected"
    assert str(infected["detail"]).startswith("This file can't be used")
    assert scanner.scanned == 1
    not_image = await upload_image(owner, shop, b"<svg xmlns='http://www.w3.org/2000/svg'/>", 422)
    assert not_image["code"] == "upload_rejected"
    scanner.unavailable = True
    down = await upload_image(owner, shop, image_bytes(), 503)
    assert down["code"] == "scan_unavailable"
    assert uploads.objects == {}

    scanner.unavailable = False
    state = await shop.builder.json("GET", "")
    one_mb = 1024 * 1024
    limit = {"max_upload_bytes": one_mb, "expected_updated_at": stamp_of(state)}
    await shop.builder.json("PUT", "", json=limit)
    too_large = await upload_image(owner, shop, b"\x89PNG" + bytes(one_mb), 413)
    assert too_large["code"] == "image_too_large"

    plain = await customizable_shop(api, engine, with_artwork=False)
    refused = await upload_image(owner, plain, image_bytes(), 422)
    assert refused["code"] == "uploads_not_accepted"
    assert uploads.objects == {}


# ---------------------------------------------------------------- designs


async def test_design_lifecycle_and_sharing(api: httpx2.AsyncClient, engine: AsyncEngine) -> None:
    shop = await customizable_shop(api, engine)
    owner = Caller(api, await customer_headers(api))
    upload = await upload_image(owner, shop, image_bytes(600, 600))
    spec = design_spec(GOLD, monogram_text("ak"), artwork_image(str(upload["id"])))
    body = {"product_id": shop.product_id, "name": "For Amma", "spec": spec}
    design = await owner.json("POST", "/customization/designs", 201, json=body)
    quote = obj(design["quote"])
    assert quote["total_minor"] == BASE_PRICE + GOLD_EXTRA + MONOGRAM_PRICE + ARTWORK_PRICE
    # 600 px across a 200 mm zone is about 76 DPI: shown, not blocking.
    assert [obj(w)["option"] for w in rows(quote["warnings"])] == ["artwork"]
    monogram = next(s for s in rows(obj(design["spec"])["selections"]) if s["kind"] == "text")
    assert monogram["text"] == "AK"
    assert [i["upload_id"] for i in rows(design["images"])] == [upload["id"]]
    assert design["share_token"] is None
    assert obj(design["product"])["path"] == f"/{shop.category_slug}/{shop.slug}"

    path = f"/customization/designs/{design['id']}"
    listed = await owner.items("/customization/designs")
    assert [(d["id"], d["shared"]) for d in listed] == [(design["id"], False)]
    renamed = await owner.json("PUT", path, json={"name": "For Maa", "spec": spec})
    assert renamed["name"] == "For Maa"
    invalid = {"spec": design_spec(monogram_text("ak"))}
    assert await owner.error("PUT", path, 422, json=invalid) == "design_invalid"

    # Another account cannot read, change, share or delete it: indistinguishable from missing.
    stranger = Caller(api, await customer_headers(api))
    assert await stranger.error("GET", path, 404) == "not_found"
    assert await stranger.error("PUT", path, 404, json={"spec": spec}) == "not_found"
    assert await stranger.error("POST", f"{path}/share", 404) == "not_found"
    await stranger.call("DELETE", path, 404)
    # Nor can it put someone else's upload into its own design.
    stolen = {"product_id": shop.product_id, "spec": spec}
    assert await stranger.error("POST", "/customization/designs", 422, json=stolen) == (
        "design_invalid"
    )

    token = str((await owner.json("POST", f"{path}/share"))["share_token"])
    public = Caller(api, {})
    shared = await public.json("GET", f"/customization/shared/{token}")
    resolved = await public.json("GET", "/catalog/resolve", params={"path": f"/designs/{token}"})
    assert resolved["kind"] == "page"
    assert shared["name"] == "For Maa"
    assert "id" not in shared
    assert len(rows(shared["images"])) == 1
    fresh = str((await owner.json("POST", f"{path}/share"))["share_token"])
    assert fresh != token
    await public.call("GET", f"/customization/shared/{token}", 404)
    # Revoked at once for the storefront proxy too (never cached).
    revoked = await public.json("GET", "/catalog/resolve", params={"path": f"/designs/{token}"})
    assert revoked["kind"] == "missing"
    assert (await owner.json("DELETE", f"{path}/share"))["share_token"] is None
    await public.call("GET", f"/customization/shared/{fresh}", 404)

    await owner.call("DELETE", path, 204)
    await owner.call("GET", path, 404)
    assert await owner.items("/customization/designs") == []


async def test_invalid_designs_are_not_saved(api: httpx2.AsyncClient, engine: AsyncEngine) -> None:
    shop = await customizable_shop(api, engine)
    owner = Caller(api, guest())
    missing_thread = {"product_id": shop.product_id, "spec": design_spec(monogram_text("AK"))}
    assert await owner.error("POST", "/customization/designs", 422, json=missing_thread) == (
        "design_invalid"
    )
    too_long = {"product_id": shop.product_id, "spec": design_spec(GOLD, monogram_text("ABCD"))}
    assert await owner.error("POST", "/customization/designs", 422, json=too_long) == (
        "design_invalid"
    )
    assert await owner.items("/customization/designs") == []


async def test_guest_work_moves_to_the_account_on_claim(
    api: httpx2.AsyncClient, engine: AsyncEngine
) -> None:
    shop = await customizable_shop(api, engine)
    session = guest()
    visitor = Caller(api, session)
    upload = await upload_image(visitor, shop, image_bytes(2400, 2400))
    spec = design_spec(GOLD, artwork_image(str(upload["id"])))
    design = await visitor.json(
        "POST", "/customization/designs", 201, json={"product_id": shop.product_id, "spec": spec}
    )
    assert obj(design["quote"])["warnings"] == []

    account = await customer_headers(api)
    nothing = await Caller(api, account).json("POST", "/customization/claim")
    assert nothing["moved"] == 0
    claimed = await Caller(api, {**account, **session}).json("POST", "/customization/claim")
    assert claimed["moved"] == 2
    customer = Caller(api, account)
    assert [d["id"] for d in await customer.items("/customization/designs")] == [design["id"]]
    assert [u["id"] for u in await customer.items("/customization/uploads")] == [upload["id"]]
    assert await visitor.items("/customization/designs") == []
    await visitor.call("GET", f"/customization/designs/{design['id']}", 404)
    assert await Caller(api, {}).error("POST", "/customization/claim", 401) == "unauthenticated"
