import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from commerce_api.auth.schemas import FullName

Segment = Literal["new", "first_order", "repeat", "high_value", "dormant", "blocked"]
NoteBody = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
Phone = Annotated[str, Field(pattern=r"^\+?[0-9 ]{8,20}$")]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class CustomerFilters(_Strict):
    # Part of a name or email address.
    q: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] | None = None
    segment: Segment | None = None
    cursor: Annotated[str, Field(max_length=200)] | None = None


class CustomerSummary(_Strict):
    id: uuid.UUID
    email: str
    full_name: str
    phone: str | None
    created_at: datetime
    email_verified: bool
    blocked: bool
    orders: int
    # Paid orders less successful refunds, in paise.
    net_spend_minor: int
    last_order_at: datetime | None
    segments: list[Segment]


class CustomerPage(_Strict):
    customers: list[CustomerSummary]
    next_cursor: str | None


class OrderLine(_Strict):
    id: uuid.UUID
    number: int
    status: str
    total_minor: int
    currency: str
    created_at: datetime


class AddressOut(_Strict):
    id: uuid.UUID
    label: str | None
    full_name: str
    line1: str
    line2: str | None
    city: str
    state: str
    postal_code: str
    phone: str
    is_default_shipping: bool


class DesignLine(_Strict):
    id: uuid.UUID
    name: str | None
    product_id: uuid.UUID
    updated_at: datetime


class NoteOut(_Strict):
    id: uuid.UUID
    body: str
    author_name: str | None
    created_at: datetime


class CustomerDetail(CustomerSummary):
    addresses: list[AddressOut]
    recent_orders: list[OrderLine]
    designs: list[DesignLine]
    notes: list[NoteOut]
    totp_enabled: bool
    last_login_at: datetime | None


class CustomerUpdate(_Strict):
    """The email address is not editable here: changing it would hand the account (and its
    recovery) to another mailbox. Customers change it themselves (CP-10)."""

    full_name: FullName | None = None
    phone: Phone | None = None


class NoteIn(_Strict):
    body: NoteBody


class BlockChange(_Strict):
    blocked: bool
    # Why: kept as a note on the customer and in the audit log.
    reason: NoteBody
