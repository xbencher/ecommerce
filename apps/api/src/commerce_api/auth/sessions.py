"""Session lifecycle.

- Access tokens: opaque, 10 minutes, stored in Redis as `auth:at:<sha256>` -> claims. Opaque
  rather than JWT so logout and revocation take effect immediately.
- Refresh tokens: opaque, one Postgres `sessions` row each, rotated on every use. Rotations of
  one login share a `family_id`. Presenting an already-rotated token outside a 10 s grace
  window is treated as theft: the whole family is revoked.
- Family revocation also writes `auth:family-revoked:<family>` for longer than an access token
  lives, so access tokens minted for that family stop working at once.
"""

import asyncio
import hashlib
import os
import uuid
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Final

import structlog
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from pydantic import BaseModel, ConfigDict, ValidationError
from redis.asyncio import Redis
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from commerce_api.audit import RequestMeta
from commerce_api.auth.accounts import may_hold_session
from commerce_api.auth.tokens import TokenKind, new_token, token_digest, token_kind
from commerce_api.db.enums import AuthRealm
from commerce_api.db.ids import uuid7
from commerce_api.db.models import Session, User

log = structlog.get_logger(__name__)

ACCESS_TTL: Final = timedelta(minutes=10)
REFRESH_TTL: Final = {
    # Customers: sliding 30 days. Admins: 12 hours from login, never extended by rotation.
    AuthRealm.CUSTOMER: timedelta(days=30),
    AuthRealm.ADMIN: timedelta(hours=12),
}
REUSE_GRACE: Final = timedelta(seconds=10)
_FAMILY_MARK_TTL: Final = ACCESS_TTL + timedelta(minutes=1)
_GRACE_POLL_ATTEMPTS: Final = 5
_GRACE_POLL_INTERVAL: Final = 0.1
_NONCE_BYTES: Final = 12


class RevokeReason(StrEnum):
    ROTATED = "rotated"
    LOGOUT = "logout"
    REUSE_DETECTED = "reuse_detected"
    CREDENTIALS_CHANGED = "credentials_changed"
    REVOKED_BY_USER = "revoked_by_user"
    ACCOUNT_DISABLED = "account_disabled"


