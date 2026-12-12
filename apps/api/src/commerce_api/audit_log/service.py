"""Reading the audit log. The table is append-only and grows forever, so every query is
bounded: keyset pages (never OFFSET), filters that match the table's indexes, and a row cap on
exports. Exports are themselves audited."""

import json
import uuid
from collections.abc import Mapping
from datetime import datetime
from typing import Annotated, Final

from fastapi import status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import ColumnElement, Select, select, tuple_

from commerce_api.backoffice import Cursor, spreadsheet_csv
from commerce_api.catalog.common import Ctx
from commerce_api.catalog.problems import Problem
from commerce_api.db.models import AuditLog, User
from commerce_api.domain.json import JsonObject

PAGE_SIZE: Final = 50
EXPORT_LIMIT: Final = 20_000
_BAD_RANGE: Final = Problem(
    status.HTTP_422_UNPROCESSABLE_CONTENT, "bad_range", "The start must be before the end."
)

ActionFilter = Annotated[str, Field(pattern=r"^[a-z_]+(\.[a-z_]+)*\.?$", max_length=100)]
EntityType = Annotated[str, Field(pattern=r"^[a-z_]+$", max_length=60)]


class AuditFilters(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    actor_id: uuid.UUID | None = None
    # A whole action ("refund.approved") or a prefix ending in "." ("staff.").
    action: ActionFilter | None = None
    entity_type: EntityType | None = None
    entity_id: Annotated[str, Field(max_length=64)] | None = None
    since: datetime | None = None
    until: datetime | None = None


class AuditSearch(AuditFilters):
    """The filters plus the page to continue from (`next_cursor` of the previous page)."""

    cursor: Annotated[str, Field(max_length=200)] | None = None


class AuditEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: uuid.UUID
    occurred_at: datetime
    actor_type: str
    actor_id: uuid.UUID | None
    actor_email: str | None
    actor_name: str | None
    action: str
    entity_type: str
    entity_id: str | None
    # Typed loosely for clients (a recursive JSON type does not survive OpenAPI codegen).
    before: Mapping[str, object] | None
    after: Mapping[str, object] | None
    ip_address: str | None
    user_agent: str | None
    request_id: str | None


class AuditPage(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    entries: list[AuditEntry]
    next_cursor: str | None


def _where(filters: AuditFilters) -> list[ColumnElement[bool]]:
    if filters.since and filters.until and filters.since >= filters.until:
        raise _BAD_RANGE.error()
    found: list[ColumnElement[bool]] = []
    if filters.actor_id is not None:
        found.append(AuditLog.actor_user_id == filters.actor_id)
    if filters.action is not None:
        if filters.action.endswith("."):
            found.append(AuditLog.action.startswith(filters.action, autoescape=True))
        else:
            found.append(AuditLog.action == filters.action)
    if filters.entity_type is not None:
        found.append(AuditLog.entity_type == filters.entity_type)
    if filters.entity_id is not None:
        found.append(AuditLog.entity_id == filters.entity_id)
    if filters.since is not None:
        found.append(AuditLog.occurred_at >= filters.since)
    if filters.until is not None:
        found.append(AuditLog.occurred_at < filters.until)
    return found


def _query(filters: AuditFilters) -> Select[AuditLog, str, str]:
    # Email and name are NULL for system actions (outer join), whatever the static type says.
    return (
        select(AuditLog, User.email, User.full_name)
        .outerjoin(User, User.id == AuditLog.actor_user_id)
        .where(*_where(filters))
        .order_by(AuditLog.occurred_at.desc(), AuditLog.id.desc())
    )


def _entry(row: AuditLog, email: str | None, name: str | None) -> AuditEntry:
    return AuditEntry(
        id=row.id,
        occurred_at=row.occurred_at,
        actor_type=row.actor_type.value,
        actor_id=row.actor_user_id,
        actor_email=email,
        actor_name=name,
        action=row.action,
        entity_type=row.entity_type,
        entity_id=row.entity_id,
        before=row.before,
        after=row.after,
        ip_address=row.ip_address,
        user_agent=row.user_agent,
        request_id=row.request_id,
    )


async def search(ctx: Ctx, filters: AuditSearch) -> AuditPage:
    query = _query(filters)
    if filters.cursor is not None:
        after = Cursor.decode(filters.cursor)
        # Strictly after the last row shown, in (time, id) order: no OFFSET, no skipped rows.
        query = query.where(tuple_(AuditLog.occurred_at, AuditLog.id) < tuple_(after.at, after.id))
    rows = list(await ctx.db.execute(query.limit(PAGE_SIZE + 1)))
    entries = [_entry(row, email, name) for row, email, name in rows[:PAGE_SIZE]]
    more = len(rows) > PAGE_SIZE
    last = entries[-1] if entries else None
    return AuditPage(
        entries=entries,
        next_cursor=Cursor(last.occurred_at, last.id).encode() if more and last else None,
    )


def _json(value: JsonObject | None) -> str:
    return "" if value is None else json.dumps(value, sort_keys=True, default=str)


async def export_csv(ctx: Ctx, filters: AuditFilters) -> tuple[bytes, int]:
    """At most EXPORT_LIMIT rows, newest first; returns the CSV and how many rows it holds."""
    rows = list(await ctx.db.execute(_query(filters).limit(EXPORT_LIMIT)))
    body = spreadsheet_csv(
        [
            "occurred_at",
            "actor_email",
            "actor_type",
            "action",
            "entity_type",
            "entity_id",
            "ip_address",
            "request_id",
            "before",
            "after",
        ],
        (
            [
                row.occurred_at.isoformat(),
                email,
                row.actor_type.value,
                row.action,
                row.entity_type,
                row.entity_id,
                row.ip_address,
                row.request_id,
                _json(row.before),
                _json(row.after),
            ]
            for row, email, _name in rows
        ),
    )
    ctx.record(
        "audit_log.exported",
        "audit_log",
        ctx.actor_id,
        after={
            "rows": len(rows),
            "filters": json.loads(filters.model_dump_json(exclude_none=True)),
        },
    )
    await ctx.db.commit()
    return body, len(rows)
