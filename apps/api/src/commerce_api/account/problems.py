from typing import Final

from fastapi import status

from commerce_api.catalog.problems import Problem

ADDRESS_NOT_FOUND: Final = Problem(status.HTTP_404_NOT_FOUND, "not_found", "Address not found.")
ADDRESS_LIMIT: Final = Problem(
    status.HTTP_422_UNPROCESSABLE_CONTENT,
    "address_limit",
    "You can keep up to 20 addresses. Remove one to add another.",
)
PRODUCT_NOT_FOUND: Final = Problem(status.HTTP_404_NOT_FOUND, "not_found", "Product not found.")
WISHLIST_FULL: Final = Problem(
    status.HTTP_422_UNPROCESSABLE_CONTENT,
    "wishlist_full",
    "Your wishlist holds up to 100 pieces. Remove one to add another.",
)
REVIEW_NOT_FOUND: Final = Problem(status.HTTP_404_NOT_FOUND, "not_found", "Review not found.")
REVIEW_NOT_ELIGIBLE: Final = Problem(
    status.HTTP_403_FORBIDDEN,
    "review_not_eligible",
    "You can review a piece once it has been delivered to you.",
)
REVIEW_EXISTS: Final = Problem(
    status.HTTP_409_CONFLICT,
    "review_exists",
    "You have already reviewed this piece. Edit your review instead.",
)
REVIEW_TEXT_REFUSED: Final = Problem(
    status.HTTP_422_UNPROCESSABLE_CONTENT,
    "text_refused",
    "Please remove offensive language from your review.",
)
REVIEW_STALE: Final = Problem(
    status.HTTP_409_CONFLICT,
    "stale",
    "The review changed while you were reading it. Reload to see the latest version.",
)
