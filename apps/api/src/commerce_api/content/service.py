"""Content admin: CMS pages, journal posts, FAQs and redirects (ADR 0017).

Pages and posts share one table. Bodies are Markdown, served to the storefront as typed rich
text nodes (never HTML). Moving a published page leaves a redirect behind.
"""

import uuid
from typing import Final

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from commerce_api.backoffice import Edit
from commerce_api.catalog.common import (
    REDIRECTS_TAG,
    Ctx,
    add_redirect,
    check_version,
    flush_unique,
    now,
    snapshot,
)
from commerce_api.catalog.seo import SeoTarget, drop_seo
from commerce_api.content.problems import (
    FAQ_NOT_FOUND,
    FROM_TAKEN,
    ORDER_MISMATCH,
    PAGE_NOT_FOUND,
    PATH_TAKEN,
    REDIRECT_CHAIN,
    REDIRECT_INTO,
    REDIRECT_NOT_FOUND,
    REDIRECT_SELF,
)
from commerce_api.content.schemas import (
    FaqIn,
    FaqOrder,
    FaqOut,
    PageIn,
    PageOut,
    PageSummary,
    PostIn,
    RedirectFilters,
    RedirectIn,
    RedirectRule,
)
from commerce_api.db.enums import PublishStatus, SeoEntityType
from commerce_api.db.models import CmsPage, Faq, Redirect

# Storefront responses built from pages, posts and FAQs depend on this tag.
CONTENT_TAG: Final = "content"
REDIRECT_LIST_LIMIT: Final = 500
# Audit entity id for a topic's order, which is not one row (the topic is in `after`).
TOPIC_ID: Final = uuid.UUID(int=0)
_PAGE_FIELDS: Final = ["path", "title", "excerpt", "status", "published_at", "is_journal"]
_FAQ_FIELDS: Final = ["topic", "question", "is_published", "position"]
_REDIRECT_FIELDS: Final = ["from_path", "to_path", "status_code", "is_active"]


def page_url(row: CmsPage) -> str:
    """Where the storefront serves it: posts under /journal, pages under /pages."""
    return f"/journal{row.path}" if row.is_journal else f"/pages{row.path}"


def seo_target(page_id: uuid.UUID) -> SeoTarget:
    return SeoTarget(SeoEntityType.CMS_PAGE, page_id, (CONTENT_TAG,))


# ---------------------------------------------------------------- pages and journal


def _page_out(row: CmsPage) -> PageOut:
    return PageOut(
        id=row.id,
        url=page_url(row),
        path=row.path,
        title=row.title,
        excerpt=row.excerpt,
        body=row.body,
        status=row.status,
        published_at=row.published_at,
        updated_at=row.updated_at,
    )


async def list_pages(db: AsyncSession, *, journal: bool) -> list[PageSummary]:
    rows = await db.scalars(
        select(CmsPage)
        .where(CmsPage.deleted_at.is_(None), CmsPage.is_journal.is_(journal))
        .order_by(CmsPage.published_at.desc().nulls_first(), CmsPage.path)
    )
    return [
        PageSummary(
            id=r.id,
            url=page_url(r),
            path=r.path,
            title=r.title,
            status=r.status,
            published_at=r.published_at,
            updated_at=r.updated_at,
        )
        for r in rows
    ]


async def live_page(
    db: AsyncSession, page_id: uuid.UUID, *, journal: bool, lock: bool = False
) -> CmsPage:
    query = select(CmsPage).where(
        CmsPage.id == page_id, CmsPage.deleted_at.is_(None), CmsPage.is_journal.is_(journal)
    )
    row = await db.scalar(query.with_for_update() if lock else query)
    if row is None:
        raise PAGE_NOT_FOUND.error()
    return row


async def get_page(db: AsyncSession, page_id: uuid.UUID, *, journal: bool) -> PageOut:
    return _page_out(await live_page(db, page_id, journal=journal))


def _path(body: PageIn | PostIn) -> str:
    return body.path if isinstance(body, PageIn) else f"/{body.slug}"


async def _check_path(db: AsyncSession, path: str, except_id: uuid.UUID | None = None) -> None:
    taken = select(CmsPage.id).where(CmsPage.path == path, CmsPage.deleted_at.is_(None))
    if except_id is not None:
        taken = taken.where(CmsPage.id != except_id)
    if await db.scalar(taken) is not None:
        raise PATH_TAKEN.error()


def _apply(row: CmsPage, body: PageIn | PostIn) -> None:
    row.path = _path(body)
    row.title = body.title
    row.excerpt = body.excerpt
    row.body = body.body
    row.status = body.status
    # The first publication date stays: unpublishing and republishing does not re-date a post.
    if body.status is PublishStatus.PUBLISHED and row.published_at is None:
        row.published_at = now()


