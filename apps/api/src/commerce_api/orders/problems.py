"""Every order-operations error the API can return, by stable machine code."""

from typing import Final

from fastapi import status

from commerce_api.catalog.problems import Problem

_403: Final = status.HTTP_403_FORBIDDEN
_404: Final = status.HTTP_404_NOT_FOUND
_409: Final = status.HTTP_409_CONFLICT
_410: Final = status.HTTP_410_GONE
_422: Final = status.HTTP_422_UNPROCESSABLE_CONTENT
_503: Final = status.HTTP_503_SERVICE_UNAVAILABLE

ORDER_NOT_FOUND: Final = Problem(_404, "not_found", "Order not found.")
REVIEW_NOT_FOUND: Final = Problem(_404, "not_found", "Design not found.")
REFUND_NOT_FOUND: Final = Problem(_404, "not_found", "Refund not found.")
ITEM_NOT_FOUND: Final = Problem(_404, "not_found", "Inventory item not found.")
MATERIAL_NOT_FOUND: Final = Problem(_404, "not_found", "Raw material not found.")
FILE_NOT_READY: Final = Problem(_404, "not_ready", "That file is not ready yet.")
FILE_PURGED: Final = Problem(
    _410, "file_purged", "That file was removed under the retention policy."
)
INVOICE_NOT_ISSUED: Final = Problem(
    _404, "not_issued", "The invoice is issued when the order ships."
)

FORBIDDEN: Final = Problem(_403, "forbidden", "You do not have permission to do that.")
STALE: Final = Problem(
    _409, "stale", "This order changed while you were looking at it. Reload and try again."
)
MOVE_NOT_ALLOWED: Final = Problem(
    _409, "move_not_allowed", "An order cannot go from {source} to {target}."
)
NOTE_REQUIRED: Final = Problem(_422, "note_required", "Add a note explaining why.")
MATERIALS_SHORT: Final = Problem(
    _409, "materials_short", "Not enough material to start production: {details}."
)
INVOICING_UNAVAILABLE: Final = Problem(
    _409,
    "invoicing_unavailable",
    "The store's legal details (name, GSTIN, address) must be set before an order can ship.",
)
REVIEW_STATE: Final = Problem(
    _409, "review_state", "This design is not waiting for that step any more. Reload the page."
)
PROOF_NOT_READY: Final = Problem(
    _409, "proof_not_ready", "The proof is still being prepared. Try again in a minute."
)

NOTHING_TO_REFUND: Final = Problem(_409, "nothing_to_refund", "This order has no captured payment.")
REFUND_TOO_LARGE: Final = Problem(
    _422, "refund_too_large", "At most {available} can still be refunded on this order."
)
REFUND_STATE: Final = Problem(
    _409, "refund_state", "This refund has already been decided. Reload the page."
)
FOUR_EYES: Final = Problem(
    _403, "four_eyes", "A refund must be approved by someone other than the person who asked."
)

SKU_TAKEN: Final = Problem(_409, "code_taken", "Another raw material already uses that code.")
STOCK_NEGATIVE: Final = Problem(
    _422, "stock_negative", "That would leave less stock than is held for open orders."
)
