"""Background rendering (run by the worker): proofs for the design queue and the print-ready
bundle once a design is approved.

Each job claims one design at a time with FOR UPDATE SKIP LOCKED, so several workers never draw
the same design, and a staff action on it waits only for that one render. A design that cannot
be drawn (unreadable or oversized artwork) records why, and the atelier sees it in the queue; a
storage outage leaves the design untouched for the next run.
"""

import asyncio
import io
import zipfile
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Final, Protocol

import structlog
from botocore.exceptions import BotoCoreError, ClientError
from PIL import Image
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from commerce_api.customization.uploads import ABSOLUTE_MAX_BYTES
from commerce_api.db.enums import DesignReviewAction, DesignReviewStatus, ReviewParty
from commerce_api.db.ids import uuid7
from commerce_api.db.models import DesignReview, DesignReviewEvent, Order, OrderItem
from commerce_api.media.images import MAX_UPLOAD_BYTES
from commerce_api.orders import production
from commerce_api.orders.production import ProductionSpec
from commerce_api.production.pdf import SpecSheet, spec_sheet_pdf
from commerce_api.production.render import (
    ARTWORK_MISSING,
    IMAGE_TOO_LARGE,
    Assets,
    RenderError,
    open_image,
    print_artwork,
    proof_images,
    proof_jpeg,
)

log = structlog.get_logger(__name__)

S = DesignReviewStatus
_NEEDS_PROOF: Final = (S.AWAITING_REVIEW, S.CHANGES_REQUESTED)
NOT_CUSTOMISED: Final = "not_customised"
_STORAGE_ERRORS: Final = (BotoCoreError, ClientError)
_MISSING: Final = frozenset({"404", "NoSuchKey", "NotFound"})


class Bucket(Protocol):
    """What rendering needs from object storage (S3Bucket in the worker)."""

    async def get(self, key: str, max_bytes: int) -> bytes: ...

    async def put(self, key: str, body: bytes, content_type: str) -> None: ...


@dataclass(frozen=True, slots=True)
class Buckets:
    # Catalog media: mockups and material textures.
    media: Bucket
    # Private bucket: customer uploads in, proofs and print bundles out.
    uploads: Bucket


@dataclass(frozen=True, slots=True)
class _Claimed:
    review: DesignReview
    order: Order
    item: OrderItem
    spec: ProductionSpec | None


async def _claim(db: AsyncSession, *, print_file: bool) -> _Claimed | None:
    query = select(DesignReview).where(DesignReview.render_error.is_(None))
    if print_file:
        query = query.where(
            DesignReview.status == S.APPROVED,
            DesignReview.print_file_key.is_(None),
            DesignReview.print_file_purged_at.is_(None),
        )
    else:
        query = query.where(DesignReview.status.in_(_NEEDS_PROOF), DesignReview.proof_key.is_(None))
    review = await db.scalar(
        query.order_by(DesignReview.created_at).limit(1).with_for_update(skip_locked=True)
    )
    if review is None:
        return None
    order = await db.get_one(Order, review.order_id)
    item = await db.get_one(OrderItem, review.order_item_id)
    return _Claimed(review=review, order=order, item=item, spec=production.parse(item.snapshot))


async def _assets(buckets: Buckets, spec: ProductionSpec) -> Assets:
    async def picture(bucket: Bucket, key: str, limit: int) -> Image.Image:
        try:
            data = await bucket.get(key, limit)
        except ValueError as exc:
            raise RenderError(IMAGE_TOO_LARGE) from exc
        except ClientError as exc:
            # A missing object will not appear by retrying; anything else is an outage.
            if exc.response.get("Error", {}).get("Code") in _MISSING:
                raise RenderError(ARTWORK_MISSING) from exc
            raise
        return await asyncio.to_thread(open_image, data)

    front = await picture(buckets.media, spec.mockup_front_key, MAX_UPLOAD_BYTES)
    back = (
        None
        if spec.mockup_back_key is None
        else await picture(buckets.media, spec.mockup_back_key, MAX_UPLOAD_BYTES)
    )
    texture = (
        None
        if spec.texture_key is None
        else await picture(buckets.media, spec.texture_key, MAX_UPLOAD_BYTES)
    )
    pictures = {
        str(art.upload_id): await picture(buckets.uploads, art.storage_key, ABSOLUTE_MAX_BYTES)
        for art in spec.artworks
    }
    return Assets(front=front, back=back, texture=texture, pictures=pictures)


def _failed(claimed: _Claimed, code: str) -> None:
    claimed.review.render_error = code
    log.warning("production.render_failed", review=str(claimed.review.id), code=code)


