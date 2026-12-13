"""Product image gallery: upload, caption, link to a variant, reorder, delete.

Uploads are decoded and re-encoded on the server (see media/images.py) and stored under a
key the server chooses; the client never supplies a URL, a file name or a content type that
is trusted. Image work runs in a small thread pool so a burst of uploads cannot starve the
event loop or exhaust memory.
"""

import uuid
from dataclasses import dataclass
from typing import Final

import anyio
import structlog
from botocore.exceptions import BotoCoreError, ClientError
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from commerce_api.catalog.common import Ctx, is_visible, snapshot
from commerce_api.catalog.problems import (
    IMAGE_REJECTED,
    IMAGE_TOO_LARGE,
    IMAGE_UNSUPPORTED,
    LAST_IMAGE,
    MEDIA_LIMIT,
    MEDIA_NOT_FOUND,
    ORDER_MISMATCH,
    STORAGE_FAILED,
    VARIANT_NOT_FOUND,
)
from commerce_api.catalog.products import live_product, media_out, visibility_tags
from commerce_api.catalog.schemas import AltText, MediaOut, MediaUpdate
from commerce_api.db.enums import MediaKind
from commerce_api.db.ids import uuid7
from commerce_api.db.models import Product, ProductMedia, ProductVariant, SeoMeta
from commerce_api.media.images import (
    MAX_UPLOAD_BYTES,
    ImageRejectedError,
    ProcessedImage,
    card_rendition,
    process_image,
    sniff,
)

log = structlog.get_logger(__name__)

MAX_IMAGES_PER_PRODUCT: Final = 30
_FIELDS: Final = ["storage_key", "alt_text", "width", "height", "position", "variant_id"]
# Decoding a 40-megapixel image takes ~160 MB; two at a time bounds memory per API process.
_IMAGE_WORK: Final = anyio.CapacityLimiter(2)
STORAGE_ERRORS: Final = (BotoCoreError, ClientError, OSError)


@dataclass(frozen=True, slots=True)
class Upload:
    data: bytes
    alt_text: AltText
    variant_id: uuid.UUID | None = None


def _tags(product: Product) -> tuple[str, ...]:
    return visibility_tags(product, product.category_id) if is_visible(product) else ()


async def _check_variant(db: AsyncSession, product_id: uuid.UUID, variant_id: uuid.UUID) -> None:
    found = await db.scalar(
        select(ProductVariant.id).where(
            ProductVariant.id == variant_id,
            ProductVariant.product_id == product_id,
            ProductVariant.deleted_at.is_(None),
        )
    )
    if found is None:
        raise VARIANT_NOT_FOUND.error()


async def _image_count(db: AsyncSession, product_id: uuid.UUID) -> int:
    count = await db.scalar(select(func.count()).where(ProductMedia.product_id == product_id))
    return count or 0


async def process_upload(data: bytes) -> ProcessedImage:
    if len(data) > MAX_UPLOAD_BYTES:
        raise IMAGE_TOO_LARGE.error()
    if sniff(data) is None:
        raise IMAGE_UNSUPPORTED.error()
    try:
        return await anyio.to_thread.run_sync(process_image, data, limiter=_IMAGE_WORK)
    except ImageRejectedError as exc:
        raise IMAGE_REJECTED.error(reason=str(exc)) from exc


async def upload(ctx: Ctx, product_id: uuid.UUID, body: Upload) -> list[MediaOut]:
    # Cheap checks first; the row lock is taken only after the slow image work.
    await live_product(ctx.db, product_id)
    if body.variant_id is not None:
        await _check_variant(ctx.db, product_id, body.variant_id)
    if await _image_count(ctx.db, product_id) >= MAX_IMAGES_PER_PRODUCT:
        raise MEDIA_LIMIT.error()
    # End the read transaction: no pooled connection sits idle through decoding and the PUT.
    await ctx.db.rollback()
    image = await process_upload(body.data)

    card = await anyio.to_thread.run_sync(card_rendition, image, limiter=_IMAGE_WORK)
    key = f"products/{product_id}/{uuid7()}.{image.extension}"
    card_key = None if card is None else f"products/{product_id}/{uuid7()}-card.jpg"
    storage = ctx.resources.storage
    stored: list[str] = []
    try:
        await storage.put(key, image.data, image.content_type)
        stored.append(key)
        if card is not None and card_key is not None:
            await storage.put(card_key, card.data, card.content_type)
            stored.append(card_key)
    except STORAGE_ERRORS as exc:
        log.exception("catalog.media_store_failed", key=key)
        with anyio.CancelScope(shield=True):
            for orphan in stored:
                await _discard(storage_key=orphan, ctx=ctx)
        raise STORAGE_FAILED.error() from exc
    try:
        product = await _insert(ctx, product_id, body, (key, card_key, image))
    except BaseException:
        # Stored but never referenced (the commit did not happen): remove it, not leak it.
        with anyio.CancelScope(shield=True):
            for orphan in stored:
                await _discard(storage_key=orphan, ctx=ctx)
        raise
    await ctx.invalidate(*_tags(product))
    return await media_out(ctx.db, storage, product.id)


