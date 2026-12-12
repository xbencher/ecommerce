"""Refuses NUL characters at the edge of the API.

PostgreSQL cannot store U+0000 in text, so a NUL that reached a query would fail there as a 500,
whichever field carried it. Rather than guard every string field, requests are checked once,
before routing: a JSON body with a `\\u0000` escape, or a path or query string with a NUL, is
answered 422. (A raw 0x00 byte is not valid JSON and is already refused by the parser; lone
surrogates are refused by validation.)
"""

import re
from typing import Final

from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from commerce_api.errors import ErrorResponse

# An unescaped `\u0000`: the escape preceded by an even run of backslashes (`\\u0000` is a
# literal backslash followed by "u0000", which is harmless).
_NUL_ESCAPE: Final = re.compile(rb"(?<!\\)(?:\\\\)*\\u0000")
_NUL_IN_URL: Final = re.compile(rb"%00")
_REFUSAL: Final = ErrorResponse(code="invalid_text", detail="Text cannot contain NUL characters.")


def has_nul_escape(body: bytes) -> bool:
    return _NUL_ESCAPE.search(body) is not None


def _is_json(scope: Scope) -> bool:
    content_type = Headers(scope=scope).get("content-type", "").split(";")[0].strip().lower()
    return content_type == "application/json" or content_type.endswith("+json")


class NulGuardMiddleware:
    """Pure ASGI. Only JSON bodies are read ahead; uploads and forms stream through untouched."""

    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def _refuse(self, scope: Scope, receive: Receive, send: Send) -> None:
        response = JSONResponse(status_code=422, content=_REFUSAL.model_dump())
        await response(scope, receive, send)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        path: str = scope["path"]
        query: bytes = scope["query_string"]
        if "\x00" in path or _NUL_IN_URL.search(query) is not None:
            await self._refuse(scope, receive, send)
            return
        if not _is_json(scope):
            await self._app(scope, receive, send)
            return
        # The route would read the whole JSON body anyway; read it here first, then replay it.
        chunks: list[bytes] = []
        while True:
            message = await receive()
            if message["type"] != "http.request":
                # The client went away: nothing to answer.
                return
            chunks.append(message.get("body", b""))
            if not message.get("more_body", False):
                break
        body = b"".join(chunks)
        if has_nul_escape(body):
            await self._refuse(scope, receive, send)
            return
        replayed = False

        async def replay() -> Message:
            nonlocal replayed
            if replayed:
                return await receive()
            replayed = True
            return {"type": "http.request", "body": body, "more_body": False}

        await self._app(scope, replay, send)
