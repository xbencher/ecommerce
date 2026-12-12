"""Marketing admin: coupons, collections, banners and the homepage arrangement (ADR 0017)."""

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Final

import anyio
import structlog
from sqlalchemy import Select, delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from commerce_api.backoffice import Edit
from commerce_api.catalog.common import Ctx, check_version, flush_unique, now, snapshot
from commerce_api.catalog.gallery import STORAGE_ERRORS, process_upload
from commerce_api.catalog.problems import STALE, STORAGE_FAILED
from commerce_api.checkout.coupons import CouponRules
from commerce_api.db.enums import BannerPlacement, DiscountType, HomepageSectionKind
from commerce_api.db.ids import uuid7
from commerce_api.db.models import (
    Banner,
    Category,
    Collection,
    CollectionProduct,
    Coupon,
    CouponRedemption,
    HomepageSection,
    Product,
)
from commerce_api.marketing.problems import (
    BANNER_IN_USE,
    BANNER_NOT_FOUND,
    CODE_TAKEN,
    COLLECTION_NOT_FOUND,
    COUPON_NOT_FOUND,
    COUPON_REDEEMED,
    SLUG_TAKEN,
    UNKNOWN_REFERENCE,
    WRONG_PLACEMENT,
)
from commerce_api.marketing.schemas import (
    BannerIn,
    BannerOut,
    CollectionIn,
    CollectionOut,
    CouponOut,
    CouponSpec,
    HomepageLayout,
    HomepageOut,
    SectionOut,
)
from commerce_api.media.storage import ObjectStorage

log = structlog.get_logger(__name__)

# Storefront responses built from banners, collections and the homepage depend on this tag.
MARKETING_TAG: Final = "marketing"
STORE_CURRENCY: Final = "INR"
_COUPON_FIELDS: Final = [
    "code",
    "description",
    "discount_type",
    "value",
    "min_subtotal_minor",
    "max_discount_minor",
    "starts_at",
    "ends_at",
    "usage_limit",
    "per_customer_limit",
    "is_active",
]
# What a redeemed coupon may no longer change: orders and receipts name it by these.
_FIXED_ONCE_USED: Final = ("code", "discount_type", "value")
_COLLECTION_FIELDS: Final = ["slug", "title", "description", "status"]
_BANNER_FIELDS: Final = [
    "placement",
    "title",
    "subtitle",
    "cta_label",
    "cta_url",
    "theme",
    "starts_at",
    "ends_at",
    "is_active",
    "image_key",
    "image_alt",
]
# Serialises homepage saves, including the first one, when there are no rows to lock yet.
_HOMEPAGE_LOCK: Final = 0x484F4D45
# Audit entity id for the homepage arrangement, which is not one row.
HOMEPAGE_ID: Final = uuid.UUID(int=0)
_BANNER_FOR: Final[dict[HomepageSectionKind, BannerPlacement]] = {
    HomepageSectionKind.HERO: BannerPlacement.HOME_HERO,
    HomepageSectionKind.EDITORIAL: BannerPlacement.EDITORIAL,
}


async def _require_known(
    db: AsyncSession, kind: str, wanted: Iterable[uuid.UUID], query: Select[uuid.UUID]
) -> None:
    """unknown_reference for any wanted id the query (selecting ids) does not return."""
    wanted_set = set(wanted)
    if not wanted_set:
        return
    found = set(await db.scalars(query))
    missing = sorted(str(i) for i in wanted_set - found)
    if missing:
        raise UNKNOWN_REFERENCE.error(kind=kind, ids=", ".join(missing))


# ---------------------------------------------------------------- coupons


