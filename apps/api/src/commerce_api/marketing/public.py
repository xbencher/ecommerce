"""What the storefront shows from marketing: the announcement bar, the homepage arrangement
and collection pages. Cached like catalog reads, under the marketing tag (and the catalog's,
since collections show product cards).

Banners come with their schedule and the storefront decides at render time which are live,
so a banner starts and ends on time without a cache flush.
"""

import uuid
from datetime import datetime
from typing import Final

from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from commerce_api.catalog.cache import cached
from commerce_api.catalog.common import CATALOG_TAG, LISTINGS_TAG
from commerce_api.catalog.public import cards_in_order
from commerce_api.catalog.public_schemas import ProductCard
from commerce_api.db.enums import BannerPlacement, HomepageSectionKind, PublishStatus, Theme
from commerce_api.db.models import Banner, Collection, CollectionProduct, HomepageSection
from commerce_api.marketing.problems import COLLECTION_NOT_FOUND
from commerce_api.marketing.service import MARKETING_TAG
from commerce_api.media.storage import ObjectStorage
from commerce_api.resources import Resources

# A homepage collection shows its first few pieces; the collection page shows them all.
FEATURED_PRODUCTS: Final = 8
COLLECTION_PRODUCTS: Final = 200
_TAGS: Final = [MARKETING_TAG, CATALOG_TAG, LISTINGS_TAG]


class _Public(BaseModel):
    model_config = ConfigDict(frozen=True)


class BannerImageOut(_Public):
    url: str
    alt: str


class PublicBanner(_Public):
    id: uuid.UUID
    placement: BannerPlacement
    title: str
    subtitle: str | None
    cta_label: str | None
    cta_url: str | None
    theme: Theme
    image: BannerImageOut | None
    starts_at: datetime | None
    ends_at: datetime | None


class FeaturedCollection(_Public):
    slug: str
    title: str
    description: str
    path: str
    products: list[ProductCard]


class PublicSection(_Public):
    kind: HomepageSectionKind
    heading: str | None
    banner: PublicBanner | None
    collection: FeaturedCollection | None


class StorefrontContent(_Public):
    announcements: list[PublicBanner]
    # Empty when nobody has arranged the homepage: the storefront shows its default layout.
    sections: list[PublicSection]


class CollectionPage(_Public):
    slug: str
    title: str
    description: str
    path: str
    products: list[ProductCard]
    updated_at: datetime


def collection_path(slug: str) -> str:
    return f"/collections/{slug}"


def _banner(storage: ObjectStorage, banner: Banner) -> PublicBanner:
    image = None
    if banner.image_key is not None and banner.image_alt is not None:
        image = BannerImageOut(url=storage.public_url(banner.image_key), alt=banner.image_alt)
    return PublicBanner(
        id=banner.id,
        placement=banner.placement,
        title=banner.title,
        subtitle=banner.subtitle,
        cta_label=banner.cta_label,
        cta_url=banner.cta_url,
        theme=banner.theme,
        image=image,
        starts_at=banner.starts_at,
        ends_at=banner.ends_at,
    )


async def _live_banners(db: AsyncSession) -> list[Banner]:
    """Active and not yet ended (future ones included: the storefront starts them on time)."""
    return list(
        await db.scalars(
            select(Banner)
            .where(
                Banner.is_active,
                or_(Banner.ends_at.is_(None), Banner.ends_at > func.now()),
            )
            .order_by(Banner.position, Banner.created_at)
        )
    )


async def _product_ids(db: AsyncSession, collection_id: uuid.UUID, limit: int) -> list[uuid.UUID]:
    return list(
        await db.scalars(
            select(CollectionProduct.product_id)
            .where(CollectionProduct.collection_id == collection_id)
            .order_by(CollectionProduct.position)
            .limit(limit)
        )
    )


async def _featured(
    db: AsyncSession, storage: ObjectStorage, collection: Collection
) -> FeaturedCollection | None:
    # Over-fetch: some listed pieces may be hidden (draft, archived) right now.
    ids = await _product_ids(db, collection.id, FEATURED_PRODUCTS * 3)
    cards = (await cards_in_order(db, storage, ids))[:FEATURED_PRODUCTS]
    if not cards:
        return None
    return FeaturedCollection(
        slug=collection.slug,
        title=collection.title,
        description=collection.description,
        path=collection_path(collection.slug),
        products=cards,
    )


async def _sections(
    db: AsyncSession, storage: ObjectStorage, banners: dict[uuid.UUID, Banner]
) -> list[PublicSection]:
    rows = list(
        await db.scalars(
            select(HomepageSection)
            .where(HomepageSection.is_active)
            .order_by(HomepageSection.position)
        )
    )
    collection_ids = {s.collection_id for s in rows if s.collection_id is not None}
    collections = {
        c.id: c
        for c in await db.scalars(
            select(Collection).where(
                Collection.id.in_(collection_ids),
                Collection.deleted_at.is_(None),
                Collection.status == PublishStatus.PUBLISHED,
            )
        )
    }
    sections: list[PublicSection] = []
    for row in rows:
        banner = None
        featured = None
        if row.banner_id is not None:
            found = banners.get(row.banner_id)
            if found is None:
                continue
            banner = _banner(storage, found)
        if row.collection_id is not None:
            collection = collections.get(row.collection_id)
            featured = None if collection is None else await _featured(db, storage, collection)
            if featured is None:
                continue
        sections.append(
            PublicSection(kind=row.kind, heading=row.heading, banner=banner, collection=featured)
        )
    return sections


async def storefront_content(db: AsyncSession, resources: Resources) -> StorefrontContent:
    async def load() -> StorefrontContent:
        storage = resources.storage
        banners = await _live_banners(db)
        return StorefrontContent(
            announcements=[
                _banner(storage, b)
                for b in banners
                if b.placement is BannerPlacement.ANNOUNCEMENT_BAR
            ],
            sections=await _sections(db, storage, {b.id: b for b in banners}),
        )

    return await cached(
        resources.redis, "storefront-content", StorefrontContent, load, lambda _: _TAGS
    )


async def collection_page(db: AsyncSession, resources: Resources, slug: str) -> CollectionPage:
    async def load() -> CollectionPage:
        collection = await db.scalar(
            select(Collection).where(
                Collection.slug == slug,
                Collection.deleted_at.is_(None),
                Collection.status == PublishStatus.PUBLISHED,
            )
        )
        if collection is None:
            raise COLLECTION_NOT_FOUND.error()
        ids = await _product_ids(db, collection.id, COLLECTION_PRODUCTS)
        return CollectionPage(
            slug=collection.slug,
            title=collection.title,
            description=collection.description,
            path=collection_path(collection.slug),
            products=await cards_in_order(db, resources.storage, ids),
            updated_at=collection.updated_at,
        )

    return await cached(
        resources.redis, f"collection:{slug}", CollectionPage, load, lambda _: _TAGS
    )


async def published_collections(db: AsyncSession) -> list[tuple[str, datetime]]:
    """For the sitemap: every published collection's path and last change."""
    rows = await db.execute(
        select(Collection.slug, Collection.updated_at)
        .where(Collection.deleted_at.is_(None), Collection.status == PublishStatus.PUBLISHED)
        .order_by(Collection.slug)
    )
    return [(collection_path(row.slug), row.updated_at) for row in rows]
