"""What the store keeps in object storage, and for how long (ADR 0020).

Three daily sweeps, each database-first: a row stops pointing at an object (and is committed)
before the object is deleted, so a failed delete only ever leaves an unreferenced file, which
the orphan sweep removes on a later run. Nothing a live row points at is ever deleted.

- Unsaved uploads: a customer image no saved design and no order uses, 30 days after upload.
- Order files: a print bundle 180 days after its order closed; its proof after three years
  (the limitation period for a claim about the order).
- Orphans: an object under a known prefix that no row points at, two days after it was
  written (time for an in-flight upload to commit its row).
"""

from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Final, Protocol

import structlog
from botocore.exceptions import BotoCoreError, ClientError
from sqlalchemy import ColumnElement, Select, String, cast, exists, func, select, union_all
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute

from commerce_api.db.enums import OrderStatus
from commerce_api.db.models import (
    Banner,
    CustomerUpload,
    CustomizationOptionValue,
    CustomizationTemplate,
    Design,
    DesignReview,
    Order,
    OrderItem,
    ProductMedia,
    SeoMeta,
)

log = structlog.get_logger(__name__)

UNSAVED_UPLOAD_AGE: Final = timedelta(days=30)
PRINT_FILE_AGE: Final = timedelta(days=180)
PROOF_AGE: Final = timedelta(days=3 * 365)
ORPHAN_GRACE: Final = timedelta(days=2)
BATCH: Final = 200
CLOSED: Final = (
    OrderStatus.DELIVERED,
    OrderStatus.CANCELLED,
    OrderStatus.RETURNED,
    OrderStatus.REFUNDED,
)
_STORAGE_ERRORS: Final = (BotoCoreError, ClientError)


class SweptBucket(Protocol):
    async def delete(self, key: str) -> None: ...

    def pages(self, prefix: str, before: datetime) -> AsyncIterator[list[str]]: ...


@dataclass(frozen=True, slots=True)
class Reference:
    """A column holding object keys, and which of its rows still count as using them."""

    column: InstrumentedAttribute[str] | InstrumentedAttribute[str | None]
    live: ColumnElement[bool] | None = None


@dataclass(frozen=True, slots=True)
class BucketPlan:
    # Only keys under these prefixes are ever swept; anything else (seed files) is left alone.
    prefixes: tuple[str, ...]
    references: tuple[Reference, ...]


MEDIA: Final = BucketPlan(
    prefixes=("products/", "banners/", "customization/"),
    references=(
        Reference(ProductMedia.storage_key),
        Reference(ProductMedia.card_key),
        Reference(SeoMeta.og_image_key),
        Reference(Banner.image_key),
        Reference(CustomizationTemplate.mockup_front_key),
        Reference(CustomizationTemplate.mockup_back_key),
        Reference(CustomizationOptionValue.swatch_image_key),
    ),
)
UPLOADS: Final = BucketPlan(
    prefixes=("uploads/", "proofs/", "print/"),
    references=(
        Reference(CustomerUpload.storage_key, CustomerUpload.deleted_at.is_(None)),
        Reference(CustomerUpload.preview_key, CustomerUpload.deleted_at.is_(None)),
        Reference(DesignReview.proof_key),
        Reference(DesignReview.print_file_key),
        Reference(Design.preview_key),
    ),
)


async def _delete(bucket: SweptBucket, keys: Sequence[str], event: str) -> int:
    removed = 0
    for key in keys:
        try:
            await bucket.delete(key)
        except _STORAGE_ERRORS:
            # The row no longer points at it: the orphan sweep retries.
            log.exception("retention.delete_failed", key=key, sweep=event)
            continue
        removed += 1
    return removed


# ---------------------------------------------------------------- unsaved uploads


