import re
import time
import uuid
from collections.abc import Awaitable, Callable

import structlog
from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from commerce_api.errors import INTERNAL_ERROR, error_response

log = structlog.get_logger("commerce_api.access")

_REQUEST_ID_HEADER = "x-request-id"
_SERVER_ERROR = 500
_VALID_REQUEST_ID = re.compile(r"^[A-Za-z0-9-]{8,64}$")

SECURITY_HEADERS: dict[str, str] = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Resource-Policy": "same-site",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
    "Cache-Control": "no-store",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}


def _incoming_request_id(scope: Scope) -> str:
    """Propagate a well-formed upstream request id (e.g. from the proxy); otherwise mint one."""
    candidate = Headers(scope=scope).get(_REQUEST_ID_HEADER)
    if candidate is not None and _VALID_REQUEST_ID.fullmatch(candidate):
        return candidate
    return str(uuid.uuid4())


class RequestContextMiddleware:
    """Pure-ASGI middleware: request id, access log and baseline security headers.

    It also answers unhandled exceptions itself: Starlette's own last-resort handler sits
    outside every middleware, so its 500s would otherwise leave without these headers.
    """

    def __init__(
        self,
        app: ASGIApp,
        *,
        enable_hsts: bool,
        on_server_error: Callable[[Scope], Awaitable[None]] | None = None,
    ) -> None:
        self._app = app
        self._enable_hsts = enable_hsts
        # Counts 5xx answers for alerting; must never raise.
        self._on_server_error = on_server_error

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return

        request_id = _incoming_request_id(scope)
        # Dependencies bind more (user_id); start and finish every request with a clean slate.
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(request_id=request_id)
        started = time.perf_counter()
        status_code = 500
        response_started = False

        async def send_wrapper(message: Message) -> None:
            nonlocal status_code, response_started
            if message["type"] == "http.response.start":
                response_started = True
                status_code = int(message["status"])
                headers = MutableHeaders(scope=message)
                headers["X-Request-ID"] = request_id
                for key, value in SECURITY_HEADERS.items():
                    headers.setdefault(key, value)
                if self._enable_hsts:
                    headers["Strict-Transport-Security"] = (
                        "max-age=63072000; includeSubDomains; preload"
                    )
            await send(message)

        try:
            await self._app(scope, receive, send_wrapper)
        except Exception:
            log.exception("http.unhandled_exception", path=scope.get("path"))
            if response_started:
                raise  # too late to answer; the server closes the connection
            # The same generic body as errors._unhandled_error: nothing about the failure
            # leaves the API.
            await error_response(500, INTERNAL_ERROR)(scope, receive, send_wrapper)
        finally:
            log.info(
                "http.request",
                method=scope.get("method"),
                path=scope.get("path"),
                status=status_code,
                duration_ms=round((time.perf_counter() - started) * 1000, 2),
            )
            structlog.contextvars.clear_contextvars()
            if status_code >= _SERVER_ERROR and self._on_server_error is not None:
                await self._on_server_error(scope)
