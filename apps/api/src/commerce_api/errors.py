from collections.abc import Mapping

import structlog
from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

log = structlog.get_logger(__name__)


class ErrorResponse(BaseModel):
    """Body of every handled 4xx: a stable machine code plus a safe, human message."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    code: str
    detail: str


class ApiError(Exception):
    """An expected failure with a client-safe message. Never carries internal detail."""

    def __init__(
        self,
        status_code: int,
        code: str,
        detail: str,
        *,
        headers: Mapping[str, str] | None = None,
    ) -> None:
        super().__init__(code)
        self.status_code = status_code
        self.code = code
        self.detail = detail
        self.headers = dict(headers or {})


async def _api_error(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, ApiError):
        return await _unhandled_error(request, exc)
    body = ErrorResponse(code=exc.code, detail=exc.detail)
    return JSONResponse(
        status_code=exc.status_code, content=body.model_dump(), headers=exc.headers or None
    )


async def _validation_error(_request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, RequestValidationError):
        return await _unhandled_error(_request, exc)
    # Echoing submitted values back can leak secrets (passwords, tokens): return location,
    # message and type only.
    detail = [
        {
            "loc": list(err.get("loc", ())),
            "msg": str(err.get("msg", "")),
            "type": str(err.get("type", "")),
        }
        for err in exc.errors()
    ]
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, content={"detail": detail}
    )


async def _unhandled_error(request: Request, exc: Exception) -> JSONResponse:
    log.error("http.unhandled_exception", path=request.url.path, exc_info=exc)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"detail": "Internal server error"},
    )


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(ApiError, _api_error)
    app.add_exception_handler(RequestValidationError, _validation_error)
    app.add_exception_handler(Exception, _unhandled_error)
