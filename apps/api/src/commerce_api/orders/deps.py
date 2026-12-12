"""Who may see and act on orders, and how often.

Admin endpoints are permission-checked and limited per admin. A customer reaches an order either
as its owner (account or guest session) or with the signed link from an order email, forwarded
by the storefront as `X-Order-Access`; the link grants that one order and nothing else.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Final

from fastapi import Depends, Header, Path
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from commerce_api.audit import RequestMeta
from commerce_api.auth.deps import Bearer, Db, Meta, Res
from commerce_api.auth.ratelimit import Limit, RateLimiter
from commerce_api.catalog.common import Ctx
from commerce_api.catalog.deps import ADMIN_READ, ADMIN_WRITE, admin_ctx
from commerce_api.checkout.orders import owned_order
from commerce_api.customization.owner import GUEST_HEADER, current_owner
from commerce_api.db.models import Order
from commerce_api.orders import access
from commerce_api.orders.problems import ORDER_NOT_FOUND
from commerce_api.resources import Resources

ACCESS_HEADER: Final = "X-Order-Access"
ORDER_READ: Final = Limit("order-read", 300, 60)
ORDER_DECIDE: Final = Limit("order-decide", 30, 60)
# Per client IP as well, so guessing link tokens is bounded however the caller rotates sessions.
ORDER_PER_IP: Final = Limit("order-ip", 600, 60)
LINK_EXCHANGE: Final = Limit("order-link", 20, 600)
# Rendering a PDF costs real CPU: a separate, smaller budget.
DOCUMENTS: Final = Limit("order-documents", 30, 60)

OrdersRead = Annotated[Ctx, Depends(admin_ctx("orders:read", ADMIN_READ))]
# Each move then checks its own permission (update_status, cancel, returns:manage).
OrdersAct = Annotated[Ctx, Depends(admin_ctx("orders:read", ADMIN_WRITE))]
OrdersExport = Annotated[Ctx, Depends(admin_ctx("orders:export", ADMIN_WRITE))]
OrdersInvoice = Annotated[Ctx, Depends(admin_ctx("orders:invoice", DOCUMENTS))]
ShippingManage = Annotated[Ctx, Depends(admin_ctx("shipping:manage", ADMIN_WRITE))]
DesignsRead = Annotated[Ctx, Depends(admin_ctx("designs:read", ADMIN_READ))]
DesignsReview = Annotated[Ctx, Depends(admin_ctx("designs:review", ADMIN_WRITE))]
RefundsInitiate = Annotated[Ctx, Depends(admin_ctx("refunds:initiate", ADMIN_WRITE))]
RefundsApprove = Annotated[Ctx, Depends(admin_ctx("refunds:approve", ADMIN_WRITE))]
RefundsRead = Annotated[Ctx, Depends(admin_ctx("orders:read", ADMIN_READ))]
InventoryRead = Annotated[Ctx, Depends(admin_ctx("inventory:read", ADMIN_READ))]
InventoryAdjust = Annotated[Ctx, Depends(admin_ctx("inventory:adjust", ADMIN_WRITE))]
InventoryConfigure = Annotated[Ctx, Depends(admin_ctx("inventory:configure", ADMIN_WRITE))]

OrderId = Annotated[uuid.UUID, Path()]


@dataclass(frozen=True, slots=True)
class Viewer:
    """A customer proven to have access to one order, with what the request needs."""

    order: Order
    by_link: bool
    db: AsyncSession
    meta: RequestMeta
    resources: Resources


@dataclass(frozen=True, slots=True)
class _Keys:
    """Whatever the caller presented: a session, a guest token, an order link."""

    credentials: HTTPAuthorizationCredentials | None
    link: str | None
    guest_token: str | None


async def _keys(
    credentials: Bearer,
    link: Annotated[str | None, Header(alias=ACCESS_HEADER, max_length=64)] = None,
    guest_token: Annotated[str | None, Header(alias=GUEST_HEADER, max_length=64)] = None,
) -> _Keys:
    return _Keys(credentials=credentials, link=link, guest_token=guest_token)


@dataclass(frozen=True, slots=True)
class _Asking:
    order_id: uuid.UUID
    keys: _Keys
    db: AsyncSession
    meta: RequestMeta
    resources: Resources


async def _asking(
    order_id: OrderId, keys: Annotated[_Keys, Depends(_keys)], db: Db, meta: Meta, resources: Res
) -> _Asking:
    return _Asking(order_id=order_id, keys=keys, db=db, meta=meta, resources=resources)


Asking = Annotated[_Asking, Depends(_asking)]


async def _view(limit: Limit, asking: _Asking) -> Viewer:
    limiter = RateLimiter(asking.resources.redis)
    await limiter.hit(ORDER_PER_IP, asking.meta.ip or "unknown")
    keys = asking.keys
    if keys.link is not None:
        secret = asking.resources.settings.ORDER_LINK_SECRET.get_secret_value().encode()
        if access.verify(secret, keys.link, datetime.now(UTC)) != asking.order_id:
            # Same answer as a missing order: a bad link reveals nothing.
            raise ORDER_NOT_FOUND.error()
        await limiter.hit(limit, f"link:{asking.order_id}")
        order = await asking.db.scalar(select(Order).where(Order.id == asking.order_id))
        if order is None:
            raise ORDER_NOT_FOUND.error()
        return Viewer(
            order=order, by_link=True, db=asking.db, meta=asking.meta, resources=asking.resources
        )
    owner = await current_owner(keys.credentials, asking.resources, keys.guest_token)
    await limiter.hit(limit, owner.key)
    order = await owned_order(asking.db, owner, asking.order_id)
    return Viewer(
        order=order, by_link=False, db=asking.db, meta=asking.meta, resources=asking.resources
    )


async def _reader(asking: Asking) -> Viewer:
    return await _view(ORDER_READ, asking)


async def _decider(asking: Asking) -> Viewer:
    return await _view(ORDER_DECIDE, asking)


async def link_exchange_limit(meta: Meta, resources: Res) -> None:
    await RateLimiter(resources.redis).hit(LINK_EXCHANGE, meta.ip or "unknown")


async def documents_limit(meta: Meta, resources: Res) -> None:
    await RateLimiter(resources.redis).hit(DOCUMENTS, meta.ip or "unknown")


OrderReader = Annotated[Viewer, Depends(_reader)]
OrderDecider = Annotated[Viewer, Depends(_decider)]