async def _insert(
    ctx: Ctx, product_id: uuid.UUID, body: Upload, stored: tuple[str, str | None, ProcessedImage]
) -> Product:
    """Record the stored image under the product's row lock, re-checking the limit that two
    concurrent uploads could otherwise both pass."""
    key, card_key, image = stored
    product = await live_product(ctx.db, product_id, lock=True)
    count = await _image_count(ctx.db, product.id)
    if count >= MAX_IMAGES_PER_PRODUCT:
        raise MEDIA_LIMIT.error()
    media = ProductMedia(
        product_id=product.id,
        variant_id=body.variant_id,
        kind=MediaKind.IMAGE,
        storage_key=key,
        card_key=card_key,
        alt_text=body.alt_text,
        width=image.width,
        height=image.height,
        position=count,
    )
    ctx.db.add(media)
    await ctx.db.flush()
    ctx.record("catalog.media.uploaded", "product_media", media.id, after=snapshot(media, _FIELDS))
    await ctx.db.commit()
    return product


async def _discard(*, storage_key: str, ctx: Ctx) -> None:
    try:
        await ctx.resources.storage.delete(storage_key)
    except STORAGE_ERRORS:
        log.exception("catalog.media_discard_failed", key=storage_key)


async def _media(db: AsyncSession, product_id: uuid.UUID, media_id: uuid.UUID) -> ProductMedia:
    media = await db.scalar(
        select(ProductMedia)
        .where(ProductMedia.id == media_id, ProductMedia.product_id == product_id)
        .with_for_update()
    )
    if media is None:
        raise MEDIA_NOT_FOUND.error()
    return media


async def update_media(
    ctx: Ctx, product_id: uuid.UUID, media_id: uuid.UUID, body: MediaUpdate
) -> list[MediaOut]:
    product = await live_product(ctx.db, product_id)
    media = await _media(ctx.db, product.id, media_id)
    before = snapshot(media, _FIELDS)
    if body.alt_text is not None:
        media.alt_text = body.alt_text
    if body.clear_variant:
        media.variant_id = None
    elif body.variant_id is not None:
        await _check_variant(ctx.db, product.id, body.variant_id)
        media.variant_id = body.variant_id
    await ctx.db.flush()
    ctx.record(
        "catalog.media.updated",
        "product_media",
        media.id,
        before=before,
        after=snapshot(media, _FIELDS),
    )
    await ctx.commit_and_invalidate(*_tags(product))
    return await media_out(ctx.db, ctx.resources.storage, product.id)


async def reorder_media(ctx: Ctx, product_id: uuid.UUID, ids: list[uuid.UUID]) -> list[MediaOut]:
    """The first image is the product's cover on listings."""
    product = await live_product(ctx.db, product_id, lock=True)
    items = list(
        await ctx.db.scalars(select(ProductMedia).where(ProductMedia.product_id == product.id))
    )
    if len(ids) != len(set(ids)) or set(ids) != {m.id for m in items}:
        raise ORDER_MISMATCH.error()
    position = {media_id: index for index, media_id in enumerate(ids)}
    for media in items:
        media.position = position[media.id]
    ctx.record(
        "catalog.media.reordered", "product", product.id, after={"order": [str(i) for i in ids]}
    )
    await ctx.commit_and_invalidate(*_tags(product))
    return await media_out(ctx.db, ctx.resources.storage, product.id)


async def delete_media(ctx: Ctx, product_id: uuid.UUID, media_id: uuid.UUID) -> list[MediaOut]:
    """The row goes first, then the object: a failed object delete leaves an unreferenced
    file (logged), never a broken image on the storefront."""
    product = await live_product(ctx.db, product_id, lock=True)
    media = await _media(ctx.db, product.id, media_id)
    if is_visible(product) and await _image_count(ctx.db, product.id) <= 1:
        raise LAST_IMAGE.error()
    key, card_key = media.storage_key, media.card_key
    await ctx.db.execute(
        update(SeoMeta).where(SeoMeta.og_image_key == key).values(og_image_key=None)
    )
    ctx.record("catalog.media.deleted", "product_media", media.id, before=snapshot(media, _FIELDS))
    await ctx.db.delete(media)
    # Close the gap so positions stay 0..n-1.
    await ctx.db.execute(
        update(ProductMedia)
        .where(ProductMedia.product_id == product.id, ProductMedia.position > media.position)
        .values(position=ProductMedia.position - 1)
    )
    await ctx.commit_and_invalidate(*_tags(product))
    await _discard(storage_key=key, ctx=ctx)
    if card_key is not None:
        await _discard(storage_key=card_key, ctx=ctx)
    return await media_out(ctx.db, ctx.resources.storage, product.id)
