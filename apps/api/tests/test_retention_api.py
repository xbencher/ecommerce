"""Retention sweeps (ADR 0020): unsaved uploads, old order files, unreferenced objects."""

import hashlib
import secrets
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

import httpx2
import pytest
from sqlalchemy import String, select, text, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from commerce_api import retention
from commerce_api.db.base import Base
from commerce_api.db.models import CustomerUpload, DesignReview, Order
from commerce_api.production.jobs import Buckets, render_pending
from commerce_api.resources import Overrides
from commerce_api.settings import Settings
from tests.conftest import make_settings
from tests.shops import rows
from tests.support import FakeRazorpay, MemoryPrivateStorage, MemoryStorage, Running
from tests.test_orders_api import MemoryBucket, as_staff, customised_order

pytestmark = pytest.mark.usefixtures("store_settings")

# Columns named like object keys that hold something else.
NOT_OBJECT_KEYS = {
    ("orders", "idempotency_key"),
    ("email_outbox", "dedupe_key"),
}


def test_every_object_key_column_is_protected_from_the_orphan_sweep() -> None:
    """A key column the sweep does not know about would have its files deleted as orphans."""
    known = {
        (ref.column.class_.__tablename__, ref.column.key)
        for plan in (retention.MEDIA, retention.UPLOADS)
        for ref in plan.references
    }
    found = {
        (table.name, column.name)
        for table in Base.metadata.tables.values()
        for column in table.columns
        if column.name.endswith("_key") and isinstance(column.type, String)
    }
    assert found - NOT_OBJECT_KEYS == known


@dataclass
class SweptMemory:
    """A bucket for the sweeps: objects, and which were written too recently to sweep."""

    objects: dict[str, tuple[bytes, str]]
    fresh: set[str] = field(default_factory=set)

    async def delete(self, key: str) -> None:
        self.objects.pop(key, None)

    async def pages(self, prefix: str, before: datetime) -> AsyncIterator[list[str]]:
        assert before.tzinfo is not None
        yield [k for k in self.objects if k.startswith(prefix) and k not in self.fresh]


@pytest.fixture
def settings(database_url: str, redis_url: str) -> Settings:
    return make_settings(DATABASE_URL=database_url, REDIS_URL=redis_url)


@pytest.fixture
def gateway() -> FakeRazorpay:
    return FakeRazorpay()


@pytest.fixture
def media() -> MemoryStorage:
    return MemoryStorage()


@pytest.fixture
def uploads() -> MemoryPrivateStorage:
    return MemoryPrivateStorage()


@pytest.fixture
async def api(
    settings: Settings, gateway: FakeRazorpay, media: MemoryStorage, uploads: MemoryPrivateStorage
) -> AsyncIterator[httpx2.AsyncClient]:
    async with Running(settings, Overrides(storage=media, uploads=uploads, payments=gateway)) as c:
        yield c


async def _until_done(engine: AsyncEngine, sweep: Callable[[AsyncSession], Awaitable[int]]) -> None:
    """Rows from other tests share the database: sweep until a run finds nothing."""
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    for _ in range(50):
        async with sessions() as db:
            if await sweep(db) == 0:
                return
    pytest.fail("the sweep never finished")


async def _stray_upload(engine: AsyncEngine, bucket: MemoryPrivateStorage) -> uuid.UUID:
    """An image a guest uploaded and never used."""
    upload_id = uuid.uuid4()
    keys = (f"uploads/{upload_id}/print-x.png", f"uploads/{upload_id}/preview-x.png")
    async with async_sessionmaker(engine)() as db:
        db.add(
            CustomerUpload(
                id=upload_id,
                guest_token_hash=hashlib.sha256(secrets.token_bytes(16)).digest(),
                storage_key=keys[0],
                preview_key=keys[1],
                format="png",
                width=800,
                height=600,
                byte_size=10,
                sha256=bytes(32),
            )
        )
        await db.commit()
    for key in keys:
        await bucket.put(key, b"png", "image/png")
    return upload_id


