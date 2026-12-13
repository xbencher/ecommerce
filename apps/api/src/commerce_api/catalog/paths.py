"""Path status for the storefront proxy (ADR 0019).

Storefront pages are Partially Prerendered: when a page is not cached yet, its static shell has
already been sent (200) by the time the page learns that its slug is unknown or has moved. The
storefront proxy asks here first, so the very first request gets a real 404 or redirect.

Each answer follows the same lookups the pages make (the cached page loaders and the redirect
table), so the proxy and the page cannot disagree.
"""

import re
from collections.abc import Awaitable, Callable
from typing import Final, Literal

from fastapi import status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from commerce_api.catalog import public
from commerce_api.catalog.categories import RESERVED_SLUGS
from commerce_api.catalog.public_schemas import PathStatus
from commerce_api.content import public as content
from commerce_api.db.models import Design
from commerce_api.errors import ApiError
from commerce_api.marketing import public as marketing
from commerce_api.resources import Resources

_SLUG: Final = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
_PAGE_PATH: Final = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*(/[a-z0-9]+(-[a-z0-9]+)*)*$")
_TOKEN: Final = re.compile(r"^[A-Za-z0-9_-]{43}$")
_MAX_PAGE_PATH: Final = 199
_EDITORIAL: Final = frozenset({"journal", "collections", "pages"})
_RedirectCode = Literal[301, 302, 307, 308]

PAGE: Final = PathStatus(kind="page")
MISSING: Final = PathStatus(kind="missing")


def _redirect_code(code: int) -> _RedirectCode:
    """The table's CHECK constraint allows exactly these."""
    match code:
        case 301 | 302 | 307 | 308:
            return code
        case _:
            msg = f"redirect row has status {code}"
            raise ValueError(msg)


async def _exists(load: Callable[[], Awaitable[object]]) -> bool:
    """Whether a page loader finds its page; only its 404 means "no"."""
    try:
        await load()
    except ApiError as exc:
        if exc.status_code == status.HTTP_404_NOT_FOUND:
            return False
        raise
    return True


async def _moved(db: AsyncSession, resources: Resources, old: str, suffix: str = "") -> PathStatus:
    """The redirect-table answer for `old`, or missing."""
    try:
        target = await public.resolve_redirect(db, resources, old)
    except ApiError as exc:
        if exc.status_code == status.HTTP_404_NOT_FOUND:
            return MISSING
        raise
    return PathStatus(
        kind="redirect",
        location=f"{target.to_path}{suffix}",
        status_code=_redirect_code(target.status_code),
    )


async def _category(db: AsyncSession, resources: Resources, slug: str) -> PathStatus:
    if await public.category_exists(db, slug):
        return PAGE
    return await _moved(db, resources, f"/{slug}")


async def _product(
    db: AsyncSession, resources: Resources, category: str, slug: str, suffix: str
) -> PathStatus:
    path = f"/{category}/{slug}"
    try:
        page = await public.product_page(db, resources, category, slug)
    except ApiError as exc:
        if exc.status_code != status.HTTP_404_NOT_FOUND:
            raise
        return await _moved(db, resources, path, suffix)
    if page.path != path:
        return PathStatus(kind="redirect", location=f"{page.path}{suffix}", status_code=308)
    return PAGE


async def _shared_design(db: AsyncSession, token: str) -> PathStatus:
    """Never cached: a link the owner revokes stops working at once."""
    product_id = await db.scalar(
        select(Design.product_id).where(Design.share_token == token, Design.deleted_at.is_(None))
    )
    if product_id is None:
        return MISSING
    return PAGE if await _exists(lambda: public.shown_product(db, product_id)) else MISSING


async def _editorial(
    db: AsyncSession, resources: Resources, path: str, head: str, rest: list[str]
) -> PathStatus:
    """/journal/<slug>, /collections/<slug> and /pages/<path>."""
    joined = "/".join(rest)
    if head == "pages":
        valid = len(joined) <= _MAX_PAGE_PATH and _PAGE_PATH.match(joined) is not None
    else:
        valid = len(rest) == 1 and _SLUG.match(joined) is not None
    if not valid:
        return MISSING
    if head == "journal":
        found = await _exists(lambda: content.page(db, resources, f"/{joined}", journal=True))
    elif head == "collections":
        found = await _exists(lambda: marketing.collection_page(db, resources, joined))
    else:
        found = await _exists(lambda: content.page(db, resources, f"/{joined}", journal=False))
    return PAGE if found else await _moved(db, resources, path)


async def _catalog(
    db: AsyncSession, resources: Resources, head: str, rest: list[str]
) -> PathStatus:
    """/<category>, /<category>/<product> and /<category>/<product>/customize."""
    match rest:
        case []:
            return await _category(db, resources, head) if _SLUG.match(head) else MISSING
        case [product]:
            suffix = ""
        case [product, "customize"]:
            suffix = "/customize"
        case _:
            return PAGE
    if not (_SLUG.match(head) and _SLUG.match(product)):
        return MISSING
    return await _product(db, resources, head, product, suffix)


async def path_status(db: AsyncSession, resources: Resources, path: str) -> PathStatus:
    """`page` for anything this does not model: Next.js answers unknown routes itself."""
    head, *rest = path.strip("/").split("/")
    if head == "" or (rest and rest[-1] == "opengraph-image"):
        return PAGE  # the home page; generated share images
    if not rest and head in RESERVED_SLUGS:
        return PAGE  # the site's own top-level routes (/journal, /account, ...)
    if head == "designs":
        token_ok = len(rest) == 1 and _TOKEN.match(rest[0]) is not None
        return await _shared_design(db, rest[0]) if token_ok else MISSING
    if head in _EDITORIAL:
        return await _editorial(db, resources, path, head, rest)
    if head in RESERVED_SLUGS:
        return PAGE  # below the site's own routes: not catalog paths
    return await _catalog(db, resources, head, rest)
