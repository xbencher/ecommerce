"""customization: customer uploads

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-11

Images customers upload for their designs: malware-scanned, re-encoded, stored in the private
uploads bucket. Owned by an account or a guest session, like `designs` (ADR 0013). Designs
gain the base variant they are made on.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "customer_uploads",
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("guest_token_hash", sa.LargeBinary(), nullable=True),
        sa.Column("storage_key", sa.String(length=512), nullable=False),
        sa.Column("preview_key", sa.String(length=512), nullable=False),
        sa.Column("format", sa.String(length=8), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("byte_size", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.LargeBinary(), nullable=False),
        sa.Column("id", sa.Uuid(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "format IN ('jpeg', 'png', 'webp')", name=op.f("ck_customer_uploads_format_allowed")
        ),
        sa.CheckConstraint(
            "guest_token_hash IS NULL OR octet_length(guest_token_hash) = 32",
            name=op.f("ck_customer_uploads_guest_token_hash_sha256"),
        ),
        sa.CheckConstraint(
            "octet_length(sha256) = 32", name=op.f("ck_customer_uploads_sha256_length")
        ),
        sa.CheckConstraint(
            "user_id IS NOT NULL OR guest_token_hash IS NOT NULL",
            name=op.f("ck_customer_uploads_has_owner"),
        ),
        sa.CheckConstraint(
            "width > 0 AND height > 0 AND byte_size > 0",
            name=op.f("ck_customer_uploads_dimensions_positive"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_customer_uploads_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_customer_uploads")),
        sa.UniqueConstraint("preview_key", name=op.f("uq_customer_uploads_preview_key")),
        sa.UniqueConstraint("storage_key", name=op.f("uq_customer_uploads_storage_key")),
    )
    op.create_index(
        op.f("ix_customer_uploads_guest_token_hash"),
        "customer_uploads",
        ["guest_token_hash"],
        unique=False,
    )
    op.create_index(
        op.f("ix_customer_uploads_user_id"), "customer_uploads", ["user_id"], unique=False
    )
    op.add_column("designs", sa.Column("variant_id", sa.Uuid(), nullable=True))
    op.create_index(op.f("ix_designs_variant_id"), "designs", ["variant_id"], unique=False)
    op.create_foreign_key(
        op.f("fk_designs_variant_id_product_variants"),
        "designs",
        "product_variants",
        ["variant_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.execute(
        "CREATE TRIGGER customer_uploads_set_updated_at BEFORE UPDATE ON customer_uploads "
        "FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("fk_designs_variant_id_product_variants"), "designs", type_="foreignkey"
    )
    op.drop_index(op.f("ix_designs_variant_id"), table_name="designs")
    op.drop_column("designs", "variant_id")
    op.drop_index(op.f("ix_customer_uploads_user_id"), table_name="customer_uploads")
    op.drop_index(op.f("ix_customer_uploads_guest_token_hash"), table_name="customer_uploads")
    op.drop_table("customer_uploads")
