"""Stateless signed links: an entity id and an expiry, authenticated with HMAC-SHA256.

Every kind of link signs under its own purpose label, so a token minted for one purpose (open
an order, confirm a newsletter address) is never accepted for another, even under one secret.
Tokens cannot be revoked one by one: they expire, and rotating the secret revokes them all.
"""

import base64
import hmac
import struct
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from typing import Final

_MAC_BYTES: Final = 16
# 16-byte UUID + 8-byte expiry (unix seconds).
_BODY: Final = struct.Struct(">16sQ")
# Base64 of body + MAC is 54 characters; anything longer is not a token.
_MAX_TOKEN: Final = 64


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


@dataclass(frozen=True, slots=True)
class SignedLink:
    purpose: bytes
    ttl: timedelta

    def _mac(self, secret: bytes, body: bytes) -> bytes:
        return hmac.new(secret, self.purpose + body, sha256).digest()[:_MAC_BYTES]

    def sign(self, secret: bytes, entity_id: uuid.UUID, now: datetime) -> str:
        body = _BODY.pack(entity_id.bytes, int((now + self.ttl).timestamp()))
        return _b64(body + self._mac(secret, body))

    def verify(self, secret: bytes, token: str, now: datetime) -> uuid.UUID | None:
        """The id the token was signed for, or None if malformed, forged or expired."""
        if not 0 < len(token) <= _MAX_TOKEN:
            return None
        try:
            raw = _unb64(token)
        except ValueError:
            return None
        if len(raw) != _BODY.size + _MAC_BYTES:
            return None
        body, mac = raw[: _BODY.size], raw[_BODY.size :]
        if not hmac.compare_digest(mac, self._mac(secret, body)):
            return None
        entity_bytes, expires = _BODY.unpack(body)
        if expires < int(now.astimezone(UTC).timestamp()):
            return None
        return uuid.UUID(bytes=entity_bytes)
