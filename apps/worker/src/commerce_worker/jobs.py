from collections.abc import Mapping
from datetime import UTC, datetime

from arq.connections import ArqRedis

HEARTBEAT_KEY = "worker:heartbeat"
HEARTBEAT_TTL_SECONDS = 180


async def record_heartbeat(ctx: Mapping[str, object]) -> str:
    """Cron job: publish a TTL'd liveness timestamp for ops dashboards and alerting."""
    redis = ctx.get("redis")
    if not isinstance(redis, ArqRedis):
        msg = "arq context is missing its redis connection"
        raise TypeError(msg)
    stamp = datetime.now(UTC).isoformat()
    await redis.set(HEARTBEAT_KEY, stamp, ex=HEARTBEAT_TTL_SECONDS)
    return stamp
