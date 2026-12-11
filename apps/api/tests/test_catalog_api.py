"""Catalog admin and storefront API end to end, against live Postgres and Redis. Media goes to
an in-memory bucket. Every test builds its own categories and products with unique slugs."""

import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import TypedDict, Unpack

import httpx2
import pytest
from redis.asyncio import Redis
from sqlalchemy import insert, select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from commerce_api.authz.permissions import PERMISSION_KEYS
from commerce_api.catalog.cache import REVALIDATE_JOB
from commerce_api.db.models import AuditLog, Permission, Product, Role, RolePermission
from commerce_api.media.images import MAX_UPLOAD_BYTES
from commerce_api.settings import Settings
from tests.conftest import make_settings
from tests.support import MemoryStorage, Running, admin_headers, image_bytes

JsonDict = dict[str, object]


class Send(TypedDict, total=False):
    json: object
    params: dict[str, str]
    content: bytes
    headers: dict[str, str]


def rows(value: object) -> list[JsonDict]:
    """Narrow a JSON array of objects."""
    assert isinstance(value, list)
    return [{str(k): v for k, v in item.items()} for item in value if isinstance(item, dict)]


@pytest.fixture
def settings(database_url: str, redis_url: str) -> Settings:
    return make_settings(DATABASE_URL=database_url, REDIS_URL=redis_url)


@pytest.fixture
def storage() -> MemoryStorage:
    return MemoryStorage()


@pytest.fixture
async def api(settings: Settings, storage: MemoryStorage) -> AsyncIterator[httpx2.AsyncClient]:
    async with Running(settings, storage=storage) as client:
        yield client


@dataclass
class Admin:
    """A signed-in admin's view of the catalog API."""

    api: httpx2.AsyncClient
    headers: dict[str, str]

    async def call(
        self, method: str, path: str, expect: int = 200, **kwargs: Unpack[Send]
    ) -> httpx2.Response:
        response = await self.api.request(
            method,
            f"/admin/catalog{path}",
            headers={**self.headers, **kwargs.get("headers", {})},
            json=kwargs.get("json"),
            params=kwargs.get("params"),
            content=kwargs.get("content"),
        )
        assert response.status_code == expect, response.text
        return response

    async def json(
        self, method: str, path: str, expect: int = 200, **kwargs: Unpack[Send]
    ) -> JsonDict:
        body: JsonDict = (await self.call(method, path, expect, **kwargs)).json()
        return body

    async def items(
        self, method: str, path: str, expect: int = 200, **kwargs: Unpack[Send]
    ) -> list[JsonDict]:
        body: list[JsonDict] = (await self.call(method, path, expect, **kwargs)).json()
        return body

    async def error(self, method: str, path: str, expect: int, **kwargs: Unpack[Send]) -> str:
        body = await self.json(method, path, expect, **kwargs)
        return str(body["code"])


async def _admin(
    api: httpx2.AsyncClient, engine: AsyncEngine, role: str = "catalog_manager"
) -> Admin:
    return Admin(api, await admin_headers(api, engine, role))


def _slug(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


def _code(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:8]}"


@dataclass
class Fixture:
    """A category with a colour axis (two values) and a required material attribute."""

    category: JsonDict
    colour: JsonDict
    material: JsonDict

    @property
    def category_id(self) -> str:
        return str(self.category["id"])

    def colour_value(self, index: int) -> str:
        values = self.colour["values"]
        assert isinstance(values, list)
        value = values[index]
        assert isinstance(value, dict)
        return str(value["id"])

    def material_value(self) -> str:
        values = self.material["values"]
        assert isinstance(values, list)
        value = values[0]
        assert isinstance(value, dict)
        return str(value["id"])


