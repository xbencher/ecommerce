"""The shopper's bag (ADR 0014).

Postgres is the record: a bag survives a Redis restart, and checkout reads it under a row lock.
Redis keeps the header badge's item count per owner, dropped on every change. A bag holds
only references (variant, design, quantity, gift wrap); prices are computed when it is read.
Each owner has one live bag; a bag untouched for 30 days is emptied the next time it is used.
"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Final

from redis.asyncio import Redis
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from commerce_api.catalog.public import live_variant, purchasable
from commerce_api.checkout.coupons import INVALID, find_coupon
from commerce_api.checkout.pricing import GONE
from commerce_api.checkout.problems import (
    CART_FULL,
    CART_ITEM_NOT_FOUND,
    COUPON_INVALID,
    DESIGN_REQUIRED,
    NOT_PURCHASABLE,
)
from commerce_api.checkout.schemas import CartItemIn, CartItemUpdate
from commerce_api.customization.owner import Owner
from commerce_api.customization.problems import DESIGN_NOT_FOUND
from commerce_api.db.enums import CartStatus
from commerce_api.db.ids import uuid7
from commerce_api.db.models import Cart, CartItem, Coupon, Design, GiftCard, ProductVariant
from commerce_api.giftcards import service as giftcards
from commerce_api.giftcards.problems import GIFT_CARD_INVALID
from commerce_api.media.storage import ObjectStorage

CART_LIFETIME: Final = timedelta(days=30)
MAX_LINES: Final = 30
MAX_QUANTITY: Final = 20
_SUMMARY_TTL_SECONDS: Final = 3600
TOO_MANY: Final = f"You can order up to {MAX_QUANTITY} of a piece."


def summary_key(owner: Owner) -> str:
    return f"cart:count:{owner.key}"


async def forget_summary(redis: Redis, owner: Owner) -> None:
    await redis.delete(summary_key(owner))


async def find_cart(db: AsyncSession, owner: Owner, *, lock: bool = False) -> Cart | None:
    query = select(Cart).where(
        owner.matches(Cart.user_id, Cart.guest_token_hash), Cart.status == CartStatus.ACTIVE
    )
    if lock:
        query = query.with_for_update()
    cart = await db.scalar(query)
    if cart is not None and cart.expires_at <= datetime.now(UTC):
        # Abandoned: start again with an empty bag (the owner keeps the same record).
        await db.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
        cart.coupon_id = None
        cart.gift_card_id = None
        cart.expires_at = datetime.now(UTC) + CART_LIFETIME
        await db.flush()
    return cart


async def ensure_cart(db: AsyncSession, owner: Owner) -> Cart:
    """The owner's live bag, locked for this transaction; created on first use."""
    cart = await find_cart(db, owner, lock=True)
    if cart is not None:
        return cart
    # Two first adds racing: the unique indexes keep one bag, the loser reads it back.
    await db.execute(
        insert(Cart)
        .values(
            id=uuid7(),
            user_id=owner.user_id,
            guest_token_hash=owner.guest_hash,
            expires_at=datetime.now(UTC) + CART_LIFETIME,
        )
        .on_conflict_do_nothing()
    )
    cart = await find_cart(db, owner, lock=True)
    if cart is None:
        msg = "cart could not be created"
        raise RuntimeError(msg)
    return cart


async def items_of(db: AsyncSession, cart: Cart) -> list[CartItem]:
    return list(
        await db.scalars(
            select(CartItem)
            .where(CartItem.cart_id == cart.id)
            .order_by(CartItem.created_at, CartItem.id)
        )
    )


async def coupon_of(db: AsyncSession, cart: Cart | None) -> Coupon | None:
    if cart is None or cart.coupon_id is None:
        return None
    return await db.get(Coupon, cart.coupon_id)


async def _check_purchasable(
    db: AsyncSession, storage: ObjectStorage, owner: Owner, body: CartItemIn
) -> None:
    variant = await db.scalar(
        select(ProductVariant).where(ProductVariant.id == body.variant_id, live_variant())
    )
    infos = await purchasable(db, storage, set() if variant is None else {variant.product_id})
    if variant is None or variant.product_id not in infos:
        raise NOT_PURCHASABLE.error(reason=GONE)
    product = infos[variant.product_id].product
    if body.design_id is None:
        if not product.is_ready_stock:
            raise DESIGN_REQUIRED.error()
        return
    design = await db.scalar(
        select(Design).where(
            Design.id == body.design_id,
            Design.deleted_at.is_(None),
            owner.matches(Design.user_id, Design.guest_token_hash),
        )
    )
    if (
        design is None
        or design.product_id != product.id
        or (design.variant_id is not None and design.variant_id != variant.id)
    ):
        raise DESIGN_NOT_FOUND.error()