async def _result(ctx: Ctx, row: CmsPage) -> PageOut:
    await ctx.commit_and_invalidate(CONTENT_TAG, REDIRECTS_TAG)
    await ctx.db.refresh(row)
    return _page_out(row)


async def create_page(ctx: Ctx, body: PageIn | PostIn) -> PageOut:
    journal = isinstance(body, PostIn)
    await _check_path(ctx.db, _path(body))
    row = CmsPage(is_journal=journal)
    _apply(row, body)
    ctx.db.add(row)
    await flush_unique(ctx.db, PATH_TAKEN)
    action = "content.post.created" if journal else "content.page.created"
    ctx.record(action, "cms_page", row.id, after=snapshot(row, _PAGE_FIELDS))
    return await _result(ctx, row)


async def update_page(ctx: Ctx, page_id: uuid.UUID, edit: Edit[PageIn] | Edit[PostIn]) -> PageOut:
    body = edit.value
    journal = isinstance(body, PostIn)
    row = await live_page(ctx.db, page_id, journal=journal, lock=True)
    check_version(row.updated_at, edit.version)
    await _check_path(ctx.db, _path(body), except_id=row.id)
    before = snapshot(row, _PAGE_FIELDS)
    old_url = page_url(row)
    was_public = row.status is PublishStatus.PUBLISHED
    _apply(row, body)
    if was_public and page_url(row) != old_url:
        # Links and search results pointing at the old address keep working.
        await add_redirect(ctx.db, old_url, page_url(row))
    await flush_unique(ctx.db, PATH_TAKEN)
    action = "content.post.updated" if journal else "content.page.updated"
    ctx.record(action, "cms_page", row.id, before=before, after=snapshot(row, _PAGE_FIELDS))
    return await _result(ctx, row)


async def delete_page(ctx: Ctx, page_id: uuid.UUID, *, journal: bool) -> None:
    row = await live_page(ctx.db, page_id, journal=journal, lock=True)
    row.deleted_at = now()
    await drop_seo(ctx.db, SeoEntityType.CMS_PAGE, row.id)
    action = "content.post.deleted" if journal else "content.page.deleted"
    ctx.record(action, "cms_page", row.id, before=snapshot(row, _PAGE_FIELDS))
    await ctx.commit_and_invalidate(CONTENT_TAG)


# ---------------------------------------------------------------- FAQs


def _faq_out(row: Faq) -> FaqOut:
    return FaqOut(
        id=row.id,
        topic=row.topic,
        question=row.question,
        answer=row.answer,
        is_published=row.is_published,
        position=row.position,
        updated_at=row.updated_at,
    )


async def list_faqs(db: AsyncSession) -> list[FaqOut]:
    rows = await db.scalars(select(Faq).order_by(Faq.topic, Faq.position, Faq.created_at))
    return [_faq_out(r) for r in rows]


async def _faq(db: AsyncSession, faq_id: uuid.UUID) -> Faq:
    row = await db.scalar(select(Faq).where(Faq.id == faq_id).with_for_update())
    if row is None:
        raise FAQ_NOT_FOUND.error()
    return row


async def _next_position(db: AsyncSession, topic: str) -> int:
    count = await db.scalar(select(func.count()).select_from(Faq).where(Faq.topic == topic))
    return count or 0


async def create_faq(ctx: Ctx, body: FaqIn) -> FaqOut:
    row = Faq(
        topic=body.topic,
        question=body.question,
        answer=body.answer,
        is_published=body.is_published,
        position=await _next_position(ctx.db, body.topic),
    )
    ctx.db.add(row)
    await ctx.db.flush()
    ctx.record("content.faq.created", "faq", row.id, after=snapshot(row, _FAQ_FIELDS))
    await ctx.commit_and_invalidate(CONTENT_TAG)
    await ctx.db.refresh(row)
    return _faq_out(row)


async def update_faq(ctx: Ctx, faq_id: uuid.UUID, edit: Edit[FaqIn]) -> FaqOut:
    row = await _faq(ctx.db, faq_id)
    check_version(row.updated_at, edit.version)
    body = edit.value
    before = snapshot(row, _FAQ_FIELDS)
    if body.topic != row.topic:
        row.position = await _next_position(ctx.db, body.topic)
    row.topic = body.topic
    row.question = body.question
    row.answer = body.answer
    row.is_published = body.is_published
    ctx.record(
        "content.faq.updated", "faq", row.id, before=before, after=snapshot(row, _FAQ_FIELDS)
    )
    await ctx.commit_and_invalidate(CONTENT_TAG)
    await ctx.db.refresh(row)
    return _faq_out(row)


async def delete_faq(ctx: Ctx, faq_id: uuid.UUID) -> None:
    row = await _faq(ctx.db, faq_id)
    ctx.record("content.faq.deleted", "faq", row.id, before=snapshot(row, _FAQ_FIELDS))
    await ctx.db.delete(row)
    await ctx.commit_and_invalidate(CONTENT_TAG)


