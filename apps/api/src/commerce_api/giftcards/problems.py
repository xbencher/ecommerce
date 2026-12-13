"""Every gift card error, by stable machine code."""

from typing import Final

from fastapi import status

from commerce_api.catalog.problems import Problem

_404: Final = status.HTTP_404_NOT_FOUND
_409: Final = status.HTTP_409_CONFLICT
_422: Final = status.HTTP_422_UNPROCESSABLE_CONTENT

GIFT_CARD_NOT_FOUND: Final = Problem(_404, "not_found", "Gift card not found.")
# At the bag: unknown codes and unusable cards, with the reason for a card the shopper holds.
GIFT_CARD_INVALID: Final = Problem(_422, "gift_card_invalid", "{reason}")
EXPIRY_OUT_OF_RANGE: Final = Problem(
    _422,
    "expiry_out_of_range",
    "A gift card must be valid until a date between tomorrow and {latest}.",
)
EMAIL_NEEDS_RECIPIENT: Final = Problem(
    _422, "recipient_required", "Add the recipient's email address to send the card."
)
ALREADY_IN_STATE: Final = Problem(_409, "gift_card_state", "This gift card is already {state}.")
NOTHING_TO_RESTORE: Final = Problem(
    _422, "nothing_to_restore", "No gift card amount on this order is left to restore."
)
RESTORE_TOO_LARGE: Final = Problem(
    _422, "restore_too_large", "At most {available} can go back to the gift card."
)
RESTORE_NOT_FOUND: Final = Problem(_404, "not_found", "Gift card refund not found.")
RESTORE_UNPAID: Final = Problem(
    _409, "order_unpaid", "The order is not paid yet; cancelling it returns the card's amount."
)
RESTORE_STATE: Final = Problem(
    _409, "restore_state", "This gift card refund has already been decided. Reload the page."
)
