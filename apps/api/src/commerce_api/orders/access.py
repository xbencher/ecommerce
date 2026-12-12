"""Signed order links: how a guest opens their order from an email, on any device (ADR 0016).

A link token is the order id and an expiry, authenticated with HMAC-SHA256 under
ORDER_LINK_SECRET. It grants read access to that one order and the customer's proof decisions
on it, nothing else. It is stateless (no table), so it cannot be revoked one by one: it
expires after 30 days, and rotating the secret revokes every link at once. The storefront
swaps it for an httpOnly cookie scoped to the order's path, so it never stays in the address
bar, browser history or a Referer header.
"""

import base64
import hmac
import struct
import uuid
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from typing import Final

LINK_TTL: Final = timedelta(days=30)
_PURPOSE: Final = b"order-link:v1:"
_MAC_BYTES: Final = 16
# 16-byte UUID + 8-byte expiry (unix seconds).
_BODY: Final = struct.Struct(">16sQ")
# Base64 of body + MAC is 54 characters; anything longer is not a token.
_MAX_TOKEN: Final = 64


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _mac(secret: bytes, body: bytes) -> bytes:
    return hmac.new(secret, _PURPOSE + body, sha256).digest()[:_MAC_BYTES]


def sign(secret: bytes, order_id: uuid.UUID, now: datetime) -> str:
    body = _BODY.pack(order_id.bytes, int((now + LINK_TTL).timestamp()))
    return _b64(body + _mac(secret, body))


def verify(secret: bytes, token: str, now: datetime) -> uuid.UUID | None:
    """The order the token opens, or None if it is malformed, forged or expired."""
    if not 0 < len(token) <= _MAX_TOKEN:
        return None
    try:
        raw = _unb64(token)
    except ValueError:
        return None
    if len(raw) != _BODY.size + _MAC_BYTES:
        return None
    body, mac = raw[: _BODY.size], raw[_BODY.size :]
    if not hmac.compare_digest(mac, _mac(secret, body)):
        return None
    order_bytes, expires = _BODY.unpack(body)
    if expires < int(now.astimezone(UTC).timestamp()):
        return None
    return uuid.UUID(bytes=order_bytes)