async def _fixture(admin: Admin) -> Fixture:
    colour = await admin.json(
        "POST",
        "/attributes",
        201,
        json={"code": _code("colour"), "name": "Colour", "kind": "color", "is_variant_axis": True},
    )
    for code, hex_color in (("noir", "#111111"), ("ivory", "#f4efe6")):
        colour = await admin.json(
            "POST",
            f"/attributes/{colour['id']}/values",
            201,
            json={"code": code, "label": code.title(), "hex_color": hex_color},
        )
    material = await admin.json(
        "POST",
        "/attributes",
        201,
        json={"code": _code("material"), "name": "Material", "kind": "select"},
    )
    material = await admin.json(
        "POST",
        f"/attributes/{material['id']}/values",
        201,
        json={"code": "silk", "label": "Silk"},
    )
    category = await admin.json(
        "POST", "/categories", 201, json={"slug": _slug("scarves"), "name": "Scarves"}
    )
    await admin.call(
        "PUT",
        f"/categories/{category['id']}/attributes",
        json={
            "attributes": [
                {"attribute_id": colour["id"]},
                {"attribute_id": material["id"], "is_required": True},
            ]
        },
    )
    return Fixture(category, colour, material)


async def _product(admin: Admin, fx: Fixture, **fields: object) -> JsonDict:
    return await admin.json(
        "POST",
        "/products",
        201,
        json={
            "category_id": fx.category_id,
            "slug": _slug("carre"),
            "name": "Carré 90",
            "description": "Hand-rolled **silk** twill.\n\n<script>alert(1)</script>",
            "base_price_minor": 4_500_000,
            **fields,
        },
    )


async def _publishable(admin: Admin, fx: Fixture) -> JsonDict:
    """A product that passes every publish check."""
    product = await _product(admin, fx)
    pid = product["id"]
    await admin.call(
        "POST",
        f"/products/{pid}/media",
        201,
        params={"alt_text": "The scarf, folded"},
        content=image_bytes(),
        headers={**admin.headers, "Content-Type": "image/png"},
    )
    await admin.call(
        "POST",
        f"/products/{pid}/variants",
        201,
        json={
            "sku": f"CAR-{uuid.uuid4().hex[:8].upper()}",
            "options": [{"attribute_id": fx.colour["id"], "value_id": fx.colour_value(0)}],
        },
    )
    await admin.call(
        "PUT",
        f"/products/{pid}/attributes",
        json={
            "attributes": [{"attribute_id": fx.material["id"], "value_ids": [fx.material_value()]}]
        },
    )
    return await admin.json("GET", f"/products/{pid}")


async def _publish(admin: Admin, product: JsonDict) -> JsonDict:
    return await admin.json(
        "PUT",
        f"/products/{product['id']}/status",
        json={"status": "published", "expected_updated_at": product["updated_at"]},
    )


async def _audit(engine: AsyncEngine, entity_id: object) -> list[str]:
    async with engine.connect() as conn:
        rows = await conn.scalars(
            select(AuditLog.action)
            .where(AuditLog.entity_id == str(entity_id))
            .order_by(AuditLog.id)
        )
        return list(rows.all())


# ================================================================ categories


