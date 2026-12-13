"""Every marketing error, by stable machine code."""

from typing import Final

from fastapi import status

from commerce_api.catalog.problems import Problem

_400: Final = status.HTTP_400_BAD_REQUEST
_404: Final = status.HTTP_404_NOT_FOUND
_409: Final = status.HTTP_409_CONFLICT
_422: Final = status.HTTP_422_UNPROCESSABLE_CONTENT

COUPON_NOT_FOUND: Final = Problem(_404, "not_found", "Coupon not found.")
COLLECTION_NOT_FOUND: Final = Problem(_404, "not_found", "Collection not found.")
BANNER_NOT_FOUND: Final = Problem(_404, "not_found", "Banner not found.")
CODE_TAKEN: Final = Problem(_409, "code_taken", "Another coupon already uses this code.")
COUPON_REDEEMED: Final = Problem(
    _409,
    "coupon_redeemed",
    "This coupon has been used, so its code and discount can no longer change. "
    "Deactivate it and create a new one.",
)
SLUG_TAKEN: Final = Problem(_409, "slug_taken", "Another collection already uses this address.")
UNKNOWN_REFERENCE: Final = Problem(_422, "unknown_reference", "Unknown {kind}: {ids}.")
WRONG_PLACEMENT: Final = Problem(
    _422, "wrong_placement", "A {kind} section needs a {placement} banner."
)
BANNER_IN_USE: Final = Problem(
    _409, "banner_in_use", "The homepage shows this banner; remove it from the homepage first."
)
CHALLENGE_FAILED: Final = Problem(
    _400, "challenge_failed", "We could not verify you are human. Please try again."
)
# 404: a well-formed token that names nothing (unknown, used or expired) is not found.
LINK_INVALID: Final = Problem(
    _404, "link_invalid", "This link is invalid or has expired. Please sign up again."
)
CAMPAIGN_NOT_FOUND: Final = Problem(_404, "not_found", "Campaign not found.")
CAMPAIGN_STATE: Final = Problem(
    _409, "campaign_state", "This campaign is {state}: {what}. Reload the page."
)
SUPPRESSION_NOT_FOUND: Final = Problem(_404, "not_found", "That address is not suppressed.")
