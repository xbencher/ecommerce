from functools import lru_cache
from typing import Annotated, Literal, Self

from pydantic import (
    AnyHttpUrl,
    BeforeValidator,
    Field,
    PostgresDsn,
    RedisDsn,
    SecretStr,
    model_validator,
)
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

Environment = Literal["development", "test", "ci", "staging", "production"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR"]

_DEPLOYED: frozenset[Environment] = frozenset({"staging", "production"})


def _split_origins(value: object) -> object:
    """Accept a comma-separated env value (`https://a.com,https://b.com`)."""
    if isinstance(value, str):
        return [part.strip() for part in value.split(",") if part.strip()]
    return value


class Settings(BaseSettings):
    """Process configuration, parsed once at boot. Invalid values abort startup."""

    model_config = SettingsConfigDict(
        env_prefix="",
        case_sensitive=True,
        extra="ignore",
        frozen=True,
        validate_default=True,
    )

    ENVIRONMENT: Environment
    BRAND_NAME: Annotated[str, Field(min_length=1, max_length=80)]
    DATABASE_URL: SecretStr
    REDIS_URL: SecretStr
    CORS_ALLOWED_ORIGINS: Annotated[
        tuple[AnyHttpUrl, ...], NoDecode, BeforeValidator(_split_origins), Field(min_length=1)
    ]
    LOG_LEVEL: LogLevel = "INFO"

    @model_validator(mode="after")
    def _validate_urls(self) -> Self:
        db = PostgresDsn(self.DATABASE_URL.get_secret_value())
        if db.scheme != "postgresql+asyncpg":
            msg = "DATABASE_URL must use the postgresql+asyncpg scheme"
            raise ValueError(msg)
        RedisDsn(self.REDIS_URL.get_secret_value())
        if self.ENVIRONMENT in _DEPLOYED:
            insecure = [str(o) for o in self.CORS_ALLOWED_ORIGINS if o.scheme != "https"]
            if insecure:
                msg = "CORS_ALLOWED_ORIGINS must be https outside local environments"
                raise ValueError(msg)
        return self

    @property
    def expose_api_docs(self) -> bool:
        """Interactive docs and the OpenAPI document are never served from deployed envs."""
        return self.ENVIRONMENT not in _DEPLOYED

    @property
    def cors_origins(self) -> list[str]:
        return [str(origin).rstrip("/") for origin in self.CORS_ALLOWED_ORIGINS]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