async def test_category_tree_rules_and_slug_redirect(
    api: httpx2.AsyncClient, engine: AsyncEngine
) -> None:
    admin = await _admin(api, engine)
    root = await admin.json(
        "POST", "/categories", 201, json={"slug": _slug("bags"), "name": "Bags"}
    )
    child = await admin.json(
        "POST",
        "/categories",
        201,
        json={"slug": _slug("totes"), "name": "Totes", "parent_id": root["id"]},
    )
    # A category cannot move under its own descendant.
    code = await admin.error(
        "PATCH",
        f"/categories/{root['id']}",
        422,
        json={"parent_id": child["id"], "expected_updated_at": root["updated_at"]},
    )
    assert code == "category_cycle"
    # Duplicate slug.
    taken = await admin.error("POST", "/categories", 409, json={"slug": root["slug"], "name": "X"})
    assert taken == "slug_taken"
    # Required fields cannot be cleared, and stale edits are refused.
    cleared = await admin.error(
        "PATCH",
        f"/categories/{root['id']}",
        422,
        json={"name": None, "expected_updated_at": root["updated_at"]},
    )
    assert cleared == "required"
    stale = await admin.error(
        "PATCH",
        f"/categories/{root['id']}",
        409,
        json={"name": "Bags", "expected_updated_at": "2000-01-01T00:00:00Z"},
    )
    assert stale == "stale"

    new_slug = _slug("handbags")
    renamed = await admin.json(
        "PATCH",
        f"/categories/{root['id']}",
        json={"slug": new_slug, "expected_updated_at": root["updated_at"]},
    )
    assert renamed["slug"] == new_slug
    moved = await api.get("/catalog/redirects", params={"path": f"/{root['slug']}"})
    assert moved.status_code == 200, moved.text
    assert moved.json() == {"to_path": f"/{new_slug}", "status_code": 301}

    # Not empty while it has a child; deletable once empty.
    assert await admin.error("DELETE", f"/categories/{root['id']}", 409) == "category_not_empty"
    await admin.call("DELETE", f"/categories/{child['id']}", 204)
    await admin.call("DELETE", f"/categories/{root['id']}", 204)
    assert await _audit(engine, root["id"]) == [
        "catalog.category.created",
        "catalog.category.updated",
        "catalog.category.deleted",
    ]


async def test_category_reorder_needs_every_sibling(
    api: httpx2.AsyncClient, engine: AsyncEngine
) -> None:
    admin = await _admin(api, engine)
    parent = await admin.json("POST", "/categories", 201, json={"slug": _slug("p"), "name": "P"})
    ids = [
        str(
            (
                await admin.json(
                    "POST",
                    "/categories",
                    201,
                    json={"slug": _slug("c"), "name": f"C{i}", "parent_id": parent["id"]},
                )
            )["id"]
        )
        for i in range(3)
    ]
    params = {"parent_id": str(parent["id"])}
    partial = await admin.error(
        "PUT", "/categories/order", 422, params=params, json={"ids": ids[:2]}
    )
    assert partial == "order_mismatch"
    await admin.call("PUT", "/categories/order", 204, params=params, json={"ids": ids[::-1]})
    listed = [c for c in await admin.items("GET", "/categories") if c["parent_id"] == parent["id"]]
    assert [c["id"] for c in sorted(listed, key=lambda c: int(str(c["position"])))] == ids[::-1]


# ================================================================ attributes


async def test_attribute_value_rules(api: httpx2.AsyncClient, engine: AsyncEngine) -> None:
    admin = await _admin(api, engine)
    colour = await admin.json(
        "POST", "/attributes", 201, json={"code": _code("c"), "name": "Colour", "kind": "color"}
    )
    path = f"/attributes/{colour['id']}/values"
    assert (
        await admin.error("POST", path, 422, json={"code": "red", "label": "Red"}) == "hex_required"
    )
    with_hex = await admin.json(
        "POST", path, 201, json={"code": "red", "label": "Red", "hex_color": "#ab12cd"}
    )
    values = with_hex["values"]
    assert isinstance(values, list)
    assert values[0]["hex_color"] == "#AB12CD"
    duplicate = await admin.error(
        "POST", path, 409, json={"code": "red", "label": "Red", "hex_color": "#AB12CD"}
    )
    assert duplicate == "code_taken"

    text = await admin.json(
        "POST", "/attributes", 201, json={"code": _code("t"), "name": "Origin", "kind": "text"}
    )
    refused = await admin.error(
        "POST", f"/attributes/{text['id']}/values", 422, json={"code": "fr", "label": "France"}
    )
    assert refused == "values_not_allowed"
    # Only choice attributes can be variant options (schema-level validation).
    axis = await api.post(
        "/admin/catalog/attributes",
        headers=admin.headers,
        json={"code": _code("n"), "name": "Weight", "kind": "number", "is_variant_axis": True},
    )
    assert axis.status_code == 422


# ================================================================ products


