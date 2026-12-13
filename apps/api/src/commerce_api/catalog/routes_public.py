from enum import Enum
from typing import Annotated, Final

from fastapi import APIRouter, Depends, Path, Query, status

from commerce_api.auth.deps import Db, Res
from commerce_api.auth.routes_common import ERROR, Responses
from commerce_api.catalog import paths, public
from commerce_api.catalog.deps import public_read, search_limit
from commerce_api.catalog.public_schemas import (
    CategoryPage,
    HomePage,
    Navigation,
    PathStatus,
    ProductPageOut,
    RedirectOut,
    SearchPage,
    SitemapIndex,
    SitemapProducts,
)
from commerce_api.catalog.schemas import ListingQuery, ProductSlug, SearchText, Slug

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
    slug: CategorySlug, query: Annotated[ListingQuery, Query()], db: Db, resources: Res
) -> CategoryPage:
    return await public.category_page(db, resources, slug, public.Listing.of(query))


@router.get("/home", tags=_TAGS, responses=ERRORS, summary="Home page: categories, new arrivals")
async def home(db: Db, resources: Res) -> HomePage:
    return await public.home(db, resources)


@router.get(
    "/search",
    tags=_TAGS,
    responses=ERRORS,
    dependencies=[Depends(search_limit)],
    summary="Search visible products by words in their name, subtitle or description",
)
async def search(
    q: Annotated[SearchText, Query()],
    db: Db,
    resources: Res,
    page: Annotated[int, Query(ge=1, le=public.SEARCH_MAX_PAGE)] = 1,
) -> SearchPage:
    return await public.search(db, resources, q, page)


@router.get(
    "/sitemap",
    tags=_TAGS,
    responses=ERRORS,
    summary="Sitemap data: category paths and how many product pages follow",
)
async def sitemap_index(db: Db, resources: Res) -> SitemapIndex:
    return await public.sitemap_index(db, resources)


@router.get(
    "/sitemap/products",
    tags=_TAGS,
    responses=ERRORS,
    summary="Sitemap data: one page of product paths with their images",
)
async def sitemap_products(
    db: Db, resources: Res, page: Annotated[int, Query(ge=1, le=1_000)] = 1
) -> SitemapProducts:
    return await public.sitemap_products(db, resources, page)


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


@router.get(
    "/resolve",
    tags=_TAGS,
    responses=ERRORS,
    summary="Whether a storefront path is a page, has moved or does not exist",
)
async def resolve_path(path: SitePath, db: Db, resources: Res) -> PathStatus:
    return await paths.path_status(db, resources, path)
