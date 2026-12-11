"""Structural rules every table must follow, checked on the SQLAlchemy metadata (no database)."""

import pytest
from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Enum,
    String,
    Text,
    UniqueConstraint,
)

from commerce_api.db import models
from commerce_api.db.base import Base

TABLE_NAMES = sorted(Base.metadata.tables)
# Long-form content that is sanitised and bounded at the API layer instead.
UNBOUNDED_TEXT_ALLOWED = {
    ("categories", "description"),
    ("products", "description"),
    ("products", "care_instructions"),
    ("products", "size_guide"),
    ("cms_pages", "body"),
}


def _check_sql(name: str) -> str:
    constraints = Base.metadata.tables[name].constraints
    return " ".join(str(c.sqltext) for c in constraints if isinstance(c, CheckConstraint))


def test_every_model_is_registered() -> None:
    assert len(models.__all__) == len(Base.metadata.tables) == 41


@pytest.mark.parametrize("name", TABLE_NAMES)
def test_has_primary_key(name: str) -> None:
    assert Base.metadata.tables[name].primary_key.columns


@pytest.mark.parametrize("name", TABLE_NAMES)
def test_foreign_keys_are_indexed(name: str) -> None:
    """An unindexed FK makes parent deletes and joins scan the child table. An index counts
    when its leading column belongs to the FK (Postgres can then seek, then filter)."""
    table = Base.metadata.tables[name]
    leading = {next(iter(index.columns)).name for index in table.indexes}
    leading.add(next(iter(table.primary_key.columns)).name)
    leading |= {
        next(iter(constraint.columns)).name
        for constraint in table.constraints
        if isinstance(constraint, UniqueConstraint)
    }
    for fk in table.foreign_key_constraints:
        columns = {column.name for column in fk.columns}
        assert columns & leading, f"{name}.{sorted(columns)} has no index"


@pytest.mark.parametrize("name", TABLE_NAMES)
def test_money_columns_are_integer_and_checked(name: str) -> None:
    table = Base.metadata.tables[name]
    checks = _check_sql(name)
    for column in table.columns:
        if column.name.endswith("_minor"):
            assert isinstance(column.type, BigInteger), f"{name}.{column.name}"
            assert column.name in checks, f"{name}.{column.name} has no CHECK"


@pytest.mark.parametrize("name", TABLE_NAMES)
def test_timestamps_are_timezone_aware(name: str) -> None:
    for column in Base.metadata.tables[name].columns:
        if isinstance(column.type, DateTime):
            assert column.type.timezone, f"{name}.{column.name}"


@pytest.mark.parametrize("name", TABLE_NAMES)
def test_strings_are_bounded(name: str) -> None:
    for column in Base.metadata.tables[name].columns:
        if isinstance(column.type, Enum):
            continue
        if isinstance(column.type, Text):
            assert (name, column.name) in UNBOUNDED_TEXT_ALLOWED, f"{name}.{column.name}"
        elif isinstance(column.type, String):
            assert column.type.length is not None, f"{name}.{column.name}"


@pytest.mark.parametrize("name", TABLE_NAMES)
def test_enums_are_check_constrained_varchar(name: str) -> None:
    for column in Base.metadata.tables[name].columns:
        if isinstance(column.type, Enum):
            assert not column.type.native_enum
            assert column.type.create_constraint


def test_constraint_and_index_names_fit_postgres_limit() -> None:
    """Postgres silently truncates identifiers over 63 bytes, which breaks later migrations."""
    for name in TABLE_NAMES:
        table = Base.metadata.tables[name]
        names = [c.name for c in table.constraints] + [i.name for i in table.indexes]
        for identifier in names:
            if isinstance(identifier, str):
                assert len(identifier.encode()) <= 63, identifier
