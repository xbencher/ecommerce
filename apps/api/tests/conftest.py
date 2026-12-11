import os
from collections.abc import Iterator

import pytest

from commerce_api.settings import Settings, get_settings

BASE_ENV: dict[str, str] = {
    "ENVIRONMENT": "test",
    "BRAND_NAME": "Maison Test",
    "DATABASE_URL": "postgresql+asyncpg://app:secret@127.0.0.1:1/commerce",
    "REDIS_URL": "redis://app:secret@127.0.0.1:1/0",
    "CORS_ALLOWED_ORIGINS": "http://localhost:3000,http://localhost:3001",
    "TOTP_ENCRYPTION_KEY": "0" * 64,
    "TURNSTILE_SECRET_KEY": "1x0000000000000000000000000000000AA",
    "PASSWORD_BREACH_CHECK": "false",
}


# Overrides that make BASE_ENV valid for a deployed environment.
PRODUCTION_ENV: dict[str, str] = {
    "ENVIRONMENT": "production",
    "CORS_ALLOWED_ORIGINS": "https://shop.example.com",
    "TURNSTILE_SECRET_KEY": "0x4AAAAAAA-production-secret",
    "PASSWORD_BREACH_CHECK": "true",
}


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch) -> Iterator[dict[str, str]]:
    """A complete, valid environment; tests mutate the returned dict before building Settings."""
    values = dict(BASE_ENV)
    for key, value in values.items():
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()
    yield values
    get_settings.cache_clear()


def make_settings(**overrides: str) -> Settings:
    with pytest.MonkeyPatch.context() as mp:
        for key, value in {**BASE_ENV, **overrides}.items():
            mp.setenv(key, value)
        return Settings()


def integration_env(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        pytest.skip(f"{name} not set: integration test needs a live service")
    return value
