"""Every customisation error the API can return, by stable machine code."""

from typing import Final

from fastapi import status

from commerce_api.catalog.problems import Problem

_404: Final = status.HTTP_404_NOT_FOUND
_409: Final = status.HTTP_409_CONFLICT
_413: Final = status.HTTP_413_CONTENT_TOO_LARGE
_422: Final = status.HTTP_422_UNPROCESSABLE_CONTENT
_503: Final = status.HTTP_503_SERVICE_UNAVAILABLE

NOT_CUSTOMIZABLE: Final = Problem(_404, "not_found", "This product cannot be customised.")
TEMPLATE_NOT_FOUND: Final = Problem(
    _404, "not_found", "Upload a front mockup to start this product's customisation."
)
OPTION_NOT_FOUND: Final = Problem(_404, "not_found", "Customisation option not found.")
VALUE_NOT_FOUND: Final = Problem(_404, "not_found", "Option value not found.")
DESIGN_NOT_FOUND: Final = Problem(_404, "not_found", "Design not found.")
UPLOAD_NOT_FOUND: Final = Problem(_404, "not_found", "Image not found.")
UPLOAD_IN_ORDER: Final = Problem(
    _409,
    "upload_in_order",
    "This image is part of an order, so the atelier keeps it with that order.",
)
RAW_MATERIAL_NOT_FOUND: Final = Problem(_404, "not_found", "Raw material not found.")

UPLOADS_NOT_ACCEPTED: Final = Problem(
    _422, "uploads_not_accepted", "This product does not take an image."
)
UPLOAD_TOO_LARGE: Final = Problem(_413, "image_too_large", "Images must be {mb} MB or smaller.")
UPLOAD_REJECTED: Final = Problem(_422, "upload_rejected", "{reason}")
UPLOAD_UNSAFE: Final = Problem(
    _422, "upload_rejected", "This file can't be used. Please upload a different image."
)
UPLOAD_LIMIT: Final = Problem(
    _409, "upload_limit", "You have reached the number of images you can keep. Remove some first."
)
SCAN_UNAVAILABLE: Final = Problem(
    _503, "scan_unavailable", "We can't accept uploads right now. Please try again shortly."
)

DESIGN_INVALID: Final = Problem(_422, "design_invalid", "{reason}")
DESIGN_LIMIT: Final = Problem(
    _409, "design_limit", "You have reached the number of designs you can save. Remove some first."
)

CODE_TAKEN: Final = Problem(_409, "code_taken", "Another option or value already uses this code.")
ZONE_IN_USE: Final = Problem(
    _422, "zone_in_use", "Zone '{zone}' is used by option '{option}'; update that option first."
)
UNKNOWN_ZONE: Final = Problem(_422, "unknown_zone", "Zone '{zone}' does not exist on this mockup.")
BACK_IN_USE: Final = Problem(
    _422, "back_in_use", "Remove the back zones before removing the back mockup."
)
BACK_MOCKUP_MISSING: Final = Problem(
    _422, "back_mockup_missing", "Upload a back mockup before adding back zones."
)
VALUES_NOT_ALLOWED: Final = Problem(
    _422, "values_not_allowed", "{kind} options take no values; they are set by the customer."
)
FONT_REQUIRED: Final = Problem(_422, "font_required", "Font values need a font family.")
MOCKUP_SHAPE: Final = Problem(
    _422, "mockup_shape", "Front and back mockups must have the same shape (aspect ratio)."
)
RULES_MISMATCH: Final = Problem(_422, "rules_mismatch", "{reason}")
