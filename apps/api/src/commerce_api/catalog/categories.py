import uuid
from typing import Final

from sqlalchemy import ColumnElement, delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from commerce_api.catalog.common import (
    NAV_TAG,
    Ctx,
    add_redirect,
    category_path,
    category_tag,
    check_version,
    now,
    product_path,
    require_value,
    snapshot,
    visible_product,
)
from commerce_api.catalog.problems import (
    ATTRIBUTE_NOT_FOUND,
    CATEGORY_CYCLE,
    CATEGORY_NOT_EMPTY,
    CATEGORY_NOT_FOUND,
    CATEGORY_SLUG_RESERVED,
    CATEGORY_SLUG_TAKEN,
    CATEGORY_TOO_DEEP,
    DUPLICATE_ATTRIBUTE,
    ORDER_MISMATCH,
)
from commerce_api.catalog.schemas import (
    CategoryAttributeOut,
    CategoryAttributesIn,
    CategoryCreate,
    CategoryOut,
    CategoryUpdate,
)
from commerce_api.db.models import Attribute, Category, CategoryAttribute, Product

_FIELDS: Final = ["parent_id", "slug", "name", "description", "is_active", "position"]
MAX_DEPTH: Final = 5
ROOT_ID: Final = uuid.UUID(int=0)
"""Audit entity id for reordering top-level categories, which have no parent row."""


async def live_category(
    db: AsyncSession, category_id: uuid.UUID, *, lock: bool = False
) -> Category:
    query = select(Category).where(Category.id == category_id, Category.deleted_at.is_(None))
    category = await db.scalar(query.with_for_update() if lock else query)
    if category is None:
        raise CATEGORY_NOT_FOUND.error()
    return category


def _children_of(parent_id: uuid.UUID | None) -> ColumnElement[bool]:
    if parent_id is None:
        return Category.parent_id.is_(None)
    return Category.parent_id == parent_id


# First path segments the storefront serves itself (current and planned routes): a category
# with one of these slugs would be unreachable at /<slug>.
RESERVED_SLUGS: Final = frozenset(
    {
        "about",
        "account",
        "accept-invite",
        "admin",
        "api",
        "bag",
        "cart",
        "checkout",
        "collections",
        "designs",
        "faq",
        "help",
        "journal",
        "login",
        "logout",
        "newsletter",
        "og",
        "orders",
        "pages",
        "search",
        "signup",
        "sitemaps",
        "styleguide",
        "wishlist",
    }
)


async def _check_slug(db: AsyncSession, slug: str, *, except_id: uuid.UUID | None = None) -> None:
    if slug in RESERVED_SLUGS:
        raise CATEGORY_SLUG_RESERVED.error()
    query = select(Category.id).where(Category.slug == slug, Category.deleted_at.is_(None))
    if except_id is not None:
        query = query.where(Category.id != except_id)
    if await db.scalar(query) is not None:
        raise CATEGORY_SLUG_TAKEN.error()


async def _subtree_height(db: AsyncSession, category_id: uuid.UUID) -> int:
    """Levels at and below this category (1 for a leaf)."""
    height = 1
    frontier = [category_id]
    while True:
        frontier = list(
            await db.scalars(
                select(Category.id).where(
                    Category.parent_id.in_(frontier), Category.deleted_at.is_(None)
                )
            )
        )
        if not frontier:
            return height
        height += 1


async def _check_parent(
    db: AsyncSession, parent_id: uuid.UUID, *, moving: uuid.UUID | None = None
) -> None:
    """The parent must exist, a category cannot move under its own subtree, and the
    resulting tree stays within MAX_DEPTH levels."""
    depth = 0
    cursor: uuid.UUID | None = parent_id
    while cursor is not None and depth <= MAX_DEPTH:
        if cursor == moving:
            raise CATEGORY_CYCLE.error()
        cursor = (await live_category(db, cursor)).parent_id
        depth += 1
    height = 1 if moving is None else await _subtree_height(db, moving)
    if depth + height > MAX_DEPTH:
        raise CATEGORY_TOO_DEEP.error(levels=MAX_DEPTH)


def _out(category: Category, product_count: int) -> CategoryOut:
    return CategoryOut(
        id=category.id,
        parent_id=category.parent_id,
        slug=category.slug,
        name=category.name,
        description=category.description,
        position=category.position,
        is_active=category.is_active,
        product_count=product_count,
        updated_at=category.updated_at,
    )


async def list_categories(db: AsyncSession) -> list[CategoryOut]:
    counts = (
        select(Product.category_id, func.count().label("n"))
        .where(Product.deleted_at.is_(None))
        .group_by(Product.category_id)
        .subquery()
    )
    rows = await db.execute(
        select(Category, func.coalesce(counts.c.n, 0))
        .outerjoin(counts, counts.c.category_id == Category.id)
        .where(Category.deleted_at.is_(None))
        .order_by(Category.position, Category.name)
    )
    return [_out(category, count) for category, count in rows]


async def _product_count(db: AsyncSession, category_id: uuid.UUID) -> int:
    count = await db.scalar(
        select(func.count()).where(Product.category_id == category_id, Product.deleted_at.is_(None))
    )
    return count or 0


async def get_category(db: AsyncSession, category_id: uuid.UUID) -> CategoryOut:
    category = await live_category(db, category_id)
    return _out(category, await _product_count(db, category.id))


