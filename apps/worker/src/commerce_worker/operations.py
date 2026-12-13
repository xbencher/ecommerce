"""Order-operations jobs: send due email, queue newsletter campaigns, draw proofs and print
files, settle refunds."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime

import structlog
from arq.connections import ArqRedis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from commerce_api import ops, retention
from commerce_api.catalog.cache import invalidate
from commerce_api.catalog.cards import backfill_cards
from commerce_api.marketing import campaigns
from commerce_api.media.storage import S3Bucket, s3_client
from commerce_api.notifications import sender
from commerce_api.notifications.sender import Mailer, SenderConfig
from commerce_api.orders import refunds
from commerce_api.production.jobs import Buckets, render_pending
from commerce_worker.config import WorkerConfig
from commerce_worker.orders import PaymentGatewayHolder

log = structlog.get_logger(__name__)


def sender_config(config: WorkerConfig) -> SenderConfig:
    return SenderConfig(
        brand=config.BRAND_NAME,
        from_address=config.EMAIL_FROM,
        storefront_url=str(config.STOREFRONT_URL),
        admin_url=str(config.ADMIN_URL),
        order_link_secret=config.ORDER_LINK_SECRET.get_secret_value().encode(),
    )


@dataclass(frozen=True, slots=True)
class Stores:
    """Both buckets with the full S3 surface: rendering, retention and card copies."""

    media: S3Bucket
    uploads: S3Bucket

    @property
    def buckets(self) -> Buckets:
        return Buckets(media=self.media, uploads=self.uploads)


def stores(config: WorkerConfig) -> Stores:
    client = s3_client(config.s3_access(), str(config.S3_ENDPOINT_URL).rstrip("/"))
    return Stores(
        media=S3Bucket(client=client, bucket=config.MEDIA_BUCKET),
        uploads=S3Bucket(client=client, bucket=config.UPLOADS_BUCKET),
    )


def _get[T](ctx: Mapping[str, object], key: str, kind: type[T]) -> T:
    value = ctx.get(key)
    if not isinstance(value, kind):
        msg = f"arq context is missing {key!r}"
        raise TypeError(msg)
    return value


def _sessions(ctx: Mapping[str, object]) -> async_sessionmaker[AsyncSession]:
    sessions = ctx.get("sessions")
    if not isinstance(sessions, async_sessionmaker):
        msg = "arq context is missing its database sessions"
        raise TypeError(msg)
    return sessions


class MailerHolder:
    """Keeps the mailer in the arq context with a checkable type."""

    def __init__(self, mailer: Mailer) -> None:
        self.mailer = mailer


async def send_email(ctx: Mapping[str, object]) -> int:
    holder = _get(ctx, "mailer", MailerHolder)
    config = _get(ctx, "sender", SenderConfig)
    handled = await sender.deliver_due(_sessions(ctx), holder.mailer, config, datetime.now(UTC))
    if handled:
        log.info("email.batch", handled=handled)
    return handled


async def queue_campaigns(ctx: Mapping[str, object]) -> int:
    session: AsyncSession
    async with _sessions(ctx)() as session:
        queued = await campaigns.fan_out(session, datetime.now(UTC))
    if queued:
        log.info("campaign.batch", queued=queued)
    return queued


async def purge_email(ctx: Mapping[str, object]) -> int:
    session: AsyncSession
    async with _sessions(ctx)() as session:
        removed = await sender.purge(session, datetime.now(UTC))
    if removed:
        log.info("email.purged", removed=removed)
    return removed


async def render_designs(ctx: Mapping[str, object]) -> int:
    drawn = await render_pending(_sessions(ctx), _get(ctx, "stores", Stores).buckets)
    if drawn:
        log.info("production.batch", drawn=drawn)
    return drawn


async def sync_refunds(ctx: Mapping[str, object]) -> int:
    gateway = _get(ctx, "payments", PaymentGatewayHolder).gateway
    if gateway is None:
        return 0
    session: AsyncSession
    async with _sessions(ctx)() as session:
        return await refunds.sync(session, gateway, datetime.now(UTC))


async def sweep_storage(ctx: Mapping[str, object]) -> int:
    """Daily retention (ADR 0020): unsaved uploads, old order files, unreferenced objects."""
    found = _get(ctx, "stores", Stores)
    now = datetime.now(UTC)
    session: AsyncSession
    async with _sessions(ctx)() as session:
        removed = await retention.sweep_unsaved_uploads(session, found.uploads, now)
        removed += await retention.sweep_order_files(session, found.uploads, now)
        removed += await retention.sweep_orphans(session, found.uploads, retention.UPLOADS, now)
        removed += await retention.sweep_orphans(session, found.media, retention.MEDIA, now)
    return removed


async def backfill_share_cards(ctx: Mapping[str, object]) -> int:
    session: AsyncSession
    async with _sessions(ctx)() as session:
        tags = await backfill_cards(session, _get(ctx, "stores", Stores).media)
    if tags:
        await invalidate(_get(ctx, "redis", ArqRedis), tags)
    return len(tags)


async def check_alerts(ctx: Mapping[str, object]) -> int:
    """Every minute: evaluate alert conditions and publish them for /health/alerts."""
    session: AsyncSession
    async with _sessions(ctx)() as session:
        firing = await ops.check(session, _get(ctx, "redis", ArqRedis), datetime.now(UTC))
    return len(firing)