def _used_by(upload_id: ColumnElement[str]) -> ColumnElement[bool]:
    """A live saved design, or any order line, names this upload in its spec."""
    selection = func.jsonb_build_object(
        "selections", func.jsonb_build_array(func.jsonb_build_object("upload_id", upload_id))
    )
    in_design = exists().where(Design.deleted_at.is_(None), Design.spec.op("@>")(selection))
    in_order = exists().where(OrderItem.design_spec.op("@>")(selection))
    return in_design | in_order


async def sweep_unsaved_uploads(db: AsyncSession, bucket: SweptBucket, now: datetime) -> int:
    uploads = list(
        await db.scalars(
            select(CustomerUpload)
            .where(
                CustomerUpload.deleted_at.is_(None),
                CustomerUpload.created_at < now - UNSAVED_UPLOAD_AGE,
                ~_used_by(cast(CustomerUpload.id, String)),
            )
            .order_by(CustomerUpload.created_at)
            .limit(BATCH)
            .with_for_update(skip_locked=True)
        )
    )
    keys: list[str] = []
    for upload in uploads:
        upload.deleted_at = now
        keys += [upload.storage_key, upload.preview_key]
    await db.commit()
    removed = await _delete(bucket, keys, "unsaved_uploads")
    if uploads:
        log.info("retention.uploads_removed", uploads=len(uploads), objects=removed)
    return len(uploads)


# ---------------------------------------------------------------- order files


def _closed_before(cutoff: datetime) -> Select[DesignReview]:
    # An order's updated_at moves on every change, so it is never earlier than its closing:
    # the age is measured from at least as late as the close, never earlier.
    return (
        select(DesignReview)
        .join(Order, Order.id == DesignReview.order_id)
        .where(Order.status.in_(CLOSED), Order.updated_at < cutoff)
    )


async def sweep_order_files(db: AsyncSession, bucket: SweptBucket, now: datetime) -> int:
    prints = list(
        await db.scalars(
            _closed_before(now - PRINT_FILE_AGE)
            .where(DesignReview.print_file_key.is_not(None))
            .limit(BATCH)
            .with_for_update(of=DesignReview, skip_locked=True)
        )
    )
    proofs = list(
        await db.scalars(
            _closed_before(now - PROOF_AGE)
            .where(DesignReview.proof_key.is_not(None))
            .limit(BATCH)
            .with_for_update(of=DesignReview, skip_locked=True)
        )
    )
    keys: list[str] = []
    for review in prints:
        if review.print_file_key is not None:
            keys.append(review.print_file_key)
        review.print_file_key, review.print_file_purged_at = None, now
    for review in proofs:
        if review.proof_key is not None:
            keys.append(review.proof_key)
        review.proof_key, review.proof_purged_at = None, now
    await db.commit()
    removed = await _delete(bucket, keys, "order_files")
    if keys:
        log.info("retention.order_files_removed", prints=len(prints), proofs=len(proofs))
    return removed


# ---------------------------------------------------------------- orphans


async def _referenced(db: AsyncSession, plan: BucketPlan, keys: list[str]) -> set[str]:
    queries = []
    for ref in plan.references:
        query = select(ref.column.label("key")).where(ref.column.in_(keys))
        if ref.live is not None:
            query = query.where(ref.live)
        queries.append(query)
    rows = await db.scalars(select(union_all(*queries).subquery().c.key))
    return {key for key in rows if key is not None}


async def sweep_orphans(
    db: AsyncSession, bucket: SweptBucket, plan: BucketPlan, now: datetime
) -> int:
    removed = 0
    for prefix in plan.prefixes:
        async for page in bucket.pages(prefix, now - ORPHAN_GRACE):
            if not page:
                continue
            used = await _referenced(db, plan, page)
            # Read-only: end the snapshot so no connection idles through the deletes.
            await db.rollback()
            orphans = [key for key in page if key not in used]
            removed += await _delete(bucket, orphans, "orphans")
    if removed:
        log.info("retention.orphans_removed", objects=removed, prefixes=list(plan.prefixes))
    return removed
