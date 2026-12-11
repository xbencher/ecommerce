"""Run against live Postgres/Redis (CI services, or the dev compose override)."""

from fastapi.testclient import TestClient

from commerce_api.main import create_app
from tests.conftest import integration_env, make_settings


def test_readiness_ok_against_live_services() -> None:
    settings = make_settings(
        DATABASE_URL=integration_env("TEST_DATABASE_URL"),
        REDIS_URL=integration_env("TEST_REDIS_URL"),
    )
    with TestClient(create_app(settings)) as client:
        response = client.get("/health/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "checks": {"database": "ok", "redis": "ok"}}