async def _redemptions(db: AsyncSession, ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    if not ids:
        return {}
    rows = await db.execute(
        select(CouponRedemption.coupon_id, func.count().label("used"))
        .where(CouponRedemption.coupon_id.in_(ids))
        .group_by(CouponRedemption.coupon_id)
    )
    return {row.coupon_id: row.used for row in rows}


def _coupon_out(coupon: Coupon, redemptions: int) -> CouponOut:
    return CouponOut(
        id=coupon.id,
        code=coupon.code,
        description=coupon.description,
        discount_type=coupon.discount_type,
        value=coupon.value,
        min_subtotal_minor=coupon.min_subtotal_minor,
        max_discount_minor=coupon.max_discount_minor,
        starts_at=coupon.starts_at,
        ends_at=coupon.ends_at,
        usage_limit=coupon.usage_limit,
        per_customer_limit=coupon.per_customer_limit,
        is_active=coupon.is_active,
        rules=CouponRules.model_validate(coupon.rules),
        redemptions=redemptions,
        created_at=coupon.created_at,
        updated_at=coupon.updated_at,
    )


async def list_coupons(db: AsyncSession) -> list[CouponOut]:
    coupons = list(
        await db.scalars(
            select(Coupon).where(Coupon.deleted_at.is_(None)).order_by(Coupon.created_at.desc())
        )
    )
    used = await _redemptions(db, [c.id for c in coupons])
    return [_coupon_out(c, used.get(c.id, 0)) for c in coupons]


async def _live_coupon(db: AsyncSession, coupon_id: uuid.UUID) -> Coupon:
    coupon = await db.scalar(
        select(Coupon).where(Coupon.id == coupon_id, Coupon.deleted_at.is_(None)).with_for_update()
    )
    if coupon is None:
        raise COUPON_NOT_FOUND.error()
    return coupon


async def _check_coupon(
    db: AsyncSession, body: CouponSpec, except_id: uuid.UUID | None = None
) -> None:
    taken = select(Coupon.id).where(Coupon.code == body.code, Coupon.deleted_at.is_(None))
    if except_id is not None:
        taken = taken.where(Coupon.id != except_id)
    if await db.scalar(taken) is not None:
        raise CODE_TAKEN.error()
    products = body.rules.product_ids
    categories = body.rules.category_ids
    await _require_known(
        db,
        "products",
        products,
        select(Product.id).where(Product.id.in_(products), Product.deleted_at.is_(None)),
    )
    await _require_known(
        db,
        "categories",
        categories,
        select(Category.id).where(Category.id.in_(categories), Category.deleted_at.is_(None)),
    )


def _apply_coupon(coupon: Coupon, body: CouponSpec) -> None:
    coupon.code = body.code
    coupon.description = body.description
    coupon.discount_type = body.discount_type
    coupon.value = body.value
    coupon.currency = STORE_CURRENCY if body.discount_type is DiscountType.FIXED_AMOUNT else None
    coupon.min_subtotal_minor = body.min_subtotal_minor
    coupon.max_discount_minor = body.max_discount_minor
    coupon.starts_at = body.starts_at
    coupon.ends_at = body.ends_at
    coupon.usage_limit = body.usage_limit
    coupon.per_customer_limit = body.per_customer_limit
    coupon.is_active = body.is_active
    coupon.rules = body.rules.model_dump(mode="json")


async def create_coupon(ctx: Ctx, body: CouponSpec) -> CouponOut:
    await _check_coupon(ctx.db, body)
    coupon = Coupon()
    _apply_coupon(coupon, body)
    ctx.db.add(coupon)
    await flush_unique(ctx.db, CODE_TAKEN)
    ctx.record(
        "marketing.coupon.created", "coupon", coupon.id, after=snapshot(coupon, _COUPON_FIELDS)
    )
    await ctx.db.commit()
    await ctx.db.refresh(coupon)
    return _coupon_out(coupon, 0)


async def update_coupon(ctx: Ctx, coupon_id: uuid.UUID, edit: Edit[CouponSpec]) -> CouponOut:
    coupon = await _live_coupon(ctx.db, coupon_id)
    check_version(coupon.updated_at, edit.version)
    body = edit.value
    used = (await _redemptions(ctx.db, [coupon.id])).get(coupon.id, 0)
    before = snapshot(coupon, _COUPON_FIELDS)
    if used and any(before[f] != _incoming(body, f) for f in _FIXED_ONCE_USED):
        raise COUPON_REDEEMED.error()
    await _check_coupon(ctx.db, body, except_id=coupon.id)
    _apply_coupon(coupon, body)
    await flush_unique(ctx.db, CODE_TAKEN)
    ctx.record(
        "marketing.coupon.updated",
        "coupon",
        coupon.id,
        before=before,
        after=snapshot(coupon, _COUPON_FIELDS),
    )
    await ctx.db.commit()
    await ctx.db.refresh(coupon)
    return _coupon_out(coupon, used)


def _incoming(body: CouponSpec, field: str) -> object:
    """The incoming value as `snapshot` would record it, to compare with the stored one."""
    value = getattr(body, field)
    return value.value if isinstance(value, DiscountType) else value


async def delete_coupon(ctx: Ctx, coupon_id: uuid.UUID) -> None:
    """Soft delete: orders that used the coupon keep their reference."""
    coupon = await _live_coupon(ctx.db, coupon_id)
    coupon.deleted_at = now()
    ctx.record(
        "marketing.coupon.deleted", "coupon", coupon.id, before=snapshot(coupon, _COUPON_FIELDS)
    )
    await ctx.db.commit()


# ---------------------------------------------------------------- collections


async def _product_ids(
    db: AsyncSession, collection_ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[uuid.UUID]]:
    found: dict[uuid.UUID, list[uuid.UUID]] = {i: [] for i in collection_ids}
    rows = await db.execute(
        select(CollectionProduct.collection_id, CollectionProduct.product_id)
        .join(Product, Product.id == CollectionProduct.product_id)
        .where(CollectionProduct.collection_id.in_(collection_ids), Product.deleted_at.is_(None))
        .order_by(CollectionProduct.collection_id, CollectionProduct.position)
    )
    for row in rows:
        found[row.collection_id].append(row.product_id)
    return found


def _collection_out(collection: Collection, product_ids: list[uuid.UUID]) -> CollectionOut:
    return CollectionOut(
        id=collection.id,
        slug=collection.slug,
        title=collection.title,
        description=collection.description,
        status=collection.status,
        product_ids=product_ids,
        updated_at=collection.updated_at,
    )


async def list_collections(db: AsyncSession) -> list[CollectionOut]:
    collections = list(
        await db.scalars(
            select(Collection).where(Collection.deleted_at.is_(None)).order_by(Collection.title)
        )
    )
    products = await _product_ids(db, [c.id for c in collections])
    return [_collection_out(c, products[c.id]) for c in collections]


async def _live_collection(db: AsyncSession, collection_id: uuid.UUID) -> Collection:
    collection = await db.scalar(
        select(Collection)
        .where(Collection.id == collection_id, Collection.deleted_at.is_(None))
        .with_for_update()
    )
    if collection is None:
        raise COLLECTION_NOT_FOUND.error()
    return collection


async def _check_slug(db: AsyncSession, slug: str, except_id: uuid.UUID | None = None) -> None:
    taken = select(Collection.id).where(Collection.slug == slug, Collection.deleted_at.is_(None))
    if except_id is not None:
        taken = taken.where(Collection.id != except_id)
    if await db.scalar(taken) is not None:
        raise SLUG_TAKEN.error()


async def _collection_result(ctx: Ctx, collection: Collection) -> CollectionOut:
    await ctx.db.commit()
    await ctx.invalidate(MARKETING_TAG)
    await ctx.db.refresh(collection)
    products = await _product_ids(ctx.db, [collection.id])
    return _collection_out(collection, products[collection.id])


async def create_collection(ctx: Ctx, body: CollectionIn) -> CollectionOut:
    await _check_slug(ctx.db, body.slug)
    collection = Collection(
        slug=body.slug, title=body.title, description=body.description, status=body.status
    )
    ctx.db.add(collection)
    await flush_unique(ctx.db, SLUG_TAKEN)
    ctx.record(
        "marketing.collection.created",
        "collection",
        collection.id,
        after=snapshot(collection, _COLLECTION_FIELDS),
    )
    return await _collection_result(ctx, collection)


async def update_collection(
    ctx: Ctx, collection_id: uuid.UUID, edit: Edit[CollectionIn]
) -> CollectionOut:
    collection = await _live_collection(ctx.db, collection_id)
    check_version(collection.updated_at, edit.version)
    body = edit.value
    await _check_slug(ctx.db, body.slug, except_id=collection.id)
    before = snapshot(collection, _COLLECTION_FIELDS)
    collection.slug = body.slug
    collection.title = body.title
    collection.description = body.description
    collection.status = body.status
    await flush_unique(ctx.db, SLUG_TAKEN)
    ctx.record(
        "marketing.collection.updated",
        "collection",
        collection.id,
        before=before,
        after=snapshot(collection, _COLLECTION_FIELDS),
    )
    return await _collection_result(ctx, collection)


async def set_collection_products(
    ctx: Ctx, collection_id: uuid.UUID, product_ids: list[uuid.UUID]
) -> CollectionOut:
    """Replace the collection's products with these, in this order."""
    collection = await _live_collection(ctx.db, collection_id)
    ordered = list(dict.fromkeys(product_ids))
    await _require_known(
        ctx.db,
        "products",
        ordered,
        select(Product.id).where(Product.id.in_(ordered), Product.deleted_at.is_(None)),
    )
    before = (await _product_ids(ctx.db, [collection.id]))[collection.id]
    await ctx.db.execute(
        delete(CollectionProduct).where(CollectionProduct.collection_id == collection.id)
    )
    ctx.db.add_all(
        CollectionProduct(collection_id=collection.id, product_id=pid, position=index)
        for index, pid in enumerate(ordered)
    )
    # Touch the row: the list is part of what the version protects.
    collection.updated_at = now()
    ctx.record(
        "marketing.collection.products_set",
        "collection",
        collection.id,
        before={"product_ids": [str(i) for i in before]},
        after={"product_ids": [str(i) for i in ordered]},
    )
    return await _collection_result(ctx, collection)


async def delete_collection(ctx: Ctx, collection_id: uuid.UUID) -> None:
    """Soft delete; homepage sections featuring it go with it."""
    collection = await _live_collection(ctx.db, collection_id)
    collection.deleted_at = now()
    await ctx.db.execute(
        delete(HomepageSection).where(HomepageSection.collection_id == collection.id)
    )
    ctx.record(
        "marketing.collection.deleted",
        "collection",
        collection.id,
        before=snapshot(collection, _COLLECTION_FIELDS),
    )
    await ctx.commit_and_invalidate(MARKETING_TAG)


# ---------------------------------------------------------------- banners


def banner_out(storage: ObjectStorage, banner: Banner) -> BannerOut:
    return BannerOut(
        id=banner.id,
        placement=banner.placement,
        title=banner.title,
        subtitle=banner.subtitle,
        cta_label=banner.cta_label,
        cta_url=banner.cta_url,
        theme=banner.theme,
        starts_at=banner.starts_at,
        ends_at=banner.ends_at,
        is_active=banner.is_active,
        image_url=None if banner.image_key is None else storage.public_url(banner.image_key),
        image_alt=banner.image_alt,
        updated_at=banner.updated_at,
    )


async def list_banners(db: AsyncSession, storage: ObjectStorage) -> list[BannerOut]:
    banners = await db.scalars(
        select(Banner).order_by(Banner.placement, Banner.position, Banner.created_at)
    )
    return [banner_out(storage, b) for b in banners]


async def _banner(db: AsyncSession, banner_id: uuid.UUID) -> Banner:
    banner = await db.scalar(select(Banner).where(Banner.id == banner_id).with_for_update())
    if banner is None:
        raise BANNER_NOT_FOUND.error()
    return banner


def _apply_banner(banner: Banner, body: BannerIn) -> None:
    banner.placement = body.placement
    banner.title = body.title
    banner.subtitle = body.subtitle
    banner.cta_label = body.cta_label
    banner.cta_url = body.cta_url
    banner.theme = body.theme
    banner.starts_at = body.starts_at
    banner.ends_at = body.ends_at
    banner.is_active = body.is_active


async def _banner_result(ctx: Ctx, banner: Banner) -> BannerOut:
    await ctx.commit_and_invalidate(MARKETING_TAG)
    await ctx.db.refresh(banner)
    return banner_out(ctx.resources.storage, banner)


async def create_banner(ctx: Ctx, body: BannerIn) -> BannerOut:
    banner = Banner()
    _apply_banner(banner, body)
    ctx.db.add(banner)
    await ctx.db.flush()
    ctx.record(
        "marketing.banner.created", "banner", banner.id, after=snapshot(banner, _BANNER_FIELDS)
    )
    return await _banner_result(ctx, banner)


async def _shown_on_homepage(db: AsyncSession, banner_id: uuid.UUID) -> bool:
    used = await db.scalar(
        select(HomepageSection.id).where(HomepageSection.banner_id == banner_id).limit(1)
    )
    return used is not None


async def update_banner(ctx: Ctx, banner_id: uuid.UUID, edit: Edit[BannerIn]) -> BannerOut:
    banner = await _banner(ctx.db, banner_id)
    check_version(banner.updated_at, edit.version)
    if edit.value.placement is not banner.placement and await _shown_on_homepage(ctx.db, banner.id):
        raise BANNER_IN_USE.error()
    before = snapshot(banner, _BANNER_FIELDS)
    _apply_banner(banner, edit.value)
    ctx.record(
        "marketing.banner.updated",
        "banner",
        banner.id,
        before=before,
        after=snapshot(banner, _BANNER_FIELDS),
    )
    return await _banner_result(ctx, banner)


async def _discard(ctx: Ctx, key: str | None) -> None:
    if key is None:
        return
    try:
        await ctx.resources.storage.delete(key)
    except STORAGE_ERRORS:
        log.exception("marketing.banner_image_discard_failed", key=key)


async def delete_banner(ctx: Ctx, banner_id: uuid.UUID) -> None:
    banner = await _banner(ctx.db, banner_id)
    if await _shown_on_homepage(ctx.db, banner.id):
        raise BANNER_IN_USE.error()
    key = banner.image_key
    ctx.record(
        "marketing.banner.deleted", "banner", banner.id, before=snapshot(banner, _BANNER_FIELDS)
    )
    await ctx.db.delete(banner)
    await ctx.commit_and_invalidate(MARKETING_TAG)
    await _discard(ctx, key)


@dataclass(frozen=True, slots=True)
class BannerUpload:
    data: bytes
    alt_text: str


async def set_banner_image(ctx: Ctx, banner_id: uuid.UUID, upload: BannerUpload) -> BannerOut:
    await _banner(ctx.db, banner_id)
    # No pooled connection waits through decoding and the storage PUT.
    await ctx.db.rollback()
    image = await process_upload(upload.data)
    key = f"banners/{banner_id}/{uuid7()}.{image.extension}"
    try:
        await ctx.resources.storage.put(key, image.data, image.content_type)
    except STORAGE_ERRORS as exc:
        log.exception("marketing.banner_image_store_failed", key=key)
        raise STORAGE_FAILED.error() from exc
    try:
        banner = await _banner(ctx.db, banner_id)
        old = banner.image_key
        before = snapshot(banner, _BANNER_FIELDS)
        banner.image_key = key
        banner.image_alt = upload.alt_text
        ctx.record(
            "marketing.banner.image_set",
            "banner",
            banner.id,
            before=before,
            after=snapshot(banner, _BANNER_FIELDS),
        )
        result = await _banner_result(ctx, banner)
    except BaseException:
        # Stored but never referenced: remove it rather than leak it.
        with anyio.CancelScope(shield=True):
            await _discard(ctx, key)
        raise
    await _discard(ctx, old)
    return result


async def remove_banner_image(ctx: Ctx, banner_id: uuid.UUID) -> BannerOut:
    banner = await _banner(ctx.db, banner_id)
    old = banner.image_key
    before = snapshot(banner, _BANNER_FIELDS)
    banner.image_key = None
    banner.image_alt = None
    ctx.record("marketing.banner.image_removed", "banner", banner.id, before=before)
    result = await _banner_result(ctx, banner)
    await _discard(ctx, old)
    return result


# ---------------------------------------------------------------- homepage


async def homepage(db: AsyncSession) -> HomepageOut:
    sections = list(await db.scalars(select(HomepageSection).order_by(HomepageSection.position)))
    return HomepageOut(
        sections=[
            SectionOut(
                id=s.id,
                kind=s.kind,
                heading=s.heading,
                banner_id=s.banner_id,
                collection_id=s.collection_id,
                is_active=s.is_active,
                position=s.position,
            )
            for s in sections
        ],
        version=max((s.updated_at for s in sections), default=None),
    )


async def _check_layout(db: AsyncSession, layout: HomepageLayout) -> None:
    banner_ids = {s.banner_id for s in layout.sections if s.banner_id is not None}
    rows = await db.execute(select(Banner.id, Banner.placement).where(Banner.id.in_(banner_ids)))
    placements = {row.id: row.placement for row in rows}
    missing = sorted(str(i) for i in banner_ids - placements.keys())
    if missing:
        raise UNKNOWN_REFERENCE.error(kind="banners", ids=", ".join(missing))
    for section in layout.sections:
        wanted = _BANNER_FOR.get(section.kind)
        if wanted is None or section.banner_id is None:
            continue
        if placements[section.banner_id] is not wanted:
            raise WRONG_PLACEMENT.error(kind=section.kind.value, placement=wanted.value)
    collection_ids = {s.collection_id for s in layout.sections if s.collection_id is not None}
    await _require_known(
        db,
        "collections",
        collection_ids,
        select(Collection.id).where(
            Collection.id.in_(collection_ids), Collection.deleted_at.is_(None)
        ),
    )


async def save_homepage(ctx: Ctx, layout: HomepageLayout) -> HomepageOut:
    """Replace the whole arrangement at once, refusing if someone saved since it was loaded."""
    await ctx.db.execute(select(func.pg_advisory_xact_lock(_HOMEPAGE_LOCK)))
    current = await homepage(ctx.db)
    if current.version != layout.version:
        raise STALE.error()
    await _check_layout(ctx.db, layout)
    await ctx.db.execute(delete(HomepageSection))
    ctx.db.add_all(
        HomepageSection(
            kind=s.kind,
            heading=s.heading,
            banner_id=s.banner_id,
            collection_id=s.collection_id,
            is_active=s.is_active,
            position=index,
        )
        for index, s in enumerate(layout.sections)
    )
    await ctx.db.flush()
    ctx.record(
        "marketing.homepage.saved",
        "homepage",
        HOMEPAGE_ID,
        before={"sections": [s.model_dump(mode="json") for s in current.sections]},
        after={"sections": [s.model_dump(mode="json") for s in layout.sections]},
    )
    await ctx.commit_and_invalidate(MARKETING_TAG)
    return await homepage(ctx.db)
