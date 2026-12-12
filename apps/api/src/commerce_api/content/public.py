"""Published pages, journal posts and FAQs as the storefront reads them: rich text nodes, never
HTML, cached under the content tag."""

from typing import Final

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from commerce_api.catalog.cache import cached
from commerce_api.catalog.seo import get_seo
from commerce_api.catalog.text import rich_text
from commerce_api.content.problems import PAGE_NOT_FOUND
from commerce_api.content.schemas import (
    ContentSitemap,
    FaqList,
    FaqTopic,
    JournalPage,
    PostCard,
    PublicFaq,
    PublicPage,
    SitemapLink,
)
from commerce_api.content.service import CONTENT_TAG, page_url
from commerce_api.db.enums import PublishStatus, SeoEntityType
from commerce_api.db.models import CmsPage, Faq, SeoMeta
from commerce_api.marketing.public import published_collections
from commerce_api.marketing.service import MARKETING_TAG
from commerce_api.resources import Resources

JOURNAL_PAGE_SIZE: Final = 12
_TAGS: Final = [CONTENT_TAG]


async def page(db: AsyncSession, resources: Resources, path: str, *, journal: bool) -> PublicPage:
    async def load() -> PublicPage:
        row = await db.scalar(
            select(CmsPage).where(
                CmsPage.path == path,
                CmsPage.is_journal.is_(journal),
                CmsPage.deleted_at.is_(None),
                CmsPage.status == PublishStatus.PUBLISHED,
            )
        )
        if row is None or row.published_at is None:
            raise PAGE_NOT_FOUND.error()
        return PublicPage(
            url=page_url(row),
            title=row.title,
            excerpt=row.excerpt,
            body=rich_text(row.body),
            published_at=row.published_at,
            updated_at=row.updated_at,
            seo=await get_seo(db, resources.storage, SeoEntityType.CMS_PAGE, row.id),
        )

    kind = "post" if journal else "page"
    return await cached(resources.redis, f"{kind}:{path}", PublicPage, load, lambda _: _TAGS)


async def journal(db: AsyncSession, resources: Resources, number: int) -> JournalPage:
    async def load() -> JournalPage:
        where = [
            CmsPage.is_journal,
            CmsPage.deleted_at.is_(None),
            CmsPage.status == PublishStatus.PUBLISHED,
        ]
        total = await db.scalar(select(func.count()).select_from(CmsPage).where(*where)) or 0
        rows = await db.scalars(
            select(CmsPage)
            .where(*where)
            .order_by(CmsPage.published_at.desc(), CmsPage.id)
            .offset((number - 1) * JOURNAL_PAGE_SIZE)
            .limit(JOURNAL_PAGE_SIZE)
        )
        posts = [
            PostCard(url=page_url(r), title=r.title, excerpt=r.excerpt, published_at=r.published_at)
            for r in rows
            if r.published_at is not None
        ]
        return JournalPage(posts=posts, page=number, pages=max(1, -(-total // JOURNAL_PAGE_SIZE)))

    return await cached(resources.redis, f"journal:{number}", JournalPage, load, lambda _: _TAGS)


async def faqs(db: AsyncSession, resources: Resources) -> FaqList:
    async def load() -> FaqList:
        rows = await db.scalars(
            select(Faq).where(Faq.is_published).order_by(Faq.topic, Faq.position, Faq.created_at)
        )
        topics: dict[str, list[PublicFaq]] = {}
        for row in rows:
            topics.setdefault(row.topic, []).append(
                PublicFaq(question=row.question, answer=rich_text(row.answer))
            )
        return FaqList(topics=[FaqTopic(topic=t, questions=q) for t, q in topics.items()])

    return await cached(resources.redis, "faqs", FaqList, load, lambda _: _TAGS)


async def sitemap(db: AsyncSession, resources: Resources) -> ContentSitemap:
    """Published pages, posts and collections, minus any an editor marked noindex."""

    async def load() -> ContentSitemap:
        hidden = select(SeoMeta.entity_id).where(
            SeoMeta.entity_type == SeoEntityType.CMS_PAGE, SeoMeta.noindex
        )
        rows = await db.scalars(
            select(CmsPage)
            .where(
                CmsPage.deleted_at.is_(None),
                CmsPage.status == PublishStatus.PUBLISHED,
                CmsPage.id.not_in(hidden),
            )
            .order_by(CmsPage.is_journal, CmsPage.path)
        )
        links = [SitemapLink(path=page_url(r), updated_at=r.updated_at) for r in rows]
        links += [
            SitemapLink(path=path, updated_at=updated)
            for path, updated in await published_collections(db)
        ]
        return ContentSitemap(links=links)

    return await cached(
        resources.redis,
        "content-sitemap",
        ContentSitemap,
        load,
        lambda _: [CONTENT_TAG, MARKETING_TAG],
    )
