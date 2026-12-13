"""Response shapes for priced bags and orders."""

from collections.abc import Sequence
from datetime import timedelta

from commerce_api.checkout.pricing import PricedCart
from commerce_api.checkout.schemas import (
    CartGiftCardOut,
    CartLineOut,
    CartOut,
    DeliveryOut,
    OrderItemOut,
    OrderOut,
    OrderTotalsOut,
    TaxOut,
    TotalsOut,
)
from commerce_api.checkout.store import CommerceSettings
from commerce_api.db.models import Order, OrderItem, Payment


def cart_out(priced: PricedCart, coupon_code: str | None) -> CartOut:
    split = priced.split
    delivery = None
    if (
        priced.ships_by is not None
        and priced.delivery_from is not None
        and priced.delivery_to is not None
    ):
        delivery = DeliveryOut(
            ships_by=priced.ships_by,
            delivery_from=priced.delivery_from,
            delivery_to=priced.delivery_to,
        )
    return CartOut(
        lines=[
            CartLineOut(
                id=line.item.id,
                product_id=line.product_id,
                product_name=line.product_name,
                product_path=None if line.info is None else line.info.path,
                image=None if line.info is None else line.info.image,
                variant_id=line.item.variant_id,
                variant_label=line.variant_label,
                sku=line.sku,
                design_id=line.item.design_id,
                design_name=None if line.design is None else line.design.name,
                design_lines=line.design_lines,
                quantity=line.item.quantity,
                unit_price_minor=line.unit_minor,
                line_total_minor=line.total_minor,
                gift_wrap=line.item.gift_wrap,
                gift_message=line.item.gift_message,
                lead_time_days=line.lead_time_days,
                issue=line.issue,
            )
            for line in priced.lines
        ],
        item_count=priced.item_count,
        coupon_code=coupon_code,
        coupon_issue=priced.coupon_issue,
        gift_card=None
        if priced.gift_card is None
        else CartGiftCardOut(
            code_last4=priced.gift_card.code_last4,
            balance_minor=priced.gift_card.balance_minor,
            expires_at=priced.gift_card.expires_at,
        ),
        gift_card_issue=priced.gift_card_issue,
        totals=TotalsOut(
            currency=priced.currency,
            subtotal_minor=priced.subtotal_minor,
            discount_minor=priced.discount_minor,
            shipping_minor=priced.shipping_minor,
            gift_wrap_minor=priced.gift_wrap_minor,
            total_minor=priced.total_minor,
            tax=TaxOut(
                total_minor=priced.tax_minor,
                cgst_minor=None if split is None else split.cgst_minor,
                sgst_minor=None if split is None else split.sgst_minor,
                igst_minor=None if split is None else split.igst_minor,
            ),
            free_shipping_gap_minor=priced.free_shipping_gap_minor,
            shipping_zone=priced.shipping_zone,
            gift_card_minor=priced.gift_card_minor,
            amount_due_minor=priced.amount_due_minor,
        ),
        delivery=delivery,
        gift_wrap_price_minor=priced.gift_wrap_price_minor,
        ready=priced.ready,
    )


def _text(value: object) -> str | None:
    return value if isinstance(value, str) else None


def _labels(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [entry for entry in value if isinstance(entry, str)]


def order_out(
    order: Order,
    items: Sequence[OrderItem],
    payment: Payment | None,
    settings: CommerceSettings | None,
) -> OrderOut:
    delivery = None
    if items and settings is not None:
        state = order.shipping_address.get("state_code")
        shipping, _zone = settings.rates_for(state if isinstance(state, str) else None)
        start = (order.placed_at or order.created_at).date()
        ships_by = start + timedelta(days=max(item.lead_time_days for item in items))
        delivery = DeliveryOut(
            ships_by=ships_by,
            delivery_from=ships_by + timedelta(days=shipping.transit_days_min),
            delivery_to=ships_by + timedelta(days=shipping.transit_days_max),
        )
    address = {
        key: value if isinstance(value, str) else None
        for key, value in order.shipping_address.items()
    }
    return OrderOut(
        id=order.id,
        number=order.number,
        status=order.status,
        payment_status=None if payment is None else payment.status,
        email=order.email,
        created_at=order.created_at,
        placed_at=order.placed_at,
        payment_due_at=order.payment_due_at,
        coupon_code=order.coupon_code,
        totals=OrderTotalsOut(
            currency=order.currency,
            subtotal_minor=order.subtotal_minor,
            discount_minor=order.discount_minor,
            shipping_minor=order.shipping_minor,
            gift_wrap_minor=order.gift_wrap_minor,
            total_minor=order.total_minor,
            tax_minor=order.tax_minor,
            cgst_minor=order.cgst_minor,
            sgst_minor=order.sgst_minor,
            igst_minor=order.igst_minor,
            gift_card_minor=order.gift_card_minor,
            amount_due_minor=order.total_minor - order.gift_card_minor,
        ),
        items=[
            OrderItemOut(
                product_name=item.product_name,
                product_path=_text(item.snapshot.get("product_path")),
                variant_label=item.variant_label,
                sku=item.sku,
                design_id=item.design_id,
                design_lines=_labels(item.snapshot.get("design_lines")),
                quantity=item.quantity,
                unit_price_minor=item.unit_price_minor,
                line_total_minor=item.line_total_minor,
                gift_wrap=item.gift_wrap,
            )
            for item in items
        ],
        shipping_address=address,
        delivery=delivery,
    )
