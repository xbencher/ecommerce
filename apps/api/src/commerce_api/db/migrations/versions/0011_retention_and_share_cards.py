"""retention markers for proofs and print files; JPEG share-card copies of WebP photos

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-13

The retention sweep removes print bundles and, later, proofs of closed orders and records when,
so the renderer never draws them again (ADR 0020). A WebP product photo gets a JPEG copy for
social share cards, which the renderer and many link-preview crawlers cannot read as WebP.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SENT_HAS_PROOF_NEW = (
    "status NOT IN ('proof_sent', 'approved') OR (proof_revision > 0 "
    "AND (proof_key IS NOT NULL OR proof_purged_at IS NOT NULL))"
)


def upgrade() -> None:
    op.add_column("product_media", sa.Column("card_key", sa.String(length=512), nullable=True))
    op.create_unique_constraint(op.f("uq_product_media_card_key"), "product_media", ["card_key"])

    op.add_column(
        "design_reviews",
        sa.Column("proof_purged_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "design_reviews",
        sa.Column("print_file_purged_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.drop_constraint(op.f("ck_design_reviews_sent_has_proof"), "design_reviews", type_="check")
    # A sent or approved proof with no key can only be one a previous run of this revision
    # removed (the old rule forbids it otherwise): mark it removed again before checking.
    op.execute(
        "UPDATE design_reviews SET proof_purged_at = now() "
        "WHERE status IN ('proof_sent', 'approved') AND proof_key IS NULL"
    )
    op.create_check_constraint(
        op.f("ck_design_reviews_sent_has_proof"), "design_reviews", _SENT_HAS_PROOF_NEW
    )
    op.create_check_constraint(
        op.f("ck_design_reviews_purged_proof_gone"),
        "design_reviews",
        "proof_purged_at IS NULL OR proof_key IS NULL",
    )
    op.create_check_constraint(
        op.f("ck_design_reviews_purged_print_gone"),
        "design_reviews",
        "print_file_purged_at IS NULL OR print_file_key IS NULL",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_design_reviews_purged_print_gone"), "design_reviews", type_="check")
    op.drop_constraint(op.f("ck_design_reviews_purged_proof_gone"), "design_reviews", type_="check")
    op.drop_constraint(op.f("ck_design_reviews_sent_has_proof"), "design_reviews", type_="check")
    # NOT VALID: the old rule binds every new write, while rows whose proof retention already
    # removed (which can never satisfy it again) are left as they are.
    op.execute(
        "ALTER TABLE design_reviews ADD CONSTRAINT ck_design_reviews_sent_has_proof CHECK "
        "(status NOT IN ('proof_sent', 'approved') "
        "OR (proof_key IS NOT NULL AND proof_revision > 0)) NOT VALID"
    )
    op.drop_column("design_reviews", "print_file_purged_at")
    op.drop_column("design_reviews", "proof_purged_at")
    op.drop_constraint(op.f("uq_product_media_card_key"), "product_media", type_="unique")
    op.drop_column("product_media", "card_key")
