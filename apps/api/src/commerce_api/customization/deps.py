"""Route dependencies: who is asking, and how often they may.

Shopper endpoints are limited per owner (account or guest session); uploads also per client IP,
so rotating guest tokens does not reset the budget. Admin builder endpoints reuse the catalog's
per-admin limits.
"""

from collections.abc import Awaitable, Callable
from typing import Annotated, Final

from fastapi import Depends

from commerce_api.audit import RequestMeta
from commerce_api.auth.deps import Meta, Res
from commerce_api.auth.ratelimit import Limit, RateLimiter
from commerce_api.catalog.common import Ctx
from commerce_api.catalog.deps import ADMIN_READ, ADMIN_WRITE, MEDIA_UPLOAD, admin_ctx
from commerce_api.customization.owner import Owner, current_owner
from commerce_api.resources import Resources

# The customizer asks for a fresh quote as the shopper changes options (debounced client-side).
QUOTE: Final = Limit("customization-quote", 240, 60)
UPLOAD_PER_OWNER: Final = Limit("customization-upload", 20, 600)
UPLOAD_PER_IP: Final = Limit("customization-upload-ip", 40, 600)
DESIGN_READ: Final = Limit("customization-design-read", 300, 60)
DESIGN_WRITE: Final = Limit("customization-design-write", 60, 60)
SHARED_READ: Final = Limit("customization-shared-read", 120, 60)

OwnerDependency = Callable[[Owner, RequestMeta, Resources], Awaitable[Owner]]


def limited_owner(limit: Limit, per_ip: Limit | None = None) -> OwnerDependency:
    async def dependency(
        owner: Annotated[Owner, Depends(current_owner)], meta: Meta, resources: Res
    ) -> Owner:
        limiter = RateLimiter(resources.redis)
        await limiter.hit(limit, owner.key)
        if per_ip is not None:
            await limiter.hit(per_ip, meta.ip or "unknown")
        return owner

    return dependency


async def shared_read_limit(meta: Meta, resources: Res) -> None:
    await RateLimiter(resources.redis).hit(SHARED_READ, meta.ip or "unknown")


QuoteOwner = Annotated[Owner, Depends(limited_owner(QUOTE))]
UploadOwner = Annotated[Owner, Depends(limited_owner(UPLOAD_PER_OWNER, UPLOAD_PER_IP))]
ReadOwner = Annotated[Owner, Depends(limited_owner(DESIGN_READ))]
WriteOwner = Annotated[Owner, Depends(limited_owner(DESIGN_WRITE))]

CustomizationRead = Annotated[Ctx, Depends(admin_ctx("customization:read", ADMIN_READ))]
CustomizationManage = Annotated[Ctx, Depends(admin_ctx("customization:manage", ADMIN_WRITE))]
CustomizationImages = Annotated[Ctx, Depends(admin_ctx("customization:manage", MEDIA_UPLOAD))]
