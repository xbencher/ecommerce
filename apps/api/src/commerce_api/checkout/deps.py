"""Who may use the bag and checkout, and how often.

Bag and checkout endpoints are limited per owner (account or guest session); placing orders and
payment webhooks also per client IP, so rotating guest tokens does not reset the budget.
"""

from dataclasses import dataclass
from typing import Annotated, Final

from fastapi import Depends

from commerce_api.audit import RequestMeta
from commerce_api.auth.deps import Meta, Res
from commerce_api.auth.ratelimit import Limit, RateLimiter
from commerce_api.customization.deps import limited_owner
from commerce_api.customization.owner import Owner

CART_READ: Final = Limit("cart-read", 300, 60)
CART_WRITE: Final = Limit("cart-write", 60, 60)
CHECKOUT_PER_OWNER: Final = Limit("checkout", 10, 600)
CHECKOUT_PER_IP: Final = Limit("checkout-ip", 30, 600)
PAYMENT_PER_OWNER: Final = Limit("checkout-payment", 30, 60)
WEBHOOK_PER_IP: Final = Limit("payment-webhook-ip", 600, 60)
# Gift card codes are 80 random bits, so guessing is hopeless; the limit keeps it that way.
GIFT_CARD_PER_OWNER: Final = Limit("gift-card", 10, 600)
GIFT_CARD_PER_IP: Final = Limit("gift-card-ip", 30, 600)


async def webhook_limit(meta: Meta, resources: Res) -> None:
    await RateLimiter(resources.redis).hit(WEBHOOK_PER_IP, meta.ip or "unknown")


CartReader = Annotated[Owner, Depends(limited_owner(CART_READ))]
CartWriter = Annotated[Owner, Depends(limited_owner(CART_WRITE))]
Shopper = Annotated[Owner, Depends(limited_owner(CHECKOUT_PER_OWNER, CHECKOUT_PER_IP))]
Payer = Annotated[Owner, Depends(limited_owner(PAYMENT_PER_OWNER))]
GiftCardEntrant = Annotated[Owner, Depends(limited_owner(GIFT_CARD_PER_OWNER, GIFT_CARD_PER_IP))]


@dataclass(frozen=True, slots=True)
class CheckoutCaller:
    """The shopper placing an order, with the request facts checkout records and checks."""

    owner: Owner
    meta: RequestMeta


async def checkout_caller(owner: Shopper, meta: Meta) -> CheckoutCaller:
    return CheckoutCaller(owner=owner, meta=meta)


Caller = Annotated[CheckoutCaller, Depends(checkout_caller)]
