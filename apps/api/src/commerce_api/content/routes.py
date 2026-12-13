import uuid
from enum import Enum
from typing import Annotated, Final

from fastapi import APIRouter, Depends, Path, Query, Response, status

from commerce_api.auth.deps import Db, Res, admin_ip_allowed
from commerce_api.auth.routes_common import ERROR, Responses
from commerce_api.backoffice import (
    ERRORS,
    CmsManage,
    Edit,
    JournalManage,
    RedirectsManage,
    SeoManage,
)
from commerce_api.catalog.common import Ctx
from commerce_api.catalog.deps import public_read
from commerce_api.catalog.schemas import SeoIn, SeoOut, Slug
from commerce_api.catalog.seo import get_seo, set_seo
from commerce_api.content import public, service
from commerce_api.content.schemas import (
    ContentSitemap,
    FaqIn,
    FaqList,
    FaqOrder,
    FaqOut,
    JournalPage,
    PageIn,
    PageOut,
    PageSummary,
    PostIn,
    PublicPage,
    RedirectFilters,
    RedirectIn,
    RedirectRule,
)
from commerce_api.db.enums import SeoEntityType

admin = APIRouter(prefix="/admin/content", dependencies=[Depends(admin_ip_allowed)])
storefront = APIRouter(prefix="/content", dependencies=[Depends(public_read)])