async def add_item(
    db: AsyncSession, storage: ObjectStorage, redis: Redis, owner: Owner, body: CartItemIn
) -> None:
    await _check_purchasable(db, storage, owner, body)
    cart = await ensure_cart(db, owner)
    existing = await db.scalar(
        select(CartItem).where(
            CartItem.cart_id == cart.id,
            CartItem.variant_id == body.variant_id,
            CartItem.design_id.is_(None)
            if body.design_id is None
            else CartItem.design_id == body.design_id,
        )
    )
    if existing is not None:
        quantity = existing.quantity + body.quantity
        if quantity > MAX_QUANTITY:
            raise NOT_PURCHASABLE.error(reason=TOO_MANY)
        existing.quantity = quantity
        if body.gift_wrap:
            existing.gift_wrap = True
            existing.gift_message = body.gift_message or existing.gift_message
    else:
        lines = await db.scalar(
            select(func.count()).select_from(CartItem).where(CartItem.cart_id == cart.id)
        )
        if (lines or 0) >= MAX_LINES:
            raise CART_FULL.error(lines=MAX_LINES)
        db.add(
            CartItem(
                id=uuid7(),
                cart_id=cart.id,
                variant_id=body.variant_id,
                design_id=body.design_id,
                quantity=body.quantity,
                gift_wrap=body.gift_wrap,
                gift_message=body.gift_message,
            )
        )
    cart.expires_at = datetime.now(UTC) + CART_LIFETIME
    await db.commit()
    await forget_summary(redis, owner)


async def _owned_item(db: AsyncSession, owner: Owner, item_id: uuid.UUID) -> tuple[Cart, CartItem]:
    cart = await find_cart(db, owner, lock=True)
    item = None if cart is None else await db.get(CartItem, item_id)
    if cart is None or item is None or item.cart_id != cart.id:
        raise CART_ITEM_NOT_FOUND.error()
    return cart, item


async def update_item(
    db: AsyncSession, redis: Redis, owner: Owner, item_id: uuid.UUID, body: CartItemUpdate
) -> None:
    cart, item = await _owned_item(db, owner, item_id)
    item.quantity = body.quantity
    item.gift_wrap = body.gift_wrap
    item.gift_message = body.gift_message
    cart.expires_at = datetime.now(UTC) + CART_LIFETIME
    await db.commit()
    await forget_summary(redis, owner)


async def remove_item(db: AsyncSession, redis: Redis, owner: Owner, item_id: uuid.UUID) -> None:
    _, item = await _owned_item(db, owner, item_id)
    await db.delete(item)
    await db.commit()
    await forget_summary(redis, owner)


async def attach_coupon(db: AsyncSession, owner: Owner, code: str) -> Cart:
    """Puts the code on the bag (not committed: the caller prices the bag first and commits
    only if the code applies)."""
    coupon = await find_coupon(db, code)
    if coupon is None:
        raise COUPON_INVALID.error(reason=INVALID)
    cart = await ensure_cart(db, owner)
    cart.coupon_id = coupon.id
    await db.flush()
    return cart


async def detach_coupon(db: AsyncSession, owner: Owner) -> None:
    cart = await find_cart(db, owner, lock=True)
    if cart is not None:
        cart.coupon_id = None
        await db.commit()


async def gift_card_of(db: AsyncSession, cart: Cart | None) -> GiftCard | None:
    if cart is None or cart.gift_card_id is None:
        return None
    return await db.get(GiftCard, cart.gift_card_id)


async def attach_gift_card(db: AsyncSession, owner: Owner, code: str) -> Cart:
    """Puts the card on the bag (not committed: the caller prices the bag first and commits
    only if the card can pay). An unknown code says nothing about why."""
    card = await giftcards.find_by_code(db, code)
    if card is None:
        raise GIFT_CARD_INVALID.error(reason=giftcards.UNKNOWN)
    cart = await ensure_cart(db, owner)
    cart.gift_card_id = card.id
    await db.flush()
    return cart


async def detach_gift_card(db: AsyncSession, owner: Owner) -> None:
    cart = await find_cart(db, owner, lock=True)
    if cart is not None:
        cart.gift_card_id = None
        await db.commit()


async def item_count(db: AsyncSession, redis: Redis, owner: Owner) -> int:
    cached = await redis.get(summary_key(owner))
    if cached is not None:
        return int(cached)
    cart = await find_cart(db, owner)
    count = 0
    if cart is not None:
        count = (
            await db.scalar(
                select(func.coalesce(func.sum(CartItem.quantity), 0)).where(
                    CartItem.cart_id == cart.id
                )
            )
            or 0
        )
    await redis.set(summary_key(owner), count, ex=_SUMMARY_TTL_SECONDS)
    return count


async def merge_guest_cart(db: AsyncSession, redis: Redis, user_id: uuid.UUID, guest: bytes) -> int:
    """After sign-in: the guest bag's pieces join the account's bag (quantities add up, to the
    per-piece limit). Returns the number of lines moved or merged."""
    guest_owner = Owner(user_id=None, guest_hash=guest)
    guest_cart = await find_cart(db, guest_owner, lock=True)
    if guest_cart is None:
        return 0
    guest_items = await items_of(db, guest_cart)
    account = Owner(user_id=user_id, guest_hash=None)
    cart = await ensure_cart(db, account)
    current = {(i.variant_id, i.design_id): i for i in await items_of(db, cart)}
    for item in guest_items:
        mine = current.get((item.variant_id, item.design_id))
        if mine is not None:
            mine.quantity = min(MAX_QUANTITY, mine.quantity + item.quantity)
            await db.delete(item)
        elif len(current) < MAX_LINES:
            item.cart_id = cart.id
            current[(item.variant_id, item.design_id)] = item
        else:
            await db.delete(item)
    if cart.coupon_id is None:
        cart.coupon_id = guest_cart.coupon_id
    await db.flush()
    await db.delete(guest_cart)
    await db.commit()
    await forget_summary(redis, guest_owner)
    await forget_summary(redis, account)
    return len(guest_items)