async def test_unsaved_uploads_go_and_used_ones_stay(
    api: httpx2.AsyncClient,
    engine: AsyncEngine,
    gateway: FakeRazorpay,
    uploads: MemoryPrivateStorage,
) -> None:
    await customised_order(api, engine, gateway)
    in_order = {k for k in uploads.objects if k.startswith("uploads/")}
    assert in_order
    stray = await _stray_upload(engine, uploads)
    bucket = SweptMemory(uploads.objects)
    soon = datetime.now(UTC) + timedelta(days=29)
    await _until_done(engine, lambda db: retention.sweep_unsaved_uploads(db, bucket, soon))
    assert any(k.startswith(f"uploads/{stray}/") for k in uploads.objects)

    later = datetime.now(UTC) + retention.UNSAVED_UPLOAD_AGE + timedelta(days=1)
    await _until_done(engine, lambda db: retention.sweep_unsaved_uploads(db, bucket, later))
    assert not any(k.startswith(f"uploads/{stray}/") for k in uploads.objects)
    # The image in the order (and its saved design) is kept.
    assert in_order <= set(uploads.objects)
    async with engine.connect() as conn:
        removed = await conn.scalar(
            select(CustomerUpload.deleted_at).where(CustomerUpload.id == stray)
        )
    assert removed is not None


async def test_order_files_are_removed_in_stages_and_never_redrawn(
    api: httpx2.AsyncClient,
    engine: AsyncEngine,
    gateway: FakeRazorpay,
    media: MemoryStorage,
    uploads: MemoryPrivateStorage,
) -> None:
    me, order_id = await customised_order(api, engine, gateway)
    review_id = str(rows((await me.json("GET", f"/orders/{order_id}"))["designs"])[0]["id"])
    proof, bundle = f"proofs/{order_id}/a.jpg", f"print/{order_id}/a.zip"
    await uploads.put(proof, b"jpg", "image/jpeg")
    await uploads.put(bundle, b"zip", "application/zip")
    async with engine.begin() as conn:
        await conn.execute(
            update(DesignReview)
            .where(DesignReview.id == review_id)
            .values(status="approved", proof_revision=1, proof_key=proof, print_file_key=bundle)
        )
        await conn.execute(
            text("UPDATE orders SET status = 'delivered' WHERE id = :id"), {"id": order_id}
        )
    bucket = SweptMemory(uploads.objects)
    atelier = await as_staff(api, engine, "super_admin")

    after_print = datetime.now(UTC) + retention.PRINT_FILE_AGE + timedelta(days=1)
    await _until_done(engine, lambda db: retention.sweep_order_files(db, bucket, after_print))
    assert bundle not in uploads.objects
    assert proof in uploads.objects
    # The renderer leaves a removed print file removed.
    buckets = Buckets(media=MemoryBucket(media.objects), uploads=MemoryBucket(uploads.objects))
    await render_pending(async_sessionmaker(engine, expire_on_commit=False), buckets)
    async with engine.connect() as conn:
        redrawn = await conn.scalar(
            select(DesignReview.print_file_key).where(DesignReview.id == review_id)
        )
    assert redrawn is None
    gone = await atelier.error("POST", f"/admin/designs/{review_id}/print-file", 410)
    assert gone == "file_purged"
    staged = await atelier.json("GET", f"/admin/designs/{review_id}")
    assert staged["files_purged"] is True
    assert staged["proof_url"]

    after_proof = datetime.now(UTC) + retention.PROOF_AGE + timedelta(days=1)
    await _until_done(engine, lambda db: retention.sweep_order_files(db, bucket, after_proof))
    assert proof not in uploads.objects
    async with engine.connect() as conn:
        review = (
            await conn.execute(
                select(
                    DesignReview.proof_key,
                    DesignReview.proof_purged_at,
                    DesignReview.print_file_purged_at,
                ).where(DesignReview.id == review_id)
            )
        ).one()
        status = await conn.scalar(select(Order.status).where(Order.id == order_id))
    assert review.proof_key is None
    assert review.proof_purged_at is not None
    assert review.print_file_purged_at is not None
    assert status == "delivered"


async def test_orphans_go_after_a_grace_period(
    api: httpx2.AsyncClient,
    engine: AsyncEngine,
    gateway: FakeRazorpay,
    uploads: MemoryPrivateStorage,
) -> None:
    await customised_order(api, engine, gateway)
    live = set(uploads.objects)
    soft_deleted = await _stray_upload(engine, uploads)
    async with engine.begin() as conn:
        await conn.execute(
            update(CustomerUpload)
            .where(CustomerUpload.id == soft_deleted)
            .values(deleted_at=datetime.now(UTC))
        )
    await uploads.put("proofs/lost/x.jpg", b"jpg", "image/jpeg")
    await uploads.put("print/in-flight.zip", b"zip", "application/zip")
    await uploads.put("seed/unknown.png", b"png", "image/png")
    bucket = SweptMemory(uploads.objects, fresh={"print/in-flight.zip"})
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with sessions() as db:
        removed = await retention.sweep_orphans(db, bucket, retention.UPLOADS, datetime.now(UTC))
    assert removed == 3
    assert set(uploads.objects) == live | {"print/in-flight.zip", "seed/unknown.png"}
