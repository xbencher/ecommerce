"""order operations: design review and proofs, shipments, GST invoices, email outbox, tokens

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-12

Customised order lines get a review row (the line itself stays immutable) and an append-only
conversation between the atelier and the customer. Shipments record how an order left.
Invoices are numbered gaplessly per financial year under a counter row lock and are
append-only. Transactional email goes through an outbox written in the same transaction as
the change it reports. Account tokens (verify email, reset password) are stored hashed.
Refunds gain their decision and outcome, and inventory remembers when it last alerted low
stock (ADR 0016).
"""

from collections.abc import Sequence
from typing import Final

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "email_outbox",
        sa.Column("recipient", sa.String(length=254), nullable=False),
        sa.Column("template", sa.String(length=40), nullable=False),
        sa.Column("context", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("dedupe_key", sa.String(length=200), nullable=True),
        sa.Column(
            "status",
            sa.Enum(
                "pending",
                "sent",
                "failed",
                name="email_status",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            server_default="pending",
            nullable=False,
        ),
        sa.Column("attempts", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "next_attempt_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.String(length=100), nullable=True),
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
        sa.CheckConstraint(
            "jsonb_typeof(context) = 'object'", name=op.f("ck_email_outbox_context_is_object")
        ),
        sa.CheckConstraint(
            "template ~ '^[a-z][a-z0-9_]*$'", name=op.f("ck_email_outbox_template_format")
        ),
        sa.CheckConstraint("attempts >= 0", name=op.f("ck_email_outbox_attempts_nonneg")),
        sa.CheckConstraint(
            "recipient = lower(recipient)", name=op.f("ck_email_outbox_recipient_lowercase")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_email_outbox")),
        sa.UniqueConstraint("dedupe_key", name=op.f("uq_email_outbox_dedupe_key")),
    )
    op.create_index(
        "ix_email_outbox_due",
        "email_outbox",
        ["next_attempt_at"],
        unique=False,
        postgresql_where=sa.text("status = 'pending'"),
    )
    op.create_table(
        "invoice_counters",
        sa.Column("financial_year", sa.String(length=7), nullable=False),
        sa.Column("last_number", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.CheckConstraint(
            "financial_year ~ '^[0-9]{4}-[0-9]{2}$'",
            name=op.f("ck_invoice_counters_financial_year_format"),
        ),
        sa.CheckConstraint("last_number >= 0", name=op.f("ck_invoice_counters_last_number_nonneg")),
        sa.PrimaryKeyConstraint("financial_year", name=op.f("pk_invoice_counters")),
    )
    op.create_table(
        "user_tokens",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "purpose",
            sa.Enum(
                "verify_email",
                "reset_password",
                name="user_token_purpose",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column("token_hash", sa.LargeBinary(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "expires_at > created_at", name=op.f("ck_user_tokens_expires_after_created")
        ),
        sa.CheckConstraint(
            "octet_length(token_hash) = 32", name=op.f("ck_user_tokens_token_hash_sha256")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_user_tokens_user_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_user_tokens")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_user_tokens_token_hash")),
    )
    op.create_index(
        "ix_user_tokens_user_purpose", "user_tokens", ["user_id", "purpose"], unique=False
    )
    op.create_table(
        "invoices",
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("number", sa.String(length=16), nullable=False),
        sa.Column("financial_year", sa.String(length=7), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("seller", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("id", sa.Uuid(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "financial_year ~ '^[0-9]{4}-[0-9]{2}$'", name=op.f("ck_invoices_financial_year_format")
        ),
        sa.CheckConstraint(
            "jsonb_typeof(seller) = 'object'", name=op.f("ck_invoices_seller_is_object")
        ),
        sa.CheckConstraint("char_length(number) <= 16", name=op.f("ck_invoices_number_length")),
        sa.CheckConstraint("sequence > 0", name=op.f("ck_invoices_sequence_positive")),
        sa.ForeignKeyConstraint(
            ["order_id"],
            ["orders.id"],
            name=op.f("fk_invoices_order_id_orders"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_invoices")),
        sa.UniqueConstraint("number", name=op.f("uq_invoices_number")),
        sa.UniqueConstraint("order_id", name=op.f("uq_invoices_order_id")),
    )
    op.create_index(
        "uq_invoices_year_sequence", "invoices", ["financial_year", "sequence"], unique=True
    )
    op.create_table(
        "shipments",
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("carrier", sa.String(length=60), nullable=False),
        sa.Column("tracking_number", sa.String(length=60), nullable=False),
        sa.Column("tracking_url", sa.String(length=500), nullable=True),
        sa.Column("shipped_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by_id", sa.Uuid(), nullable=False),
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
        sa.CheckConstraint(
            "tracking_url IS NULL OR tracking_url ~ '^https://'",
            name=op.f("ck_shipments_https_url"),
        ),
        sa.CheckConstraint(
            "delivered_at IS NULL OR delivered_at >= shipped_at",
            name=op.f("ck_shipments_delivered_after_shipped"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by_id"],
            ["users.id"],
            name=op.f("fk_shipments_created_by_id_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["order_id"],
            ["orders.id"],
            name=op.f("fk_shipments_order_id_orders"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_shipments")),
        sa.UniqueConstraint("order_id", name=op.f("uq_shipments_order_id")),
    )
    op.create_index(
        op.f("ix_shipments_created_by_id"), "shipments", ["created_by_id"], unique=False
    )
    op.create_table(
        "design_reviews",
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("order_item_id", sa.Uuid(), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "awaiting_review",
                "proof_sent",
                "changes_requested",
                "approved",
                "rejected",
                name="design_review_status",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            server_default="awaiting_review",
            nullable=False,
        ),
        sa.Column("proof_revision", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("proof_key", sa.String(length=512), nullable=True),
        sa.Column("proof_rendered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("print_file_key", sa.String(length=512), nullable=True),
        sa.Column("print_file_rendered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("render_error", sa.String(length=100), nullable=True),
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
        sa.CheckConstraint(
            "status NOT IN ('proof_sent', 'approved') OR (proof_key IS NOT NULL "
            "AND proof_revision > 0)",
            name=op.f("ck_design_reviews_sent_has_proof"),
        ),
        sa.CheckConstraint(
            "proof_revision >= 0", name=op.f("ck_design_reviews_proof_revision_nonneg")
        ),
        sa.ForeignKeyConstraint(
            ["order_id"],
            ["orders.id"],
            name=op.f("fk_design_reviews_order_id_orders"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["order_item_id"],
            ["order_items.id"],
            name=op.f("fk_design_reviews_order_item_id_order_items"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_design_reviews")),
        sa.UniqueConstraint("order_item_id", name=op.f("uq_design_reviews_order_item_id")),
    )
    op.create_index(
        op.f("ix_design_reviews_order_id"), "design_reviews", ["order_id"], unique=False
    )
    op.create_index(
        "ix_design_reviews_status_created", "design_reviews", ["status", "created_at"], unique=False
    )
    op.create_table(
        "design_review_events",
        sa.Column("review_id", sa.Uuid(), nullable=False),
        sa.Column(
            "party",
            sa.Enum(
                "atelier",
                "customer",
                "system",
                name="review_party",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column(
            "action",
            sa.Enum(
                "proof_sent",
                "approved",
                "changes_requested",
                "rejected",
                "message",
                name="design_review_action",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column("actor_user_id", sa.Uuid(), nullable=True),
        sa.Column("proof_revision", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("message", sa.String(length=1000), nullable=True),
        sa.Column("id", sa.Uuid(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "action NOT IN ('changes_requested', 'rejected', 'message') OR message IS NOT NULL",
            name=op.f("ck_design_review_events_explained"),
        ),
        sa.CheckConstraint(
            "party <> 'atelier' OR actor_user_id IS NOT NULL",
            name=op.f("ck_design_review_events_atelier_has_actor"),
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.id"],
            name=op.f("fk_design_review_events_actor_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["review_id"],
            ["design_reviews.id"],
            name=op.f("fk_design_review_events_review_id_design_reviews"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_design_review_events")),
    )
    op.create_index(
        op.f("ix_design_review_events_actor_user_id"),
        "design_review_events",
        ["actor_user_id"],
        unique=False,
    )
    op.create_index(
        "ix_design_review_events_review_created",
        "design_review_events",
        ["review_id", "created_at"],
        unique=False,
    )
    op.add_column(
        "inventory_items",
        sa.Column("low_stock_alerted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column("refunds", sa.Column("decision_note", sa.String(length=500), nullable=True))
    op.add_column("refunds", sa.Column("failure_reason", sa.String(length=300), nullable=True))
    op.add_column("refunds", sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("refunds", sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True))
    _create_guarantees()


def downgrade() -> None:
    # Every table that has triggers is created here, so dropping it below drops them too.
    op.drop_column("refunds", "processed_at")
    op.drop_column("refunds", "decided_at")
    op.drop_column("refunds", "failure_reason")
    op.drop_column("refunds", "decision_note")
    op.drop_column("inventory_items", "low_stock_alerted_at")
    op.drop_index("ix_design_review_events_review_created", table_name="design_review_events")
    op.drop_index(op.f("ix_design_review_events_actor_user_id"), table_name="design_review_events")
    op.drop_table("design_review_events")
    op.drop_index("ix_design_reviews_status_created", table_name="design_reviews")
    op.drop_index(op.f("ix_design_reviews_order_id"), table_name="design_reviews")
    op.drop_table("design_reviews")
    op.drop_index(op.f("ix_shipments_created_by_id"), table_name="shipments")
    op.drop_table("shipments")
    op.drop_index("uq_invoices_year_sequence", table_name="invoices")
    op.drop_table("invoices")
    op.drop_index("ix_user_tokens_user_purpose", table_name="user_tokens")
    op.drop_table("user_tokens")
    op.drop_table("invoice_counters")
    op.drop_index(
        "ix_email_outbox_due",
        table_name="email_outbox",
        postgresql_where=sa.text("status = 'pending'"),
    )
    op.drop_table("email_outbox")


UPDATED_AT_TABLES: Final = ("design_reviews", "shipments", "email_outbox")
# History that must never be rewritten, by the app or anyone using its role.
APPEND_ONLY_TABLES: Final = ("design_review_events", "invoices")


def _create_guarantees() -> None:
    for table in UPDATED_AT_TABLES:
        op.execute(
            f"CREATE TRIGGER {table}_set_updated_at BEFORE UPDATE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
        )
    for table in APPEND_ONLY_TABLES:
        op.execute(
            f"CREATE TRIGGER {table}_append_only BEFORE UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION forbid_mutation()"
        )
        op.execute(
            f"CREATE TRIGGER {table}_no_truncate BEFORE TRUNCATE ON {table} "
            "FOR EACH STATEMENT EXECUTE FUNCTION forbid_mutation()"
        )
    op.execute(
        """
        DO $$
        BEGIN
          IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'commerce_app') THEN
            REVOKE UPDATE, DELETE, TRUNCATE ON design_review_events, invoices FROM commerce_app;
            -- Counters only move forward, under a row lock; never deleted.
            REVOKE DELETE, TRUNCATE ON invoice_counters FROM commerce_app;
          END IF;
        END $$;
        """
    )