async def test_publish_checks_then_storefront_and_redirects(
    api: httpx2.AsyncClient, engine: AsyncEngine, storage: MemoryStorage
) -> None:
    admin = await _admin(api, engine)
    fx = await _fixture(admin)
    product = await _product(admin, fx)
    assert product["status"] == "draft"

    problems = await admin.items("GET", f"/products/{product['id']}/readiness")
    assert {p["code"] for p in problems} == {"no_image", "no_variant", "attribute_missing"}
    refused = await admin.json(
        "PUT",
        f"/products/{product['id']}/status",
        422,
        json={"status": "published", "expected_updated_at": product["updated_at"]},
    )
    assert refused["code"] == "not_publishable"
    assert "Add at least one image." in str(refused["detail"])

    ready = await _publishable(admin, fx)
    assert await admin.items("GET", f"/products/{ready['id']}/readiness") == []
    # The upload was re-encoded and stored under a server-chosen key.
    media = ready["media"]
    assert isinstance(media, list)
    assert len(media) == 1
    ((key, (_, content_type)),) = storage.objects.items()
    assert key.startswith(f"products/{ready['id']}/")
    assert content_type == "image/png"

    # Drafts are invisible to the storefront.
    category_slug = fx.category["slug"]
    page_path = f"/catalog/products/{category_slug}/{ready['slug']}"
    assert (await api.get(page_path)).status_code == 404

    published = await _publish(admin, ready)
    assert published["status"] == "published"
    assert published["published_at"] is not None
    page = await api.get(page_path)
    assert page.status_code == 200, page.text
    body = page.json()
    # Markdown rendered; raw HTML in the source never becomes markup.
    assert "<strong>silk</strong>" in body["description_html"]
    assert "<script>" not in body["description_html"]
    assert body["attributes"] == [
        {"code": fx.material["code"], "name": "Material", "values": ["Silk"]}
    ]
    assert len(body["variants"]) == 1
    listing = await api.get(f"/catalog/categories/{category_slug}")
    assert [p["id"] for p in listing.json()["products"]] == [ready["id"]]

    # A slug change on a live product leaves a 301 from the old URL.
    new_slug = _slug("carre-renamed")
    renamed = await admin.json(
        "PATCH",
        f"/products/{ready['id']}",
        json={"slug": new_slug, "expected_updated_at": published["updated_at"]},
    )
    assert renamed["path"] == f"/{category_slug}/{new_slug}"
    assert (await api.get(page_path)).status_code == 404
    redirect = await api.get(
        "/catalog/redirects", params={"path": f"/{category_slug}/{ready['slug']}"}
    )
    assert redirect.json()["to_path"] == f"/{category_slug}/{new_slug}"

    # Deleting a live product redirects its URL to the category; the chain is flattened.
    await admin.call("DELETE", f"/products/{ready['id']}", 204)
    for old in (ready["slug"], new_slug):
        hop = await api.get("/catalog/redirects", params={"path": f"/{category_slug}/{old}"})
        assert hop.json()["to_path"] == f"/{category_slug}"
    assert "catalog.product.status_changed" in await _audit(engine, ready["id"])


async def test_storefront_cache_is_invalidated_and_revalidation_queued(
    api: httpx2.AsyncClient, engine: AsyncEngine, redis_url: str
) -> None:
    admin = await _admin(api, engine)
    fx = await _fixture(admin)
    product = await _publish(admin, await _publishable(admin, fx))
    path = f"/catalog/products/{fx.category['slug']}/{product['slug']}"
    assert (await api.get(path)).json()["name"] == "Carré 90"

    redis = Redis.from_url(redis_url)
    try:
        assert await redis.exists(f"cache:product:{fx.category['slug']}/{product['slug']}")
        await admin.call(
            "PATCH",
            f"/products/{product['id']}",
            json={"name": "Carré 140", "expected_updated_at": product["updated_at"]},
        )
        assert (await api.get(path)).json()["name"] == "Carré 140"
        queued = await redis.zrange("arq:queue", 0, -1)
        assert queued, "a storefront revalidation job is queued"
        jobs = [await redis.get(f"arq:job:{job_id.decode()}") for job_id in queued]
        assert any(job and REVALIDATE_JOB.encode() in job for job in jobs)
    finally:
        await redis.aclose()


