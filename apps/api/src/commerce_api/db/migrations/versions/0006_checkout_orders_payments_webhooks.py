"""checkout: GST split, guest orders, payment deadlines, stock holds, webhook replay log

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-11

Orders gain the CGST/SGST/IGST split and place of supply, a guest owner (hashed session token,
as designs), and a payment deadline after which an unpaid order is cancelled and its stock
released. Order items record the ready-stock units held for them. `webhook_events` remembers
each accepted payment event once, so replays are ignored; it is append-only (ADR 0014).
"""

from collections.abc import Sequence
from typing import Final

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ORDER_CHECKS: Final = (
    ("cgst_minor_nonneg", "cgst_minor >= 0"),
    ("sgst_minor_nonneg", "sgst_minor >= 0"),
    ("igst_minor_nonneg", "igst_minor >= 0"),
    ("tax_split_balances", "cgst_minor + sgst_minor + igst_minor = tax_minor"),
    ("tax_split_kind", "igst_minor = 0 OR cgst_minor + sgst_minor = 0"),
    ("place_of_supply_format", "place_of_supply ~ '^[0-9]{2}$'"),
    (
        "guest_token_hash_sha256",
        "guest_token_hash IS NULL OR octet_length(guest_token_hash) = 32",
    ),
    ("pending_has_deadline", "status <> 'pending_payment' OR payment_due_at IS NOT NULL"),
)


def upgrade() -> None:
    op.create_table(
        "webhook_events",
        sa.Column(
            "provider",
            sa.Enum(
                "razorpay",
                "stripe",
                name="webhook_provider",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column("event_id", sa.String(length=100), nullable=False),
        sa.Column("event_type", sa.String(length=100), nullable=False),
        sa.Column("body_sha256", sa.LargeBinary(), nullable=False),
        sa.Column("id", sa.Uuid(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "octet_length(body_sha256) = 32", name=op.f("ck_webhook_events_body_sha256_length")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_webhook_events")),
        sa.UniqueConstraint(
            "provider", "event_id", name=op.f("uq_webhook_events_provider_event_id")
        ),
    )
    op.create_unique_constraint(
        op.f("uq_cart_items_cart_id_variant_id_design_id"),
        "cart_items",
        ["cart_id", "variant_id", "design_id"],
        postgresql_nulls_not_distinct=True,
    )
    op.add_column(
        "order_items",
        sa.Column("reserved_quantity", sa.Integer(), server_default=sa.text("0"), nullable=False),
    )
    op.add_column(
        "orders",
        sa.Column("cgst_minor", sa.BigInteger(), server_default=sa.text("0"), nullable=False),
    )
    op.add_column(
        "orders",
        sa.Column("sgst_minor", sa.BigInteger(), server_default=sa.text("0"), nullable=False),
    )
    op.add_column(
        "orders",
        sa.Column("igst_minor", sa.BigInteger(), server_default=sa.text("0"), nullable=False),
    )
    # Orders before CP-7 could only be written by hand (there was no checkout); they get "00"
    # (unknown) so the column can be NOT NULL, and new orders must always set it.
    op.add_column(
        "orders",
        sa.Column("place_of_supply", sa.String(length=2), server_default="00", nullable=False),
    )
    op.alter_column("orders", "place_of_supply", server_default=None)
    op.add_column("orders", sa.Column("guest_token_hash", sa.LargeBinary(), nullable=True))
    op.add_column("orders", sa.Column("payment_due_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index(
        op.f("ix_orders_guest_token_hash"), "orders", ["guest_token_hash"], unique=False
    )
    op.create_index(
        "ix_orders_pending_due",
        "orders",
        ["payment_due_at"],
        unique=False,
        postgresql_where=sa.text("status = 'pending_payment'"),
    )
    op.execute(
        "UPDATE orders SET payment_due_at = created_at + interval '30 minutes' "
        "WHERE status = 'pending_payment' AND payment_due_at IS NULL"
    )
    for name, condition in ORDER_CHECKS:
        op.create_check_constraint(op.f(f"ck_orders_{name}"), "orders", condition)
    op.create_check_constraint(
        op.f("ck_order_items_reserved_within_quantity"),
        "order_items",
        "reserved_quantity BETWEEN 0 AND quantity",
    )
    op.execute(
        "CREATE TRIGGER webhook_events_append_only BEFORE UPDATE OR DELETE ON webhook_events "
        "FOR EACH ROW EXECUTE FUNCTION forbid_mutation()"
    )
    op.execute(
        "CREATE TRIGGER webhook_events_no_truncate BEFORE TRUNCATE ON webhook_events "
        "FOR EACH STATEMENT EXECUTE FUNCTION forbid_mutation()"
    )
    op.execute(
        """
        DO $$
        BEGIN
          IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'commerce_app') THEN
            REVOKE UPDATE, DELETE, TRUNCATE ON webhook_events FROM commerce_app;
          END IF;
        END $$;
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS webhook_events_no_truncate ON webhook_events")
    op.execute("DROP TRIGGER IF EXISTS webhook_events_append_only ON webhook_events")
    op.drop_constraint(
        op.f("ck_order_items_reserved_within_quantity"), "order_items", type_="check"
    )
    for name, _condition in ORDER_CHECKS:
        op.drop_constraint(op.f(f"ck_orders_{name}"), "orders", type_="check")
    op.drop_index(
        "ix_orders_pending_due",
        table_name="orders",
        postgresql_where=sa.text("status = 'pending_payment'"),
    )
    op.drop_index(op.f("ix_orders_guest_token_hash"), table_name="orders")
    op.drop_column("orders", "payment_due_at")
    op.drop_column("orders", "guest_token_hash")
    op.drop_column("orders", "place_of_supply")
    op.drop_column("orders", "igst_minor")
    op.drop_column("orders", "sgst_minor")
    op.drop_column("orders", "cgst_minor")
    op.drop_column("order_items", "reserved_quantity")
    op.drop_constraint(
        op.f("uq_cart_items_cart_id_variant_id_design_id"), "cart_items", type_="unique"
    )
    op.drop_table("webhook_events")
