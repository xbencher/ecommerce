from functools import lru_cache
from typing import Annotated, Literal, Self

from arq.connections import RedisSettings
from pydantic import (
    AnyHttpUrl,
    Field,
    PostgresDsn,
    RedisDsn,
    SecretStr,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict

from commerce_api.media.storage import S3Access
from commerce_api.settings import Blank, Environment, LogLevel, RazorpayKeyId

BucketName = Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9-]{1,61}[a-z0-9]$")]
_LOCAL: frozenset[Environment] = frozenset({"development", "test", "ci"})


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

    # Transactional email (ADR 0016). Locally Mailpit catches everything; deployed
    # environments must use an authenticated, encrypted relay.
    SMTP_HOST: Annotated[str, Field(min_length=1, max_length=253)]
    SMTP_PORT: Annotated[int, Field(ge=1, le=65535)] = 587
    SMTP_SECURITY: Literal["starttls", "tls", "none"] = "starttls"
    SMTP_USERNAME: Annotated[str | None, Blank] = None
    SMTP_PASSWORD: Annotated[SecretStr | None, Blank] = None
    EMAIL_FROM: Annotated[
        str, Field(max_length=254, pattern=r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
    ]
    BRAND_NAME: Annotated[str, Field(min_length=1, max_length=80)]
    # Absolute links in emails: the storefront for customers, the admin for staff alerts.
    STOREFRONT_URL: AnyHttpUrl
    ADMIN_URL: AnyHttpUrl
    # Signs the order links in emails; the API verifies with the same key.
    ORDER_LINK_SECRET: Annotated[SecretStr, Field(min_length=32)]

    # Object storage: mockups and textures (media bucket), customer artwork in and proofs and
    # print bundles out (private uploads bucket).
    S3_ENDPOINT_URL: AnyHttpUrl
    S3_REGION: Annotated[str, Field(min_length=1, max_length=32)] = "auto"
    S3_ACCESS_KEY_ID: SecretStr
    S3_SECRET_ACCESS_KEY: SecretStr
    MEDIA_BUCKET: BucketName
    UPLOADS_BUCKET: BucketName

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

    @model_validator(mode="after")
    def _deployed_mail_is_secure(self) -> Self:
        if self.ENVIRONMENT not in _LOCAL:
            if self.SMTP_SECURITY == "none":
                msg = "SMTP_SECURITY=none is allowed only in local environments"
                raise ValueError(msg)
            if self.SMTP_USERNAME is None or self.SMTP_PASSWORD is None:
                msg = "SMTP_USERNAME and SMTP_PASSWORD are required outside local environments"
                raise ValueError(msg)
            if self.STOREFRONT_URL.scheme != "https" or self.ADMIN_URL.scheme != "https":
                msg = "STOREFRONT_URL and ADMIN_URL must be https outside local environments"
                raise ValueError(msg)
        return self

    def s3_access(self) -> S3Access:
        return S3Access(
            region=self.S3_REGION,
            access_key_id=self.S3_ACCESS_KEY_ID.get_secret_value(),
            secret_access_key=self.S3_SECRET_ACCESS_KEY.get_secret_value(),
        )

    def redis_settings(self) -> RedisSettings:
        return RedisSettings.from_dsn(self.REDIS_URL.get_secret_value())


@lru_cache(maxsize=1)
def get_worker_config() -> WorkerConfig:
    return WorkerConfig()
