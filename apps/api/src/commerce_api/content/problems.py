"""Every content error, by stable machine code."""

from typing import Final

from fastapi import status

from commerce_api.catalog.problems import Problem

_404: Final = status.HTTP_404_NOT_FOUND
_409: Final = status.HTTP_409_CONFLICT
_422: Final = status.HTTP_422_UNPROCESSABLE_CONTENT

PAGE_NOT_FOUND: Final = Problem(_404, "not_found", "Page not found.")
FAQ_NOT_FOUND: Final = Problem(_404, "not_found", "Question not found.")
REDIRECT_NOT_FOUND: Final = Problem(_404, "not_found", "Redirect not found.")
PATH_TAKEN: Final = Problem(_409, "path_taken", "Another page or post already uses this address.")
FROM_TAKEN: Final = Problem(_409, "from_taken", "Another redirect already starts at this address.")
# A visitor should reach the final page in one hop: search engines stop following long chains.
REDIRECT_CHAIN: Final = Problem(
    _422,
    "redirect_chain",
    "{path} already redirects to {target}. Point this redirect straight at the final address.",
)
REDIRECT_INTO: Final = Problem(
    _422,
    "redirect_into",
    "{count} redirect(s) already lead to {path}; it cannot redirect onwards. "
    "Re-point them first, or edit this one's target instead.",
)
ORDER_MISMATCH: Final = Problem(
    _422, "order_mismatch", "Send every question of the topic exactly once."
)
REDIRECT_SELF: Final = Problem(_422, "redirect_self", "A redirect cannot point at itself.")
