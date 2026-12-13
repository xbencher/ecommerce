"""arq entrypoint: `arq commerce_worker.main.WorkerSettings`."""

from typing import ClassVar

import httpx2
from arq import cron
from arq.connections import RedisSettings
from arq.cron import CronJob
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine

from commerce_api.logging import configure_logging
from commerce_api.payments.gateway import PaymentGateway
from commerce_api.payments.razorpay import RazorpayGateway
from commerce_worker.config import WorkerConfig, get_worker_config
from commerce_worker.jobs import record_heartbeat
from commerce_worker.mail import SmtpMailer
from commerce_worker.operations import (
    MailerHolder,
    backfill_share_cards,
    check_alerts,
    purge_email,
    queue_campaigns,
    render_designs,
    send_email,
    sender_config,
    stores,
    sweep_storage,
    sync_refunds,
)
from commerce_worker.orders import PaymentGatewayHolder, expire_unpaid_orders
from commerce_worker.revalidate import MAX_TRIES, revalidate_storefront

_config = get_worker_config()


def _gateway(config: WorkerConfig, http: httpx2.AsyncClient) -> PaymentGateway | None:
    key_id, secret, webhook = (
        config.RAZORPAY_KEY_ID,
        config.RAZORPAY_KEY_SECRET,
        config.RAZORPAY_WEBHOOK_SECRET,
    )
    if key_id is None or secret is None or webhook is None:
        return None
    return RazorpayGateway(
        http,
        key_id=key_id,
        key_secret=secret.get_secret_value(),
        webhook_secret=webhook.get_secret_value(),
    )


async def on_startup(ctx: dict[str, object]) -> None:
    configure_logging(_config.LOG_LEVEL)
    ctx["config"] = _config
    http = httpx2.AsyncClient(timeout=httpx2.Timeout(10.0, connect=3.0), follow_redirects=False)
    ctx["http"] = http
    engine = create_async_engine(
        _config.DATABASE_URL.get_secret_value(),
        pool_size=2,
        max_overflow=2,
        pool_pre_ping=True,
        connect_args={"server_settings": {"application_name": "commerce-worker"}, "timeout": 5},
    )
    ctx["engine"] = engine
    ctx["sessions"] = async_sessionmaker(engine, expire_on_commit=False)
    ctx["payments"] = PaymentGatewayHolder(_gateway(_config, http))
    ctx["mailer"] = MailerHolder(SmtpMailer(_config))
    ctx["sender"] = sender_config(_config)
    ctx["stores"] = stores(_config)


async def on_shutdown(ctx: dict[str, object]) -> None:
    http = ctx.get("http")
    if isinstance(http, httpx2.AsyncClient):
        await http.aclose()
    engine = ctx.get("engine")
    if isinstance(engine, AsyncEngine):
        await engine.dispose()


class WorkerSettings:
    redis_settings: ClassVar[RedisSettings] = _config.redis_settings()
    functions: ClassVar[list[object]] = [revalidate_storefront]
    cron_jobs: ClassVar[list[CronJob]] = [
        cron(record_heartbeat, second=0, run_at_startup=True, unique=True, timeout=10),
        cron(check_alerts, second=50, run_at_startup=True, unique=True, timeout=30),
        cron(expire_unpaid_orders, second=30, unique=True, timeout=120),
        # Email every 15 s: a verification or reset link should arrive while the customer waits.
        cron(send_email, second={5, 20, 35, 50}, unique=True, timeout=240),
        cron(render_designs, second={10, 40}, unique=True, timeout=280),
        cron(queue_campaigns, second=25, unique=True, timeout=120),
        cron(sync_refunds, minute=set(range(0, 60, 5)), second=15, unique=True, timeout=120),
        cron(purge_email, hour=3, minute=17, second=0, unique=True, timeout=300),
        cron(sweep_storage, hour=3, minute=41, second=0, unique=True, timeout=1800),
        cron(
            backfill_share_cards, minute=set(range(3, 60, 10)), second=45, unique=True, timeout=240
        ),
    ]
    on_startup = on_startup
    on_shutdown = on_shutdown
    max_tries: ClassVar[int] = MAX_TRIES
    health_check_interval: ClassVar[int] = 30
    max_jobs: ClassVar[int] = 20
    job_timeout: ClassVar[int] = 300
    keep_result: ClassVar[int] = 3600
