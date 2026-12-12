"""Signed order links: how a guest opens their order from an email, on any device (ADR 0016).

A link token is the order id and an expiry, authenticated with HMAC-SHA256 under
ORDER_LINK_SECRET. It grants read access to that one order and the customer's proof decisions
on it, nothing else. It is stateless (no table), so it cannot be revoked one by one: it
expires after 30 days, and rotating the secret revokes every link at once. The storefront
swaps it for an httpOnly cookie scoped to the order's path, so it never stays in the address
bar, browser history or a Referer header.
"""

import uuid
from datetime import datetime, timedelta
from typing import Final

from commerce_api.signed_links import SignedLink

LINK_TTL: Final = timedelta(days=30)
_LINK: Final = SignedLink(b"order-link:v1:", LINK_TTL)


def sign(secret: bytes, order_id: uuid.UUID, now: datetime) -> str:
    return _LINK.sign(secret, order_id, now)


def verify(secret: bytes, token: str, now: datetime) -> uuid.UUID | None:
    """The order the token opens, or None if it is malformed, forged or expired."""
    return _LINK.verify(secret, token, now)
