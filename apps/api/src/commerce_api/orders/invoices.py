"""GST tax invoices (ADR 0016).

An invoice is issued once, when the order ships (the time of supply for goods). Its number is
`INV/<FY>/<serial>`: consecutive within each Indian financial year (April-March), drawn under
a row lock on that year's counter in the same transaction as the shipment, so a number is
never skipped or reused. The row stores the number and the seller's identity on the day;
every amount comes from the order's immutable snapshot, so the PDF can be rebuilt identically
at any time instead of being stored.
"""

import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Annotated, Final, Self

import structlog
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from commerce_api.checkout.gst import STATES, TaxSplit, split
from commerce_api.db.ids import uuid7
from commerce_api.db.models import Invoice, InvoiceCounter, Order, OrderItem, Setting

log = structlog.get_logger(__name__)

LEGAL_ENTITY_KEY: Final = "store.legal_entity"
IST: Final = timezone(timedelta(hours=5, minutes=30), "IST")
_GSTIN_CHARS: Final = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
_GSTIN_PATTERN: Final = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")
_APRIL: Final = 4
_SERIAL_DIGITS: Final = 5


def gstin_valid(gstin: str) -> bool:
    """Format and check digit (base-36, alternating weights 1 and 2) of a GSTIN."""
    if not _GSTIN_PATTERN.fullmatch(gstin):
        return False
    total = 0
    for index, char in enumerate(gstin[:14]):
        product = _GSTIN_CHARS.index(char) * (1 if index % 2 == 0 else 2)
        total += product // 36 + product % 36
    return gstin[14] == _GSTIN_CHARS[(36 - total % 36) % 36]