async def _one_proof(db: AsyncSession, buckets: Buckets) -> bool:
    claimed = await _claim(db, print_file=False)
    if claimed is None:
        return False
    if claimed.spec is None:
        _failed(claimed, NOT_CUSTOMISED)
        await db.commit()
        return True
    try:
        assets = await _assets(buckets, claimed.spec)
        jpeg = await asyncio.to_thread(proof_jpeg, proof_images(claimed.spec, assets))
    except RenderError as exc:
        _failed(claimed, exc.code)
        await db.commit()
        return True
    key = f"proofs/{claimed.order.id}/{claimed.review.id}/{uuid7()}.jpg"
    await buckets.uploads.put(key, jpeg, "image/jpeg")
    claimed.review.proof_key = key
    claimed.review.proof_rendered_at = datetime.now(UTC)
    await db.commit()
    log.info("production.proof_rendered", review=str(claimed.review.id))
    return True


async def _sheet_facts(db: AsyncSession, review: DesignReview) -> tuple[datetime | None, list[str]]:
    events = list(
        await db.scalars(
            select(DesignReviewEvent)
            .where(DesignReviewEvent.review_id == review.id)
            .order_by(DesignReviewEvent.created_at, DesignReviewEvent.id)
        )
    )
    approved = [
        e.created_at
        for e in events
        if e.action is DesignReviewAction.APPROVED and e.party is ReviewParty.CUSTOMER
    ]
    notes = [
        e.message
        for e in events
        if e.message
        and e.party is not ReviewParty.SYSTEM
        and e.action in {DesignReviewAction.MESSAGE, DesignReviewAction.CHANGES_REQUESTED}
    ]
    return (approved[-1] if approved else None), notes


def _bundle(
    claimed: _Claimed,
    spec: ProductionSpec,
    assets: Assets,
    facts: tuple[datetime | None, list[str]],
) -> bytes:
    """The print-ready ZIP: spec sheet, the approved proof, one transparent PNG per zone."""
    used = {a.zone for a in spec.artworks} | {t.zone for t in spec.lettering}
    files = {zone.id: f"artwork-{zone.id}.png" for zone in spec.zones if zone.id in used}
    proofs = proof_images(spec, assets)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        for zone in spec.zones:
            if zone.id in files:
                archive.writestr(
                    files[zone.id], print_artwork(spec, zone, assets.pictures), zipfile.ZIP_STORED
                )
        archive.writestr("proof.jpg", proof_jpeg(proofs), zipfile.ZIP_STORED)
        sheet = SpecSheet(
            order_number=claimed.order.number,
            sku=claimed.item.sku,
            product_name=claimed.item.product_name,
            variant_label=claimed.item.variant_label,
            quantity=claimed.item.quantity,
            proof_revision=claimed.review.proof_revision,
            approved_at=facts[0],
            spec=spec,
            notes=facts[1],
            proofs=proofs,
            artwork_files=files,
        )
        archive.writestr("spec-sheet.pdf", spec_sheet_pdf(sheet), zipfile.ZIP_DEFLATED)
    return out.getvalue()


async def _one_print_file(db: AsyncSession, buckets: Buckets) -> bool:
    claimed = await _claim(db, print_file=True)
    if claimed is None:
        return False
    spec = claimed.spec
    if spec is None:
        _failed(claimed, NOT_CUSTOMISED)
        await db.commit()
        return True
    facts = await _sheet_facts(db, claimed.review)
    try:
        assets = await _assets(buckets, spec)
        bundle = await asyncio.to_thread(_bundle, claimed, spec, assets, facts)
    except RenderError as exc:
        _failed(claimed, exc.code)
        await db.commit()
        return True
    key = f"print/{claimed.order.id}/{claimed.review.id}/{uuid7()}.zip"
    await buckets.uploads.put(key, bundle, "application/zip")
    claimed.review.print_file_key = key
    claimed.review.print_file_rendered_at = datetime.now(UTC)
    await db.commit()
    log.info("production.print_file_rendered", review=str(claimed.review.id))
    return True


async def render_pending(
    sessions: async_sessionmaker[AsyncSession], buckets: Buckets, *, limit: int = 10
) -> int:
    """Draws waiting proofs, then waiting print files, up to `limit` designs in all."""
    done = 0
    for print_file in (False, True):
        while done < limit:
            session: AsyncSession
            async with sessions() as session:
                try:
                    drew = (
                        await _one_print_file(session, buckets)
                        if print_file
                        else await _one_proof(session, buckets)
                    )
                except _STORAGE_ERRORS:
                    log.warning("production.storage_unavailable", exc_info=True)
                    await session.rollback()
                    return done
            if not drew:
                break
            done += 1
    return done
