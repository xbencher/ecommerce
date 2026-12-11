import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from commerce_api.db.base import (
    Base,
    CreatedAt,
    InetString,
    SoftDelete,
    Timestamps,
    UUIDPrimaryKey,
    str_enum,
)
from commerce_api.db.enums import AuthRealm, UserKind


class User(UUIDPrimaryKey, Timestamps, SoftDelete, Base):
    """Customers and staff. Staff permissions come only from roles (user_roles)."""

    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("email = lower(email)", name="email_lowercase"),
        CheckConstraint("failed_login_count >= 0", name="failed_login_count_nonneg"),
        # One live account per email; soft-deleted accounts free the address.
        Index(
            "uq_users_email_live", "email", unique=True, postgresql_where=text("deleted_at IS NULL")
        ),
    )

    email: Mapped[str] = mapped_column(String(254))
    email_verified_at: Mapped[datetime | None]
    # Argon2id hash (CP-3). Null for accounts that have not set a password yet.
    password_hash: Mapped[str | None] = mapped_column(String(255))
    full_name: Mapped[str] = mapped_column(String(120))
    phone: Mapped[str | None] = mapped_column(String(20))
    kind: Mapped[UserKind] = mapped_column(str_enum(UserKind, "user_kind"), index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    blocked_at: Mapped[datetime | None]
    # TOTP secret encrypted at the application layer (CP-3); never stored in plaintext.
    totp_secret_encrypted: Mapped[bytes | None] = mapped_column(LargeBinary)
    totp_enabled_at: Mapped[datetime | None]
    failed_login_count: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    locked_until: Mapped[datetime | None]
    last_login_at: Mapped[datetime | None]
    # Sessions issued before this instant are invalid (password change / reset).
    password_changed_at: Mapped[datetime | None]


class Permission(UUIDPrimaryKey, CreatedAt, Base):
    """Granular permission keys (`orders:refund:approve`), defined in code, seeded by migration."""

    __tablename__ = "permissions"
    __table_args__ = (CheckConstraint("key ~ '^[a-z_]+(:[a-z_]+)+$'", name="key_format"),)

    key: Mapped[str] = mapped_column(String(100), unique=True)
    description: Mapped[str] = mapped_column(String(300))


class Role(UUIDPrimaryKey, Timestamps, Base):
    """A bundle of permissions. System roles are seeded; Super Admin can edit them all."""

    __tablename__ = "roles"
    __table_args__ = (CheckConstraint("key ~ '^[a-z_]+$'", name="key_format"),)

    key: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(80))
    description: Mapped[str] = mapped_column(String(500), server_default="")
    is_system: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))


class RolePermission(Base):
    __tablename__ = "role_permissions"

    role_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True
    )
    permission_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("permissions.id", ondelete="CASCADE"), primary_key=True, index=True
    )


class UserRole(CreatedAt, Base):
    __tablename__ = "user_roles"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    role_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    granted_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )


class Session(UUIDPrimaryKey, CreatedAt, Base):
    """Refresh-token sessions. Only a SHA-256 of the token is stored; `family_id` links rotations
    so reuse of a rotated token revokes the whole family (CP-3)."""

    __tablename__ = "sessions"
    __table_args__ = (
        CheckConstraint("octet_length(refresh_token_hash) = 32", name="token_hash_sha256"),
        CheckConstraint("expires_at > created_at", name="expires_after_created"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    realm: Mapped[AuthRealm] = mapped_column(str_enum(AuthRealm, "auth_realm"))
    family_id: Mapped[uuid.UUID] = mapped_column(index=True)
    refresh_token_hash: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    user_agent: Mapped[str | None] = mapped_column(String(512))
    ip_address: Mapped[str | None] = mapped_column(InetString)
    last_used_at: Mapped[datetime | None]
    expires_at: Mapped[datetime]
    revoked_at: Mapped[datetime | None]
    revoke_reason: Mapped[str | None] = mapped_column(String(40))


class Address(UUIDPrimaryKey, Timestamps, SoftDelete, Base):
    __tablename__ = "addresses"
    __table_args__ = (
        CheckConstraint("country_code ~ '^[A-Z]{2}$'", name="country_code_iso3166"),
        Index(
            "uq_addresses_default_shipping",
            "user_id",
            unique=True,
            postgresql_where=text("is_default_shipping AND deleted_at IS NULL"),
        ),
        Index(
            "uq_addresses_default_billing",
            "user_id",
            unique=True,
            postgresql_where=text("is_default_billing AND deleted_at IS NULL"),
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    label: Mapped[str | None] = mapped_column(String(40))
    full_name: Mapped[str] = mapped_column(String(120))
    phone: Mapped[str] = mapped_column(String(20))
    line1: Mapped[str] = mapped_column(String(200))
    line2: Mapped[str | None] = mapped_column(String(200))
    landmark: Mapped[str | None] = mapped_column(String(120))
    city: Mapped[str] = mapped_column(String(100))
    state: Mapped[str] = mapped_column(String(100))
    postal_code: Mapped[str] = mapped_column(String(12))
    country_code: Mapped[str] = mapped_column(String(2), server_default="IN")
    is_default_shipping: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    is_default_billing: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    delivery_instructions: Mapped[str | None] = mapped_column(String(500))
