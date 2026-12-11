"""arq entrypoint: `arq commerce_worker.main.WorkerSettings`."""

from collections.abc import Mapping
from typing import ClassVar

from arq import cron
from arq.connections import RedisSettings
from arq.cron import CronJob

from commerce_api.logging import configure_logging
from commerce_worker.config import get_worker_config
from commerce_worker.jobs import record_heartbeat

_config = get_worker_config()


async def on_startup(_ctx: Mapping[str, object]) -> None:
    configure_logging(_config.LOG_LEVEL)


class WorkerSettings:
    redis_settings: ClassVar[RedisSettings] = _config.redis_settings()
    functions: ClassVar[list[object]] = []
    cron_jobs: ClassVar[list[CronJob]] = [
        cron(record_heartbeat, second=0, run_at_startup=True, unique=True, timeout=10),
    ]
    on_startup = on_startup
    health_check_interval: ClassVar[int] = 30
    max_jobs: ClassVar[int] = 20
    job_timeout: ClassVar[int] = 300
    keep_result: ClassVar[int] = 3600
