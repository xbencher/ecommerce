"""The customer's order history: their own orders, newest first, in keyset pages."""

import uuid
from typing import Final

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from commerce_api.account.schemas import OrderHistory, OrderSummary
from commerce_api.backoffice import Cursor
from commerce_api.db.models import Order, OrderItem

PAGE_SIZE: Final = 20
NAMES_SHOWN: Final = 3


async def order_history(db: AsyncSession, user_id: uuid.UUID, cursor: str | None) -> OrderHistory:
    query = select(Order).where(Order.user_id == user_id)
    if cursor is not None:
        after = Cursor.decode(cursor)
        query = query.where(
            or_(
                Order.created_at < after.at,
                and_(Order.created_at == after.at, Order.id < after.id),
            )
        )
    rows = list(
        await db.scalars(
            query.order_by(Order.created_at.desc(), Order.id.desc()).limit(PAGE_SIZE + 1)
        )
    )
    page, more = rows[:PAGE_SIZE], len(rows) > PAGE_SIZE
    counts: dict[uuid.UUID, int] = {}
    names: dict[uuid.UUID, list[str]] = {}
    if page:
        ids = [order.id for order in page]
        for order_id, quantity in await db.execute(
            select(OrderItem.order_id, func.sum(OrderItem.quantity))
            .where(OrderItem.order_id.in_(ids))
            .group_by(OrderItem.order_id)
        ):
            counts[order_id] = int(quantity)
        for order_id, name in await db.execute(
            select(OrderItem.order_id, OrderItem.product_name)
            .where(OrderItem.order_id.in_(ids))
            .order_by(OrderItem.order_id, OrderItem.id)
        ):
            shown = names.setdefault(order_id, [])
            if len(shown) < NAMES_SHOWN and name not in shown:
                shown.append(name)
    last = page[-1] if more and page else None
    return OrderHistory(
        orders=[
            OrderSummary(
                id=order.id,
                number=order.number,
                status=order.status,
                placed_at=order.placed_at,
                created_at=order.created_at,
                currency=order.currency,
                total_minor=order.total_minor,
                item_count=counts.get(order.id, 0),
                item_names=names.get(order.id, []),
            )
            for order in page
        ],
        next_cursor=None if last is None else Cursor(last.created_at, last.id).encode(),
    )
