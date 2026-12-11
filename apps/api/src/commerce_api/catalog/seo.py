"""Per-entity SEO overrides. Anything left empty falls back to the entity's own name and text
on the storefront, so a row exists only once an editor has overridden something."""

import uuid
from dataclasses import dataclass
from typing import Final

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from commerce_api.catalog.common import Ctx, snapshot
from commerce_api.catalog.problems import OG_IMAGE_FOREIGN
from commerce_api.catalog.schemas import SeoIn, SeoOut
from commerce_api.db.enums import SeoEntityType
from commerce_api.db.models import ProductMedia, SeoMeta
from commerce_api.media.storage import ObjectStorage

_FIELDS: Final = ["meta_title", "meta_description", "canonical_url", "og_image_key", "noindex"]


@dataclass(frozen=True, slots=True)
class SeoTarget:
    """Whose SEO is edited, the cache tags its pages carry, and (for products) the product
    whose images may serve as the sharing image."""

    entity: SeoEntityType
    entity_id: uuid.UUID
    tags: tuple[str, ...]
    product_id: uuid.UUID | None = None


async def _row(db: AsyncSession, entity: SeoEntityType, entity_id: uuid.UUID) -> SeoMeta | None:
    return await db.scalar(
        select(SeoMeta).where(SeoMeta.entity_type == entity, SeoMeta.entity_id == entity_id)
    )


def seo_out(row: SeoMeta | None, storage: ObjectStorage) -> SeoOut:
    if row is None:
        return SeoOut(
            meta_title=None,
            meta_description=None,
            canonical_url=None,
            noindex=False,
            og_image_url=None,
        )
    return SeoOut(
        meta_title=row.meta_title,
        meta_description=row.meta_description,
        canonical_url=row.canonical_url,
        noindex=row.noindex,
        og_image_url=storage.public_url(row.og_image_key) if row.og_image_key else None,
    )


async def get_seo(
    db: AsyncSession, storage: ObjectStorage, entity: SeoEntityType, entity_id: uuid.UUID
) -> SeoOut:
    return seo_out(await _row(db, entity, entity_id), storage)


async def _og_image_key(
    db: AsyncSession, media_id: uuid.UUID | None, product_id: uuid.UUID | None
) -> str | None:
    """Only an image already in the media bucket can be the sharing image, never a URL. For a
    product it must be one of that product's own images."""
    if media_id is None:
        return None
    query = select(ProductMedia.storage_key).where(ProductMedia.id == media_id)
    if product_id is not None:
        query = query.where(ProductMedia.product_id == product_id)
    key = await db.scalar(query)
    if key is None:
        raise OG_IMAGE_FOREIGN.error()
    return key


async def set_seo(ctx: Ctx, target: SeoTarget, body: SeoIn) -> SeoOut:
    row = await _row(ctx.db, target.entity, target.entity_id)
    before = snapshot(row, _FIELDS) if row else None
    og_image_key = await _og_image_key(ctx.db, body.og_image_media_id, target.product_id)
    empty = not (
        body.meta_title
        or body.meta_description
        or body.canonical_url
        or body.noindex
        or og_image_key
    )
    if empty:
        if row is not None:
            await ctx.db.delete(row)
        row = None
    else:
        if row is None:
            row = SeoMeta(entity_type=target.entity, entity_id=target.entity_id)
            ctx.db.add(row)
        row.meta_title = body.meta_title or None
        row.meta_description = body.meta_description or None
        row.canonical_url = body.canonical_url
        row.noindex = body.noindex
        row.og_image_key = og_image_key
        await ctx.db.flush()
    ctx.record(
        "catalog.seo.updated",
        target.entity.value,
        target.entity_id,
        before=before,
        after=snapshot(row, _FIELDS) if row else None,
    )
    await ctx.commit_and_invalidate(*target.tags)
    return seo_out(row, ctx.resources.storage)


async def drop_seo(db: AsyncSession, entity: SeoEntityType, entity_id: uuid.UUID) -> None:
    """The table is polymorphic (no FK), so deleting an entity removes its row explicitly."""
    await db.execute(
        delete(SeoMeta).where(SeoMeta.entity_type == entity, SeoMeta.entity_id == entity_id)
    )
