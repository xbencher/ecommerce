"""Shared plumbing for the CP-9 admin modules: one error table and one permission-checked,
rate-limited context per permission (the same `admin_ctx` the catalog uses)."""

import base64
import binascii
import csv
import io
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Final, Self

from fastapi import Depends, Response, status
from pydantic import BaseModel, ConfigDict

from commerce_api.auth.ratelimit import Limit
from commerce_api.auth.routes_common import ERROR, Responses
from commerce_api.catalog.common import Ctx
from commerce_api.catalog.deps import ADMIN_READ, ADMIN_WRITE, admin_ctx
from commerce_api.catalog.problems import Problem

ERRORS: Final[Responses] = {
    status.HTTP_401_UNAUTHORIZED: ERROR,
    status.HTTP_403_FORBIDDEN: ERROR,
    status.HTTP_404_NOT_FOUND: ERROR,
    status.HTTP_409_CONFLICT: ERROR,
    status.HTTP_422_UNPROCESSABLE_CONTENT: ERROR,
    status.HTTP_429_TOO_MANY_REQUESTS: ERROR,
}

BAD_CURSOR: Final = Problem(
    status.HTTP_422_UNPROCESSABLE_CONTENT, "bad_cursor", "That page link is no longer valid."
)


class Edit[T: BaseModel](BaseModel):
    """A whole record to save, with the `updated_at` the editor loaded: a change someone else
    saved in between is refused (409 stale), not overwritten."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    value: T
    version: datetime


@dataclass(frozen=True, slots=True)
class Cursor:
    """Where a newest-first list continues: the last row's (time, id). Opaque to clients."""

    at: datetime
    id: uuid.UUID

    def encode(self) -> str:
        raw = f"{self.at.isoformat()}|{self.id}".encode()
        return base64.urlsafe_b64encode(raw).decode().rstrip("=")

    @classmethod
    def decode(cls, value: str) -> Self:
        try:
            raw = base64.urlsafe_b64decode(value + "=" * (-len(value) % 4)).decode()
            at, _, row_id = raw.partition("|")
            return cls(datetime.fromisoformat(at), uuid.UUID(row_id))
        except (binascii.Error, UnicodeDecodeError, ValueError) as exc:
            raise BAD_CURSOR.error() from exc


# A spreadsheet treats a cell starting with one of these as a formula (CSV injection).
_FORMULA_START: Final = ("=", "+", "-", "@", "\t", "\r")


def _cell(value: str | None) -> str:
    if value is None:
        return ""
    return f"'{value}" if value.startswith(_FORMULA_START) else value


def spreadsheet_csv(header: list[str], rows: Iterable[list[str | None]]) -> bytes:
    """CSV that is safe to open in a spreadsheet: formula-like cells are quoted as text, and
    a UTF-8 byte-order mark makes accented names read correctly."""
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(header)
    writer.writerows([_cell(v) for v in row] for row in rows)
    return ("\ufeff" + out.getvalue()).encode()


def csv_download(body: bytes, rows: int, name: str) -> Response:
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    return Response(
        content=body,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{name}-{stamp}.csv"',
            "Cache-Control": "no-store",
            "X-Export-Rows": str(rows),
        },
    )


CSV_RESPONSE: Final[Responses] = {
    status.HTTP_200_OK: {"content": {"text/csv": {}}, "description": "CSV download"}
}

# Exports are heavier than page reads: a few per minute per admin.
EXPORT: Final = Limit("admin-export", 10, 60)

# Users and roles
StaffRead = Annotated[Ctx, Depends(admin_ctx("admin_users:read", ADMIN_READ))]
StaffManage = Annotated[Ctx, Depends(admin_ctx("admin_users:manage", ADMIN_WRITE))]
RolesManage = Annotated[Ctx, Depends(admin_ctx("roles:manage", ADMIN_WRITE))]
SessionsManage = Annotated[Ctx, Depends(admin_ctx("sessions:manage", ADMIN_WRITE))]
# Audit log
AuditRead = Annotated[Ctx, Depends(admin_ctx("audit_log:read", ADMIN_READ))]
AuditExport = Annotated[Ctx, Depends(admin_ctx("audit_log:export", EXPORT))]
# Settings
SettingsRead = Annotated[Ctx, Depends(admin_ctx("settings:read", ADMIN_READ))]
SettingsUpdate = Annotated[Ctx, Depends(admin_ctx("settings:update", ADMIN_WRITE))]
TaxesManage = Annotated[Ctx, Depends(admin_ctx("taxes:manage", ADMIN_WRITE))]
# Customers
CustomersRead = Annotated[Ctx, Depends(admin_ctx("customers:read", ADMIN_READ))]
CustomersUpdate = Annotated[Ctx, Depends(admin_ctx("customers:update", ADMIN_WRITE))]
CustomersNotes = Annotated[Ctx, Depends(admin_ctx("customers:notes", ADMIN_WRITE))]
CustomersBlock = Annotated[Ctx, Depends(admin_ctx("customers:block", ADMIN_WRITE))]
# Dashboard
DashboardRead = Annotated[Ctx, Depends(admin_ctx("dashboard:read", ADMIN_READ))]
# Marketing
CouponsManage = Annotated[Ctx, Depends(admin_ctx("coupons:manage", ADMIN_WRITE))]
CollectionsManage = Annotated[Ctx, Depends(admin_ctx("collections:manage", ADMIN_WRITE))]
BannersManage = Annotated[Ctx, Depends(admin_ctx("banners:manage", ADMIN_WRITE))]
HomepageManage = Annotated[Ctx, Depends(admin_ctx("homepage:manage", ADMIN_WRITE))]
NewsletterManage = Annotated[Ctx, Depends(admin_ctx("newsletter:manage", ADMIN_WRITE))]
NewsletterExport = Annotated[Ctx, Depends(admin_ctx("newsletter:manage", EXPORT))]
GiftCardsManage = Annotated[Ctx, Depends(admin_ctx("gift_cards:manage", ADMIN_WRITE))]
# Content and SEO
CmsManage = Annotated[Ctx, Depends(admin_ctx("cms:manage", ADMIN_WRITE))]
JournalManage = Annotated[Ctx, Depends(admin_ctx("journal:manage", ADMIN_WRITE))]
RedirectsManage = Annotated[Ctx, Depends(admin_ctx("redirects:manage", ADMIN_WRITE))]
SeoManage = Annotated[Ctx, Depends(admin_ctx("seo:manage", ADMIN_WRITE))]
