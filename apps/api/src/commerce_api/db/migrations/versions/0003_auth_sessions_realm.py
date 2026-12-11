"""auth: session realm and password_changed_at

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-11

`sessions.realm` separates customer and admin sessions, so a customer refresh token can never
mint an admin access token. `users.password_changed_at` invalidates every session issued before
a password change. No session rows exist before CP-3, so the NOT NULL column needs no backfill.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("sessions", sa.Column("realm", sa.String(length=40), nullable=False))
    op.create_check_constraint(
        op.f("ck_sessions_auth_realm"), "sessions", "realm IN ('customer', 'admin')"
    )
    op.add_column(
        "users", sa.Column("password_changed_at", sa.DateTime(timezone=True), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("users", "password_changed_at")
    op.drop_constraint(op.f("ck_sessions_auth_realm"), "sessions", type_="check")
    op.drop_column("sessions", "realm")
