import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from commerce_api.main import create_app
from commerce_api.middleware import SECURITY_HEADERS
from commerce_api.text_guard import NulGuardMiddleware, has_nul_escape
from tests.conftest import make_settings


def _echo_app() -> FastAPI:
    app = FastAPI()

    @app.post("/echo")
    async def echo(request: Request) -> dict[str, int]:
        return {"bytes": len(await request.body())}

    @app.get("/echo")
    async def echo_query(q: str = "") -> dict[str, str]:
        return {"q": q}

    app.add_middleware(NulGuardMiddleware)
    return app


@pytest.mark.parametrize(
    ("body", "refused"),
    [
        (rb'{"a": "x\u0000y"}', True),
        (rb'{"a": "\\\u0000"}', True),  # an escaped backslash, then a real NUL
        (rb'{"a": "\\u0000"}', False),  # a literal backslash followed by "u0000"
        (rb'{"a": "\\\\u0000"}', False),
        (rb'{"a": "\u00001"}', True),
        (rb'{"a": "\u0001"}', False),
        (rb'{"a": "plain"}', False),
    ],
)
def test_only_real_nul_escapes_are_detected(body: bytes, *, refused: bool) -> None:
    assert has_nul_escape(body) is refused


def test_json_with_nul_is_refused_and_clean_json_reaches_the_route() -> None:
    with TestClient(_echo_app()) as client:
        refused = client.post(
            "/echo", content=rb'{"name": "a\u0000b"}', headers={"content-type": "application/json"}
        )
        passed = client.post(
            "/echo", content=b'{"name": "ab"}', headers={"content-type": "application/json"}
        )
    assert refused.status_code == 422
    assert refused.json() == {
        "code": "invalid_text",
        "detail": "Text cannot contain NUL characters.",
    }
    # The body read ahead is replayed whole to the route.
    assert passed.status_code == 200
    assert passed.json() == {"bytes": len(b'{"name": "ab"}')}


def test_nul_in_the_query_string_is_refused() -> None:
    with TestClient(_echo_app()) as client:
        assert client.get("/echo?q=a%00b").status_code == 422
        assert client.get("/echo?q=a%2500b").json() == {"q": "a%00b"}


def test_non_json_bodies_stream_through_unread() -> None:
    raw = b"\x00binary\x00" * 10
    with TestClient(_echo_app()) as client:
        response = client.post(
            "/echo", content=raw, headers={"content-type": "application/octet-stream"}
        )
    assert response.json() == {"bytes": len(raw)}


def test_the_real_app_refuses_before_routing_with_security_headers() -> None:
    with TestClient(create_app(make_settings())) as client:
        response = client.post(
            "/newsletter/subscribe",
            content=rb'{"email": "a\u0000b@example.com", "consent": true, "turnstile_token": "t"}',
            headers={"content-type": "application/json"},
        )
    assert response.status_code == 422
    assert response.json()["code"] == "invalid_text"
    for header, value in SECURITY_HEADERS.items():
        assert response.headers[header] == value
    assert response.headers["X-Request-ID"]
