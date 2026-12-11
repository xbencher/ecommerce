"""Route dependencies: every admin catalog call is authenticated, permission-checked and
rate-limited per admin; every public call is rate-limited per client IP, except the
storefront server's own cache fills, which have their own (larger) budget."""

from collections.abc import Awaitable, Callable
from typing import Annotated, Final

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from commerce_api.audit import RequestMeta
from commerce_api.auth.deps import Db, Meta, Res, require_permission
from commerce_api.auth.ratelimit import Limit, RateLimiter
from commerce_api.auth.sessions import AccessClaims
from commerce_api.authz.resolve import user_permissions
from commerce_api.catalog.common import Ctx
from commerce_api.resources import Resources

ADMIN_READ: Final = Limit("catalog-admin-read", 1200, 60)
ADMIN_WRITE: Final = Limit("catalog-admin-write", 300, 60)
MEDIA_UPLOAD: Final = Limit("catalog-media-upload", 60, 600)
# Direct callers and shopper-driven reads the storefront forwards (search), per client IP.
PUBLIC_READ: Final = Limit("catalog-public-read", 1200, 60)
# The storefront server filling its page cache (no shopper IP forwarded): one shared budget,
# sized for a full crawl of the catalog, still bounding a runaway renderer (ADR 0012).
STOREFRONT_RENDER: Final = Limit("catalog-storefront-render", 12_000, 60)
SEARCH: Final = Limit("catalog-search", 60, 60)

CtxDependency = Callable[[AccessClaims, AsyncSession, Resources, RequestMeta], Awaitable[Ctx]]


def admin_ctx(permission: str, limit: Limit) -> CtxDependency:
    check = require_permission(permission)

    async def dependency(
        claims: Annotated[AccessClaims, Depends(check)], db: Db, resources: Res, meta: Meta
    ) -> Ctx:
        await RateLimiter(resources.redis).hit(limit, str(claims.user_id))
        # Cached for 60 s by the check above, so this is a Redis hit, not a query.
        granted = await user_permissions(db, resources.redis, claims.user_id)
        return Ctx(
            db=db,
            resources=resources,
            meta=meta,
            actor_id=claims.user_id,
            permissions=frozenset(granted),
        )

    return dependency


async def public_read(meta: Meta, resources: Res) -> None:
    limiter = RateLimiter(resources.redis)
    if meta.ip is not None and meta.ip in resources.settings.storefront_ips:
        await limiter.hit(STOREFRONT_RENDER, meta.ip)
    else:
        await limiter.hit(PUBLIC_READ, meta.ip or "unknown")


async def search_limit(meta: Meta, resources: Res) -> None:
    """On top of `public_read`: searches are uncacheable per shopper and cost more."""
    await RateLimiter(resources.redis).hit(SEARCH, meta.ip or "unknown")


CategoriesRead = Annotated[Ctx, Depends(admin_ctx("categories:read", ADMIN_READ))]
CategoriesManage = Annotated[Ctx, Depends(admin_ctx("categories:manage", ADMIN_WRITE))]
AttributesRead = Annotated[Ctx, Depends(admin_ctx("attributes:read", ADMIN_READ))]
AttributesManage = Annotated[Ctx, Depends(admin_ctx("attributes:manage", ADMIN_WRITE))]
ProductsRead = Annotated[Ctx, Depends(admin_ctx("products:read", ADMIN_READ))]
ProductsCreate = Annotated[Ctx, Depends(admin_ctx("products:create", ADMIN_WRITE))]
ProductsUpdate = Annotated[Ctx, Depends(admin_ctx("products:update", ADMIN_WRITE))]
ProductsDelete = Annotated[Ctx, Depends(admin_ctx("products:delete", ADMIN_WRITE))]
ProductsPublish = Annotated[Ctx, Depends(admin_ctx("products:publish", ADMIN_WRITE))]
MediaUpload = Annotated[Ctx, Depends(admin_ctx("media:upload", MEDIA_UPLOAD))]
MediaDelete = Annotated[Ctx, Depends(admin_ctx("media:delete", ADMIN_WRITE))]
SeoManage = Annotated[Ctx, Depends(admin_ctx("seo:manage", ADMIN_WRITE))]
