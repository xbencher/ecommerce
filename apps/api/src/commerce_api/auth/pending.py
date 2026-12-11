"""Half-finished logins: password verified, second factor outstanding. Held in Redis for five
minutes and good for five code attempts; consumed atomically on success."""

import uuid
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Final

from pydantic import BaseModel, ConfigDict, ValidationError
from redis.asyncio import Redis

from commerce_api.auth.tokens import TokenKind, new_token, token_digest, token_kind
from commerce_api.db.enums import AuthRealm

PENDING_TTL: Final = timedelta(minutes=5)
MAX_ATTEMPTS: Final = 5


class PendingPurpose(StrEnum):
    TOTP_VERIFY = "totp_verify"
    TOTP_SETUP = "totp_setup"


class PendingLogin(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    user_id: uuid.UUID
    realm: AuthRealm
    purpose: PendingPurpose


def _key(token: str) -> str:
    return f"auth:pending:{token_digest(token).hex()}"


def _attempts_key(token: str) -> str:
    return f"auth:pending-attempts:{token_digest(token).hex()}"


async def create_pending(redis: Redis, login: PendingLogin, now: datetime) -> tuple[str, datetime]:
    token = new_token(TokenKind.PENDING)
    await redis.set(_key(token), login.model_dump_json(), ex=int(PENDING_TTL.total_seconds()))
    return token, now + PENDING_TTL


async def load_pending(
    redis: Redis, token: str, realm: AuthRealm, purpose: PendingPurpose
) -> PendingLogin | None:
    if token_kind(token) is not TokenKind.PENDING:
        return None
    raw = await redis.get(_key(token))
    if not isinstance(raw, bytes):
        return None
    try:
        login = PendingLogin.model_validate_json(raw)
    except ValidationError:
        return None
    if login.realm is not realm or login.purpose is not purpose:
        return None
    return login


async def record_failed_attempt(redis: Redis, token: str) -> None:
    attempts = await redis.incr(_attempts_key(token))
    await redis.expire(_attempts_key(token), int(PENDING_TTL.total_seconds()))
    if attempts >= MAX_ATTEMPTS:
        await redis.delete(_key(token), _attempts_key(token))


async def consume_pending(redis: Redis, token: str) -> bool:
    """True for exactly one caller: a pending login cannot be completed twice."""
    deleted: int = await redis.delete(_key(token))
    await redis.delete(_attempts_key(token))
    return deleted == 1
