"""Backfill JPEG share-card copies for WebP product photos uploaded before copies were made
at upload (ADR 0020). New uploads get theirs in `gallery.upload`."""

import uuid
from dataclasses import dataclass
from typing import Final, Protocol

import anyio
import structlog
from botocore.exceptions import BotoCoreError, ClientError
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from commerce_api.catalog.common import is_visible
from commerce_api.catalog.products import visibility_tags
from commerce_api.db.ids import uuid7
from commerce_api.db.models import Product, ProductMedia
from commerce_api.media.images import (
    MAX_UPLOAD_BYTES,
    ImageRejectedError,
    card_rendition,
    process_image,
)

log = structlog.get_logger(__name__)

BATCH: Final = 10
_IMAGE_WORK: Final = anyio.CapacityLimiter(1)
_STORAGE_ERRORS: Final = (BotoCoreError, ClientError)


class MediaBucket(Protocol):
    async def get(self, key: str, max_bytes: int) -> bytes: ...

    async def put_public(self, key: str, body: bytes, content_type: str) -> None: ...


@dataclass(frozen=True, slots=True)
class _Photo:
    id: uuid.UUID
    product_id: uuid.UUID
    storage_key: str


async def _card_for(bucket: MediaBucket, media: _Photo) -> str | None:
    """Draw and store one copy; None when the photo cannot be read (logged, left as is)."""
    try:
        data = await bucket.get(media.storage_key, MAX_UPLOAD_BYTES)
        image = await anyio.to_thread.run_sync(process_image, data, limiter=_IMAGE_WORK)
        card = await anyio.to_thread.run_sync(card_rendition, image, limiter=_IMAGE_WORK)
    except (*_STORAGE_ERRORS, ValueError, ImageRejectedError):
        log.exception("catalog.card_backfill_failed", media_id=str(media.id))
        return None
    if card is None:
        return None
    key = f"products/{media.product_id}/{uuid7()}-card.jpg"
    try:
        await bucket.put_public(key, card.data, card.content_type)
    except _STORAGE_ERRORS:
        log.exception("catalog.card_backfill_failed", media_id=str(media.id))
        return None
    return key


async def backfill_cards(db: AsyncSession, bucket: MediaBucket) -> set[str]:
    """Copies for up to BATCH WebP photos; the cache tags of the products that changed."""
    found = await db.execute(
        select(ProductMedia.id, ProductMedia.product_id, ProductMedia.storage_key)
        .where(ProductMedia.card_key.is_(None), ProductMedia.storage_key.endswith(".webp"))
        # Random, so a photo that keeps failing cannot hold up the rest.
        .order_by(func.random())
        .limit(BATCH)
    )
    pending = [_Photo(id=i, product_id=p, storage_key=k) for i, p, k in found.all()]
    # End the read: no connection idles through the downloads and image work.
    await db.rollback()
    tags: set[str] = set()
    for media in pending:
        key = await _card_for(bucket, media)
        if key is None:
            continue
        # Only if the photo is still there and still has no copy; otherwise the new copy is
        # unreferenced and the orphan sweep removes it.
        done = await db.scalar(
            update(ProductMedia)
            .where(
                ProductMedia.id == media.id,
                ProductMedia.storage_key == media.storage_key,
                ProductMedia.card_key.is_(None),
            )
            .values(card_key=key)
            .returning(ProductMedia.id)
        )
        await db.commit()
        if done is None:
            continue
        product = await db.get(Product, media.product_id)
        if product is not None and is_visible(product):
            tags.update(visibility_tags(product, product.category_id))
    if pending:
        log.info("catalog.cards_backfilled", tried=len(pending), products=len(tags))
    return tags
