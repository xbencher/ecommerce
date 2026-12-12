"""`python -m commerce_api.seed`: load the demo catalog (development and staging only)."""

import asyncio
import sys

import structlog
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from commerce_api.logging import configure_logging
from commerce_api.media.storage import s3_storage
from commerce_api.seed.catalog import seed_catalog
from commerce_api.seed.commerce import seed_commerce
from commerce_api.seed.mockups import store_seed_mockups
from commerce_api.settings import get_settings

log = structlog.get_logger(__name__)


async def _main() -> int:
    settings = get_settings()
    configure_logging(settings.LOG_LEVEL)
    if settings.ENVIRONMENT == "production":
        log.error("seed.refused", reason="demo data is never loaded into production")
        return 1
    engine = create_async_engine(settings.DATABASE_URL.get_secret_value())
    try:
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        async with sessions.begin() as session:
            summary = await seed_catalog(session)
        async with sessions.begin() as session:
            added_settings, added_coupons = await seed_commerce(session)
        # Idempotent: re-running restores any missing demo mockup images.
        async with sessions() as session:
            mockups = await store_seed_mockups(session, s3_storage(settings))
    finally:
        await engine.dispose()
    log.info(
        "seed.done",
        skipped=summary.skipped,
        categories=summary.categories,
        products=summary.products,
        variants=summary.variants,
        templates=summary.templates,
        raw_materials=summary.raw_materials,
        mockups=mockups,
        settings_added=added_settings,
        coupons_added=added_coupons,
        notes=list(summary.notes),
    )
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(_main()))
