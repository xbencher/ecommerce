"""Customer image uploads: scan, re-encode, store privately.

Order matters: the raw bytes are scanned by ClamAV first (fail closed), then decoded under the
pixel limits and re-encoded (EXIF, ICC tricks and appended payloads dropped), and only the
re-encoded print file and a screen-size preview are stored, under random keys, in the private
bucket. Nothing a customer uploads is ever served from the app origin or a public URL.
"""

import hashlib
import secrets
import uuid
from datetime import UTC, datetime
from functools import partial
from typing import Final

import anyio
import structlog
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from commerce_api import ops
from commerce_api.catalog.public import shown_product
from commerce_api.customization.context import options_of, template_of
from commerce_api.customization.owner import Owner
from commerce_api.customization.problems import (
    SCAN_UNAVAILABLE,
    UPLOAD_IN_ORDER,
    UPLOAD_LIMIT,
    UPLOAD_NOT_FOUND,
    UPLOAD_REJECTED,
    UPLOAD_TOO_LARGE,
    UPLOAD_UNSAFE,
    UPLOADS_NOT_ACCEPTED,
)
from commerce_api.customization.schemas import UploadOut
from commerce_api.db.enums import CustomizationKind
from commerce_api.db.ids import uuid7
from commerce_api.db.models import CustomerUpload, OrderItem
from commerce_api.media.images import (
    ImageRejectedError,
    ProcessedImage,
    preview_rendition,
    process_image,
)
from commerce_api.media.scanner import ScannerUnavailableError, Verdict
from commerce_api.media.storage import PrivateStorage
from commerce_api.resources import Resources

log = structlog.get_logger(__name__)

# Live uploads one owner may keep; bounds what an abusive session can store.
MAX_UPLOADS_PER_OWNER: Final = 50
# Hard ceiling whatever a template allows (the database caps templates at 25 MB too).
ABSOLUTE_MAX_BYTES: Final = 25 * 1024 * 1024
# Concurrent decodes per process: large images are CPU and memory heavy.
_PROCESSING: Final = anyio.Semaphore(2)


def upload_out(storage: PrivateStorage, upload: CustomerUpload) -> UploadOut:
    return UploadOut(
        id=upload.id,
        preview_url=storage.signed_url(upload.preview_key),
        width=upload.width,
        height=upload.height,
        format=upload.format,
        created_at=upload.created_at,
    )


async def upload_limit(db: AsyncSession, product_id: uuid.UUID) -> int:
    """The byte limit for uploads to this product; refuses products that take no image."""
    product, _ = await shown_product(db, product_id)
    template = await template_of(db, product)
    options, _values = await options_of(db, template.id)
    if not any(option.kind is CustomizationKind.IMAGE for option in options):
        raise UPLOADS_NOT_ACCEPTED.error()
    return min(template.max_upload_bytes, ABSOLUTE_MAX_BYTES)


async def _scan(resources: Resources, owner: Owner, data: bytes) -> None:
    try:
        verdict = await resources.scanner.scan(data)
    except ScannerUnavailableError as exc:
        log.exception("security.scanner_unavailable")
        await ops.count(resources.redis, ops.Signal.SCANNER_UNAVAILABLE, datetime.now(UTC))
        raise SCAN_UNAVAILABLE.error() from exc
    if verdict is Verdict.INFECTED:
        log.warning("security.upload_infected", owner=owner.key, size=len(data))
        raise UPLOAD_UNSAFE.error()


async def _process(data: bytes, max_bytes: int) -> tuple[ProcessedImage, ProcessedImage]:
    async with _PROCESSING:
        try:
            full = await anyio.to_thread.run_sync(partial(process_image, data, max_bytes=max_bytes))
        except ImageRejectedError as exc:
            raise UPLOAD_REJECTED.error(reason=str(exc)) from exc
        preview = await anyio.to_thread.run_sync(partial(preview_rendition, full))
    return full, preview


def _key(upload_id: uuid.UUID, kind: str, image: ProcessedImage) -> str:
    # Random component: keys are unguessable even if an id leaks.
    return f"uploads/{upload_id}/{kind}-{secrets.token_urlsafe(16)}.{image.extension}"


async def create_upload(
    db: AsyncSession, resources: Resources, owner: Owner, max_bytes: int, data: bytes
) -> UploadOut:
    if len(data) > max_bytes:
        raise UPLOAD_TOO_LARGE.error(mb=max_bytes // (1024 * 1024))
    live = await db.scalar(
        select(func.count()).where(
            CustomerUpload.deleted_at.is_(None),
            owner.matches(CustomerUpload.user_id, CustomerUpload.guest_token_hash),
        )
    )
    if (live or 0) >= MAX_UPLOADS_PER_OWNER:
        raise UPLOAD_LIMIT.error()
    await _scan(resources, owner, data)
    full, preview = await _process(data, max_bytes)
    upload_id = uuid7()
    storage = resources.uploads
    upload = CustomerUpload(
        id=upload_id,
        user_id=owner.user_id,
        guest_token_hash=owner.guest_hash,
        storage_key=_key(upload_id, "print", full),
        preview_key=_key(upload_id, "preview", preview),
        format=full.format.value,
        width=full.width,
        height=full.height,
        byte_size=len(full.data),
        sha256=hashlib.sha256(full.data).digest(),
    )
    await storage.put(upload.storage_key, full.data, full.content_type)
    await storage.put(upload.preview_key, preview.data, preview.content_type)
    try:
        db.add(upload)
        await db.commit()
    except BaseException:
        await _discard(storage, upload)
        raise
    await db.refresh(upload)
    log.info("customization.upload_stored", upload_id=str(upload.id), owner=owner.key)
    return upload_out(storage, upload)


async def _discard(storage: PrivateStorage, upload: CustomerUpload) -> None:
    with anyio.CancelScope(shield=True):
        for key in (upload.storage_key, upload.preview_key):
            try:
                await storage.delete(key)
            except Exception:
                log.exception("customization.upload_orphaned", key=key)


async def list_uploads(db: AsyncSession, storage: PrivateStorage, owner: Owner) -> list[UploadOut]:
    rows = await db.scalars(
        select(CustomerUpload)
        .where(
            CustomerUpload.deleted_at.is_(None),
            owner.matches(CustomerUpload.user_id, CustomerUpload.guest_token_hash),
        )
        .order_by(CustomerUpload.created_at.desc())
    )
    return [upload_out(storage, upload) for upload in rows]


async def delete_upload(
    db: AsyncSession, storage: PrivateStorage, owner: Owner, upload_id: uuid.UUID
) -> None:
    """Soft delete, then remove the objects. Designs that used it report the image missing."""
    upload = await db.scalar(
        select(CustomerUpload).where(
            CustomerUpload.id == upload_id,
            CustomerUpload.deleted_at.is_(None),
            owner.matches(CustomerUpload.user_id, CustomerUpload.guest_token_hash),
        )
    )
    if upload is None:
        raise UPLOAD_NOT_FOUND.error()
    # The print file is made from this image: an order keeps it for as long as it is kept.
    in_order = await db.scalar(
        select(OrderItem.id)
        .where(OrderItem.design_spec.contains({"selections": [{"upload_id": str(upload.id)}]}))
        .limit(1)
    )
    if in_order is not None:
        raise UPLOAD_IN_ORDER.error()
    upload.deleted_at = datetime.now(UTC)
    await db.commit()
    await _discard(storage, upload)
