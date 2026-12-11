"""Route dependencies: every admin catalog call is authenticated, permission-checked and
rate-limited per admin; every public call is rate-limited per client IP."""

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
# The storefront renders server-side, so render traffic shares the web container's budget;
# Redis and the Next.js data cache sit in front of the database for it (ADR 0011).
PUBLIC_READ: Final = Limit("catalog-public-read", 1200, 60)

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
    await RateLimiter(resources.redis).hit(PUBLIC_READ, meta.ip or "unknown")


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