class SessionTokens(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    access_token: str
    access_expires_at: datetime
    refresh_token: str
    refresh_expires_at: datetime


class AccessClaims(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    user_id: uuid.UUID
    session_id: uuid.UUID
    family_id: uuid.UUID
    realm: AuthRealm


class SessionInvalidError(Exception):
    """Unknown, expired, revoked or wrong-realm refresh token."""


class SessionReuseError(SessionInvalidError):
    """A rotated refresh token came back: its family has been revoked."""

    def __init__(self, user_id: uuid.UUID, family_id: uuid.UUID) -> None:
        super().__init__("refresh token reuse")
        self.user_id = user_id
        self.family_id = family_id


def utcnow() -> datetime:
    return datetime.now(UTC)


def _access_key(token: str) -> str:
    return f"auth:at:{token_digest(token).hex()}"


def _family_key(family_id: uuid.UUID) -> str:
    return f"auth:family-revoked:{family_id}"


def _grace_key(token: str) -> str:
    return f"auth:grace:{token_digest(token).hex()}"


def _grace_cipher(token: str) -> AESGCM:
    # Keyed by the presented refresh token itself: only its holder can read the successor.
    return AESGCM(hashlib.sha256(b"refresh-grace:" + token.encode()).digest())


async def authenticate_access(
    redis: Redis, access_token: str, realm: AuthRealm
) -> AccessClaims | None:
    """One Redis read plus the family-revocation check; no database round trip."""
    if token_kind(access_token) is not TokenKind.ACCESS:
        return None
    raw = await redis.get(_access_key(access_token))
    if not isinstance(raw, bytes):
        return None
    try:
        claims = AccessClaims.model_validate_json(raw)
    except ValidationError:
        return None
    if claims.realm is not realm:
        return None
    if await redis.exists(_family_key(claims.family_id)):
        return None
    return claims


class SessionStore:
    def __init__(self, db: AsyncSession, redis: Redis) -> None:
        self._db = db
        self._redis = redis

    async def issue(
        self,
        user_id: uuid.UUID,
        realm: AuthRealm,
        meta: RequestMeta,
        *,
        family_id: uuid.UUID | None = None,
        expires_at: datetime | None = None,
    ) -> SessionTokens:
        """Create a session row, COMMIT the unit of work (including anything the caller added,
        such as audit rows), then mint the access token. Redis is written only after the
        commit, so a failed transaction never leaves a usable access token behind."""
        now = utcnow()
        refresh_token = new_token(TokenKind.REFRESH)
        row = Session(
            id=uuid7(),
            user_id=user_id,
            realm=realm,
            family_id=family_id or uuid7(),
            refresh_token_hash=token_digest(refresh_token),
            user_agent=meta.user_agent,
            ip_address=meta.ip,
            last_used_at=now,
            expires_at=expires_at or now + REFRESH_TTL[realm],
        )
        self._db.add(row)
        await self._db.commit()
        access_token = new_token(TokenKind.ACCESS)
        claims = AccessClaims(
            user_id=user_id, session_id=row.id, family_id=row.family_id, realm=realm
        )
        await self._redis.set(
            _access_key(access_token),
            claims.model_dump_json(),
            ex=int(ACCESS_TTL.total_seconds()),
        )
        return SessionTokens(
            access_token=access_token,
            access_expires_at=now + ACCESS_TTL,
            refresh_token=refresh_token,
            refresh_expires_at=row.expires_at,
        )

    async def rotate(
        self, refresh_token: str, realm: AuthRealm, meta: RequestMeta
    ) -> tuple[uuid.UUID, SessionTokens]:
        """Exchange a refresh token for a new pair; returns (user_id, tokens). The row is
        locked, so of two concurrent refreshes exactly one rotates; the other is answered from
        the grace cache with the same successor pair."""
        if token_kind(refresh_token) is not TokenKind.REFRESH:
            raise SessionInvalidError
        row = await self._db.scalar(
            select(Session)
            .where(Session.refresh_token_hash == token_digest(refresh_token))
            .with_for_update()
        )
        if row is None or row.realm is not realm:
            raise SessionInvalidError
        now = utcnow()
        if row.revoked_at is not None:
            if row.revoke_reason == RevokeReason.ROTATED and now - row.revoked_at <= REUSE_GRACE:
                user_id = row.user_id
                await self._db.rollback()  # release the row lock while waiting
                return user_id, await self._await_grace(refresh_token)
            if row.revoke_reason == RevokeReason.ROTATED:
                await self._revoke_families([row.family_id], RevokeReason.REUSE_DETECTED, now)
                raise SessionReuseError(row.user_id, row.family_id)
            raise SessionInvalidError
        if row.expires_at <= now:
            raise SessionInvalidError
        if not may_hold_session(await self._db.get(User, row.user_id), realm):
            await self._revoke_families([row.family_id], RevokeReason.ACCOUNT_DISABLED, now)
            raise SessionInvalidError
        row.revoked_at = now
        row.revoke_reason = RevokeReason.ROTATED
        expires_at = row.expires_at if realm is AuthRealm.ADMIN else now + REFRESH_TTL[realm]
        tokens = await self.issue(
            row.user_id, realm, meta, family_id=row.family_id, expires_at=expires_at
        )
        await self._store_grace(refresh_token, tokens)
        return row.user_id, tokens

    async def session_for_refresh(self, refresh_token: str) -> Session | None:
        if token_kind(refresh_token) is not TokenKind.REFRESH:
            return None
        return await self._db.scalar(
            select(Session).where(Session.refresh_token_hash == token_digest(refresh_token))
        )

    async def revoke_family(self, family_id: uuid.UUID, reason: RevokeReason) -> None:
        await self._revoke_families([family_id], reason, utcnow())

    async def revoke_user(
        self, user_id: uuid.UUID, reason: RevokeReason, *, realm: AuthRealm | None = None
    ) -> None:
        """Revoke every live session of a user (password change, account disabled)."""
        query = select(Session.family_id).where(
            Session.user_id == user_id, Session.revoked_at.is_(None)
        )
        if realm is not None:
            query = query.where(Session.realm == realm)
        families = list(set((await self._db.scalars(query)).all()))
        await self._revoke_families(families, reason, utcnow())

    async def list_active(self, user_id: uuid.UUID, realm: AuthRealm) -> list[Session]:
        rows = await self._db.scalars(
            select(Session)
            .where(
                Session.user_id == user_id,
                Session.realm == realm,
                Session.revoked_at.is_(None),
                Session.expires_at > utcnow(),
            )
            .order_by(Session.last_used_at.desc())
        )
        return list(rows.all())

    async def _revoke_families(
        self, families: list[uuid.UUID], reason: RevokeReason, now: datetime
    ) -> None:
        """Commits: revocation must stick even when the request then fails."""
        if families:
            await self._db.execute(
                update(Session)
                .where(Session.family_id.in_(families), Session.revoked_at.is_(None))
                .values(revoked_at=now, revoke_reason=reason)
            )
        await self._db.commit()
        ttl = int(_FAMILY_MARK_TTL.total_seconds())
        for family_id in families:
            await self._redis.set(_family_key(family_id), b"1", ex=ttl)

    async def _store_grace(self, refresh_token: str, tokens: SessionTokens) -> None:
        nonce = os.urandom(_NONCE_BYTES)
        sealed = nonce + _grace_cipher(refresh_token).encrypt(
            nonce, tokens.model_dump_json().encode(), None
        )
        await self._redis.set(
            _grace_key(refresh_token), sealed, ex=int(REUSE_GRACE.total_seconds())
        )

    async def _await_grace(self, refresh_token: str) -> SessionTokens:
        """The winning request commits before it writes the grace entry: poll briefly."""
        for _ in range(_GRACE_POLL_ATTEMPTS):
            sealed = await self._redis.get(_grace_key(refresh_token))
            if isinstance(sealed, bytes):
                try:
                    plain = _grace_cipher(refresh_token).decrypt(
                        sealed[:_NONCE_BYTES], sealed[_NONCE_BYTES:], None
                    )
                    return SessionTokens.model_validate_json(plain)
                except (InvalidTag, ValidationError):
                    break
            await asyncio.sleep(_GRACE_POLL_INTERVAL)
        # A benign race we could not resolve: refuse, but do not treat it as theft.
        raise SessionInvalidError
