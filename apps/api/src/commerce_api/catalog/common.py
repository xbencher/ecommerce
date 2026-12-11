import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime
from enum import Enum
from typing import Final

import structlog
from sqlalchemy import ColumnElement, and_, delete, func, or_, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from commerce_api import audit
from commerce_api.audit import RequestMeta
from commerce_api.catalog.cache import invalidate
from commerce_api.catalog.problems import REQUIRED, STALE, Problem
from commerce_api.db.base import Base
from commerce_api.db.enums import ProductStatus
from commerce_api.db.models import Category, Product, Redirect
from commerce_api.domain.json import JsonObject, JsonValue
from commerce_api.resources import Resources

log = structlog.get_logger(__name__)

NAV_TAG: Final = "catalog:nav"
CATALOG_TAG: Final = "catalog"
REDIRECTS_TAG: Final = "redirects"
# Every change to a visible product: pages listing products from anywhere in the catalog
# (home, search, sitemaps) depend on this one tag instead of every category's.
LISTINGS_TAG: Final = "catalog:listings"
_UNIQUE_VIOLATION: Final = "23505"


def category_tag(category_id: uuid.UUID) -> str:
    return f"category:{category_id}"


def product_tag(product_id: uuid.UUID) -> str:
    return f"product:{product_id}"


@dataclass(frozen=True, slots=True)
class Ctx:
    """One admin request: database session, shared resources, who and from where."""

    db: AsyncSession
    resources: Resources
    meta: RequestMeta
    actor_id: uuid.UUID
    permissions: frozenset[str]

    def require(self, permission: str, problem: Problem) -> None:
        """For rules finer than the route's permission, e.g. prices need `pricing:update`."""
        if permission not in self.permissions:
            log.warning(
                "security.permission_denied", user_id=str(self.actor_id), missing=[permission]
            )
            raise problem.error()

    def record(
        self,
        action: str,
        entity_type: str,
        entity_id: uuid.UUID,
        *,
        before: JsonObject | None = None,
        after: JsonObject | None = None,
    ) -> None:
        audit.record(
            self.db,
            self.meta,
            audit.AuditEvent(
                action=action,
                entity_type=entity_type,
                entity_id=entity_id,
                actor_user_id=self.actor_id,
                before=before,
                after=after,
            ),
        )

    async def commit_and_invalidate(self, *tags: str) -> None:
        """Commit first: caches are only cleared for changes that are durable."""
        await self.db.commit()
        await self.invalidate(*tags)

    async def invalidate(self, *tags: str) -> None:
        if tags:
            await invalidate(self.resources.redis, set(tags))


def now() -> datetime:
    return datetime.now(UTC)


async def flush_unique(db: AsyncSession, problem: Problem) -> None:
    """Flush, turning a unique-index race lost to a concurrent request into `problem`. The
    pre-checks give the friendly answer; this keeps the answer right when two saves collide."""
    try:
        await db.flush()
    except IntegrityError as exc:
        if getattr(exc.orig, "sqlstate", None) != _UNIQUE_VIOLATION:
            raise
        await db.rollback()
        raise problem.error() from exc


def check_version(current: datetime, expected: datetime) -> None:
    if current != expected:
        raise STALE.error()


def require_value[T](field: str, value: T | None) -> T:
    """PATCH semantics: an explicit null clears optional fields but never required ones."""
    if value is None:
        raise REQUIRED.error(field=field)
    return value


def _json(value: object) -> JsonValue:
    if value is None or isinstance(value, bool | int | float | str):
        return value
    if isinstance(value, Enum):
        return _json(value.value)
    if isinstance(value, uuid.UUID | datetime | date):
        return str(value)
    return repr(value)


def snapshot(row: Base, fields: list[str]) -> JsonObject:
    """Audit-friendly copy of selected columns (no PII lives on catalog rows)."""
    return {field: _json(getattr(row, field)) for field in fields}


def visible_product() -> ColumnElement[bool]:
    """Live and published, or scheduled with its time come. The storefront never needs a job
    to flip the status: visibility is decided at read time."""
    return and_(
        Product.deleted_at.is_(None),
        or_(
            Product.status == ProductStatus.PUBLISHED,
            and_(Product.status == ProductStatus.SCHEDULED, Product.publish_at <= func.now()),
        ),
    )


def is_visible(product: Product) -> bool:
    if product.deleted_at is not None:
        return False
    if product.status is ProductStatus.PUBLISHED:
        return True
    return (
        product.status is ProductStatus.SCHEDULED
        and product.publish_at is not None
        and product.publish_at <= now()
    )


def product_path(category: Category, product: Product) -> str:
    return f"/{category.slug}/{product.slug}"


def category_path(category: Category) -> str:
    return f"/{category.slug}"


async def add_redirect(db: AsyncSession, old: str, new: str) -> None:
    """301 old -> new. The new URL stops redirecting (it is live again) and redirects that
    pointed at the old URL are re-aimed, so visitors never follow a chain."""
    if old == new:
        return
    await db.execute(delete(Redirect).where(Redirect.from_path == new))
    await db.execute(update(Redirect).where(Redirect.to_path == old).values(to_path=new))
    await db.execute(
        insert(Redirect)
        .values(from_path=old, to_path=new, status_code=301, is_active=True)
        .on_conflict_do_update(
            index_elements=[Redirect.from_path],
            set_={"to_path": new, "status_code": 301, "is_active": True},
        )
    )
    log.info("catalog.redirect_added", from_path=old, to_path=new)
