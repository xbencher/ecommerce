"""One error contract for every response the API sends (ADR 0019).

Every error body is an `ErrorResponse`: a stable machine `code` and a safe, human `detail`;
request-validation failures also list the fields at fault in `errors`. That holds for errors
the framework raises too (malformed JSON, unknown route, wrong method, validation), and the
OpenAPI document says so on every operation (`document_errors`).
"""

from collections.abc import Iterable, Iterator, Mapping
from http import HTTPStatus
from typing import Final

import structlog
from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.routing import BaseRoute, Match

log = structlog.get_logger(__name__)


class FieldError(BaseModel):
    """One invalid value: where it is, what is wrong, and the rule's identifier."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    loc: list[str | int]
    msg: str
    type: str


class ErrorResponse(BaseModel):
    """Body of every error: a stable machine code plus a safe, human message."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    code: str
    detail: str
    # Request validation only (code `invalid_request`).
    errors: list[FieldError] | None = None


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


def error_response(
    status_code: int,
    body: ErrorResponse,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content=body.model_dump(exclude_none=True),
        headers=dict(headers) if headers else None,
    )


INTERNAL_ERROR: Final = ErrorResponse(code="internal_error", detail="Internal server error")

# Errors the framework raises before a route runs: code and message per status.
_FRAMEWORK: Final[dict[int, tuple[str, str]]] = {
    status.HTTP_400_BAD_REQUEST: ("malformed_request", "The request body could not be read."),
    status.HTTP_404_NOT_FOUND: ("not_found", "There is nothing at this address."),
    status.HTTP_405_METHOD_NOT_ALLOWED: (
        "method_not_allowed",
        "This address does not accept that method.",
    ),
}


async def _api_error(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, ApiError):
        return await _unhandled_error(request, exc)
    body = ErrorResponse(code=exc.code, detail=exc.detail)
    return error_response(exc.status_code, body, exc.headers)


async def _validation_error(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, RequestValidationError):
        return await _unhandled_error(request, exc)
    # Echoing submitted values back can leak secrets (passwords, tokens): return location,
    # message and type only.
    errors = [
        FieldError(
            loc=[part for part in err.get("loc", ()) if isinstance(part, str | int)],
            msg=str(err.get("msg", "")),
            type=str(err.get("type", "")),
        )
        for err in exc.errors()
    ]
    body = ErrorResponse(
        code="invalid_request", detail="Some values in the request are not valid.", errors=errors
    )
    return error_response(status.HTTP_422_UNPROCESSABLE_CONTENT, body)


def _leaf_routes(routes: Iterable[object]) -> Iterator[BaseRoute]:
    """Routes, looking inside included routers (FastAPI keeps each as one wrapper route)."""
    for route in routes:
        inner = getattr(getattr(route, "original_router", None), "routes", None)
        if isinstance(inner, list):
            yield from _leaf_routes(inner)
        elif isinstance(route, BaseRoute):
            yield route


def allowed_methods(request: Request) -> str:
    """Every method any route at this path accepts. Starlette's own 405 lists only the first
    matching route's, and each method here is its own route."""
    methods: set[str] = set()
    template: str | None = None  # the first route that matched picks the resource
    for route in _leaf_routes(request.app.router.routes):
        match, _ = route.matches(request.scope)
        path: object = getattr(route, "path", None)
        route_methods: object = getattr(route, "methods", None)
        if match is Match.NONE or not isinstance(path, str):
            continue
        template = template or path
        # `/values/order` also matches `/values/{value_id}`: only the chosen template counts.
        if path == template and isinstance(route_methods, set | frozenset):
            methods.update(str(method) for method in route_methods)
    methods.discard("HEAD")  # implied by GET, never documented
    return ", ".join(sorted(methods))


async def _http_error(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, StarletteHTTPException):
        return await _unhandled_error(request, exc)
    phrase = HTTPStatus(exc.status_code).phrase
    code, detail = _FRAMEWORK.get(exc.status_code, ("http_error", f"{phrase}."))
    headers = dict(exc.headers or {})
    if exc.status_code == status.HTTP_405_METHOD_NOT_ALLOWED:
        headers["Allow"] = allowed_methods(request)
    return error_response(exc.status_code, ErrorResponse(code=code, detail=detail), headers)


async def _unhandled_error(request: Request, exc: Exception) -> JSONResponse:
    log.error("http.unhandled_exception", path=request.url.path, exc_info=exc)
    return error_response(status.HTTP_500_INTERNAL_SERVER_ERROR, INTERNAL_ERROR)


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(ApiError, _api_error)
    app.add_exception_handler(RequestValidationError, _validation_error)
    app.add_exception_handler(StarletteHTTPException, _http_error)
    app.add_exception_handler(Exception, _unhandled_error)


# ---------------------------------------------------------------- OpenAPI

_ERROR_REF: Final = {"$ref": "#/components/schemas/ErrorResponse"}
_METHODS: Final = frozenset({"get", "put", "post", "delete", "patch"})
_NO_NUL: Final = (
    "Text never contains NUL (U+0000): a request with one anywhere in its URL or JSON body is"
    " refused with 422 `invalid_text`."
)


def _error(description: str) -> dict[str, object]:
    return {"description": description, "content": {"application/json": {"schema": _ERROR_REF}}}


def _document(operation: dict[str, object]) -> None:
    responses = operation.setdefault("responses", {})
    if not isinstance(responses, dict):
        return
    # Validation failures share the one error body (FastAPI documents its own by default).
    if "422" in responses or "requestBody" in operation or "parameters" in operation:
        responses["422"] = _error("Some values in the request are not valid")
    if "requestBody" in operation:
        responses.setdefault("400", _error("The request body could not be read"))


def document_errors(schema: dict[str, object]) -> None:
    """Apply the error contract to a generated OpenAPI document, in place (idempotent)."""
    paths = schema.get("paths")
    for item in paths.values() if isinstance(paths, dict) else ():
        if not isinstance(item, dict):
            continue
        for method, operation in item.items():
            if method in _METHODS and isinstance(operation, dict):
                _document(operation)
    components = schema.get("components", {})
    schemas = components.get("schemas", {}) if isinstance(components, dict) else {}
    if isinstance(schemas, dict):
        schemas.pop("HTTPValidationError", None)
        schemas.pop("ValidationError", None)
    info = schema.setdefault("info", {})
    if isinstance(info, dict):
        info["description"] = _NO_NUL
