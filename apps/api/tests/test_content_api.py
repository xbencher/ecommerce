"""CP-9 content against a real database and Redis: CMS pages, the journal, FAQs, redirects and
the content sitemap (ADR 0017)."""

import json
from collections.abc import AsyncIterator

import httpx2
import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from commerce_api.resources import Overrides
from commerce_api.settings import Settings
from tests.conftest import make_settings
from tests.shops import Caller, obj, rows
from tests.support import FakeRazorpay, MemoryStorage, Running, admin_headers
from tests.test_backoffice_api import letters


@pytest.fixture
def settings(database_url: str, redis_url: str) -> Settings:
    return make_settings(DATABASE_URL=database_url, REDIS_URL=redis_url)


@pytest.fixture
async def api(settings: Settings) -> AsyncIterator[httpx2.AsyncClient]:
    overrides = Overrides(storage=MemoryStorage(), payments=FakeRazorpay())
    async with Running(settings, overrides) as client:
        yield client


async def editor(api: httpx2.AsyncClient, engine: AsyncEngine) -> Caller:
    return Caller(api, await admin_headers(api, engine, "super_admin"))


async def test_pages_publish_as_rich_text_and_moving_one_leaves_a_redirect(
    api: httpx2.AsyncClient, engine: AsyncEngine
) -> None:
    boss = await editor(api, engine)
    path = f"/care-{letters(6)}"
    body = (
        "## Silk\n\nHand wash **cold**. <script>alert(1)</script>\n\n"
        "[Our story](/pages/about) and [bad](javascript:alert(1))"
    )
    draft = await boss.json(
        "POST", "/admin/content/pages", 201, json={"path": path, "title": "Care", "body": body}
    )
    assert draft["url"] == f"/pages{path}"
    # Drafts are not public.
    assert (await api.get(f"/content/pages{path}")).status_code == 404

    published = await boss.json(
        "PUT",
        f"/admin/content/pages/{draft['id']}",
        json={
            "value": {"path": path, "title": "Care", "body": body, "status": "published"},
            "version": draft["updated_at"],
        },
    )
    assert published["published_at"] is not None
    shown = await api.get(f"/content/pages{path}")
    assert shown.status_code == 200
    page = obj(shown.json())
    nodes = json.dumps(page["body"])
    # Raw HTML is text, never markup; unsafe links lose their href.
    assert "<script>" in nodes
    assert '"type": "heading"' in nodes
    assert '"href": "javascript' not in nodes
    assert '"href": "/pages/about"' in nodes

    moved = f"{path}-guide"
    await boss.json(
        "PUT",
        f"/admin/content/pages/{draft['id']}",
        json={
            "value": {"path": moved, "title": "Care", "body": body, "status": "published"},
            "version": published["updated_at"],
        },
    )
    hop = await api.get("/catalog/redirects", params={"path": f"/pages{path}"})
    assert hop.status_code == 200
    assert obj(hop.json())["to_path"] == f"/pages{moved}"
    # The storefront proxy gets the same answer before the page renders.
    for site_path, expected in (
        (f"/pages{path}", {"kind": "redirect", "location": f"/pages{moved}", "status_code": 301}),
        (f"/pages{moved}", {"kind": "page", "location": None, "status_code": None}),
    ):
        resolved = await api.get("/catalog/resolve", params={"path": site_path})
        assert obj(resolved.json()) == expected
    taken = await boss.error(
        "POST", "/admin/content/pages", 409, json={"path": moved, "title": "Copy"}
    )
    assert taken == "path_taken"