_PAGES: Final[list[str | Enum]] = ["admin-content-pages"]
_JOURNAL: Final[list[str | Enum]] = ["admin-content-journal"]
_FAQS: Final[list[str | Enum]] = ["admin-content-faqs"]
_REDIRECTS: Final[list[str | Enum]] = ["admin-content-redirects"]
_PUBLIC: Final[list[str | Enum]] = ["content"]
_PUBLIC_ERRORS: Final[Responses] = {
    status.HTTP_404_NOT_FOUND: ERROR,
    status.HTTP_429_TOO_MANY_REQUESTS: ERROR,
}
_NO_CONTENT: Final = status.HTTP_204_NO_CONTENT
# The page's path without its leading slash, as it appears after /pages/ in the URL.
PagePathParam = Annotated[
    str,
    Path(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*(/[a-z0-9]+(-[a-z0-9]+)*)*$", max_length=199),
]


async def _seo(ctx: Ctx, page_id: uuid.UUID, *, journal: bool) -> SeoOut:
    await service.live_page(ctx.db, page_id, journal=journal)
    return await get_seo(ctx.db, ctx.resources.storage, SeoEntityType.CMS_PAGE, page_id)


async def _set_seo(ctx: Ctx, page_id: uuid.UUID, body: SeoIn, *, journal: bool) -> SeoOut:
    await service.live_page(ctx.db, page_id, journal=journal)
    return await set_seo(ctx, service.seo_target(page_id), body)


# ---------------------------------------------------------------- pages


@admin.get("/pages", tags=_PAGES, responses=ERRORS, summary="All CMS pages")
async def list_pages(ctx: CmsManage) -> list[PageSummary]:
    return await service.list_pages(ctx.db, journal=False)


@admin.post("/pages", tags=_PAGES, responses=ERRORS, status_code=201, summary="Create a CMS page")
async def create_page(body: PageIn, ctx: CmsManage) -> PageOut:
    return await service.create_page(ctx, body)


@admin.get("/pages/{page_id}", tags=_PAGES, responses=ERRORS, summary="One CMS page")
async def get_page(page_id: uuid.UUID, ctx: CmsManage) -> PageOut:
    return await service.get_page(ctx.db, page_id, journal=False)


@admin.put("/pages/{page_id}", tags=_PAGES, responses=ERRORS, summary="Save a CMS page")
async def update_page(page_id: uuid.UUID, body: Edit[PageIn], ctx: CmsManage) -> PageOut:
    return await service.update_page(ctx, page_id, body)


@admin.delete(
    "/pages/{page_id}",
    tags=_PAGES,
    responses=ERRORS,
    status_code=_NO_CONTENT,
    summary="Delete a CMS page",
)
async def delete_page(page_id: uuid.UUID, ctx: CmsManage) -> Response:
    await service.delete_page(ctx, page_id, journal=False)
    return Response(status_code=_NO_CONTENT)


@admin.get("/pages/{page_id}/seo", tags=_PAGES, responses=ERRORS, summary="A page's SEO")
async def get_page_seo(page_id: uuid.UUID, ctx: SeoManage) -> SeoOut:
    return await _seo(ctx, page_id, journal=False)


@admin.put("/pages/{page_id}/seo", tags=_PAGES, responses=ERRORS, summary="Set a page's SEO")
async def set_page_seo(page_id: uuid.UUID, body: SeoIn, ctx: SeoManage) -> SeoOut:
    return await _set_seo(ctx, page_id, body, journal=False)


# ---------------------------------------------------------------- journal


@admin.get("/journal", tags=_JOURNAL, responses=ERRORS, summary="All journal posts")
async def list_posts(ctx: JournalManage) -> list[PageSummary]:
    return await service.list_pages(ctx.db, journal=True)


@admin.post("/journal", tags=_JOURNAL, responses=ERRORS, status_code=201, summary="Create a post")
async def create_post(body: PostIn, ctx: JournalManage) -> PageOut:
    return await service.create_page(ctx, body)


@admin.get("/journal/{post_id}", tags=_JOURNAL, responses=ERRORS, summary="One post")
async def get_post(post_id: uuid.UUID, ctx: JournalManage) -> PageOut:
    return await service.get_page(ctx.db, post_id, journal=True)


@admin.put("/journal/{post_id}", tags=_JOURNAL, responses=ERRORS, summary="Save a post")
async def update_post(post_id: uuid.UUID, body: Edit[PostIn], ctx: JournalManage) -> PageOut:
    return await service.update_page(ctx, post_id, body)


@admin.delete(
    "/journal/{post_id}",
    tags=_JOURNAL,
    responses=ERRORS,
    status_code=_NO_CONTENT,
    summary="Delete a post",
)
async def delete_post(post_id: uuid.UUID, ctx: JournalManage) -> Response:
    await service.delete_page(ctx, post_id, journal=True)
    return Response(status_code=_NO_CONTENT)


@admin.get("/journal/{post_id}/seo", tags=_JOURNAL, responses=ERRORS, summary="A post's SEO")
async def get_post_seo(post_id: uuid.UUID, ctx: SeoManage) -> SeoOut:
    return await _seo(ctx, post_id, journal=True)


@admin.put("/journal/{post_id}/seo", tags=_JOURNAL, responses=ERRORS, summary="Set a post's SEO")
async def set_post_seo(post_id: uuid.UUID, body: SeoIn, ctx: SeoManage) -> SeoOut:
    return await _set_seo(ctx, post_id, body, journal=True)


# ---------------------------------------------------------------- FAQs


@admin.get("/faqs", tags=_FAQS, responses=ERRORS, summary="All questions, by topic")
async def list_faqs(ctx: CmsManage) -> list[FaqOut]:
    return await service.list_faqs(ctx.db)


@admin.post("/faqs", tags=_FAQS, responses=ERRORS, status_code=201, summary="Add a question")
async def create_faq(body: FaqIn, ctx: CmsManage) -> FaqOut:
    return await service.create_faq(ctx, body)


@admin.put("/faqs/order", tags=_FAQS, responses=ERRORS, summary="Reorder a topic's questions")
async def reorder_faqs(body: FaqOrder, ctx: CmsManage) -> list[FaqOut]:
    return await service.reorder_faqs(ctx, body)


@admin.put("/faqs/{faq_id:uuid}", tags=_FAQS, responses=ERRORS, summary="Save a question")
async def update_faq(faq_id: uuid.UUID, body: Edit[FaqIn], ctx: CmsManage) -> FaqOut:
    return await service.update_faq(ctx, faq_id, body)


@admin.delete(
    "/faqs/{faq_id:uuid}",
    tags=_FAQS,
    responses=ERRORS,
    status_code=_NO_CONTENT,
    summary="Delete a question",
)
async def delete_faq(faq_id: uuid.UUID, ctx: CmsManage) -> Response:
    await service.delete_faq(ctx, faq_id)
    return Response(status_code=_NO_CONTENT)


# ---------------------------------------------------------------- redirects


@admin.get(
    "/redirects",
    tags=_REDIRECTS,
    responses=ERRORS,
    summary=f"Redirects by source path (first {service.REDIRECT_LIST_LIMIT} matches)",
)
async def list_redirects(
    filters: Annotated[RedirectFilters, Query()], ctx: RedirectsManage
) -> list[RedirectRule]:
    return await service.list_redirects(ctx.db, filters)


@admin.post(
    "/redirects", tags=_REDIRECTS, responses=ERRORS, status_code=201, summary="Add a redirect"
)
async def create_redirect(body: RedirectIn, ctx: RedirectsManage) -> RedirectRule:
    return await service.create_redirect(ctx, body)


@admin.put("/redirects/{redirect_id}", tags=_REDIRECTS, responses=ERRORS, summary="Save a redirect")
async def update_redirect(
    redirect_id: uuid.UUID, body: Edit[RedirectIn], ctx: RedirectsManage
) -> RedirectRule:
    return await service.update_redirect(ctx, redirect_id, body)


@admin.delete(
    "/redirects/{redirect_id}",
    tags=_REDIRECTS,
    responses=ERRORS,
    status_code=_NO_CONTENT,
    summary="Delete a redirect",
)
async def delete_redirect(redirect_id: uuid.UUID, ctx: RedirectsManage) -> Response:
    await service.delete_redirect(ctx, redirect_id)
    return Response(status_code=_NO_CONTENT)


# ---------------------------------------------------------------- storefront


@storefront.get(
    "/pages/{path:path}", tags=_PUBLIC, responses=_PUBLIC_ERRORS, summary="A published page"
)
async def public_page(path: PagePathParam, db: Db, resources: Res) -> PublicPage:
    return await public.page(db, resources, f"/{path}", journal=False)


@storefront.get(
    "/journal", tags=_PUBLIC, responses=_PUBLIC_ERRORS, summary="Published posts, newest first"
)
async def public_journal(
    db: Db, resources: Res, page: Annotated[int, Query(ge=1, le=500)] = 1
) -> JournalPage:
    return await public.journal(db, resources, page)


@storefront.get(
    "/journal/{slug}", tags=_PUBLIC, responses=_PUBLIC_ERRORS, summary="A published post"
)
async def public_post(slug: Annotated[Slug, Path()], db: Db, resources: Res) -> PublicPage:
    return await public.page(db, resources, f"/{slug}", journal=True)


@storefront.get("/faqs", tags=_PUBLIC, responses=_PUBLIC_ERRORS, summary="Published FAQs")
async def public_faqs(db: Db, resources: Res) -> FaqList:
    return await public.faqs(db, resources)


@storefront.get(
    "/sitemap",
    tags=_PUBLIC,
    responses=_PUBLIC_ERRORS,
    summary="Published pages, posts and collections for the sitemap",
)
async def public_sitemap(db: Db, resources: Res) -> ContentSitemap:
    return await public.sitemap(db, resources)
