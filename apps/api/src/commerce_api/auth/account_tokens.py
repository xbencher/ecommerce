"""Single-use account links: verify an email address, recover an account.

The worker mints a token when it sends the email, so a token exists only in the email itself;
the database keeps its SHA-256. Redeeming locks the row, so a link works exactly once.
"""

import hashlib
import secrets
import uuid
from datetime import datetime, timedelta
from typing import Final

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from commerce_api.db.enums import UserTokenPurpose
from commerce_api.db.ids import uuid7
from commerce_api.db.models import UserToken

TTL: Final[dict[UserTokenPurpose, timedelta]] = {
    UserTokenPurpose.VERIFY_EMAIL: timedelta(hours=48),
    # Short: a recovery link in a mailbox is a standing way into the account.
    UserTokenPurpose.ACCOUNT_RECOVERY: timedelta(hours=1),
    # Long enough to cross a weekend; the invitee still needs the password and authenticator.
    UserTokenPurpose.ADMIN_INVITE: timedelta(hours=72),
}
# 32 random bytes, base64url without padding.
LINK_FORMAT: Final = r"^[A-Za-z0-9_-]{43}$"


def _hash(token: str) -> bytes:
    return hashlib.sha256(token.encode("ascii")).digest()


def mint(db: AsyncSession, user_id: uuid.UUID, purpose: UserTokenPurpose, now: datetime) -> str:
    """A new token for `user_id`. Does not commit."""
    token = secrets.token_urlsafe(32)
    db.add(
        UserToken(
            id=uuid7(),
            user_id=user_id,
            purpose=purpose,
            token_hash=_hash(token),
            created_at=now,
            expires_at=now + TTL[purpose],
        )
    )
    return token


async def find(
    db: AsyncSession, token: str, purpose: UserTokenPurpose, now: datetime
) -> UserToken | None:
    """The live token row, locked until the transaction ends; None if unknown, used or expired."""
    return await db.scalar(
        select(UserToken)
        .where(
            UserToken.token_hash == _hash(token),
            UserToken.purpose == purpose,
            UserToken.used_at.is_(None),
            UserToken.expires_at > now,
        )
        .with_for_update()
    )


async def spend_all(
    db: AsyncSession, user_id: uuid.UUID, purpose: UserTokenPurpose, now: datetime
) -> None:
    """Marks every unused token of this purpose used: one success closes all older links."""
    await db.execute(
        update(UserToken)
        .where(
            UserToken.user_id == user_id,
            UserToken.purpose == purpose,
            UserToken.used_at.is_(None),
        )
        .values(used_at=now)
    )
