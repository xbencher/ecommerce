import os
from collections.abc import AsyncIterator, Iterator

import pytest
import structlog
from alembic import command
from redis.asyncio import Redis
from sqlalchemy import delete, make_url
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from commerce_api.checkout.store import SHIPPING_KEY, SHIPPING_ZONES_KEY
from commerce_api.db.migrate import alembic_config
from commerce_api.db.models import Setting
from commerce_api.seed.commerce import SETTINGS as STORE_SETTINGS
from commerce_api.settings import Settings, get_settings

# Tests price pieces well under the free-shipping threshold, so they pin their own rates
# instead of following the demo store's (which a merchant may lower, e.g. to ₹499).
TEST_SHIPPING = {
    "flat_rate_minor": 25_000,
    "free_over_minor": 1_000_000,
    "transit_days_min": 2,
    "transit_days_max": 6,
}

BASE_ENV: dict[str, str] = {
    "ENVIRONMENT": "test",
    "BRAND_NAME": "Maison Test",
    "DATABASE_URL": "postgresql+asyncpg://app:secret@127.0.0.1:1/commerce",
    "REDIS_URL": "redis://app:secret@127.0.0.1:1/0",
    "CORS_ALLOWED_ORIGINS": "http://localhost:3000,http://localhost:3001",
    "TOTP_ENCRYPTION_KEY": "0" * 64,
    "TURNSTILE_SECRET_KEY": "1x0000000000000000000000000000000AA",
    "PASSWORD_BREACH_CHECK": "false",
    "S3_ENDPOINT_URL": "http://127.0.0.1:1",
    "S3_ACCESS_KEY_ID": "test-access-key",
    "S3_SECRET_ACCESS_KEY": "test-secret-key",
    "MEDIA_BUCKET": "catalog-media",
    "MEDIA_PUBLIC_BASE_URL": "http://127.0.0.1:1/catalog-media",
    "UPLOADS_BUCKET": "customer-uploads",
    "CLAMAV_HOST": "127.0.0.1",
    "ORDER_LINK_SECRET": "order-link-test-secret-0123456789abcdef",
}


# Overrides that make BASE_ENV valid for a deployed environment.
PRODUCTION_ENV: dict[str, str] = {
    "ENVIRONMENT": "production",
    "CORS_ALLOWED_ORIGINS": "https://shop.example.com",
    "TURNSTILE_SECRET_KEY": "0x4AAAAAAA-production-secret",
    "PASSWORD_BREACH_CHECK": "true",
    "MEDIA_PUBLIC_BASE_URL": "https://media.example.com",
    "S3_ENDPOINT_URL": "https://account.r2.example.com",
    # Placeholders in the live-key format (no real key is ever in tests).
    "RAZORPAY_KEY_ID": "rzp_live_EXAMPLEONLY0001",
    "RAZORPAY_KEY_SECRET": "example-secret-not-real-0001",
    "RAZORPAY_WEBHOOK_SECRET": "example-webhook-not-real-0001",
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


# Live services for the integration suites ----------------------------------------------------


@pytest.fixture(scope="module")
def database_url() -> str:
    """The app-role URL of a migrated *_test database."""
    migrator = integration_env("TEST_MIGRATOR_DATABASE_URL")
    app_url = integration_env("TEST_DATABASE_URL")
    if not (make_url(migrator).database or "").endswith("_test"):
        pytest.fail("TEST_MIGRATOR_DATABASE_URL must name a *_test database")
    command.upgrade(alembic_config(migrator), "head")
    return app_url


@pytest.fixture
async def redis_url() -> str:
    """A dedicated Redis database, flushed for each test."""
    url = integration_env("TEST_REDIS_URL")
    redis = Redis.from_url(url)
    await redis.flushdb()
    await redis.aclose()
    return url


@pytest.fixture
async def engine(database_url: str) -> AsyncIterator[AsyncEngine]:
    engine = create_async_engine(database_url, poolclass=NullPool)
    yield engine
    await engine.dispose()


@pytest.fixture
async def store_settings(engine: AsyncEngine) -> None:
    """The demo store settings checkout and quotes read (shipping, GST state, gift wrap), and
    no shipping zones: a test that saves zones never changes another test's prices."""
    async with AsyncSession(engine) as session, session.begin():
        await session.execute(delete(Setting).where(Setting.key == SHIPPING_ZONES_KEY))
        for key, seeded, description in STORE_SETTINGS:
            value = TEST_SHIPPING if key == SHIPPING_KEY else seeded
            await session.execute(
                pg_insert(Setting)
                .values(key=key, value=value, description=description)
                .on_conflict_do_update(index_elements=[Setting.key], set_={"value": value})
            )


@pytest.fixture(autouse=True)
def _reset_logging() -> Iterator[None]:
    """`create_app` configures structlog to print to the current `sys.stdout`, which is
    pytest's capture for that one test; reset so later tests (and packages) never log to a
    closed stream."""
    yield
    structlog.reset_defaults()
