"""Newsletter links, signed like order links but under their own purpose labels (ADR 0017).

A confirmation link proves the visitor controls the address (double opt-in); an unsubscribe
link works without signing in, as every marketing email must allow. Neither can be used as
the other, nor as an order link, though all share ORDER_LINK_SECRET.
"""

from datetime import timedelta
from typing import Final

from commerce_api.signed_links import SignedLink

CONFIRM: Final = SignedLink(b"newsletter-confirm:v1:", timedelta(days=7))
# Long-lived: an old email's unsubscribe link should still work.
UNSUBSCRIBE: Final = SignedLink(b"newsletter-unsubscribe:v1:", timedelta(days=730))