async def test_scheduled_product_goes_live_at_its_time(
    api: httpx2.AsyncClient, engine: AsyncEngine
) -> None:
    admin = await _admin(api, engine)
    fx = await _fixture(admin)
    product = await _publishable(admin, fx)
    past = await admin.error(
        "PUT",
        f"/products/{product['id']}/status",
        422,
        json={
            "status": "scheduled",
            "publish_at": "2001-01-01T00:00:00Z",
            "expected_updated_at": product["updated_at"],
        },
    )
    assert past == "publish_at_past"
    at = datetime.now(UTC) + timedelta(hours=1)
    scheduled = await admin.json(
        "PUT",
        f"/products/{product['id']}/status",
        json={
            "status": "scheduled",
            "publish_at": at.isoformat(),
            "expected_updated_at": product["updated_at"],
        },
    )
    assert scheduled["status"] == "scheduled"
    path = f"/catalog/products/{fx.category['slug']}/{product['slug']}"
    assert (await api.get(path)).status_code == 404
    # Visibility is decided at read time: once the time passes, no job is needed.
    async with engine.begin() as conn:
        await conn.execute(
            update(Product)
            .where(Product.id == uuid.UUID(str(product["id"])))
            .values(publish_at=datetime.now(UTC) - timedelta(seconds=1))
        )
    assert (await api.get(path)).status_code == 200


async def test_variant_rules(api: httpx2.AsyncClient, engine: AsyncEngine) -> None:
    admin = await _admin(api, engine)
    fx = await _fixture(admin)
    product = await _product(admin, fx)
    path = f"/products/{product['id']}/variants"
    colour = fx.colour["id"]
    sku = f"VAR-{uuid.uuid4().hex[:8].upper()}"
    missing_axis = await admin.error("POST", path, 422, json={"sku": sku, "options": []})
    assert missing_axis == "variant_axes"
    foreign_value = await admin.error(
        "POST",
        path,
        422,
        json={"sku": sku, "options": [{"attribute_id": colour, "value_id": fx.material_value()}]},
    )
    assert foreign_value == "variant_axes"
    option = [{"attribute_id": colour, "value_id": fx.colour_value(0)}]
    created = await admin.items("POST", path, 201, json={"sku": sku, "options": option})
    assert rows(created[0]["options"])[0]["value_code"] == "noir"
    duplicate = await admin.error("POST", path, 409, json={"sku": f"{sku}-B", "options": option})
    assert duplicate == "variant_duplicate"
    reused = await admin.error(
        "POST",
        path,
        409,
        json={"sku": sku, "options": [{"attribute_id": colour, "value_id": fx.colour_value(1)}]},
    )
    assert reused == "sku_taken"
    price = await admin.error(
        "PATCH",
        f"{path}/{created[0]['id']}",
        422,
        json={"compare_at_price_minor": 100, "expected_updated_at": created[0]["updated_at"]},
    )
    assert price == "compare_at_not_higher"
    # A value in use cannot be deleted; deleting the variant keeps its SKU reserved.
    in_use = await admin.error("DELETE", f"/attributes/{colour}/values/{fx.colour_value(0)}", 409)
    assert in_use == "value_in_use"
    assert await admin.items("DELETE", f"{path}/{created[0]['id']}") == []
    again = await admin.error("POST", path, 409, json={"sku": sku, "options": option})
    assert again == "sku_taken"