async def create_category(ctx: Ctx, body: CategoryCreate) -> CategoryOut:
    if body.parent_id is not None:
        await _check_parent(ctx.db, body.parent_id)
    await _check_slug(ctx.db, body.slug)
    position = await ctx.db.scalar(
        select(func.coalesce(func.max(Category.position) + 1, 0)).where(
            _children_of(body.parent_id), Category.deleted_at.is_(None)
        )
    )
    category = Category(
        parent_id=body.parent_id,
        slug=body.slug,
        name=body.name,
        description=body.description,
        is_active=body.is_active,
        position=position or 0,
    )
    ctx.db.add(category)
    await ctx.db.flush()
    ctx.record(
        "catalog.category.created", "category", category.id, after=snapshot(category, _FIELDS)
    )
    await ctx.commit_and_invalidate(NAV_TAG)
    return await get_category(ctx.db, category.id)


async def update_category(ctx: Ctx, category_id: uuid.UUID, body: CategoryUpdate) -> CategoryOut:
    category = await live_category(ctx.db, category_id, lock=True)
    check_version(category.updated_at, body.expected_updated_at)
    before = snapshot(category, _FIELDS)
    old_slug = category.slug
    changes = body.model_fields_set

    if "parent_id" in changes:
        if body.parent_id is not None:
            await _check_parent(ctx.db, body.parent_id, moving=category.id)
        category.parent_id = body.parent_id
    if "slug" in changes:
        slug = require_value("slug", body.slug)
        await _check_slug(ctx.db, slug, except_id=category.id)
        category.slug = slug
    if "name" in changes:
        category.name = require_value("name", body.name)
    if "description" in changes:
        category.description = body.description or ""
    if "is_active" in changes:
        category.is_active = require_value("is_active", body.is_active)

    if category.slug != old_slug:
        await _redirect_category(ctx.db, category, old_slug)
    await ctx.db.flush()
    ctx.record(
        "catalog.category.updated",
        "category",
        category.id,
        before=before,
        after=snapshot(category, _FIELDS),
    )
    await ctx.commit_and_invalidate(NAV_TAG, category_tag(category.id))
    return await get_category(ctx.db, category.id)


async def _redirect_category(db: AsyncSession, category: Category, old_slug: str) -> None:
    """The category page and every visible product page under it move with the slug."""
    await add_redirect(db, f"/{old_slug}", category_path(category))
    products = await db.scalars(
        select(Product).where(Product.category_id == category.id, visible_product())
    )
    for product in products:
        await add_redirect(db, f"/{old_slug}/{product.slug}", product_path(category, product))


async def reorder_categories(ctx: Ctx, parent_id: uuid.UUID | None, ids: list[uuid.UUID]) -> None:
    siblings = list(
        await ctx.db.scalars(
            select(Category)
            .where(_children_of(parent_id), Category.deleted_at.is_(None))
            .with_for_update()
        )
    )
    if len(ids) != len(set(ids)) or set(ids) != {c.id for c in siblings}:
        raise ORDER_MISMATCH.error()
    position = {category_id: index for index, category_id in enumerate(ids)}
    for category in siblings:
        category.position = position[category.id]
    ctx.record(
        "catalog.category.reordered",
        "category",
        parent_id or ROOT_ID,
        after={"order": [str(i) for i in ids]},
    )
    await ctx.commit_and_invalidate(NAV_TAG)


async def delete_category(ctx: Ctx, category_id: uuid.UUID) -> None:
    category = await live_category(ctx.db, category_id, lock=True)
    children = await ctx.db.scalar(
        select(func.count()).where(Category.parent_id == category.id, Category.deleted_at.is_(None))
    )
    if children or await _product_count(ctx.db, category.id):
        raise CATEGORY_NOT_EMPTY.error()
    category.deleted_at = now()
    ctx.record(
        "catalog.category.deleted", "category", category.id, before=snapshot(category, _FIELDS)
    )
    await ctx.commit_and_invalidate(NAV_TAG, category_tag(category.id))


async def category_attributes(
    db: AsyncSession, category_id: uuid.UUID
) -> list[CategoryAttributeOut]:
    await live_category(db, category_id)
    rows = await db.execute(
        select(CategoryAttribute, Attribute)
        .join(Attribute, Attribute.id == CategoryAttribute.attribute_id)
        .where(CategoryAttribute.category_id == category_id)
        .order_by(CategoryAttribute.position)
    )
    return [
        CategoryAttributeOut(
            attribute_id=attribute.id,
            code=attribute.code,
            name=attribute.name,
            kind=attribute.kind,
            is_variant_axis=attribute.is_variant_axis,
            is_required=link.is_required,
            position=link.position,
        )
        for link, attribute in rows
    ]


async def set_category_attributes(
    ctx: Ctx, category_id: uuid.UUID, body: CategoryAttributesIn
) -> list[CategoryAttributeOut]:
    category = await live_category(ctx.db, category_id, lock=True)
    ids = [link.attribute_id for link in body.attributes]
    if len(ids) != len(set(ids)):
        raise DUPLICATE_ATTRIBUTE.error()
    found = set(await ctx.db.scalars(select(Attribute.id).where(Attribute.id.in_(ids))))
    if found != set(ids):
        raise ATTRIBUTE_NOT_FOUND.error()
    before = [str(a.attribute_id) for a in await category_attributes(ctx.db, category.id)]
    await ctx.db.execute(
        delete(CategoryAttribute).where(CategoryAttribute.category_id == category.id)
    )
    ctx.db.add_all(
        CategoryAttribute(
            category_id=category.id,
            attribute_id=link.attribute_id,
            is_required=link.is_required,
            position=position,
        )
        for position, link in enumerate(body.attributes)
    )
    ctx.record(
        "catalog.category.attributes_set",
        "category",
        category.id,
        before={"attributes": list(before)},
        after={"attributes": [str(i) for i in ids]},
    )
    await ctx.commit_and_invalidate(category_tag(category.id))
    return await category_attributes(ctx.db, category.id)
