"""Coupon rules: whether a code applies to a bag, and what it takes off.

`evaluate` is pure; `usage_of` counts redemptions from the database. A coupon's `rules` object
may restrict it to products or categories, or to a customer's first order. Unknown rule keys
make a coupon unusable rather than silently broader than intended.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Final

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from commerce_api.db.enums import DiscountType, OrderStatus
from commerce_api.db.models import Coupon, CouponRedemption, Order

_FULL: Final = 10_000  # 100% in basis points
_GROUP: Final = 2  # Indian grouping: thousands, then pairs (1,25,000)

INVALID: Final = "This code is not valid."
EXPIRED: Final = "This code has expired."
EXHAUSTED: Final = "This code has reached its limit."
USED: Final = "You have already used this code."
FIRST_ORDER: Final = "This code is for a first order only."
NOT_ELIGIBLE: Final = "This code does not apply to the pieces in your bag."


class CouponRefusedError(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class CouponRules(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    product_ids: list[uuid.UUID] = Field(default_factory=list, max_length=500)
    category_ids: list[uuid.UUID] = Field(default_factory=list, max_length=200)
    first_order_only: bool = False


@dataclass(frozen=True, slots=True)
class CouponLine:
    product_id: uuid.UUID
    category_id: uuid.UUID
    amount_minor: int


@dataclass(frozen=True, slots=True)
class Usage:
    """Redemptions so far. `by_customer` and `prior_orders` are None while the customer is not
    yet known (a guest before checkout); their checks then wait for checkout."""

    total: int
    by_customer: int | None
    prior_orders: int | None


@dataclass(frozen=True, slots=True)
class CouponOutcome:
    discount_minor: int
    free_shipping: bool


def rupees(amount_minor: int) -> str:
    """₹ with Indian digit grouping (₹1,25,000), for messages; whole rupees when exact."""
    rupee, paise = divmod(amount_minor, 100)
    digits = str(rupee)
    head, tail = digits[:-3], digits[-3:]
    groups: list[str] = []
    while len(head) > _GROUP:
        groups.insert(0, head[-_GROUP:])
        head = head[:-_GROUP]
    if head:
        groups.insert(0, head)
    whole = ",".join([*groups, tail]) if groups else tail
    return f"₹{whole}" if paise == 0 else f"₹{whole}.{paise:02d}"


def rules_of(coupon: Coupon) -> CouponRules:
    try:
        return CouponRules.model_validate(coupon.rules)
    except ValidationError as exc:
        raise CouponRefusedError(INVALID) from exc


def _check_open(coupon: Coupon, currency: str, now: datetime) -> None:
    if not coupon.is_active or coupon.deleted_at is not None:
        raise CouponRefusedError(INVALID)
    if coupon.starts_at is not None and now < coupon.starts_at:
        raise CouponRefusedError(INVALID)
    if coupon.ends_at is not None and now >= coupon.ends_at:
        raise CouponRefusedError(EXPIRED)
    if coupon.currency is not None and coupon.currency != currency:
        raise CouponRefusedError(INVALID)


def _check_usage(coupon: Coupon, rules: CouponRules, usage: Usage) -> None:
    if coupon.usage_limit is not None and usage.total >= coupon.usage_limit:
        raise CouponRefusedError(EXHAUSTED)
    if (
        coupon.per_customer_limit is not None
        and usage.by_customer is not None
        and usage.by_customer >= coupon.per_customer_limit
    ):
        raise CouponRefusedError(USED)
    if rules.first_order_only and usage.prior_orders is not None and usage.prior_orders > 0:
        raise CouponRefusedError(FIRST_ORDER)


def _eligible(rules: CouponRules, lines: Sequence[CouponLine]) -> int:
    products, categories = set(rules.product_ids), set(rules.category_ids)
    if not products and not categories:
        return sum(line.amount_minor for line in lines)
    return sum(
        line.amount_minor
        for line in lines
        if line.product_id in products or line.category_id in categories
    )


def evaluate(
    coupon: Coupon,
    lines: Sequence[CouponLine],
    currency: str,
    usage: Usage,
    now: datetime,
) -> CouponOutcome:
    """What the coupon takes off this bag, or why it does not apply."""
    _check_open(coupon, currency, now)
    rules = rules_of(coupon)
    _check_usage(coupon, rules, usage)
    subtotal = sum(line.amount_minor for line in lines)
    if coupon.min_subtotal_minor is not None and subtotal < coupon.min_subtotal_minor:
        reason = f"Spend {rupees(coupon.min_subtotal_minor)} to use this code."
        raise CouponRefusedError(reason)
    eligible = _eligible(rules, lines)
    if eligible == 0:
        raise CouponRefusedError(NOT_ELIGIBLE)
    if coupon.discount_type is DiscountType.FREE_SHIPPING:
        return CouponOutcome(discount_minor=0, free_shipping=True)
    if coupon.discount_type is DiscountType.PERCENTAGE:
        discount = eligible * coupon.value // _FULL
    else:
        discount = min(coupon.value, eligible)
    if coupon.max_discount_minor is not None:
        discount = min(discount, coupon.max_discount_minor)
    return CouponOutcome(discount_minor=discount, free_shipping=False)


async def find_coupon(db: AsyncSession, code: str, *, lock: bool = False) -> Coupon | None:
    query = select(Coupon).where(Coupon.code == code.strip().upper(), Coupon.deleted_at.is_(None))
    if lock:
        query = query.with_for_update()
    return await db.scalar(query)


async def usage_of(
    db: AsyncSession, coupon: Coupon, *, user_id: uuid.UUID | None, email: str | None
) -> Usage:
    total = await db.scalar(
        select(func.count())
        .select_from(CouponRedemption)
        .where(CouponRedemption.coupon_id == coupon.id)
    )
    if user_id is None and email is None:
        return Usage(total=total or 0, by_customer=None, prior_orders=None)
    who = []
    if user_id is not None:
        who.append(CouponRedemption.user_id == user_id)
    if email is not None:
        who.append(CouponRedemption.email == email.lower())
    mine = await db.scalar(
        select(func.count())
        .select_from(CouponRedemption)
        .where(CouponRedemption.coupon_id == coupon.id, or_(*who))
    )
    orders_by = []
    if user_id is not None:
        orders_by.append(Order.user_id == user_id)
    if email is not None:
        orders_by.append(Order.email == email.lower())
    prior = await db.scalar(
        select(func.count())
        .select_from(Order)
        .where(
            or_(*orders_by),
            Order.status.not_in([OrderStatus.PENDING_PAYMENT, OrderStatus.CANCELLED]),
        )
    )
    return Usage(total=total or 0, by_customer=mine or 0, prior_orders=prior or 0)
