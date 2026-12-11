from functools import lru_cache
from typing import Annotated

from arq.connections import RedisSettings
from pydantic import AnyHttpUrl, Field, RedisDsn, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from commerce_api.settings import Environment, LogLevel


class WorkerConfig(BaseSettings):
    """Worker process configuration; validated at import time by the arq entrypoint."""

    model_config = SettingsConfigDict(case_sensitive=True, extra="ignore", frozen=True)

    ENVIRONMENT: Environment
    REDIS_URL: SecretStr
    LOG_LEVEL: LogLevel = "INFO"
    # The storefront's revalidation endpoint and the HMAC secret both sides share.
    REVALIDATE_URL: AnyHttpUrl
    REVALIDATE_SECRET: Annotated[SecretStr, Field(min_length=32)]

    @field_validator("REDIS_URL")
    @classmethod
    def _valid_redis_dsn(cls, value: SecretStr) -> SecretStr:
        RedisDsn(value.get_secret_value())
        return value

    def redis_settings(self) -> RedisSettings:
        return RedisSettings.from_dsn(self.REDIS_URL.get_secret_value())


@lru_cache(maxsize=1)
def get_worker_config() -> WorkerConfig:
    return WorkerConfig()
