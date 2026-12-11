import enum
import uuid
from datetime import datetime
from typing import ClassVar, override

from sqlalchemy import CheckConstraint, DateTime, Dialect, Enum, MetaData, func, text
from sqlalchemy.dialects.postgresql import INET
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.types import TypeDecorator

from commerce_api.db.ids import uuid7

# Deterministic constraint names: Alembic can diff, drop and rename them reliably.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_N_label)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_N_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

SLUG_PATTERN = "^[a-z0-9]+(-[a-z0-9]+)*$"
HEX_COLOR_PATTERN = "^#[0-9A-Fa-f]{6}$"
CURRENCY_PATTERN = "^[A-Z]{3}$"
ENUM_LENGTH = 40


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)
    # Every datetime column is TIMESTAMPTZ.
    type_annotation_map: ClassVar[dict[type, DateTime]] = {datetime: DateTime(timezone=True)}


class InetString(TypeDecorator[str]):
    """Postgres INET (validated and compact in the database) surfaced as a plain string, so the
    Python type matches the `str` annotation instead of an ipaddress object."""

    impl = INET
    cache_ok = True

    @override
    def process_bind_param(self, value: str | None, dialect: Dialect) -> str | None:
        return value

    @override
    def process_result_value(self, value: object | None, dialect: Dialect) -> str | None:
        return None if value is None else str(value)


class UUIDPrimaryKey:
    """UUIDv7 primary key, generated in Python (pre-flush) with a Postgres 18 default."""

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, default=uuid7, server_default=text("uuidv7()")
    )


class CreatedAt:
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Timestamps(CreatedAt):
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class SoftDelete:
    """Soft-deleted rows stay for order history, audit and redirects; queries filter them out."""

    deleted_at: Mapped[datetime | None]


def _enum_values(enum_cls: type[enum.Enum]) -> list[str]:
    return [str(member.value) for member in enum_cls]


def str_enum(enum_cls: type[enum.StrEnum], name: str) -> Enum:
    """VARCHAR + CHECK instead of a native enum: adding a value is a simple migration."""
    return Enum(
        enum_cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=ENUM_LENGTH,
        values_callable=_enum_values,
        validate_strings=True,
    )


def non_negative(*columns: str) -> list[CheckConstraint]:
    return [CheckConstraint(f"{column} >= 0", name=f"{column}_nonneg") for column in columns]


def currency_code(column: str = "currency") -> CheckConstraint:
    return CheckConstraint(f"{column} ~ '{CURRENCY_PATTERN}'", name=f"{column}_iso4217")


def slug(column: str = "slug") -> CheckConstraint:
    return CheckConstraint(f"{column} ~ '{SLUG_PATTERN}'", name=f"{column}_format")


def hex_color(column: str) -> CheckConstraint:
    return CheckConstraint(
        f"{column} IS NULL OR {column} ~ '{HEX_COLOR_PATTERN}'", name=f"{column}_hex"
    )
