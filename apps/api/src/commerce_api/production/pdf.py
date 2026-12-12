"""PDF documents: the GST tax invoice and the production spec sheet (fpdf2, pure Python).

Fonts are embedded from this package (Inter; OFL), so the rupee sign and every name render the
same everywhere. Nothing is fetched while rendering: images come in as bytes or Pillow images.
"""

import io
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Final

from fpdf import FPDF
from fpdf.enums import XPos, YPos
from fpdf.fonts import FontFace
from PIL import Image

from commerce_api.checkout.gst import STATES
from commerce_api.domain.json import JsonObject
from commerce_api.domain.money import grouped as money
from commerce_api.orders.invoices import IST, InvoiceFigures, LegalEntity
from commerce_api.orders.production import UNIT_LABELS, ProductionSpec

FONTS: Final = Path(__file__).parent / "fonts"
_ONYX: Final = (11, 11, 12)
_STONE: Final = (94, 85, 77)
_MIST: Final = (232, 226, 217)
_BORDEAUX: Final = (90, 30, 43)
_HEAD: Final = FontFace(family="Inter", emphasis="BOLD", fill_color=_MIST)
_ONES: Final = (
    "",
    "One",
    "Two",
    "Three",
    "Four",
    "Five",
    "Six",
    "Seven",
    "Eight",
    "Nine",
    "Ten",
    "Eleven",
    "Twelve",
    "Thirteen",
    "Fourteen",
    "Fifteen",
    "Sixteen",
    "Seventeen",
    "Eighteen",
    "Nineteen",
)
_TENS: Final = (
    "",
    "",
    "Twenty",
    "Thirty",
    "Forty",
    "Fifty",
    "Sixty",
    "Seventy",
    "Eighty",
    "Ninety",
)
_TEEN_LIMIT: Final = 20
_HUNDRED: Final = 100
# Indian scale: crore (10^7), lakh (10^5), thousand, then hundreds.
_SCALES: Final = ((10_000_000, "Crore"), (100_000, "Lakh"), (1_000, "Thousand"), (100, "Hundred"))


def _below_hundred(number: int) -> str:
    if number < _TEEN_LIMIT:
        return _ONES[number]
    tens, ones = divmod(number, 10)
    return f"{_TENS[tens]}-{_ONES[ones]}" if ones else _TENS[tens]


def _words(number: int) -> str:
    if number == 0:
        return "Zero"
    parts: list[str] = []
    for size, name in _SCALES:
        if number >= size:
            count, number = divmod(number, size)
            parts.append(f"{_words(count) if count >= _HUNDRED else _below_hundred(count)} {name}")
    if number:
        parts.append(_below_hundred(number))
    return " ".join(parts)


def amount_in_words(minor: int) -> str:
    """ "Rupees Twelve Thousand Three Hundred Forty-Five and Sixty-Seven Paise Only"."""
    rupees, paise = divmod(minor, 100)
    text = f"Rupees {_words(rupees)}"
    if paise:
        text += f" and {_below_hundred(paise)} Paise"
    return f"{text} Only"


