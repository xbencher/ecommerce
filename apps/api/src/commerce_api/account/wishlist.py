"""The wishlist: up to 100 pieces per account. Only pieces on sale can be added, and pieces
taken off sale later drop out of the list rather than showing as broken cards."""

import uuid
from typing import Final

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert

from commerce_api.account.deps import Shopper
from commerce_api.account.problems import PRODUCT_NOT_FOUND, WISHLIST_FULL
from commerce_api.account.schemas import Wishlist, WishlistState
from commerce_api.catalog.common import visible_product
from commerce_api.catalog.public import cards_in_order
from commerce_api.db.models import Product, WishlistItem

MAX_ITEMS: Final = 100


async def wishlist(shopper: Shopper) -> Wishlist:
    ids = list(
        await shopper.db.scalars(
            select(WishlistItem.product_id)
            .where(WishlistItem.user_id == shopper.user_id)
            .order_by(WishlistItem.created_at.desc(), WishlistItem.product_id)
        )
    )
    return Wishlist(products=await cards_in_order(shopper.db, shopper.resources.storage, ids))


async def is_saved(shopper: Shopper, product_id: uuid.UUID) -> WishlistState:
    found = await shopper.db.scalar(
        select(WishlistItem.product_id).where(
            WishlistItem.user_id == shopper.user_id, WishlistItem.product_id == product_id
        )
    )
    return WishlistState(saved=found is not None)


async def save(shopper: Shopper, product_id: uuid.UUID) -> None:
    db = shopper.db
    on_sale = await db.scalar(select(Product.id).where(Product.id == product_id, visible_product()))
    if on_sale is None:
        raise PRODUCT_NOT_FOUND.error()
    count = await db.scalar(
        select(func.count())
        .select_from(WishlistItem)
        .where(WishlistItem.user_id == shopper.user_id)
    )
    if (count or 0) >= MAX_ITEMS and not (await is_saved(shopper, product_id)).saved:
        raise WISHLIST_FULL.error()
    # Saving twice is not an error.
    await db.execute(
        insert(WishlistItem)
        .values(user_id=shopper.user_id, product_id=product_id)
        .on_conflict_do_nothing()
    )
    await db.commit()


async def remove(shopper: Shopper, product_id: uuid.UUID) -> None:
    await shopper.db.execute(
        delete(WishlistItem).where(
            WishlistItem.user_id == shopper.user_id, WishlistItem.product_id == product_id
        )
    )
    await shopper.db.commit()
