"""Migrations, reference data, seed and database-level guarantees against a live Postgres 18
set up with the production roles (infra/postgres/init). Destructive: the target database is
reset, so its name must end in `_test`."""

import asyncio
import io
import uuid
from collections.abc import AsyncIterator

import pytest
from alembic import command
from alembic.config import Config
from PIL import Image
from sqlalchemy import make_url, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import (
    AsyncConnection,
    AsyncEngine,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

from commerce_api.authz.permissions import PERMISSION_KEYS, ROLES
from commerce_api.db.migrate import alembic_config, main
from commerce_api.db.models import Category
from commerce_api.seed.catalog import seed_catalog
from commerce_api.seed.mockups import store_seed_mockups
from tests.conftest import integration_env
from tests.support import MemoryStorage


@pytest.fixture(scope="module")
def migrator_config() -> Config:
    url = integration_env("TEST_MIGRATOR_DATABASE_URL")
    integration_env("TEST_DATABASE_URL")
    database = make_url(url).database or ""
    if not database.endswith("_test"):
        pytest.fail(f"refusing to reset database {database!r}: name must end in '_test'")
    config = alembic_config(url)
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    return config


@pytest.fixture
async def app_engine(migrator_config: Config) -> AsyncIterator[AsyncEngine]:
    assert migrator_config.attributes["database_url"]
    engine = create_async_engine(integration_env("TEST_DATABASE_URL"), poolclass=NullPool)
    yield engine
    await engine.dispose()


@pytest.fixture
async def migrator_engine(migrator_config: Config) -> AsyncIterator[AsyncEngine]:
    url = migrator_config.attributes["database_url"]
    assert isinstance(url, str)
    engine = create_async_engine(url, poolclass=NullPool)
    yield engine
    await engine.dispose()


@pytest.fixture
async def seeded(app_engine: AsyncEngine) -> AsyncEngine:
    async with async_sessionmaker(app_engine).begin() as session:
        await seed_catalog(session)
    return app_engine


async def _scalar(conn: AsyncConnection, sql: str, **params: object) -> object:
    return (await conn.execute(text(sql), params)).scalar_one()


async def _insert_order(conn: AsyncConnection) -> uuid.UUID:
    order_id = await _scalar(
        conn,
        "INSERT INTO orders (email, currency, subtotal_minor, total_minor, shipping_address, "
        "place_of_supply, payment_due_at) VALUES ('a@example.com', 'INR', 650000, 650000, "
        "'{}'::jsonb, '27', now() + interval '30 minutes') RETURNING id",
    )
    assert isinstance(order_id, uuid.UUID)
    return order_id


# ------------------------------------------------------------------ migrations


async def test_downgrade_removes_everything_and_upgrade_restores_it(
    migrator_config: Config, migrator_engine: AsyncEngine
) -> None:
    count_sql = (
        "SELECT count(*) FROM information_schema.tables "
        "WHERE table_schema = 'public' AND table_name <> 'alembic_version'"
    )
    await asyncio.to_thread(command.downgrade, migrator_config, "base")
    async with migrator_engine.connect() as conn:
        assert await _scalar(conn, count_sql) == 0
        assert (
            await _scalar(
                conn, "SELECT count(*) FROM pg_proc WHERE pronamespace = 'public'::regnamespace"
            )
            == 0
        )
    await asyncio.to_thread(command.upgrade, migrator_config, "head")
    async with migrator_engine.connect() as conn:
        assert await _scalar(conn, count_sql) == 50


async def test_schema_matches_models(migrator_config: Config) -> None:
    await asyncio.to_thread(command.check, migrator_config)


async def test_reference_data_matches_code(app_engine: AsyncEngine) -> None:
    async with app_engine.connect() as conn:
        keys = (await conn.execute(text("SELECT key FROM permissions"))).scalars().all()
        assert set(keys) == PERMISSION_KEYS
        rows = await conn.execute(
            text(
                "SELECT r.key, p.key FROM roles r "
                "JOIN role_permissions rp ON rp.role_id = r.id "
                "JOIN permissions p ON p.id = rp.permission_id"
            )
        )
        granted: dict[str, set[str]] = {}
        for row in rows:
            granted.setdefault(str(row[0]), set()).add(str(row[1]))
    assert granted == {role.key: set(role.permissions) for role in ROLES}


# ------------------------------------------------------------------ seed


async def test_seed_is_idempotent_and_stock_ledger_balances(app_engine: AsyncEngine) -> None:
    sessions = async_sessionmaker(app_engine)
    async with sessions.begin() as session:
        first = await seed_catalog(session)
    async with sessions.begin() as session:
        second = await seed_catalog(session)
    assert (first.skipped, first.categories, first.products) == (False, 3, 18)
    assert second.skipped
    async with app_engine.connect() as conn:
        assert await _scalar(conn, "SELECT count(*) FROM product_variants") == first.variants
        unbalanced = await _scalar(
            conn,
            "SELECT count(*) FROM inventory_items i LEFT JOIN ("
            "  SELECT inventory_item_id, sum(delta) AS total FROM stock_movements GROUP BY 1"
            ") m ON m.inventory_item_id = i.id WHERE i.on_hand IS DISTINCT FROM m.total",
        )
        assert unbalanced == 0


async def test_seed_mockups_cover_every_seeded_template(seeded: AsyncEngine) -> None:
    storage = MemoryStorage()
    async with async_sessionmaker(seeded)() as session:
        written = await store_seed_mockups(session, storage)
    async with seeded.connect() as conn:
        sides = await _scalar(
            conn,
            "SELECT count(*) + count(mockup_back_key) FROM customization_templates"
            " WHERE mockup_front_key LIKE 'seed/mockups/%'",
        )
    assert written == sides == len(storage.objects)
    for key, (body, content_type) in storage.objects.items():
        assert key.startswith("seed/mockups/")
        assert content_type == "image/png"
        with Image.open(io.BytesIO(body)) as image:
            assert (image.size, image.mode) == ((1200, 1500), "RGBA")
            # Transparent surround, opaque product: the storefront tints only the product.
            assert image.getpixel((0, 0)) == (0, 0, 0, 0)
            centre = image.getpixel((600, 750))
            assert isinstance(centre, tuple)
            assert centre[3] == 255


# ------------------------------------------------------------------ constraints


async def test_money_and_stock_cannot_go_negative(seeded: AsyncEngine) -> None:
    async with seeded.connect() as conn:
        with pytest.raises(IntegrityError, match="ck_products_base_price_minor_nonneg"):
            await conn.execute(text("UPDATE products SET base_price_minor = -1"))
    async with seeded.connect() as conn:
        with pytest.raises(IntegrityError, match="ck_inventory_items_reserved_within_on_hand"):
            await conn.execute(text("UPDATE inventory_items SET reserved = on_hand + 1"))


async def test_order_totals_must_balance(seeded: AsyncEngine) -> None:
    async with seeded.connect() as conn:
        with pytest.raises(IntegrityError, match="ck_orders_total_balances"):
            await conn.execute(
                text(
                    "INSERT INTO orders (email, currency, subtotal_minor, total_minor, "
                    "shipping_address, place_of_supply, payment_due_at) VALUES "
                    "('a@example.com', 'INR', 100, 1, '{}'::jsonb, '27', now())"
                )
            )


async def test_order_numbers_come_from_the_sequence(seeded: AsyncEngine) -> None:
    async with seeded.connect() as conn:
        order_id = await _insert_order(conn)
        number = await _scalar(conn, "SELECT number FROM orders WHERE id = :id", id=order_id)
        assert isinstance(number, int)
        assert number >= 100_001
        await conn.rollback()


async def test_refunds_cannot_be_self_approved(seeded: AsyncEngine) -> None:
    async with seeded.connect() as conn:
        staff = await _scalar(
            conn,
            "INSERT INTO users (email, full_name, kind) VALUES ('s@example.com', 'S', 'staff') "
            "RETURNING id",
        )
        order_id = await _insert_order(conn)
        payment = await _scalar(
            conn,
            "INSERT INTO payments (order_id, provider, provider_order_id, amount_minor, currency) "
            "VALUES (:o, 'razorpay', 'order_x', 650000, 'INR') RETURNING id",
            o=order_id,
        )
        with pytest.raises(IntegrityError, match="ck_refunds_four_eyes"):
            await conn.execute(
                text(
                    "INSERT INTO refunds (payment_id, order_id, amount_minor, currency, reason, "
                    "status, requested_by_id, approved_by_id) VALUES "
                    "(:p, :o, 100, 'INR', 'test', 'approved', :u, :u)"
                ),
                {"p": payment, "o": order_id, "u": staff},
            )


async def test_server_defaults_uuid7_and_updated_at(seeded: AsyncEngine) -> None:
    async with seeded.begin() as conn:
        category_id = await _scalar(
            conn, "INSERT INTO categories (slug, name) VALUES ('scarves-test', 'S') RETURNING id"
        )
    assert isinstance(category_id, uuid.UUID)
    assert category_id.version == 7
    async with seeded.begin() as conn:
        await conn.execute(
            text("UPDATE categories SET name = 'Scarves' WHERE id = :id"), {"id": category_id}
        )
    async with seeded.begin() as conn:
        bumped = await _scalar(
            conn, "SELECT updated_at > created_at FROM categories WHERE id = :id", id=category_id
        )
        await conn.execute(text("DELETE FROM categories WHERE id = :id"), {"id": category_id})
    assert bumped is True


# ------------------------------------------------------------------ append-only and privileges


async def test_app_role_cannot_rewrite_ledgers(seeded: AsyncEngine) -> None:
    async with seeded.begin() as conn:
        await conn.execute(
            text(
                "INSERT INTO audit_logs (actor_type, action, entity_type) "
                "VALUES ('system', 'test.event', 'test')"
            )
        )
    for statement in (
        "UPDATE audit_logs SET action = 'tampered'",
        "DELETE FROM audit_logs",
        "DELETE FROM stock_movements",
        "UPDATE order_status_history SET note = 'x'",
        "UPDATE order_items SET unit_price_minor = 0",
        "TRUNCATE products CASCADE",
    ):
        async with seeded.connect() as conn:
            with pytest.raises(DBAPIError, match="permission denied"):
                await conn.execute(text(statement))


async def test_triggers_block_even_the_schema_owner(migrator_engine: AsyncEngine) -> None:
    for statement in (
        "UPDATE audit_logs SET action = 'tampered'",
        "DELETE FROM stock_movements",
        "TRUNCATE order_status_history",
    ):
        async with migrator_engine.connect() as conn:
            with pytest.raises(DBAPIError, match="append-only"):
                await conn.execute(text(statement))


async def test_order_items_are_immutable_except_reference_cleanup(
    seeded: AsyncEngine, migrator_engine: AsyncEngine
) -> None:
    async with seeded.begin() as conn:
        category_id = await _scalar(conn, "SELECT id FROM categories WHERE slug = 'bandanas'")
        product_id = await _scalar(
            conn,
            "INSERT INTO products (category_id, slug, name, base_price_minor) "
            "VALUES (:c, 'retired-piece', 'Retired', 650000) RETURNING id",
            c=category_id,
        )
        order_id = await _insert_order(conn)
        item_id = await _scalar(
            conn,
            "INSERT INTO order_items (order_id, product_id, sku, product_name, variant_label, "
            "unit_price_minor, quantity, line_total_minor, gst_rate_bps, snapshot) VALUES "
            "(:o, :p, 'BAN-X-1', 'Retired', 'Noir', 650000, 1, 650000, 1200, '{}'::jsonb) "
            "RETURNING id",
            o=order_id,
            p=product_id,
        )
    async with migrator_engine.connect() as conn:
        with pytest.raises(DBAPIError, match="immutable"):
            await conn.execute(text("UPDATE order_items SET unit_price_minor = 1"))
    async with migrator_engine.connect() as conn:
        with pytest.raises(DBAPIError, match="immutable"):
            await conn.execute(text("DELETE FROM order_items"))
    # Hard-deleting the product is allowed; the snapshot survives with the link cleared.
    async with seeded.begin() as conn:
        await conn.execute(text("DELETE FROM products WHERE id = :id"), {"id": product_id})
    async with seeded.connect() as conn:
        row = (
            await conn.execute(
                text("SELECT product_id, product_name FROM order_items WHERE id = :id"),
                {"id": item_id},
            )
        ).one()
    assert (row.product_id, row.product_name) == (None, "Retired")


async def test_app_role_cannot_change_schema_or_migration_state(seeded: AsyncEngine) -> None:
    for statement in (
        "CREATE TABLE intruder (id int)",
        "UPDATE alembic_version SET version_num = '0000'",
        "ALTER TABLE products ADD COLUMN x int",
    ):
        async with seeded.connect() as conn:
            with pytest.raises(DBAPIError, match=r"permission denied|must be owner"):
                await conn.execute(text(statement))


async def test_orm_reads_seeded_rows(seeded: AsyncEngine) -> None:
    async with async_sessionmaker(seeded)() as session:
        slugs = (await session.scalars(select(Category.slug).order_by(Category.position))).all()
    assert slugs[:3] == ["bandanas", "mufflers", "handbags"]


async def test_migrate_cli_read_only_commands(
    migrator_config: Config, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("MIGRATOR_DATABASE_URL", str(migrator_config.attributes["database_url"]))
    for action in ("current", "check", "history", "upgrade"):
        await asyncio.to_thread(main, [action])
