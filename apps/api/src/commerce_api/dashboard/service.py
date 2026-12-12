"""The dashboard's numbers, for a window of days ending now, in India time.

- Revenue: GST-inclusive totals of orders paid in the window that are not cancelled or
  reversed; refunds settled in the window are shown beside it, not netted silently.
- Conversion: paid orders per bag started in the window. The store does not track visits
  (no analytics cookies), so this is bag-to-order conversion, labelled as such.
- Every figure is compared with the window just before it.
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from enum import IntEnum
from typing import Final, Literal

from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select

from commerce_api.auth.sessions import utcnow
from commerce_api.catalog.common import Ctx
from commerce_api.customers.service import PAID
from commerce_api.db.enums import DesignReviewStatus, OrderStatus, RefundStatus
from commerce_api.db.models import Cart, DesignReview, Order, OrderItem, Refund
from commerce_api.inventory.admin import list_items
from commerce_api.inventory.schemas import InventoryFilters, InventoryItemOut
from commerce_api.orders.invoices import IST


class Window(IntEnum):
    """The windows the dashboard offers, in days."""

    WEEK = 7
    MONTH = 30
    QUARTER = 90


_TOP: Final = 5
_LOW_STOCK_SHOWN: Final = 8


class _Out(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Figure(_Out):
    value: int
    previous: int


class DayPoint(_Out):
    day: date
    revenue_minor: int
    orders: int


class TopProduct(_Out):
    name: str
    units: int
    revenue_minor: int


class Dashboard(_Out):
    days: Window
    currency: Literal["INR"]
    revenue_minor: Figure
    orders: Figure
    average_order_minor: Figure
    refunds_minor: Figure
    # Paid orders per 10,000 bags started (basis points), so the client never rounds money.
    bag_conversion_bps: Figure
    series: list[DayPoint]
    top_products: list[TopProduct]
    low_stock: list[InventoryItemOut]
    low_stock_total: int
    awaiting_review: int
    changes_requested: int
    orders_to_dispatch: int


@dataclass(frozen=True, slots=True)
class _Period:
    start: datetime
    end: datetime


@dataclass(frozen=True, slots=True)
class _Totals:
    revenue: int
    orders: int
    refunds: int
    bags: int


async def _totals(ctx: Ctx, period: _Period) -> _Totals:
    in_window = (Order.created_at >= period.start, Order.created_at < period.end)
    sold = (
        await ctx.db.execute(
            select(func.coalesce(func.sum(Order.total_minor), 0), func.count(Order.id)).where(
                Order.status.in_(PAID), *in_window
            )
        )
    ).one()
    revenue, orders = sold
    refunds = await ctx.db.scalar(
        select(func.coalesce(func.sum(Refund.amount_minor), 0)).where(
            Refund.status == RefundStatus.SUCCEEDED,
            Refund.updated_at >= period.start,
            Refund.updated_at < period.end,
        )
    )
    bags = await ctx.db.scalar(
        select(func.count(Cart.id)).where(
            Cart.created_at >= period.start, Cart.created_at < period.end
        )
    )
    return _Totals(
        revenue=int(revenue), orders=int(orders), refunds=int(refunds or 0), bags=bags or 0
    )


def _average(totals: _Totals) -> int:
    return totals.revenue // totals.orders if totals.orders else 0


def _conversion(totals: _Totals) -> int:
    return totals.orders * 10_000 // totals.bags if totals.bags else 0


async def _series(ctx: Ctx, period: _Period) -> list[DayPoint]:
    day = func.date(func.timezone("Asia/Kolkata", Order.created_at)).label("day")
    found = await ctx.db.execute(
        select(day, func.sum(Order.total_minor), func.count(Order.id))
        .where(
            Order.status.in_(PAID), Order.created_at >= period.start, Order.created_at < period.end
        )
        .group_by(day)
    )
    by_day = {row[0]: (int(row[1]), int(row[2])) for row in found}
    first = period.start.astimezone(IST).date()
    last = (period.end - timedelta(microseconds=1)).astimezone(IST).date()
    points: list[DayPoint] = []
    current = first
    while current <= last:
        revenue, orders = by_day.get(current, (0, 0))
        points.append(DayPoint(day=current, revenue_minor=revenue, orders=orders))
        current += timedelta(days=1)
    return points


async def _top_products(ctx: Ctx, period: _Period) -> list[TopProduct]:
    units = func.sum(OrderItem.quantity).label("units")
    found = await ctx.db.execute(
        select(OrderItem.product_name, units, func.sum(OrderItem.line_total_minor))
        .join(Order, Order.id == OrderItem.order_id)
        .where(
            Order.status.in_(PAID), Order.created_at >= period.start, Order.created_at < period.end
        )
        .group_by(OrderItem.product_name)
        .order_by(units.desc(), OrderItem.product_name)
        .limit(_TOP)
    )
    return [
        TopProduct(name=name, units=int(n), revenue_minor=int(total)) for name, n, total in found
    ]


async def _count_reviews(ctx: Ctx, review_status: DesignReviewStatus) -> int:
    return (
        await ctx.db.scalar(
            select(func.count(DesignReview.id)).where(DesignReview.status == review_status)
        )
        or 0
    )


async def dashboard(ctx: Ctx, days: Window) -> Dashboard:
    now = utcnow()
    current = _Period(now - timedelta(days=days.value), now)
    before = _Period(current.start - timedelta(days=days.value), current.start)
    this, last = await _totals(ctx, current), await _totals(ctx, before)
    low = await list_items(ctx.db, InventoryFilters(low=True, page_size=_LOW_STOCK_SHOWN))
    dispatch = await ctx.db.scalar(
        select(func.count(Order.id)).where(
            Order.status.in_((OrderStatus.PAID, OrderStatus.QUALITY_CHECK))
        )
    )
    return Dashboard(
        days=days,
        currency="INR",
        revenue_minor=Figure(value=this.revenue, previous=last.revenue),
        orders=Figure(value=this.orders, previous=last.orders),
        average_order_minor=Figure(value=_average(this), previous=_average(last)),
        refunds_minor=Figure(value=this.refunds, previous=last.refunds),
        bag_conversion_bps=Figure(value=_conversion(this), previous=_conversion(last)),
        series=await _series(ctx, current),
        top_products=await _top_products(ctx, current),
        low_stock=low.items,
        low_stock_total=low.total,
        awaiting_review=await _count_reviews(ctx, DesignReviewStatus.AWAITING_REVIEW),
        changes_requested=await _count_reviews(ctx, DesignReviewStatus.CHANGES_REQUESTED),
        orders_to_dispatch=dispatch or 0,
    )
