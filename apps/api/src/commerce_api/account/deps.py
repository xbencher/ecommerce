"""Who is asking, and how often. Account endpoints need a signed-in customer and are limited per
account; review moderation uses the admin catalog limits."""

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Annotated, Final

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from commerce_api.audit import RequestMeta
from commerce_api.auth.deps import CurrentCustomer, Db, Meta, Res
from commerce_api.auth.ratelimit import Limit, RateLimiter
from commerce_api.auth.sessions import AccessClaims
from commerce_api.catalog.common import Ctx
from commerce_api.catalog.deps import ADMIN_READ, ADMIN_WRITE, admin_ctx
from commerce_api.resources import Resources

ACCOUNT_READ: Final = Limit("account-read", 300, 60)
ACCOUNT_WRITE: Final = Limit("account-write", 60, 60)
# Reviews are public text: a slow, per-account budget.
REVIEW_WRITE: Final = Limit("review-write", 20, 3600)


@dataclass(frozen=True, slots=True)
class Shopper:
    """One signed-in customer's request."""

    db: AsyncSession
    resources: Resources
    meta: RequestMeta
    user_id: uuid.UUID


ShopperDependency = Callable[
    [AccessClaims, AsyncSession, Resources, RequestMeta], Awaitable[Shopper]
]


def shopper(limit: Limit) -> ShopperDependency:
    async def dependency(claims: CurrentCustomer, db: Db, resources: Res, meta: Meta) -> Shopper:
        await RateLimiter(resources.redis).hit(limit, str(claims.user_id))
        return Shopper(db=db, resources=resources, meta=meta, user_id=claims.user_id)

    return dependency


ShopperRead = Annotated[Shopper, Depends(shopper(ACCOUNT_READ))]
ShopperWrite = Annotated[Shopper, Depends(shopper(ACCOUNT_WRITE))]
ReviewWriter = Annotated[Shopper, Depends(shopper(REVIEW_WRITE))]

ReviewsRead = Annotated[Ctx, Depends(admin_ctx("reviews:moderate", ADMIN_READ))]
ReviewsModerate = Annotated[Ctx, Depends(admin_ctx("reviews:moderate", ADMIN_WRITE))]
