"""arq entrypoint: `arq commerce_worker.main.WorkerSettings`."""

from typing import ClassVar

import httpx2
from arq import cron
from arq.connections import RedisSettings
from arq.cron import CronJob

from commerce_api.logging import configure_logging
from commerce_worker.config import get_worker_config
from commerce_worker.jobs import record_heartbeat
from commerce_worker.revalidate import MAX_TRIES, revalidate_storefront

_config = get_worker_config()


async def on_startup(ctx: dict[str, object]) -> None:
    configure_logging(_config.LOG_LEVEL)
    ctx["config"] = _config
    ctx["http"] = httpx2.AsyncClient(
        timeout=httpx2.Timeout(10.0, connect=3.0), follow_redirects=False
    )


async def on_shutdown(ctx: dict[str, object]) -> None:
    http = ctx.get("http")
    if isinstance(http, httpx2.AsyncClient):
        await http.aclose()


class WorkerSettings:
    redis_settings: ClassVar[RedisSettings] = _config.redis_settings()
    functions: ClassVar[list[object]] = [revalidate_storefront]
    cron_jobs: ClassVar[list[CronJob]] = [
        cron(record_heartbeat, second=0, run_at_startup=True, unique=True, timeout=10),
    ]
    on_startup = on_startup
    on_shutdown = on_shutdown
    max_tries: ClassVar[int] = MAX_TRIES
    health_check_interval: ClassVar[int] = 30
    max_jobs: ClassVar[int] = 20
    job_timeout: ClassVar[int] = 300
    keep_result: ClassVar[int] = 3600
