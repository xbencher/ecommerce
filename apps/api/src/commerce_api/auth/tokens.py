import hashlib
import re
import secrets
from enum import StrEnum
from typing import Final

_TOKEN_BYTES: Final = 32  # 256 bits of entropy


class TokenKind(StrEnum):
    """The prefix makes a leaked token identifiable (log scrubbing, secret scanners) and stops
    one kind being accepted where another is expected."""

    ACCESS = "cat"
    REFRESH = "crt"
    PENDING = "cpt"


# token_urlsafe(32) yields exactly 43 base64url characters.
OPAQUE_ID_REGEX: Final = r"^c(at|rt|pt)_[A-Za-z0-9_-]{43}$"
_TOKEN_RE: Final = re.compile(OPAQUE_ID_REGEX)


def new_token(kind: TokenKind) -> str:
    return f"{kind.value}_{secrets.token_urlsafe(_TOKEN_BYTES)}"


def token_kind(token: str) -> TokenKind | None:
    if not _TOKEN_RE.fullmatch(token):
        return None
    return TokenKind(token.split("_", 1)[0])


def token_digest(token: str) -> bytes:
    """Tokens are 256-bit random values, so a fast unsalted hash is sufficient: the database
    and Redis only ever hold this digest, never a usable token."""
    return hashlib.sha256(token.encode()).digest()
