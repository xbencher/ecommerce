import uuid
from datetime import datetime, timedelta
from typing import Final

import structlog
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from commerce_api.db.enums import AuthRealm, UserKind
from commerce_api.db.models import User

log = structlog.get_logger(__name__)

LOCKOUT_THRESHOLD: Final = 5
_LOCKOUT_BASE: Final = timedelta(seconds=30)
_LOCKOUT_MAX: Final = timedelta(hours=1)

REALM_KIND: Final = {AuthRealm.CUSTOMER: UserKind.CUSTOMER, AuthRealm.ADMIN: UserKind.STAFF}


def normalize_email(email: str) -> str:
    return email.strip().lower()


async def find_live_user(db: AsyncSession, email: str, realm: AuthRealm) -> User | None:
    """Staff and customers are separate populations: a customer account can never be used to
    sign in to the admin, nor a staff account to the storefront."""
    return await db.scalar(
        select(User).where(
            User.email == normalize_email(email),
            User.kind == REALM_KIND[realm],
            User.deleted_at.is_(None),
        )
    )


def account_usable(user: User | None, realm: AuthRealm) -> bool:
    """Active, not blocked, not deleted, and of the population this realm serves."""
    if user is None or user.deleted_at is not None or not user.is_active:
        return False
    return user.blocked_at is None and user.kind is REALM_KIND[realm]


def may_hold_session(user: User | None, realm: AuthRealm) -> bool:
    if user is None or not account_usable(user, realm):
        return False
    # An admin session exists only after a second factor, so the account must have one.
    return realm is AuthRealm.CUSTOMER or user.totp_enabled_at is not None


def is_locked(user: User, now: datetime) -> bool:
    return user.locked_until is not None and user.locked_until > now


def lockout_duration(failures: int) -> timedelta:
    """30 s after the 5th consecutive failure, doubling per further failure, capped at 1 h."""
    if failures < LOCKOUT_THRESHOLD:
        return timedelta(0)
    exponent = min(failures - LOCKOUT_THRESHOLD, 7)
    return min(_LOCKOUT_BASE * (1 << exponent), _LOCKOUT_MAX)


async def register_failure(db: AsyncSession, user_id: uuid.UUID, now: datetime) -> int:
    """Atomic increment (concurrent guesses cannot lose counts); locks once over threshold.
    Commits, because the request that triggered it is about to fail."""
    failures = await db.scalar(
        update(User)
        .where(User.id == user_id)
        .values(failed_login_count=User.failed_login_count + 1)
        .returning(User.failed_login_count)
    )
    count = failures or 0
    duration = lockout_duration(count)
    if duration:
        await db.execute(update(User).where(User.id == user_id).values(locked_until=now + duration))
        log.warning(
            "security.account_locked",
            user_id=str(user_id),
            failures=count,
            seconds=int(duration.total_seconds()),
        )
    await db.commit()
    return count


def register_success(user: User, now: datetime) -> None:
    user.failed_login_count = 0
    user.locked_until = None
    user.last_login_at = now
