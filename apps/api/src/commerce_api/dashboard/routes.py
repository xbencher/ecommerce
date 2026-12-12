from enum import Enum
from typing import Annotated, Final

from fastapi import APIRouter, Depends, Query

from commerce_api.auth.deps import admin_ip_allowed
from commerce_api.backoffice import ERRORS, DashboardRead
from commerce_api.dashboard.service import Dashboard, Window, dashboard

router = APIRouter(prefix="/admin", dependencies=[Depends(admin_ip_allowed)])
_TAGS: Final[list[str | Enum]] = ["admin-dashboard"]


@router.get(
    "/dashboard",
    tags=_TAGS,
    responses=ERRORS,
    summary="Sales, conversion, top products, low stock and work waiting, for 7, 30 or 90 days",
)
async def read(ctx: DashboardRead, days: Annotated[Window, Query()] = Window.MONTH) -> Dashboard:
    return await dashboard(ctx, days)
