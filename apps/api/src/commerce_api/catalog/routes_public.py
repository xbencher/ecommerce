from enum import Enum
from typing import Annotated, Final

from fastapi import APIRouter, Depends, Path, Query, status

from commerce_api.auth.deps import Db, Res
from commerce_api.auth.routes_common import ERROR, Responses
from commerce_api.catalog import public
from commerce_api.catalog.deps import public_read
from commerce_api.catalog.public_schemas import (
    CategoryPage,
    Navigation,
    ProductPageOut,
    RedirectOut,
)
from commerce_api.catalog.schemas import ProductSlug, Slug

router = APIRouter(prefix="/catalog", dependencies=[Depends(public_read)])

_TAGS: Final[list[str | Enum]] = ["catalog"]
ERRORS: Final[Responses] = {
    status.HTTP_404_NOT_FOUND: ERROR,
    status.HTTP_429_TOO_MANY_REQUESTS: ERROR,
}

CategorySlug = Annotated[Slug, Path()]
# Same-site path only: what the storefront received, without query string.
SitePath = Annotated[str, Query(pattern=r"^/[^/\s?#][^\s?#]*$", max_length=512)]


@router.get("/navigation", tags=_TAGS, responses=ERRORS, summary="Visible categories")
async def navigation(db: Db, resources: Res) -> Navigation:
    return await public.navigation(db, resources)


@router.get(
    "/categories/{slug}",
    tags=_TAGS,
    responses=ERRORS,
    summary="A visible category and one page of its visible products",
)
async def category_page(
    slug: CategorySlug,
    db: Db,
    resources: Res,
    page: Annotated[int, Query(ge=1, le=public.MAX_PAGE)] = 1,
) -> CategoryPage:
    return await public.category_page(db, resources, slug, page)


@router.get(
    "/products/{category_slug}/{slug}",
    tags=_TAGS,
    responses=ERRORS,
    summary="A visible product page",
)
async def product_page(
    category_slug: CategorySlug,
    slug: Annotated[ProductSlug, Path()],
    db: Db,
    resources: Res,
) -> ProductPageOut:
    return await public.product_page(db, resources, category_slug, slug)


@router.get(
    "/redirects", tags=_TAGS, responses=ERRORS, summary="Where an old storefront path moved"
)
async def resolve_redirect(path: SitePath, db: Db, resources: Res) -> RedirectOut:
    return await public.resolve_redirect(db, resources, path)
