"""Order-operations jobs: send due email, draw proofs and print files, settle refunds."""

from collections.abc import Mapping
from datetime import UTC, datetime

import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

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


def buckets(config: WorkerConfig) -> Buckets:
    client = s3_client(config.s3_access(), str(config.S3_ENDPOINT_URL).rstrip("/"))
    return Buckets(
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


async def purge_email(ctx: Mapping[str, object]) -> int:
    session: AsyncSession
    async with _sessions(ctx)() as session:
        removed = await sender.purge(session, datetime.now(UTC))
    if removed:
        log.info("email.purged", removed=removed)
    return removed


async def render_designs(ctx: Mapping[str, object]) -> int:
    drawn = await render_pending(_sessions(ctx), _get(ctx, "buckets", Buckets))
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
