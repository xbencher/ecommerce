"""catalog: product search (full-text + trigram)

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-11

Storefront search ranks Postgres full-text matches (weighted name > subtitle > description)
and falls back to trigram similarity on the name for typos ("cashmre"). `pg_trgm` must be
created by a superuser in the `extensions` schema: the init script does it on new databases;
existing ones need the one-off step in docs/runbooks/local-development.md. The migrator role
deliberately cannot create extensions, so this migration only checks and fails with a clear
message.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SEARCH_VECTOR = (
    "setweight(to_tsvector('english'::regconfig, name), 'A') || "
    "setweight(to_tsvector('english'::regconfig, coalesce(subtitle, '')), 'B') || "
    "setweight(to_tsvector('english'::regconfig, description), 'C')"
)


def upgrade() -> None:
    present = op.get_bind().scalar(
        sa.text(
            "SELECT 1 FROM pg_extension e JOIN pg_namespace n ON n.oid = e.extnamespace "
            "WHERE e.extname = 'pg_trgm' AND n.nspname = 'extensions'"
        )
    )
    if present is None:
        msg = (
            "pg_trgm is missing from the `extensions` schema: as a superuser run the "
            "extensions step of infra/postgres/init/01-roles.sh (see the local development "
            "runbook)"
        )
        raise RuntimeError(msg)
    op.add_column(
        "products",
        sa.Column(
            "search_vector",
            postgresql.TSVECTOR(),
            sa.Computed(SEARCH_VECTOR, persisted=True),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_products_search_vector", "products", ["search_vector"], postgresql_using="gin"
    )
    op.create_index(
        "ix_products_name_trgm",
        "products",
        ["name"],
        postgresql_using="gin",
        postgresql_ops={"name": "extensions.gin_trgm_ops"},
    )


def downgrade() -> None:
    op.drop_index("ix_products_name_trgm", table_name="products")
    op.drop_index("ix_products_search_vector", table_name="products")
    op.drop_column("products", "search_vector")