async def reorder_faqs(ctx: Ctx, order: FaqOrder) -> list[FaqOut]:
    rows = list(await ctx.db.scalars(select(Faq).where(Faq.topic == order.topic).with_for_update()))
    by_id = {r.id: r for r in rows}
    if len(order.ids) != len(by_id) or set(order.ids) != set(by_id):
        raise ORDER_MISMATCH.error()
    for position, faq_id in enumerate(order.ids):
        by_id[faq_id].position = position
    ctx.record(
        "content.faq.reordered",
        "faq_topic",
        TOPIC_ID,
        after={"topic": order.topic, "ids": [str(i) for i in order.ids]},
    )
    await ctx.commit_and_invalidate(CONTENT_TAG)
    return await list_faqs(ctx.db)


# ---------------------------------------------------------------- redirects


def _redirect_out(row: Redirect) -> RedirectRule:
    return RedirectRule(
        id=row.id,
        from_path=row.from_path,
        to_path=row.to_path,
        status_code=row.status_code,
        is_active=row.is_active,
        hit_count=row.hit_count,
        updated_at=row.updated_at,
    )


def _escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


async def list_redirects(db: AsyncSession, filters: RedirectFilters) -> list[RedirectRule]:
    query = select(Redirect).order_by(Redirect.from_path).limit(REDIRECT_LIST_LIMIT)
    if filters.q:
        pattern = f"%{_escape_like(filters.q)}%"
        query = query.where(
            or_(
                Redirect.from_path.ilike(pattern, escape="\\"),
                Redirect.to_path.ilike(pattern, escape="\\"),
            )
        )
    return [_redirect_out(r) for r in await db.scalars(query)]


async def _check_redirect(
    db: AsyncSession, body: RedirectIn, except_id: uuid.UUID | None = None
) -> None:
    if body.from_path == body.to_path:
        raise REDIRECT_SELF.error()
    others = select(Redirect).where(Redirect.id != except_id) if except_id else select(Redirect)
    taken = await db.scalar(others.where(Redirect.from_path == body.from_path))
    if taken is not None:
        raise FROM_TAKEN.error()
    if not body.is_active:
        return
    onward = await db.scalar(others.where(Redirect.from_path == body.to_path, Redirect.is_active))
    if onward is not None:
        raise REDIRECT_CHAIN.error(path=body.to_path, target=onward.to_path)
    into = await db.scalar(
        select(func.count()).select_from(
            others.where(Redirect.to_path == body.from_path, Redirect.is_active).subquery()
        )
    )
    if into:
        raise REDIRECT_INTO.error(count=into, path=body.from_path)


async def _redirect(db: AsyncSession, redirect_id: uuid.UUID) -> Redirect:
    row = await db.scalar(select(Redirect).where(Redirect.id == redirect_id).with_for_update())
    if row is None:
        raise REDIRECT_NOT_FOUND.error()
    return row


def _apply_redirect(row: Redirect, body: RedirectIn) -> None:
    row.from_path = body.from_path
    row.to_path = body.to_path
    row.status_code = body.status_code
    row.is_active = body.is_active


async def create_redirect(ctx: Ctx, body: RedirectIn) -> RedirectRule:
    await _check_redirect(ctx.db, body)
    row = Redirect()
    _apply_redirect(row, body)
    ctx.db.add(row)
    await flush_unique(ctx.db, FROM_TAKEN)
    ctx.record(
        "content.redirect.created", "redirect", row.id, after=snapshot(row, _REDIRECT_FIELDS)
    )
    await ctx.commit_and_invalidate(REDIRECTS_TAG)
    await ctx.db.refresh(row)
    return _redirect_out(row)


async def update_redirect(ctx: Ctx, redirect_id: uuid.UUID, edit: Edit[RedirectIn]) -> RedirectRule:
    row = await _redirect(ctx.db, redirect_id)
    check_version(row.updated_at, edit.version)
    await _check_redirect(ctx.db, edit.value, except_id=row.id)
    before = snapshot(row, _REDIRECT_FIELDS)
    _apply_redirect(row, edit.value)
    await flush_unique(ctx.db, FROM_TAKEN)
    ctx.record(
        "content.redirect.updated",
        "redirect",
        row.id,
        before=before,
        after=snapshot(row, _REDIRECT_FIELDS),
    )
    await ctx.commit_and_invalidate(REDIRECTS_TAG)
    await ctx.db.refresh(row)
    return _redirect_out(row)


async def delete_redirect(ctx: Ctx, redirect_id: uuid.UUID) -> None:
    row = await _redirect(ctx.db, redirect_id)
    ctx.record(
        "content.redirect.deleted", "redirect", row.id, before=snapshot(row, _REDIRECT_FIELDS)
    )
    await ctx.db.delete(row)
    await ctx.commit_and_invalidate(REDIRECTS_TAG)
