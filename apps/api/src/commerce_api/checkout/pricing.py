"""Prices a bag from the live catalog, every time (ADR 0014).

Nothing stored in the cart is a price. Each line is priced from its variant, or from a fresh
quote of its design; then the coupon, gift wrap, shipping and GST are applied, and last any
gift card, which pays part of the total rather than lowering it. A line that can
no longer be bought as it is (hidden product, retired variant, invalid design, too little
stock) carries an `issue`, and checkout refuses the bag until it is resolved.
"""

import uuid
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from commerce_api.catalog.public import Purchasable, purchasable
from commerce_api.checkout.coupons import (
    CouponLine,
    CouponRefusedError,
    evaluate,
    usage_of,
)
from commerce_api.checkout.gst import TaxSplit, allocate, included_tax, split
from commerce_api.checkout.store import CommerceSettings, ShippingRates
from commerce_api.customization.context import check_design
from commerce_api.customization.owner import Owner
from commerce_api.db.models import (
    AttributeValue,
    CartItem,
    Coupon,
    Design,
    GiftCard,
    InventoryItem,
    Product,
    ProductVariant,
    VariantOption,
)
from commerce_api.domain.customization import DesignSpec
from commerce_api.giftcards.service import unusable_reason
from commerce_api.media.storage import ObjectStorage

GONE = "This piece is no longer available."
DESIGN_GONE = "This design is no longer available."
NEEDS_DESIGN = "This piece is made to your design. Personalise it first."
SOLD_OUT = "Sold out."


@dataclass(slots=True)
class PricedLine:
    item: CartItem
    # The product's name even when it is no longer shown (so the bag can say what is gone).
    product_name: str
    product_id: uuid.UUID | None
    sku: str
    info: Purchasable | None
    variant: ProductVariant | None
    variant_label: str
    design: Design | None
    design_spec: DesignSpec | None
    design_lines: list[str]
    unit_minor: int
    lead_time_days: int
    issue: str | None = None
    # Ready-stock units this line needs held at checkout (0 for made-to-order pieces).
    stock_needed: int = 0

    @property
    def total_minor(self) -> int:
        return self.unit_minor * self.item.quantity

    @property
    def gst_rate_bps(self) -> int:
        return 0 if self.info is None else self.info.product.gst_rate_bps


@dataclass(slots=True)
class PricedCart:
    currency: str
    lines: list[PricedLine]
    gift_wrap_price_minor: int
    coupon: Coupon | None = None
    coupon_issue: str | None = None
    subtotal_minor: int = 0
    discount_minor: int = 0
    line_discounts: list[int] = field(default_factory=list)
    shipping_minor: int = 0
    gift_wrap_minor: int = 0
    tax_minor: int = 0
    line_taxes: list[int] = field(default_factory=list)
    split: TaxSplit | None = None
    free_shipping_gap_minor: int | None = None
    # The shipping zone that priced this bag; None for the domestic rates.
    shipping_zone: str | None = None
    ships_by: date | None = None
    delivery_from: date | None = None
    delivery_to: date | None = None
    # Paid by gift card (a payment: prices and GST are unchanged).
    gift_card: GiftCard | None = None
    gift_card_issue: str | None = None
    gift_card_minor: int = 0

    @property
    def total_minor(self) -> int:
        return (
            self.subtotal_minor - self.discount_minor + self.shipping_minor + self.gift_wrap_minor
        )

    @property
    def amount_due_minor(self) -> int:
        """What is left to pay through the payment provider."""
        return self.total_minor - self.gift_card_minor

    @property
    def item_count(self) -> int:
        return sum(line.item.quantity for line in self.lines)

    @property
    def ready(self) -> bool:
        return bool(self.lines) and all(line.issue is None for line in self.lines)


