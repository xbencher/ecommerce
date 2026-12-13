import hmac
import ipaddress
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

from commerce_api.auth.totp import TotpKeys
from commerce_api.auth.turnstile import TEST_SECRETS as TURNSTILE_TEST_SECRETS

Environment = Literal["development", "test", "ci", "staging", "production"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR"]

_DEPLOYED: frozenset[Environment] = frozenset({"staging", "production"})

_AES_256_KEY_HEX_LENGTH = 64
_MIN_TOKEN_LENGTH = 32
_MIN_PAYMENT_SECRET = 16

IPNetwork = ipaddress.IPv4Network | ipaddress.IPv6Network


def _blank_to_none(value: object) -> object:
    """Compose passes an unset optional variable as an empty string: treat it as unset."""
    if isinstance(value, str) and not value.strip():
        return None
    return value


Blank = BeforeValidator(_blank_to_none)
RazorpayKeyId = Annotated[str, Field(pattern=r"^rzp_(test|live)_[A-Za-z0-9]{8,32}$")]


def _check_aes_key(name: str, value: SecretStr) -> None:
    key = value.get_secret_value()
    if len(key) != _AES_256_KEY_HEX_LENGTH or not all(c in "0123456789abcdef" for c in key):
        msg = f"{name} must be 64 lowercase hex characters (256 bits)"
        raise ValueError(msg)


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
    # AES-256-GCM key (64 hex chars) encrypting TOTP secrets at rest.
    TOTP_ENCRYPTION_KEY: SecretStr
    # Set only while rotating: the key being replaced, until `commerce_api.auth.rotate_totp`
    # has re-encrypted every secret (docs/runbooks/operations.md).
    TOTP_ENCRYPTION_KEY_PREVIOUS: Annotated[SecretStr | None, Blank] = None
    TURNSTILE_SECRET_KEY: SecretStr
    # k-anonymity check against Have I Been Pwned on signup and password change.
    PASSWORD_BREACH_CHECK: bool = True
    # Optional CIDR allowlist for the admin API, on top of Cloudflare Access. Empty = off.
    ADMIN_IP_ALLOWLIST: Annotated[
        tuple[IPNetwork, ...], NoDecode, BeforeValidator(_split_origins)
    ] = ()

    # Storefront servers (web containers) whose catalog reads without a forwarded shopper IP
    # are page-cache fills, rate-limited as one budget instead of as a single shopper.
    STOREFRONT_IPS: Annotated[
        tuple[ipaddress.IPv4Address | ipaddress.IPv6Address, ...],
        NoDecode,
        BeforeValidator(_split_origins),
    ] = ()

    # Object storage (Cloudflare R2 in production; any S3-compatible server locally).
    S3_ENDPOINT_URL: AnyHttpUrl
    S3_REGION: Annotated[str, Field(min_length=1, max_length=32)] = "auto"
    S3_ACCESS_KEY_ID: SecretStr
    S3_SECRET_ACCESS_KEY: SecretStr
    # Public bucket for curated catalog media (customer uploads use a private bucket, CP-6).
    MEDIA_BUCKET: Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9-]{1,61}[a-z0-9]$")]
    # Where that bucket is served from (R2 custom domain behind the Cloudflare CDN).
    MEDIA_PUBLIC_BASE_URL: AnyHttpUrl
    # Private bucket for customer uploads: no public access, read only through short-lived
    # signed URLs (ADR 0013).
    UPLOADS_BUCKET: Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9-]{1,61}[a-z0-9]$")]
    # Host the browser reaches for signed URLs, when it differs from S3_ENDPOINT_URL (local
    # stacks: the API talks to `media:8333`, browsers to `localhost:8333`).
    S3_PRESIGN_ENDPOINT_URL: AnyHttpUrl | None = None
    UPLOAD_URL_TTL_SECONDS: Annotated[int, Field(ge=60, le=3600)] = 600
    # clamd (ClamAV daemon) on the internal network; every customer upload is scanned there.
    CLAMAV_HOST: Annotated[str, Field(min_length=1, max_length=253)]
    CLAMAV_PORT: Annotated[int, Field(ge=1, le=65535)] = 3310
    # Bearer token an uptime monitor sends to GET /health/alerts (ADR 0020); unset, that
    # endpoint answers 404. At least 32 characters (`openssl rand -hex 32`).
    ALERTS_TOKEN: Annotated[SecretStr | None, Blank] = None
    # Razorpay (ADR 0014). All three or none: without them checkout answers "payments
    # unavailable" (local stacks); deployed environments must set live keys.
    RAZORPAY_KEY_ID: Annotated[RazorpayKeyId | None, Blank] = None
    RAZORPAY_KEY_SECRET: Annotated[SecretStr | None, Blank] = None
    RAZORPAY_WEBHOOK_SECRET: Annotated[SecretStr | None, Blank] = None
    # HMAC key for the signed order links in emails (guests open their order with them). The
    # worker signs with the same key; rotating it invalidates links already sent (ADR 0016).
    ORDER_LINK_SECRET: Annotated[SecretStr, Field(min_length=32)]

    @property
    def storefront_ips(self) -> frozenset[str]:
        return frozenset(str(address) for address in self.STOREFRONT_IPS)

    @model_validator(mode="after")
    def _validate_keys(self) -> Self:
        alerts = self.ALERTS_TOKEN
        if alerts is not None and len(alerts.get_secret_value()) < _MIN_TOKEN_LENGTH:
            msg = "ALERTS_TOKEN must be at least 32 characters"
            raise ValueError(msg)
        _check_aes_key("TOTP_ENCRYPTION_KEY", self.TOTP_ENCRYPTION_KEY)
        if self.TOTP_ENCRYPTION_KEY_PREVIOUS is not None:
            _check_aes_key("TOTP_ENCRYPTION_KEY_PREVIOUS", self.TOTP_ENCRYPTION_KEY_PREVIOUS)
            if hmac.compare_digest(
                self.TOTP_ENCRYPTION_KEY_PREVIOUS.get_secret_value(),
                self.TOTP_ENCRYPTION_KEY.get_secret_value(),
            ):
                msg = "TOTP_ENCRYPTION_KEY_PREVIOUS must differ from TOTP_ENCRYPTION_KEY"
                raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _validate_urls(self) -> Self:
        db = PostgresDsn(self.DATABASE_URL.get_secret_value())
        if db.scheme != "postgresql+asyncpg":
            msg = "DATABASE_URL must use the postgresql+asyncpg scheme"
            raise ValueError(msg)
        RedisDsn(self.REDIS_URL.get_secret_value())
        if self.UPLOADS_BUCKET == self.MEDIA_BUCKET:
            msg = "UPLOADS_BUCKET must be a separate, private bucket, not MEDIA_BUCKET"
            raise ValueError(msg)
        if self.ENVIRONMENT in _DEPLOYED:
            if self.TURNSTILE_SECRET_KEY.get_secret_value() in TURNSTILE_TEST_SECRETS:
                msg = "TURNSTILE_SECRET_KEY is a Cloudflare test key; use a real secret"
                raise ValueError(msg)
            if not self.PASSWORD_BREACH_CHECK:
                msg = "PASSWORD_BREACH_CHECK cannot be disabled outside local environments"
                raise ValueError(msg)
            if self.MEDIA_PUBLIC_BASE_URL.scheme != "https":
                msg = "MEDIA_PUBLIC_BASE_URL must be https outside local environments"
                raise ValueError(msg)
            if self.presign_endpoint.startswith("http://"):
                msg = "signed upload URLs must be https outside local environments"
                raise ValueError(msg)
            insecure = [str(o) for o in self.CORS_ALLOWED_ORIGINS if o.scheme != "https"]
            if insecure:
                msg = "CORS_ALLOWED_ORIGINS must be https outside local environments"
                raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _validate_payments(self) -> Self:
        parts = (self.RAZORPAY_KEY_ID, self.RAZORPAY_KEY_SECRET, self.RAZORPAY_WEBHOOK_SECRET)
        configured = [part is not None for part in parts]
        if any(configured) and not all(configured):
            msg = "set RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET and RAZORPAY_WEBHOOK_SECRET together"
            raise ValueError(msg)
        secrets = [part for part in parts[1:] if isinstance(part, SecretStr)]
        if any(len(secret.get_secret_value()) < _MIN_PAYMENT_SECRET for secret in secrets):
            msg = "Razorpay secrets look truncated"
            raise ValueError(msg)
        if self.ENVIRONMENT in _DEPLOYED and not all(configured):
            msg = "Razorpay keys are required outside local environments"
            raise ValueError(msg)
        if (
            self.ENVIRONMENT == "production"
            and self.RAZORPAY_KEY_ID is not None
            and not self.RAZORPAY_KEY_ID.startswith("rzp_live_")
        ):
            msg = "production must use live Razorpay keys"
            raise ValueError(msg)
        return self

    @property
    def expose_api_docs(self) -> bool:
        """Interactive docs and the OpenAPI document are never served from deployed envs."""
        return self.ENVIRONMENT not in _DEPLOYED

    @property
    def totp_keys(self) -> TotpKeys:
        previous = self.TOTP_ENCRYPTION_KEY_PREVIOUS
        return TotpKeys(
            current=bytes.fromhex(self.TOTP_ENCRYPTION_KEY.get_secret_value()),
            previous=None if previous is None else bytes.fromhex(previous.get_secret_value()),
        )

    @property
    def media_base_url(self) -> str:
        return str(self.MEDIA_PUBLIC_BASE_URL).rstrip("/")

    @property
    def presign_endpoint(self) -> str:
        return str(self.S3_PRESIGN_ENDPOINT_URL or self.S3_ENDPOINT_URL).rstrip("/")

    @property
    def cors_origins(self) -> list[str]:
        return [str(origin).rstrip("/") for origin in self.CORS_ALLOWED_ORIGINS]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
