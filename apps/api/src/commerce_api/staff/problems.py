"""Every staff and role error, by stable machine code."""

from typing import Final

from fastapi import status

from commerce_api.catalog.problems import Problem

_403: Final = status.HTTP_403_FORBIDDEN
_404: Final = status.HTTP_404_NOT_FOUND
_409: Final = status.HTTP_409_CONFLICT
_422: Final = status.HTTP_422_UNPROCESSABLE_CONTENT

STAFF_NOT_FOUND: Final = Problem(_404, "not_found", "Admin user not found.")
ROLE_NOT_FOUND: Final = Problem(_404, "not_found", "Role not found.")
SESSION_NOT_FOUND: Final = Problem(_404, "not_found", "Session not found.")
EMAIL_IN_USE: Final = Problem(_409, "email_in_use", "An account already uses this email address.")
ROLE_KEY_TAKEN: Final = Problem(_409, "code_taken", "Another role already uses this key.")
# Nobody can hand out access they do not have themselves.
CANNOT_GRANT: Final = Problem(
    _403, "cannot_grant", "You cannot grant permissions you do not hold: {missing}."
)
SELF_CHANGE: Final = Problem(
    _409, "self_change", "Ask another administrator to change your own access."
)
LAST_SUPER_ADMIN: Final = Problem(
    _409, "last_super_admin", "The store must keep at least one active Super Admin."
)
SYSTEM_ROLE: Final = Problem(_409, "system_role", "{reason}")
ROLE_IN_USE: Final = Problem(
    _409, "role_in_use", "Remove this role from its {count} member(s) before deleting it."
)
NOT_INVITED: Final = Problem(
    _409, "not_invited", "This admin already set up their access; use Reset access instead."
)
UNKNOWN_PERMISSION: Final = Problem(_422, "unknown_permission", "Unknown permission: {keys}.")
