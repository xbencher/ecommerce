"""Alembic environment. Migrations run as `commerce_migrator` (schema owner); the app role
only gets DML through default privileges (ADR 0005)."""

import asyncio
import os

from alembic import context
from sqlalchemy import pool, text
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import create_async_engine

from commerce_api.db import models
from commerce_api.db.base import Base

target_metadata = Base.metadata
REGISTERED_MODELS = models.__all__


def _database_url() -> str:
    configured = context.config.attributes.get("database_url")
    if isinstance(configured, str) and configured:
        return configured
    from_env = os.environ.get("MIGRATOR_DATABASE_URL", "")
    if not from_env:
        msg = "MIGRATOR_DATABASE_URL is not set"
        raise RuntimeError(msg)
    return from_env


def _run(connection: Connection) -> None:
    # Fail fast instead of queueing behind live traffic for a lock.
    connection.execute(text("SET lock_timeout = '5s'"))
    connection.execute(text("SET statement_timeout = '5min'"))
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
        compare_server_default=True,
        transaction_per_migration=True,
    )
    with context.begin_transaction():
        context.run_migrations()


async def _run_online() -> None:
    engine = create_async_engine(_database_url(), poolclass=pool.NullPool)
    try:
        async with engine.connect() as connection:
            await connection.run_sync(_run)
            await connection.commit()
    finally:
        await engine.dispose()


if context.is_offline_mode():
    context.configure(url=_database_url(), target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    asyncio.run(_run_online())