async def test_product_attribute_kinds_are_enforced(
    api: httpx2.AsyncClient, engine: AsyncEngine
) -> None:
    admin = await _admin(api, engine)
    fx = await _fixture(admin)
    product = await _product(admin, fx)
    path = f"/products/{product['id']}/attributes"
    material = fx.material["id"]
    two = await admin.error(
        "PUT",
        path,
        422,
        json={
            "attributes": [
                {"attribute_id": material, "value_ids": [fx.material_value()], "text": "x"}
            ]
        },
    )
    assert two == "attribute_value_mismatch"
    axis = await admin.error(
        "PUT",
        path,
        422,
        json={"attributes": [{"attribute_id": fx.colour["id"], "value_ids": [fx.colour_value(0)]}]},
    )
    assert axis == "attribute_not_in_category"
    foreign = await admin.error(
        "PUT",
        path,
        422,
        json={"attributes": [{"attribute_id": material, "value_ids": [fx.colour_value(0)]}]},
    )
    assert foreign == "attribute_value_mismatch"
    saved = await admin.items(
        "PUT",
        path,
        json={"attributes": [{"attribute_id": material, "value_ids": [fx.material_value()]}]},
    )
    assert saved[0]["labels"] == ["Silk"]


async def test_related_products(api: httpx2.AsyncClient, engine: AsyncEngine) -> None:
    admin = await _admin(api, engine)
    fx = await _fixture(admin)
    first = await _product(admin, fx)
    second = await _product(admin, fx)
    path = f"/products/{first['id']}/related"
    selfie = await admin.error("PUT", path, 422, json={"product_ids": [first["id"]]})
    assert selfie == "related_invalid"
    unknown = await admin.error("PUT", path, 422, json={"product_ids": [str(uuid.uuid4())]})
    assert unknown == "related_invalid"
    related = await admin.items("PUT", path, json={"product_ids": [second["id"]]})
    assert [r["id"] for r in related] == [second["id"]]


async def test_list_search_and_filters(api: httpx2.AsyncClient, engine: AsyncEngine) -> None:
    admin = await _admin(api, engine)
    fx = await _fixture(admin)
    marker = uuid.uuid4().hex[:8]
    product = await _product(admin, fx, name=f"Twill {marker}")
    page = await admin.json("GET", "/products", params={"q": marker})
    assert [p["id"] for p in rows(page["items"])] == [product["id"]]
    wildcard = await admin.json(
        "GET", "/products", params={"q": "%", "category_id": fx.category_id}
    )
    assert wildcard["total"] == 0  # "%" is a literal, not a wildcard
    drafts = await admin.json(
        "GET", "/products", params={"category_id": fx.category_id, "status": "draft"}
    )
    assert drafts["total"] == 1


# ================================================================ media


async def test_media_upload_validation_and_cleanup(
    api: httpx2.AsyncClient, engine: AsyncEngine, storage: MemoryStorage
) -> None:
    admin = await _admin(api, engine)
    fx = await _fixture(admin)
    product = await _product(admin, fx)
    path = f"/products/{product['id']}/media"

    async def upload(data: bytes, expect: int) -> httpx2.Response:
        return await admin.call(
            "POST",
            path,
            expect,
            params={"alt_text": "Detail"},
            content=data,
            headers={**admin.headers, "Content-Type": "image/png"},
        )

    assert (await upload(b"%PDF-1.7 not an image", 415)).json()["code"] == "image_unsupported"
    small = await upload(image_bytes(50, 50), 422)
    assert small.json()["code"] == "image_rejected"
    assert "200 pixels" in small.json()["detail"]
    assert (await upload(b"\x89PNG" + b"\0" * MAX_UPLOAD_BYTES, 413)).json()[
        "code"
    ] == "image_too_large"

    storage.fail_puts = True
    assert (await upload(image_bytes(), 502)).json()["code"] == "storage_unavailable"
    storage.fail_puts = False
    assert storage.objects == {}
    assert (await admin.json("GET", f"/products/{product['id']}"))["media"] == []

    first = (await upload(image_bytes(), 201)).json()
    second = (await upload(image_bytes(fmt="JPEG"), 201)).json()
    assert [m["position"] for m in second] == [0, 1]
    reordered = await admin.items(
        "PUT", f"{path}/order", json={"ids": [second[1]["id"], first[0]["id"]]}
    )
    assert [m["id"] for m in reordered] == [second[1]["id"], first[0]["id"]]
    remaining = await admin.items("DELETE", f"{path}/{second[1]['id']}", 200)
    assert [m["position"] for m in remaining] == [0]
    assert len(storage.objects) == 1


