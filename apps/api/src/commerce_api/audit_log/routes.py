from enum import Enum
from typing import Annotated, Final

from fastapi import APIRouter, Depends, Query, Response

from commerce_api.audit_log import service
from commerce_api.audit_log.service import AuditFilters, AuditPage, AuditSearch
from commerce_api.auth.deps import admin_ip_allowed
from commerce_api.backoffice import CSV_RESPONSE, ERRORS, AuditExport, AuditRead, csv_download

router = APIRouter(prefix="/admin", dependencies=[Depends(admin_ip_allowed)])
_TAGS: Final[list[str | Enum]] = ["admin-audit"]


@router.get("/audit", tags=_TAGS, responses=ERRORS, summary="Search the audit log, newest first")
async def search(filters: Annotated[AuditSearch, Query()], ctx: AuditRead) -> AuditPage:
    return await service.search(ctx, filters)


@router.get(
    "/audit/export",
    tags=_TAGS,
    responses={**CSV_RESPONSE, **ERRORS},
    summary=f"Export matching entries as CSV (newest {service.EXPORT_LIMIT:,} at most)",
)
async def export(filters: Annotated[AuditFilters, Query()], ctx: AuditExport) -> Response:
    body, count = await service.export_csv(ctx, filters)
    return csv_download(body, count, "audit-log")
