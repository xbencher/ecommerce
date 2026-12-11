import pytest
from pydantic import ValidationError

from tests.conftest import make_settings


def test_valid_settings_parse_origins() -> None:
    settings = make_settings()
    assert settings.cors_origins == ["http://localhost:3000", "http://localhost:3001"]
    assert settings.expose_api_docs is True


def test_secrets_are_not_rendered() -> None:
    settings = make_settings()
    assert "secret" not in repr(settings)


def test_rejects_non_asyncpg_database_url() -> None:
    with pytest.raises(ValidationError, match="postgresql\\+asyncpg"):
        make_settings(DATABASE_URL="postgresql://app:secret@db:5432/commerce")


def test_rejects_invalid_redis_url() -> None:
    with pytest.raises(ValidationError):
        make_settings(REDIS_URL="http://not-redis")


def test_rejects_empty_origin_list() -> None:
    with pytest.raises(ValidationError):
        make_settings(CORS_ALLOWED_ORIGINS=" , ")


def test_production_requires_https_origins() -> None:
    with pytest.raises(ValidationError, match="https"):
        make_settings(ENVIRONMENT="production", CORS_ALLOWED_ORIGINS="http://shop.example.com")


def test_production_hides_api_docs() -> None:
    settings = make_settings(
        ENVIRONMENT="production", CORS_ALLOWED_ORIGINS="https://shop.example.com"
    )
    assert settings.expose_api_docs is False


def test_rejects_unknown_environment() -> None:
    with pytest.raises(ValidationError):
        make_settings(ENVIRONMENT="prod")
