"""Shared test scaffolding: a caller wrapper over the API client, JSON narrowing, and a
published, customisable product with a configured customizer (used by the customisation and
checkout suites)."""

import secrets
import uuid
from dataclasses import dataclass
from typing import TypedDict, Unpack

import httpx2
from sqlalchemy import insert
from sqlalchemy.ext.asyncio import AsyncEngine

from commerce_api.customization.owner import GUEST_HEADER
from commerce_api.db.enums import ProductStatus
from commerce_api.db.models import Category, Product
from tests.support import admin_headers, image_bytes

JsonDict = dict[str, object]

BASE_PRICE = 1_000_000
LEAD_DAYS = 7
GOLD_EXTRA = 50_000
MONOGRAM_PRICE = 150_000
MONOGRAM_DAYS = 2
ARTWORK_PRICE = 250_000
ARTWORK_DAYS = 3
CHEST = {
    "id": "chest",
    "label": "Chest",
    "side": "front",
    "x": 0.25,
    "y": 0.2,
    "width": 0.5,
    "height": 0.4,
    "methods": ["print", "embroidery"],
    "width_mm": 200,
}


class Send(TypedDict, total=False):
    json: object
    content: bytes
    params: dict[str, str]
    headers: dict[str, str]


def obj(value: object) -> JsonDict:
    """Narrow a JSON object."""
    assert isinstance(value, dict)
    return {str(k): v for k, v in value.items()}


def rows(value: object) -> list[JsonDict]:
    """Narrow a JSON array of objects."""
    assert isinstance(value, list)
    return [obj(item) for item in value]


def guest() -> dict[str, str]:
    """A fresh guest session, as the storefront server forwards it."""
    return {GUEST_HEADER: secrets.token_urlsafe(32)}


@dataclass
class Caller:
    """One party's view of the API: an admin, a customer or a guest."""

    api: httpx2.AsyncClient
    headers: dict[str, str]
    prefix: str = ""

    async def call(
        self, method: str, path: str, expect: int = 200, **kwargs: Unpack[Send]
    ) -> httpx2.Response:
        response = await self.api.request(
            method,
            f"{self.prefix}{path}",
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
        return obj((await self.call(method, path, expect, **kwargs)).json())

    async def items(self, path: str) -> list[JsonDict]:
        return rows((await self.call("GET", path)).json())

    async def error(self, method: str, path: str, expect: int, **kwargs: Unpack[Send]) -> str:
        return str((await self.json(method, path, expect, **kwargs))["code"])


def unique_slug(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


@dataclass
class Shop:
    """A published, made-to-order product and the builder that customises it."""

    product_id: str
    category_slug: str
    slug: str
    builder: Caller

    @property
    def path(self) -> str:
        return f"/customization/products/{self.category_slug}/{self.slug}"


async def made_to_order_product(engine: AsyncEngine) -> tuple[str, str, str]:
    category_slug, slug = unique_slug("shawls"), unique_slug("pashmina")
    async with engine.begin() as conn:
        category_id = await conn.scalar(
            insert(Category).values(slug=category_slug, name="Shawls").returning(Category.id)
        )
        product_id = await conn.scalar(
            insert(Product)
            .values(
                category_id=category_id,
                slug=slug,
                name="Pashmina shawl",
                status=ProductStatus.PUBLISHED,
                base_price_minor=BASE_PRICE,
                is_ready_stock=False,
                is_customizable=True,
                lead_time_days=LEAD_DAYS,
            )
            .returning(Product.id)
        )
    return str(product_id), category_slug, slug


async def builder_for(api: httpx2.AsyncClient, engine: AsyncEngine, role: str) -> Caller:
    return Caller(api, await admin_headers(api, engine, role))


async def bare_shop(api: httpx2.AsyncClient, engine: AsyncEngine) -> Shop:
    product_id, category_slug, slug = await made_to_order_product(engine)
    builder = await builder_for(api, engine, "catalog_manager")
    builder.prefix = f"/admin/catalog/products/{product_id}/customization"
    return Shop(product_id, category_slug, slug, builder)


def option_of(state: JsonDict, code: str) -> JsonDict:
    template = obj(state["template"])
    return next(o for o in rows(template["options"]) if o["code"] == code)


def stamp_of(state: JsonDict) -> str:
    return str(obj(state["template"])["updated_at"])


async def customizable_shop(
    api: httpx2.AsyncClient, engine: AsyncEngine, *, with_artwork: bool = True
) -> Shop:
    """Front mockup, one chest zone, a required thread colour, a monogram and (optionally) an
    artwork image, enabled."""
    shop = await bare_shop(api, engine)
    b = shop.builder
    state = await b.json("POST", "/mockups/front", content=image_bytes(800, 1000))
    state = await b.json("PUT", "", json={"zones": [CHEST], "expected_updated_at": stamp_of(state)})
    state = await b.json(
        "POST",
        "/options",
        json={"kind": "color", "code": "thread", "label": "Thread colour", "is_required": True},
    )
    thread = str(option_of(state, "thread")["id"])
    await b.json(
        "POST",
        f"/options/{thread}/values",
        json={
            "code": "gold",
            "label": "Gold",
            "hex_color": "#C9A227",
            "price_modifier_minor": GOLD_EXTRA,
        },
    )
    await b.json(
        "POST",
        f"/options/{thread}/values",
        json={"code": "ivory", "label": "Ivory", "hex_color": "#F4EFE6"},
    )
    state = await b.json(
        "POST",
        "/options",
        json={
            "kind": "text",
            "code": "monogram",
            "label": "Monogram",
            "rules": {
                "text": {
                    "zone_ids": ["chest"],
                    "max_length": 3,
                    "charset": "monogram",
                    "uppercase": True,
                }
            },
            "price_modifier_minor": MONOGRAM_PRICE,
            "lead_time_modifier_days": MONOGRAM_DAYS,
        },
    )
    if with_artwork:
        state = await b.json(
            "POST",
            "/options",
            json={
                "kind": "image",
                "code": "artwork",
                "label": "Your artwork",
                "rules": {"image": {"zone_ids": ["chest"]}},
                "price_modifier_minor": ARTWORK_PRICE,
                "lead_time_modifier_days": ARTWORK_DAYS,
            },
        )
    await b.json("PUT", "", json={"is_enabled": True, "expected_updated_at": stamp_of(state)})
    return shop


def design_spec(*selections: JsonDict) -> JsonDict:
    return {"version": 1, "selections": list(selections)}


GOLD: JsonDict = {"kind": "color", "option": "thread", "value": "gold"}


def monogram_text(text: str) -> JsonDict:
    return {"kind": "text", "option": "monogram", "zone": "chest", "text": text}


def artwork_image(upload_id: str, scale: float = 1.0) -> JsonDict:
    return {
        "kind": "image",
        "option": "artwork",
        "zone": "chest",
        "upload_id": upload_id,
        "placement": {"scale": scale},
    }


async def upload_image(owner: Caller, shop: Shop, data: bytes, expect: int = 201) -> JsonDict:
    return await owner.json(
        "POST",
        "/customization/uploads",
        expect,
        params={"product_id": shop.product_id},
        content=data,
        headers={"content-type": "image/png"},
    )
