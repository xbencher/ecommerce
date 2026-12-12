from functools import lru_cache
from typing import Annotated

from arq.connections import RedisSettings
from pydantic import AnyHttpUrl, Field, PostgresDsn, RedisDsn, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from commerce_api.settings import Blank, Environment, LogLevel, RazorpayKeyId


class WorkerConfig(BaseSettings):
    """Worker process configuration; validated at import time by the arq entrypoint."""

    model_config = SettingsConfigDict(case_sensitive=True, extra="ignore", frozen=True)

    ENVIRONMENT: Environment
    REDIS_URL: SecretStr
    LOG_LEVEL: LogLevel = "INFO"
    # The storefront's revalidation endpoint and the HMAC secret both sides share.
    REVALIDATE_URL: AnyHttpUrl
    REVALIDATE_SECRET: Annotated[SecretStr, Field(min_length=32)]
    # The app role: the worker cancels unpaid orders past their deadline (ADR 0014).
    DATABASE_URL: SecretStr
    # Optional, as for the API: without them, unpaid orders that opened a payment are kept
    # until the provider can be asked whether money arrived.
    RAZORPAY_KEY_ID: Annotated[RazorpayKeyId | None, Blank] = None
    RAZORPAY_KEY_SECRET: Annotated[SecretStr | None, Blank] = None
    RAZORPAY_WEBHOOK_SECRET: Annotated[SecretStr | None, Blank] = None

    @field_validator("REDIS_URL")
    @classmethod
    def _valid_redis_dsn(cls, value: SecretStr) -> SecretStr:
        RedisDsn(value.get_secret_value())
        return value

    @field_validator("DATABASE_URL")
    @classmethod
    def _asyncpg_dsn(cls, value: SecretStr) -> SecretStr:
        if PostgresDsn(value.get_secret_value()).scheme != "postgresql+asyncpg":
            msg = "DATABASE_URL must use the postgresql+asyncpg scheme"
            raise ValueError(msg)
        return value

    def redis_settings(self) -> RedisSettings:
        return RedisSettings.from_dsn(self.REDIS_URL.get_secret_value())


@lru_cache(maxsize=1)
def get_worker_config() -> WorkerConfig:
    return WorkerConfig()