async def test_journal_lists_posts_and_noindex_leaves_the_sitemap(
    api: httpx2.AsyncClient, engine: AsyncEngine
) -> None:
    boss = await editor(api, engine)
    slug = f"atelier-{letters(6)}"
    post = await boss.json(
        "POST",
        "/admin/content/journal",
        201,
        json={"slug": slug, "title": "Inside the atelier", "status": "published"},
    )
    assert post["url"] == f"/journal/{slug}"
    listing = obj((await api.get("/content/journal")).json())
    assert f"/journal/{slug}" in {p["url"] for p in rows(listing["posts"])}
    assert (await api.get(f"/content/journal/{slug}")).status_code == 200
    # A journal post is not reachable as a page, nor the other way round.
    assert (await api.get(f"/content/pages/{slug}")).status_code == 404

    sitemap = obj((await api.get("/content/sitemap")).json())
    assert f"/journal/{slug}" in {link["path"] for link in rows(sitemap["links"])}
    await boss.json("PUT", f"/admin/content/journal/{post['id']}/seo", json={"noindex": True})
    sitemap = obj((await api.get("/content/sitemap")).json())
    assert f"/journal/{slug}" not in {link["path"] for link in rows(sitemap["links"])}
    seo = obj((await api.get(f"/content/journal/{slug}")).json())["seo"]
    assert obj(seo)["noindex"] is True


async def test_faqs_are_ordered_by_topic_and_only_published_ones_show(
    api: httpx2.AsyncClient, engine: AsyncEngine
) -> None:
    boss = await editor(api, engine)
    topic = f"care-{letters(6)}"
    made = [
        await boss.json(
            "POST",
            "/admin/content/faqs",
            201,
            json={"topic": topic, "question": q, "answer": "Yes, **gently**.", "is_published": p},
        )
        for q, p in (("Can I wash it?", True), ("Can I iron it?", True), ("Secret?", False))
    ]
    ids = [str(m["id"]) for m in made]
    response = await boss.call(
        "PUT", "/admin/content/faqs/order", json={"topic": topic, "ids": ids[::-1]}
    )
    reordered = rows(response.json())
    assert [f["id"] for f in reordered if f["topic"] == topic] == ids[::-1]
    mismatch = await boss.error(
        "PUT", "/admin/content/faqs/order", 422, json={"topic": topic, "ids": ids[:2]}
    )
    assert mismatch == "order_mismatch"

    public = obj((await api.get("/content/faqs")).json())
    mine = next(t for t in rows(public["topics"]) if t["topic"] == topic)
    assert [q["question"] for q in rows(mine["questions"])] == ["Can I iron it?", "Can I wash it?"]


async def test_redirects_refuse_loops_and_chains(
    api: httpx2.AsyncClient, engine: AsyncEngine
) -> None:
    boss = await editor(api, engine)
    stem = f"/old-{letters(6)}"
    first = await boss.json(
        "POST", "/admin/content/redirects", 201, json={"from_path": stem, "to_path": "/stoles"}
    )
    assert (
        await boss.error(
            "POST", "/admin/content/redirects", 422, json={"from_path": "/x", "to_path": "/x"}
        )
        == "redirect_self"
    )
    # /older -> /old would chain to /stoles: point it straight at the end instead.
    chain = await boss.error(
        "POST",
        "/admin/content/redirects",
        422,
        json={"from_path": f"{stem}er", "to_path": stem},
    )
    assert chain == "redirect_chain"
    # /stoles cannot start redirecting onwards while /old leads to it.
    into = await boss.error(
        "POST",
        "/admin/content/redirects",
        422,
        json={"from_path": "/stoles", "to_path": "/scarves"},
    )
    assert into == "redirect_into"
    assert (
        await boss.error(
            "POST", "/admin/content/redirects", 409, json={"from_path": stem, "to_path": "/a"}
        )
        == "from_taken"
    )
    for unsafe in ("javascript:alert(1)", "//evil.example", "http://plain.example"):
        await boss.call(
            "POST",
            "/admin/content/redirects",
            422,
            json={"from_path": f"{stem}-x", "to_path": unsafe},
        )

    hop = await api.get("/catalog/redirects", params={"path": stem})
    assert obj(hop.json())["to_path"] == "/stoles"
    await boss.json(
        "PUT",
        f"/admin/content/redirects/{first['id']}",
        json={
            "value": {"from_path": stem, "to_path": "/scarves", "status_code": 302},
            "version": first["updated_at"],
        },
    )
    # The cached answer was dropped with the change.
    hop = await api.get("/catalog/redirects", params={"path": stem})
    assert obj(hop.json()) == {"to_path": "/scarves", "status_code": 302}
    await boss.call("DELETE", f"/admin/content/redirects/{first['id']}", 204)
    assert (await api.get("/catalog/redirects", params={"path": stem})).status_code == 404
