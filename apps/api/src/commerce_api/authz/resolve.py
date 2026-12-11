import json
import uuid
from typing import Final

import structlog
from pydantic import TypeAdapter, ValidationError
from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from commerce_api.db.models import Permission, RolePermission, UserRole

log = structlog.get_logger(__name__)

# Role edits take effect within a minute everywhere, immediately where invalidated.
_CACHE_TTL_SECONDS: Final = 60
_KEYS: Final = TypeAdapter(list[str])


def _cache_key(user_id: uuid.UUID) -> str:
    return f"authz:perms:{user_id}"


async def user_permissions(db: AsyncSession, redis: Redis, user_id: uuid.UUID) -> frozenset[str]:
    cached = await redis.get(_cache_key(user_id))
    if isinstance(cached, bytes):
        try:
            return frozenset(_KEYS.validate_json(cached))
        except ValidationError:
            log.warning("authz.permission_cache_corrupt", user_id=str(user_id))
    rows = await db.scalars(
        select(Permission.key)
        .join(RolePermission, RolePermission.permission_id == Permission.id)
        .join(UserRole, UserRole.role_id == RolePermission.role_id)
        .where(UserRole.user_id == user_id)
        .distinct()
    )
    keys = sorted(rows.all())
    await redis.set(_cache_key(user_id), json.dumps(keys), ex=_CACHE_TTL_SECONDS)
    return frozenset(keys)


async def invalidate_permissions(redis: Redis, user_id: uuid.UUID) -> None:
    await redis.delete(_cache_key(user_id))
