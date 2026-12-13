"""Every cart, checkout and payment error the API can return, by stable machine code."""

from typing import Final

from fastapi import status

from commerce_api.catalog.problems import Problem

_400: Final = status.HTTP_400_BAD_REQUEST
_404: Final = status.HTTP_404_NOT_FOUND
_409: Final = status.HTTP_409_CONFLICT
_422: Final = status.HTTP_422_UNPROCESSABLE_CONTENT
_503: Final = status.HTTP_503_SERVICE_UNAVAILABLE

CART_ITEM_NOT_FOUND: Final = Problem(_404, "not_found", "That item is not in your bag.")
ORDER_NOT_FOUND: Final = Problem(_404, "not_found", "Order not found.")

CART_FULL: Final = Problem(
    _409, "cart_full", "Your bag holds up to {lines} different pieces. Remove one to add another."
)
NOT_PURCHASABLE: Final = Problem(_422, "not_purchasable", "{reason}")
DESIGN_REQUIRED: Final = Problem(
    _422, "design_required", "This piece is made to your design. Personalise it first."
)
COUPON_INVALID: Final = Problem(_422, "coupon_invalid", "{reason}")

CART_EMPTY: Final = Problem(_422, "cart_empty", "Your bag is empty.")
CART_CHANGED: Final = Problem(
    _409,
    "cart_changed",
    "Some pieces in your bag are no longer available as they were. Please review your bag.",
)
PRICE_CHANGED: Final = Problem(
    _409, "price_changed", "Your total has changed. Please review it before paying."
)
CHALLENGE_FAILED: Final = Problem(
    _400, "challenge_failed", "We could not verify you are human. Please try again."
)

ORDER_CLOSED: Final = Problem(_409, "order_closed", "This order can no longer be paid.")
PAYMENT_INVALID: Final = Problem(_422, "payment_invalid", "We could not verify this payment.")
# 401: the sender could not prove it is the payment provider (no other credential applies).
WEBHOOK_INVALID: Final = Problem(
    status.HTTP_401_UNAUTHORIZED, "invalid_signature", "Signature verification failed."
)

CHECKOUT_UNAVAILABLE: Final = Problem(
    _503, "checkout_unavailable", "Checkout is unavailable right now. Please try again shortly."
)
PAYMENTS_UNAVAILABLE: Final = Problem(
    _503, "payments_unavailable", "We can't take payments right now. Please try again shortly."
)