async def test_last_image_of_live_product_is_kept(
    api: httpx2.AsyncClient, engine: AsyncEngine
) -> None:
    admin = await _admin(api, engine)
    fx = await _fixture(admin)
    product = await _publish(admin, await _publishable(admin, fx))
    media = product["media"]
    assert isinstance(media, list)
    code = await admin.error("DELETE", f"/products/{product['id']}/media/{media[0]['id']}", 409)
    assert code == "last_image"


# ================================================================ permissions


async def test_roles_without_catalog_write_are_refused(
    api: httpx2.AsyncClient, engine: AsyncEngine
) -> None:
    support = await _admin(api, engine, "customer_support")
    assert (await support.json("GET", "/products"))["page"] == 1
    refused = await support.error(
        "POST", "/categories", 403, json={"slug": _slug("x"), "name": "X"}
    )
    assert refused == "forbidden"
    anonymous = await api.get("/admin/catalog/products")
    assert anonymous.status_code == 401


async def test_price_changes_need_pricing_permission(
    api: httpx2.AsyncClient, engine: AsyncEngine
) -> None:
    manager = await _admin(api, engine)
    fx = await _fixture(manager)
    product = await _product(manager, fx)
    # Role keys are letters and underscores only.
    role_key = "copy_editor_" + "".join(chr(97 + b % 26) for b in uuid.uuid4().bytes[:8])
    keys = {"products:read", "products:update"}
    assert keys <= PERMISSION_KEYS
    async with engine.begin() as conn:
        role_id = await conn.scalar(
            insert(Role)
            .values(key=role_key, name="Copy editor", description="Test role")
            .returning(Role.id)
        )
        permission_ids = await conn.scalars(select(Permission.id).where(Permission.key.in_(keys)))
        await conn.execute(
            insert(RolePermission),
            [{"role_id": role_id, "permission_id": p} for p in permission_ids],
        )
    editor = await _admin(api, engine, role_key)
    refused = await editor.error(
        "PATCH",
        f"/products/{product['id']}",
        403,
        json={"base_price_minor": 1, "expected_updated_at": product["updated_at"]},
    )
    assert refused == "forbidden"
    renamed = await editor.json(
        "PATCH",
        f"/products/{product['id']}",
        json={"name": "Carré 70", "expected_updated_at": product["updated_at"]},
    )
    assert renamed["base_price_minor"] == product["base_price_minor"]


# ================================================================ SEO


async def test_seo_overrides(api: httpx2.AsyncClient, engine: AsyncEngine) -> None:
    admin = await _admin(api, engine, "store_manager")
    fx = await _fixture(admin)
    product = await _publish(admin, await _publishable(admin, fx))
    other = await _publishable(admin, fx)
    media = product["media"]
    other_media = other["media"]
    assert isinstance(media, list)
    assert isinstance(other_media, list)
    path = f"/products/{product['id']}/seo"
    foreign = await admin.error("PUT", path, 422, json={"og_image_media_id": other_media[0]["id"]})
    assert foreign == "og_image_invalid"
    unsafe = await api.put(
        f"/admin/catalog{path}",
        headers=admin.headers,
        json={"canonical_url": "javascript:alert(1)"},
    )
    assert unsafe.status_code == 422
    seo = await admin.json(
        "PUT",
        path,
        json={"meta_title": "Silk carré", "og_image_media_id": media[0]["id"], "noindex": False},
    )
    assert seo["meta_title"] == "Silk carré"
    assert str(seo["og_image_url"]).startswith("https://media.test/products/")
    page = await api.get(f"/catalog/products/{fx.category['slug']}/{product['slug']}")
    assert page.json()["seo"]["meta_title"] == "Silk carré"
    cleared = await admin.json("PUT", path, json={})
    assert cleared["meta_title"] is None