class LegalEntity(BaseModel):
    """The seller as it must appear on a tax invoice. Admin-editable in CP-9."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    legal_name: Annotated[str, Field(min_length=2, max_length=120)]
    gstin: Annotated[str, Field(min_length=15, max_length=15)]
    address_lines: Annotated[
        list[Annotated[str, Field(min_length=1, max_length=120)]], Field(min_length=1, max_length=4)
    ]
    city: Annotated[str, Field(min_length=1, max_length=80)]
    postcode: Annotated[str, Field(pattern=r"^[1-9][0-9]{5}$")]
    state_code: Annotated[str, Field(pattern=r"^[0-9]{2}$")]
    email: Annotated[str, Field(max_length=254)]

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.state_code not in STATES:
            msg = "state_code must be a GST state code"
            raise ValueError(msg)
        if not gstin_valid(self.gstin):
            msg = "gstin is not a valid GSTIN"
            raise ValueError(msg)
        if self.gstin[:2] != self.state_code:
            msg = "the GSTIN belongs to another state"
            raise ValueError(msg)
        return self


async def legal_entity(db: AsyncSession) -> LegalEntity | None:
    """The configured seller, or None if it is missing or invalid (logged)."""
    value = await db.scalar(select(Setting.value).where(Setting.key == LEGAL_ENTITY_KEY))
    if value is None:
        log.error("invoices.legal_entity_missing")
        return None
    try:
        return LegalEntity.model_validate(value)
    except ValidationError:
        log.exception("invoices.legal_entity_invalid")
        return None


def financial_year(moment: datetime) -> str:
    """ "2026-27" for any moment from 1 April 2026 to 31 March 2027, India time."""
    local = moment.astimezone(IST)
    start = local.year if local.month >= _APRIL else local.year - 1
    return f"{start}-{(start + 1) % 100:02d}"


def invoice_number(year: str, sequence: int) -> str:
    return f"INV/{year[2:4]}-{year[5:7]}/{sequence:0{_SERIAL_DIGITS}d}"


async def issue(db: AsyncSession, order: Order, seller: LegalEntity, now: datetime) -> Invoice:
    """Numbers and records the invoice for `order`. Does not commit."""
    existing = await db.scalar(select(Invoice).where(Invoice.order_id == order.id))
    if existing is not None:
        return existing
    year = financial_year(now)
    await db.execute(
        insert(InvoiceCounter)
        .values(financial_year=year, last_number=0)
        .on_conflict_do_nothing(index_elements=[InvoiceCounter.financial_year])
    )
    counter = await db.scalar(
        select(InvoiceCounter).where(InvoiceCounter.financial_year == year).with_for_update()
    )
    if counter is None:
        msg = "invoice counter row vanished"
        raise RuntimeError(msg)
    counter.last_number += 1
    invoice = Invoice(
        id=uuid7(),
        order_id=order.id,
        number=invoice_number(year, counter.last_number),
        financial_year=year,
        sequence=counter.last_number,
        issued_at=now,
        seller=seller.model_dump(mode="json"),
    )
    db.add(invoice)
    return invoice


# ---------------------------------------------------------------- the invoice's figures


@dataclass(frozen=True, slots=True)
class InvoiceLine:
    description: str
    hsn: str
    quantity: int
    rate_bps: int
    # GST-inclusive value after discount, the GST in it, and its split.
    gross_minor: int
    tax: TaxSplit

    @property
    def tax_minor(self) -> int:
        return self.tax.cgst_minor + self.tax.sgst_minor + self.tax.igst_minor

    @property
    def taxable_minor(self) -> int:
        return self.gross_minor - self.tax_minor


@dataclass(frozen=True, slots=True)
class InvoiceFigures:
    lines: list[InvoiceLine]
    intra_state: bool

    @property
    def taxable_minor(self) -> int:
        return sum(line.taxable_minor for line in self.lines)

    @property
    def tax(self) -> TaxSplit:
        return TaxSplit(
            cgst_minor=sum(line.tax.cgst_minor for line in self.lines),
            sgst_minor=sum(line.tax.sgst_minor for line in self.lines),
            igst_minor=sum(line.tax.igst_minor for line in self.lines),
        )

    @property
    def total_minor(self) -> int:
        return sum(line.gross_minor for line in self.lines)


# Courier and packing charges are a composite supply with the goods: same rate, and the SAC of
# courier services for the description.
_CHARGES_SAC: Final = "996812"


def _snapshot_int(item: OrderItem, key: str) -> int:
    value = item.snapshot.get(key)
    if not isinstance(value, int):
        msg = f"order item {item.id} snapshot has no integer {key!r}"
        raise TypeError(msg)
    return value


def figures(order: Order, items: list[OrderItem]) -> InvoiceFigures:
    """Per-line taxable value and GST, from the order snapshot. Intra- or inter-state follows
    the split recorded on the order at purchase; the charges line takes the rest of the
    order's GST, so every total matches the order to the paisa."""
    intra_state = order.igst_minor == 0
    # `split` decides by comparing states; give it the outcome the order recorded.
    store_state = order.place_of_supply if intra_state else "00"
    lines: list[InvoiceLine] = []
    for item in items:
        tax = _snapshot_int(item, "tax_minor")
        lines.append(
            InvoiceLine(
                description=f"{item.product_name} ({item.variant_label})",
                hsn=item.hsn_code or "",
                quantity=item.quantity,
                rate_bps=item.gst_rate_bps,
                gross_minor=_snapshot_int(item, "taxable_minor"),
                tax=split(tax, store_state=store_state, place_of_supply=order.place_of_supply),
            )
        )
    charges = order.shipping_minor + order.gift_wrap_minor
    if charges:
        recorded = TaxSplit(
            cgst_minor=order.cgst_minor, sgst_minor=order.sgst_minor, igst_minor=order.igst_minor
        )
        rest = TaxSplit(
            cgst_minor=recorded.cgst_minor - sum(line.tax.cgst_minor for line in lines),
            sgst_minor=recorded.sgst_minor - sum(line.tax.sgst_minor for line in lines),
            igst_minor=recorded.igst_minor - sum(line.tax.igst_minor for line in lines),
        )
        parts = [
            label
            for label, amount in (
                ("Shipping", order.shipping_minor),
                ("Gift wrapping", order.gift_wrap_minor),
            )
            if amount
        ]
        lines.append(
            InvoiceLine(
                description=" and ".join(parts),
                hsn=_CHARGES_SAC,
                quantity=1,
                rate_bps=max((item.gst_rate_bps for item in items), default=0),
                gross_minor=charges,
                tax=rest,
            )
        )
    result = InvoiceFigures(lines=lines, intra_state=intra_state)
    if result.total_minor != order.total_minor or (
        result.tax.cgst_minor + result.tax.sgst_minor + result.tax.igst_minor != order.tax_minor
    ):
        msg = f"invoice figures for order {order.id} do not balance"
        raise ValueError(msg)
    return result
