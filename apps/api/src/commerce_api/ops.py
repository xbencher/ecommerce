"""Operational alerting (ADR 0020).

The API and worker count failure signals in Redis, one counter per signal per minute. Once a
minute the worker checks those counters and a few database facts, logs each alert as it
starts (`alert.firing`) and stops (`alert.resolved`), and stores the current set. The API's
`/health/alerts` answers 503 while any alert is firing, or when the worker has stopped
checking, so an ordinary uptime monitor pages someone. Counting never fails a request.
"""

import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Final

import structlog
from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from commerce_api.db.enums import EmailStatus
from commerce_api.db.models import DesignReview, EmailOutbox
from commerce_api.notifications.sender import MAX_ATTEMPTS

log = structlog.get_logger(__name__)

STATE_KEY: Final = "ops:alerts"
# The worker refreshes the state every minute; missing for three means it stopped checking.
STATE_TTL_SECONDS: Final = 180
_COUNTER_TTL_SECONDS: Final = 15 * 60
WINDOW: Final = timedelta(minutes=5)


class Signal(StrEnum):
    SERVER_ERROR = "server_error"
    SCANNER_UNAVAILABLE = "scanner_unavailable"
    WEBHOOK_REJECTED = "webhook_rejected"
    REVALIDATION_FAILED = "revalidation_failed"


class Alert(StrEnum):
    SERVER_ERRORS = "server_errors"
    SCANNER_DOWN = "scanner_down"
    WEBHOOKS_REJECTED = "webhooks_rejected"
    REVALIDATION_FAILING = "revalidation_failing"
    EMAIL_FAILING = "email_failing"
    EMAIL_BACKLOG = "email_backlog"
    RENDERS_FAILING = "renders_failing"
    # Not checked: reported by /health/alerts when the worker's state has expired.
    WORKER_SILENT = "worker_silent"


# How many of a signal in the window fire its alert. One rejected webhook or failed scan is
# worth a look; a handful of 5xx can be one bad request retried.
THRESHOLDS: Final = {
    Signal.SERVER_ERROR: (Alert.SERVER_ERRORS, 10),
    Signal.SCANNER_UNAVAILABLE: (Alert.SCANNER_DOWN, 1),
    Signal.WEBHOOK_REJECTED: (Alert.WEBHOOKS_REJECTED, 3),
    Signal.REVALIDATION_FAILED: (Alert.REVALIDATION_FAILING, 1),
}
EMAIL_BACKLOG_AGE: Final = timedelta(minutes=15)


def _minute(now: datetime) -> int:
    return int(now.timestamp()) // 60


def _counter(signal: Signal, minute: int) -> str:
    return f"ops:signal:{signal.value}:{minute}"


async def count(redis: Redis, signal: Signal, now: datetime) -> None:
    key = _counter(signal, _minute(now))
    try:
        async with redis.pipeline(transaction=True) as pipe:
            pipe.incr(key)
            pipe.expire(key, _COUNTER_TTL_SECONDS)
            await pipe.execute()
    except RedisError:
        log.warning("ops.count_failed", signal=signal.value)


async def recent(redis: Redis, signal: Signal, now: datetime) -> int:
    last = _minute(now)
    minutes = range(last - int(WINDOW.total_seconds()) // 60 + 1, last + 1)
    values = await redis.mget([_counter(signal, m) for m in minutes])
    return sum(int(v) for v in values if v is not None)


@dataclass(frozen=True, slots=True)
class Firing:
    alert: Alert
    value: int


async def _database_alerts(db: AsyncSession, now: datetime) -> list[Firing]:
    found: list[Firing] = []
    failed = await db.scalar(
        select(func.count())
        .select_from(EmailOutbox)
        .where(
            EmailOutbox.status == EmailStatus.FAILED,
            # Gave up after every retry: a transport problem. Skips (suppressed, unsubscribed)
            # and permanent bounces stop after one attempt and are routine.
            EmailOutbox.attempts >= MAX_ATTEMPTS,
            EmailOutbox.updated_at >= now - WINDOW,
        )
    )
    if failed:
        found.append(Firing(Alert.EMAIL_FAILING, failed))
    backlog = await db.scalar(
        select(func.count())
        .select_from(EmailOutbox)
        .where(
            EmailOutbox.status == EmailStatus.PENDING,
            EmailOutbox.next_attempt_at < now - EMAIL_BACKLOG_AGE,
        )
    )
    if backlog:
        found.append(Firing(Alert.EMAIL_BACKLOG, backlog))
    renders = await db.scalar(
        select(func.count()).select_from(DesignReview).where(DesignReview.render_error.is_not(None))
    )
    if renders:
        found.append(Firing(Alert.RENDERS_FAILING, renders))
    await db.rollback()
    return found


async def check(db: AsyncSession, redis: Redis, now: datetime) -> list[Firing]:
    """Evaluate every alert, log changes since the last check, and store the current set."""
    firing = await _database_alerts(db, now)
    for signal, (alert, threshold) in THRESHOLDS.items():
        seen = await recent(redis, signal, now)
        if seen >= threshold:
            firing.append(Firing(alert, seen))
    previous = await firing_now(redis)
    current = {f.alert for f in firing}
    for f in firing:
        if f.alert not in previous:
            log.error("alert.firing", alert=f.alert.value, value=f.value)
    for alert in previous - current:
        log.info("alert.resolved", alert=alert.value)
    state = json.dumps({"checked_at": now.isoformat(), "alerts": sorted(a.value for a in current)})
    await redis.set(STATE_KEY, state, ex=STATE_TTL_SECONDS)
    return firing


async def firing_now(redis: Redis) -> set[Alert]:
    """The alerts at the last check; WORKER_SILENT when there has been no recent check."""
    raw = await redis.get(STATE_KEY)
    if raw is None:
        return {Alert.WORKER_SILENT}
    state = json.loads(raw)
    names = state.get("alerts", []) if isinstance(state, dict) else []
    return {Alert(n) for n in names if isinstance(n, str) and n in Alert.__members__.values()}