async def variant_labels(db: AsyncSession, variant_ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    """ "Noir · 90 cm" for each variant (its option values, by attribute)."""
    labels: defaultdict[uuid.UUID, list[str]] = defaultdict(list)
    if variant_ids:
        rows = await db.execute(
            select(VariantOption.variant_id, AttributeValue.label)
            .join(AttributeValue, AttributeValue.id == VariantOption.attribute_value_id)
            .where(VariantOption.variant_id.in_(variant_ids))
            .order_by(VariantOption.variant_id, AttributeValue.position, AttributeValue.label)
        )
        for variant_id, label in rows:
            labels[variant_id].append(label)
    return {variant_id: " · ".join(parts) for variant_id, parts in labels.items()}


async def available_stock(db: AsyncSession, variant_ids: set[uuid.UUID]) -> dict[uuid.UUID, int]:
    """Units on hand and not held for unpaid orders; variants without stock records have none."""
    if not variant_ids:
        return {}
    rows = await db.execute(
        select(InventoryItem.variant_id, InventoryItem.on_hand - InventoryItem.reserved).where(
            InventoryItem.variant_id.in_(variant_ids)
        )
    )
    return {variant_id: free for variant_id, free in rows if variant_id is not None}


async def _price_design(
    db: AsyncSession, owner: Owner, line: PricedLine, info: Purchasable, design: Design
) -> None:
    spec = DesignSpec.model_validate(design.spec)
    quote, normalised = await check_design(db, owner, info.product, design.variant_id, spec)
    line.design_spec = normalised
    line.design_lines = [quote_line.label for quote_line in quote.lines]
    line.unit_minor = quote.total_minor
    line.lead_time_days = quote.production_days
    if not quote.valid:
        line.issue = quote.issues[0].message if quote.issues else DESIGN_GONE


async def _price_lines(
    db: AsyncSession,
    storage: ObjectStorage,
    owner: Owner,
    items: Sequence[CartItem],
) -> list[PricedLine]:
    every_variant = {
        v.id: v
        for v in await db.scalars(
            select(ProductVariant).where(ProductVariant.id.in_({i.variant_id for i in items}))
        )
    }
    variants = {v.id: v for v in every_variant.values() if v.deleted_at is None and v.is_active}
    product_rows = await db.execute(
        select(Product.id, Product.name).where(
            Product.id.in_({v.product_id for v in every_variant.values()})
        )
    )
    names = {row.id: row.name for row in product_rows}
    infos = await purchasable(db, storage, {v.product_id for v in variants.values()})
    labels = await variant_labels(db, set(variants))
    design_ids = {i.design_id for i in items if i.design_id is not None}
    designs = {
        d.id: d
        for d in await db.scalars(
            select(Design).where(
                Design.id.in_(design_ids),
                Design.deleted_at.is_(None),
                owner.matches(Design.user_id, Design.guest_token_hash),
            )
        )
    }
    stock = await available_stock(db, set(variants))
    lines: list[PricedLine] = []
    for item in items:
        variant = variants.get(item.variant_id)
        info = None if variant is None else infos.get(variant.product_id)
        design = None if item.design_id is None else designs.get(item.design_id)
        known = every_variant.get(item.variant_id)
        line = PricedLine(
            item=item,
            product_name="" if known is None else names.get(known.product_id, ""),
            product_id=None if known is None else known.product_id,
            sku="" if known is None else known.sku,
            info=info,
            variant=variant,
            variant_label=labels.get(item.variant_id, ""),
            design=design,
            design_spec=None,
            design_lines=[],
            unit_minor=0,
            lead_time_days=0,
        )
        lines.append(line)
        if variant is None or info is None:
            line.issue = GONE
            continue
        if item.design_id is not None:
            if design is None or design.product_id != info.product.id:
                line.issue = DESIGN_GONE
                continue
            await _price_design(db, owner, line, info, design)
            continue
        line.unit_minor = (
            info.product.base_price_minor if variant.price_minor is None else variant.price_minor
        )
        line.lead_time_days = info.product.lead_time_days
        if not info.product.is_ready_stock:
            line.issue = NEEDS_DESIGN
            continue
        line.stock_needed = item.quantity
        free = stock.get(variant.id, 0)
        if free < item.quantity:
            line.issue = SOLD_OUT if free <= 0 else f"Only {free} left."
    return lines


@dataclass(frozen=True, slots=True)
class PriceRequest:
    items: Sequence[CartItem]
    coupon: Coupon | None
    currency: str
    settings: CommerceSettings
    # The delivery state's GST code, once known (checkout); splits the GST.
    place_of_supply: str | None
    # The customer's email, once known; per-customer coupon limits wait for it.
    email: str | None
    today: date
    now: datetime
    # A gift card on the bag pays part or all of the total; it is not a discount.
    gift_card: GiftCard | None = None


async def _apply_coupon(
    db: AsyncSession,
    cart: PricedCart,
    coupon: Coupon,
    user_id: uuid.UUID | None,
    request: PriceRequest,
) -> bool:
    """Sets the discount; returns whether the coupon grants free shipping."""
    coupon_lines = [
        CouponLine(
            product_id=line.info.product.id,
            category_id=line.info.product.category_id,
            amount_minor=line.total_minor,
        )
        for line in cart.lines
        if line.info is not None and line.issue is None
    ]
    try:
        usage = await usage_of(db, coupon, user_id=user_id, email=request.email)
        outcome = evaluate(coupon, coupon_lines, cart.currency, usage, request.now)
    except CouponRefusedError as refused:
        cart.coupon_issue = refused.reason
        return False
    cart.coupon = coupon
    cart.discount_minor = min(outcome.discount_minor, cart.subtotal_minor)
    return outcome.free_shipping


def _shipping(cart: PricedCart, rates: ShippingRates, *, free_shipping: bool) -> None:
    after_discount = cart.subtotal_minor - cart.discount_minor
    if not cart.lines:
        cart.shipping_minor = 0
        return
    if free_shipping:
        cart.shipping_minor = 0
        return
    if rates.free_over_minor is not None and after_discount >= rates.free_over_minor:
        cart.shipping_minor = 0
        return
    cart.shipping_minor = rates.flat_rate_minor
    if rates.free_over_minor is not None:
        cart.free_shipping_gap_minor = rates.free_over_minor - after_discount


def _tax(cart: PricedCart, settings: CommerceSettings, place_of_supply: str | None) -> None:
    """GST contained in each line after its share of the discount; shipping and gift wrap
    follow the highest rate in the bag (they are part of a composite supply)."""
    cart.line_discounts = allocate(cart.discount_minor, [line.total_minor for line in cart.lines])
    cart.line_taxes = [
        included_tax(line.total_minor - share, line.gst_rate_bps)
        for line, share in zip(cart.lines, cart.line_discounts, strict=True)
    ]
    principal_rate = max((line.gst_rate_bps for line in cart.lines), default=0)
    charges_tax = included_tax(cart.shipping_minor + cart.gift_wrap_minor, principal_rate)
    cart.tax_minor = sum(cart.line_taxes) + charges_tax
    if place_of_supply is not None:
        cart.split = split(
            cart.tax_minor, store_state=settings.store_state, place_of_supply=place_of_supply
        )


def _delivery(cart: PricedCart, rates: ShippingRates, today: date) -> None:
    if not cart.lines:
        return
    production = max(line.lead_time_days for line in cart.lines)
    cart.ships_by = today + timedelta(days=production)
    cart.delivery_from = cart.ships_by + timedelta(days=rates.transit_days_min)
    cart.delivery_to = cart.ships_by + timedelta(days=rates.transit_days_max)


def _apply_gift_card(cart: PricedCart, card: GiftCard, now: datetime) -> None:
    """After everything else: the card pays as much of the total as its balance covers."""
    cart.gift_card = card
    issue = unusable_reason(card, cart.currency, now)
    if issue is not None:
        cart.gift_card_issue = issue
        return
    cart.gift_card_minor = min(card.balance_minor, cart.total_minor) if cart.lines else 0


async def price_cart(
    db: AsyncSession, storage: ObjectStorage, owner: Owner, request: PriceRequest
) -> PricedCart:
    settings, coupon = request.settings, request.coupon
    cart = PricedCart(
        currency=request.currency,
        lines=await _price_lines(db, storage, owner, request.items),
        gift_wrap_price_minor=settings.gift_wrap_minor,
    )
    cart.subtotal_minor = sum(line.total_minor for line in cart.lines)
    cart.gift_wrap_minor = sum(
        line.item.quantity * settings.gift_wrap_minor for line in cart.lines if line.item.gift_wrap
    )
    free_shipping = False
    if coupon is not None:
        free_shipping = await _apply_coupon(db, cart, coupon, owner.user_id, request)
    rates, cart.shipping_zone = settings.rates_for(request.place_of_supply)
    _shipping(cart, rates, free_shipping=free_shipping)
    _tax(cart, settings, request.place_of_supply)
    _delivery(cart, rates, request.today)
    if request.gift_card is not None:
        _apply_gift_card(cart, request.gift_card, request.now)
    return cart
