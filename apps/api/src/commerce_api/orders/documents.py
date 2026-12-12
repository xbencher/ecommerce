"""Documents rebuilt on demand from immutable records: the tax invoice PDF.

The invoice row (number, date, seller snapshot) and the order's frozen figures never change, so
the PDF is rendered when asked for instead of being stored; the same request always yields the
same document.
"""

import asyncio

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from commerce_api.db.models import Invoice, Order, OrderItem
from commerce_api.orders.invoices import LegalEntity, figures
from commerce_api.orders.problems import INVOICE_NOT_ISSUED
from commerce_api.production.pdf import InvoiceDocument, invoice_pdf
from commerce_api.settings import Settings


def invoice_filename(invoice: Invoice) -> str:
    return f"invoice-{invoice.number.replace('/', '-')}.pdf"


async def invoice_for(db: AsyncSession, order: Order, settings: Settings) -> tuple[Invoice, bytes]:
    invoice = await db.scalar(select(Invoice).where(Invoice.order_id == order.id))
    if invoice is None:
        raise INVOICE_NOT_ISSUED.error()
    items = list(
        await db.scalars(
            select(OrderItem).where(OrderItem.order_id == order.id).order_by(OrderItem.id)
        )
    )
    document = InvoiceDocument(
        number=invoice.number,
        issued_at=invoice.issued_at,
        order_number=order.number,
        placed_at=order.placed_at,
        seller=LegalEntity.model_validate(invoice.seller),
        bill_to=order.billing_address or order.shipping_address,
        ship_to=order.shipping_address,
        place_of_supply=order.place_of_supply,
        figures=figures(order, items),
        specimen=settings.ENVIRONMENT != "production",
    )
    # fpdf2 is CPU-bound: keep the event loop free while it lays out the page.
    return invoice, await asyncio.to_thread(invoice_pdf, document)
