from typing import Annotated, Final

from fastapi import Depends, status

from commerce_api.auth.deps import Db, Meta, Res
from commerce_api.auth.service import AuthService
from commerce_api.errors import ErrorResponse


def auth_service(db: Db, resources: Res, meta: Meta) -> AuthService:
    return AuthService(db, resources, meta)


Service = Annotated[AuthService, Depends(auth_service)]

Responses = dict[int | str, dict[str, object]]

ERROR: Final[dict[str, object]] = {"model": ErrorResponse}
ERRORS_PUBLIC: Final[Responses] = {
    status.HTTP_400_BAD_REQUEST: ERROR,
    status.HTTP_401_UNAUTHORIZED: ERROR,
    status.HTTP_429_TOO_MANY_REQUESTS: ERROR,
}
# Endpoints that take an emailed link's token: an unknown, used or expired one is a 404.
ERRORS_LINK: Final[Responses] = {
    **ERRORS_PUBLIC,
    status.HTTP_404_NOT_FOUND: ERROR,
    status.HTTP_422_UNPROCESSABLE_CONTENT: ERROR,
}
ERRORS_AUTHENTICATED: Final[Responses] = {
    status.HTTP_401_UNAUTHORIZED: ERROR,
    status.HTTP_409_CONFLICT: ERROR,
    status.HTTP_422_UNPROCESSABLE_CONTENT: ERROR,
    status.HTTP_429_TOO_MANY_REQUESTS: ERROR,
}
