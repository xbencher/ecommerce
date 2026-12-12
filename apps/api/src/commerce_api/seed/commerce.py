"""Demo store settings and coupons for checkout (development and staging only).

Idempotent: settings are inserted only where missing (an edited value is kept), and a coupon
only if no live coupon has its code. Real stores set these values in the admin (CP-9).
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Final

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from commerce_api.checkout.store import (
    GIFT_WRAP_KEY,
    PAYMENT_WINDOW_KEY,
    SHIPPING_KEY,
    STORE_STATE_KEY,
)
from commerce_api.db.enums import DiscountType
from commerce_api.db.ids import uuid7
from commerce_api.db.models import Coupon, Setting
from commerce_api.domain.json import JsonValue
from commerce_api.orders.invoices import LEGAL_ENTITY_KEY

SETTINGS: Final[tuple[tuple[str, JsonValue, str], ...]] = (
    (STORE_STATE_KEY, "27", "GST state code of the store's registered place of business"),
    (
        SHIPPING_KEY,
        {
            "flat_rate_minor": 25_000,
            "free_over_minor": 1_000_000,
            "transit_days_min": 2,
            "transit_days_max": 6,
        },
        "Domestic shipping: flat rate per order, free from a threshold, courier transit days",
    ),
    (GIFT_WRAP_KEY, 35_000, "Gift wrapping, per piece"),
    (PAYMENT_WINDOW_KEY, 30, "Minutes an unpaid order holds its stock before it is cancelled"),
    (
        LEGAL_ENTITY_KEY,
        {
            # Fictitious seller: the GSTIN is made up (valid checksum, no real registration).
            "legal_name": "Maison Demo Atelier Private Limited",
            "gstin": "27AAACM0000Q1ZP",
            "address_lines": ["Unit 4, Demo Industrial Estate", "Lower Parel"],
            "city": "Mumbai",
            "postcode": "400013",
            "state_code": "27",
            "email": "accounts@example.com",
        },
        "The seller printed on tax invoices (legal name, GSTIN, registered address)",
    ),
)


@dataclass(frozen=True, slots=True)
class _CouponSeed:
    code: str
    description: str
    discount_type: DiscountType
    value: int
    min_subtotal_minor: int | None = None
    max_discount_minor: int | None = None
    per_customer_limit: int | None = None
    first_order_only: bool = False


COUPONS: Final = (
    _CouponSeed(
        code="WELCOME10",
        description="10% off a first order, up to ₹2,500",
        discount_type=DiscountType.PERCENTAGE,
        value=1_000,
        max_discount_minor=250_000,
        per_customer_limit=1,
        first_order_only=True,
    ),
    _CouponSeed(
        code="ATELIER1500",
        description="₹1,500 off orders of ₹15,000 or more",
        discount_type=DiscountType.FIXED_AMOUNT,
        value=150_000,
        min_subtotal_minor=1_500_000,
    ),
    _CouponSeed(
        code="FREESHIP",
        description="Free shipping",
        discount_type=DiscountType.FREE_SHIPPING,
        value=0,
    ),
)


async def seed_commerce(session: AsyncSession) -> tuple[int, int]:
    """Returns (settings added, coupons added)."""
    added_settings = 0
    for key, value, description in SETTINGS:
        inserted = await session.scalar(
            insert(Setting)
            .values(key=key, value=value, description=description)
            .on_conflict_do_nothing(index_elements=[Setting.key])
            .returning(Setting.key)
        )
        added_settings += inserted is not None
    added_coupons = 0
    now = datetime.now(UTC)
    for seed in COUPONS:
        exists = await session.scalar(
            select(Coupon.id).where(Coupon.code == seed.code, Coupon.deleted_at.is_(None))
        )
        if exists is not None:
            continue
        session.add(
            Coupon(
                id=uuid7(),
                code=seed.code,
                description=seed.description,
                discount_type=seed.discount_type,
                value=seed.value,
                currency="INR" if seed.discount_type is DiscountType.FIXED_AMOUNT else None,
                min_subtotal_minor=seed.min_subtotal_minor,
                max_discount_minor=seed.max_discount_minor,
                per_customer_limit=seed.per_customer_limit,
                starts_at=now - timedelta(days=1),
                ends_at=now + timedelta(days=365),
                rules={"first_order_only": True} if seed.first_order_only else {},
            )
        )
        added_coupons += 1
    return added_settings, added_coupons
