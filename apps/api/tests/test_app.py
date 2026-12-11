import json
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel

from commerce_api.errors import register_error_handlers
from commerce_api.main import build_app, create_app, create_app_from_env
from commerce_api.middleware import SECURITY_HEADERS
from commerce_api.openapi_export import main as export_main
from commerce_api.openapi_export import render_openapi
from commerce_api.resources import Resources
from tests.conftest import PRODUCTION_ENV, make_settings


def test_liveness_and_security_headers() -> None:
    with TestClient(create_app(make_settings())) as client:
        response = client.get("/health/live")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    for header, value in SECURITY_HEADERS.items():
        assert response.headers[header] == value
    assert "Strict-Transport-Security" not in response.headers


def test_hsts_enabled_in_production() -> None:
    settings = make_settings(**PRODUCTION_ENV)
    with TestClient(create_app(settings)) as client:
        response = client.get("/health/live")
    assert response.headers["Strict-Transport-Security"].startswith("max-age=63072000")


def test_docs_hidden_in_production() -> None:
    settings = make_settings(**PRODUCTION_ENV)
    with TestClient(create_app(settings)) as client:
        assert client.get("/openapi.json").status_code == 404
        assert client.get("/docs").status_code == 404


def test_request_id_propagated_when_well_formed() -> None:
    with TestClient(create_app(make_settings())) as client:
        good = client.get("/health/live", headers={"X-Request-ID": "abcd1234-ef56"})
        bad = client.get("/health/live", headers={"X-Request-ID": "<script>"})
    assert good.headers["X-Request-ID"] == "abcd1234-ef56"
    assert bad.headers["X-Request-ID"] != "<script>"
    assert len(bad.headers["X-Request-ID"]) == 36


def test_cors_allows_only_configured_origins() -> None:
    with TestClient(create_app(make_settings())) as client:
        allowed = client.options(
            "/health/live",
            headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "GET"},
        )
        denied = client.options(
            "/health/live",
            headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"},
        )
    assert allowed.headers["access-control-allow-origin"] == "http://localhost:3000"
    assert "access-control-allow-origin" not in denied.headers


def test_readiness_reports_unavailable_dependencies() -> None:
    # Settings point at 127.0.0.1:1, where nothing listens.
    with TestClient(create_app(make_settings())) as client:
        response = client.get("/health/ready")
    assert response.status_code == 503
    assert response.json() == {
        "status": "unavailable",
        "checks": {"database": "fail", "redis": "fail"},
    }


def test_lifespan_stores_typed_resources() -> None:
    app = create_app(make_settings())
    with TestClient(app):
        resources = app.state.resources
        assert isinstance(resources, Resources)


def test_readiness_without_lifespan_fails_closed() -> None:
    # build_app() has no lifespan, so no pools exist: the dependency must refuse, not crash open.
    client = TestClient(build_app(expose_docs=False), raise_server_exceptions=False)
    response = client.get("/health/ready")
    assert response.status_code == 500
    assert response.json() == {"detail": "Internal server error"}


def test_create_app_from_env(env: dict[str, str]) -> None:
    assert env["ENVIRONMENT"] == "test"
    assert isinstance(create_app_from_env(), FastAPI)


class _Body(BaseModel):
    quantity: int


def _app_with_failing_routes() -> FastAPI:
    app = FastAPI()
    register_error_handlers(app)

    @app.post("/echo")
    def echo(body: _Body) -> _Body:
        return body

    @app.get("/boom")
    def boom() -> None:
        msg = "database password=hunter2 exploded"
        raise RuntimeError(msg)

    return app


def test_validation_errors_do_not_echo_input() -> None:
    client = TestClient(_app_with_failing_routes())
    response = client.post("/echo", json={"quantity": "hunter2-secret"})
    assert response.status_code == 422
    assert "hunter2" not in response.text
    assert response.json()["detail"][0]["loc"] == ["body", "quantity"]


def test_unhandled_errors_are_generic() -> None:
    client = TestClient(_app_with_failing_routes(), raise_server_exceptions=False)
    response = client.get("/boom")
    assert response.status_code == 500
    assert response.json() == {"detail": "Internal server error"}


def test_openapi_export_is_deterministic(tmp_path: Path) -> None:
    rendered = render_openapi()
    assert rendered == render_openapi()
    schema = json.loads(rendered)
    assert {"/health/live", "/health/ready", "/auth/login", "/admin/auth/login"} <= set(
        schema["paths"]
    )
    # The committed contract the TypeScript client is generated from must not drift.
    committed = Path(__file__).parents[3] / "packages/api-client/openapi.json"
    assert committed.read_text(encoding="utf-8") == rendered

    target = tmp_path / "openapi.json"
    assert export_main([str(target)]) == 0
    assert target.read_text(encoding="utf-8") == rendered
    assert export_main([]) == 2
