"""Who owns customer uploads and designs: a signed-in customer, or a guest session.

Guests can customise before creating an account. The storefront server keeps a random guest
token in an httpOnly cookie and forwards it in `X-Guest-Token`; only its SHA-256 is stored, so
a database leak does not reveal live tokens. A bearer token, when present, always wins and
must be valid: an expired session is an error, never a silent fall-back to the guest.
"""

import hashlib
import re
import uuid
from dataclasses import dataclass
from typing import Annotated, Final

from fastapi import Depends, Header
from sqlalchemy import ColumnElement
from sqlalchemy.orm import InstrumentedAttribute

from commerce_api.auth.deps import Bearer, Res, current_customer, unauthenticated

GUEST_HEADER: Final = "X-Guest-Token"
_GUEST_TOKEN: Final = re.compile(r"^[A-Za-z0-9_-]{43}$")


@dataclass(frozen=True, slots=True)
class Owner:
    user_id: uuid.UUID | None
    guest_hash: bytes | None

    @property
    def key(self) -> str:
        """Rate-limit key."""
        if self.user_id is not None:
            return f"user:{self.user_id}"
        return f"guest:{(self.guest_hash or b'').hex()}"

    def matches(
        self,
        user_column: InstrumentedAttribute[uuid.UUID | None],
        guest_column: InstrumentedAttribute[bytes | None],
    ) -> ColumnElement[bool]:
        if self.user_id is not None:
            return user_column == self.user_id
        return guest_column == self.guest_hash


def guest_hash(token: str) -> bytes:
    return hashlib.sha256(token.encode("ascii")).digest()


def _guest(token: str | None) -> bytes | None:
    if token is None or not _GUEST_TOKEN.fullmatch(token):
        return None
    return guest_hash(token)


async def current_owner(
    credentials: Bearer,
    resources: Res,
    guest_token: Annotated[str | None, Header(alias=GUEST_HEADER, max_length=64)] = None,
) -> Owner:
    if credentials is not None:
        claims = await current_customer(credentials, resources)
        return Owner(user_id=claims.user_id, guest_hash=None)
    hashed = _guest(guest_token)
    if hashed is None:
        raise unauthenticated()
    return Owner(user_id=None, guest_hash=hashed)


async def guest_of(
    guest_token: Annotated[str | None, Header(alias=GUEST_HEADER, max_length=64)] = None,
) -> bytes | None:
    """The guest session's hash, if one was forwarded (for moving its work to an account)."""
    return _guest(guest_token)


CurrentOwner = Annotated[Owner, Depends(current_owner)]
GuestHash = Annotated[bytes | None, Depends(guest_of)]