class _Document(FPDF):
    def __init__(self, title: str) -> None:
        super().__init__(orientation="portrait", unit="mm", format="A4")
        self.add_font("Inter", "", FONTS / "Inter-Regular.ttf")
        self.add_font("Inter", "B", FONTS / "Inter-SemiBold.ttf")
        self.set_title(title)
        self.set_creator("commerce-api")
        self.set_auto_page_break(auto=True, margin=18)
        self.set_margins(16, 16, 16)
        self.add_page()
        self.set_text_color(*_ONYX)

    def text_block(self, text: str, *, size: float = 9, bold: bool = False) -> None:
        self.set_font("Inter", "B" if bold else "", size)
        self.multi_cell(0, size * 0.5, text, new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    def heading(self, text: str, size: float = 16) -> None:
        self.set_font("Inter", "B", size)
        self.cell(0, size * 0.55, text, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.ln(2)

    def watermark(self, text: str) -> None:
        with self.local_context(fill_opacity=0.12, text_color=_BORDEAUX):
            self.set_font("Inter", "B", 34)
            width = self.get_string_width(text)
            with self.rotation(35, x=self.w / 2, y=self.h / 2):
                self.text(self.w / 2 - width / 2, self.h / 2, text)

    def bytes(self) -> bytes:
        return bytes(self.output())


def _address(lines: Sequence[str]) -> str:
    return "\n".join(line for line in lines if line)


def _buyer(order_address: JsonObject) -> list[str]:
    def text(key: str) -> str:
        value = order_address.get(key)
        return value if isinstance(value, str) else ""

    state = text("state_code")
    return [
        text("full_name"),
        text("line1"),
        text("line2"),
        f"{text('city')} {text('postcode')}".strip(),
        f"{STATES.get(state, '')} ({state})" if state else "",
    ]


@dataclass(frozen=True, slots=True)
class InvoiceDocument:
    number: str
    issued_at: datetime
    order_number: int
    placed_at: datetime | None
    seller: LegalEntity
    bill_to: JsonObject
    ship_to: JsonObject
    place_of_supply: str
    figures: InvoiceFigures
    # Outside production every invoice is marked as a specimen.
    specimen: bool


def invoice_pdf(doc: InvoiceDocument) -> bytes:
    pdf = _Document(f"Tax invoice {doc.number}")
    if doc.specimen:
        pdf.watermark("SPECIMEN - NOT A TAX INVOICE")
    pdf.heading("Tax Invoice")
    seller = doc.seller
    pdf.text_block(seller.legal_name, size=11, bold=True)
    pdf.text_block(
        _address(
            [
                *seller.address_lines,
                f"{seller.city} {seller.postcode}",
                f"{STATES[seller.state_code]} ({seller.state_code})",
                f"GSTIN: {seller.gstin}",
                seller.email,
            ]
        )
    )
    pdf.ln(4)
    pdf.set_font("Inter", "", 9)
    issued = doc.issued_at.astimezone(IST).strftime("%d %b %Y")
    placed = doc.placed_at.astimezone(IST).strftime("%d %b %Y") if doc.placed_at else "-"
    pos = f"{STATES.get(doc.place_of_supply, '')} ({doc.place_of_supply})"
    with pdf.table(
        col_widths=(30, 60, 30, 58), first_row_as_headings=False, borders_layout="NONE"
    ) as table:
        for left, right in (
            (("Invoice no.", doc.number), ("Invoice date", issued)),
            (("Order no.", str(doc.order_number)), ("Order date", placed)),
            (("Place of supply", pos), ("Reverse charge", "No")),
        ):
            row = table.row()
            for label, value in (left, right):
                row.cell(label)
                row.cell(value)
    pdf.ln(4)
    y = pdf.get_y()
    pdf.text_block("Bill to", bold=True)
    pdf.text_block(_address(_buyer(doc.bill_to)))
    after_bill = pdf.get_y()
    pdf.set_xy(pdf.l_margin + 90, y)
    pdf.set_left_margin(pdf.l_margin + 90)
    pdf.text_block("Ship to", bold=True)
    pdf.text_block(_address(_buyer(doc.ship_to)))
    pdf.set_left_margin(16)
    pdf.set_y(max(after_bill, pdf.get_y()) + 4)
    _invoice_table(pdf, doc.figures)
    pdf.ln(3)
    pdf.text_block(amount_in_words(doc.figures.total_minor), bold=True)
    pdf.ln(2)
    pdf.set_text_color(*_STONE)
    pdf.text_block(
        "Prices include GST. This is a computer-generated invoice and needs no signature.",
        size=8,
    )
    return pdf.bytes()


def _invoice_table(pdf: _Document, figures: InvoiceFigures) -> None:
    tax_heads = ("CGST", "SGST") if figures.intra_state else ("IGST",)
    widths = (
        (8, 52, 16, 10, 22, 12, 20, 20, 18)
        if figures.intra_state
        else (8, 60, 18, 10, 24, 14, 24, 20)
    )
    headings = ("#", "Item", "HSN/SAC", "Qty", "Taxable (₹)", "Rate", *tax_heads, "Total (₹)")
    pdf.set_font("Inter", "", 8)
    with pdf.table(
        col_widths=widths,
        text_align=(
            "LEFT",
            "LEFT",
            "LEFT",
            "RIGHT",
            "RIGHT",
            "RIGHT",
            *("RIGHT",) * len(tax_heads),
            "RIGHT",
        ),
        headings_style=_HEAD,
        line_height=5,
        borders_layout="HORIZONTAL_LINES",
    ) as table:
        head = table.row()
        for heading in headings:
            head.cell(heading)
        for index, line in enumerate(figures.lines, start=1):
            row = table.row()
            taxes = (
                (line.tax.cgst_minor, line.tax.sgst_minor)
                if figures.intra_state
                else (line.tax.igst_minor,)
            )
            rate = line.rate_bps / 100
            for value in (
                str(index),
                line.description,
                line.hsn,
                str(line.quantity),
                money(line.taxable_minor),
                f"{rate:g}%",
                *(money(tax) for tax in taxes),
                money(line.gross_minor),
            ):
                row.cell(value)
        total = figures.tax
        totals = (
            (total.cgst_minor, total.sgst_minor) if figures.intra_state else (total.igst_minor,)
        )
        row = table.row()
        for value in (
            "",
            "Total",
            "",
            "",
            money(figures.taxable_minor),
            "",
            *(money(tax) for tax in totals),
            money(figures.total_minor),
        ):
            row.cell(value)


# ---------------------------------------------------------------- spec sheet


@dataclass(frozen=True, slots=True)
class SpecSheet:
    order_number: int
    sku: str
    product_name: str
    variant_label: str
    quantity: int
    proof_revision: int
    approved_at: datetime | None
    spec: ProductionSpec
    # Production notes the atelier recorded while reviewing (newest last).
    notes: list[str]
    # Composited proof (front, and back if any), as Pillow images.
    proofs: list[Image.Image]
    # File name of each zone's artwork inside the bundle.
    artwork_files: dict[str, str]


def _image_bytes(image: Image.Image) -> bytes:
    out = io.BytesIO()
    image.convert("RGB").save(out, format="JPEG", quality=88)
    return out.getvalue()


def spec_sheet_pdf(sheet: SpecSheet) -> bytes:
    pdf = _Document(f"Spec sheet - order {sheet.order_number} - {sheet.sku}")
    pdf.heading(f"Order {sheet.order_number} - production spec")
    pdf.text_block(f"{sheet.product_name} ({sheet.variant_label})", size=11, bold=True)
    approved = (
        sheet.approved_at.astimezone(IST).strftime("%d %b %Y %H:%M IST")
        if sheet.approved_at
        else "not yet approved"
    )
    pdf.text_block(
        f"SKU {sheet.sku}   Quantity {sheet.quantity}   Proof v{sheet.proof_revision}, "
        f"customer approval: {approved}"
    )
    pdf.ln(3)
    pdf.set_font("Inter", "", 9)
    with pdf.table(
        col_widths=(50, 128), headings_style=_HEAD, borders_layout="HORIZONTAL_LINES"
    ) as table:
        head = table.row()
        head.cell("Choice")
        head.cell("Value")
        for choice in sheet.spec.choices:
            row = table.row()
            row.cell(choice.option_label)
            row.cell(f"{choice.value_label}{f' ({choice.hex})' if choice.hex else ''}")
        for text in sheet.spec.lettering:
            row = table.row()
            row.cell(f"Lettering - {text.zone}")
            row.cell(f'"{" / ".join(text.lines)}"  {text.font_family}, {text.color_hex}')
        for art in sheet.spec.artworks:
            zone = sheet.spec.zone(art.zone)
            size = (
                f", {zone.width_mm} x {zone.height_mm} mm"
                if zone and zone.width_mm and zone.height_mm
                else ""
            )
            row = table.row()
            row.cell(f"Artwork - {art.zone}")
            row.cell(
                f"{sheet.artwork_files.get(art.zone, '')} ({art.width} x {art.height} px{size}); "
                f"scale {art.placement.scale:g}, rotation {art.placement.rotation:g} deg"
            )
        for use in sheet.spec.materials:
            row = table.row()
            row.cell(f"Material - {use.code}")
            total = use.per_piece * sheet.quantity
            row.cell(f"{use.name}: {total} {UNIT_LABELS[use.unit]} in total")
    if sheet.notes:
        pdf.ln(3)
        pdf.text_block("Atelier notes", bold=True)
        for note in sheet.notes:
            pdf.text_block(f"- {note}")
    for proof in sheet.proofs:
        pdf.add_page()
        width = pdf.w - pdf.l_margin - pdf.r_margin
        ratio = proof.height / proof.width
        height = min(width * ratio, pdf.h - 40)
        pdf.image(_image_bytes(proof), x=pdf.l_margin, y=20, w=height / ratio, h=height)
    return pdf.bytes()
