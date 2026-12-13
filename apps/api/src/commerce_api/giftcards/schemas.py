"""Gift card bodies: admin issue and review, and the bag's code entry."""

import uuid
from datetime import date, datetime
from typing import Annotated, Final

from pydantic import BaseModel, ConfigDict, Field

from commerce_api.auth.schemas import Email
from commerce_api.db.enums import GiftCardEntryKind, GiftCardRestoreStatus, GiftCardStatus
from commerce_api.domain.text import Trimmed

MAX_VALUE_MINOR: Final = 10_000_000  # ₹1,00,000


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class GiftCardIssueIn(_Strict):
    amount_minor: Annotated[int, Field(ge=100, le=MAX_VALUE_MINOR)]
    # Valid through this date (India time); empty means one year from today.
    expires_on: date | None = None
    recipient_name: Annotated[str, Trimmed(min_length=1, max_length=120)] | None = None
    recipient_email: Email | None = None
    # Shown in the recipient's email.
    message: Annotated[str, Trimmed(min_length=1, max_length=300)] | None = None
    # Staff only: why it was issued (goodwill, sold in store…).
    note: Annotated[str, Trimmed(max_length=300)] = ""
    send_email: bool = False


class GiftCardOut(_Strict):
    id: uuid.UUID
    code_last4: str
    currency: str
    initial_minor: int
    balance_minor: int
    status: GiftCardStatus
    expires_at: datetime
    expired: bool
    recipient_name: str | None
    recipient_email: str | None
    note: str
    created_at: datetime
    disabled_at: datetime | None


class GiftCardIssued(_Strict):
    card: GiftCardOut
    # Shown once, here: only its hash is kept.
    code: str
    emailed: bool


class GiftCardEntryOut(_Strict):
    id: uuid.UUID
    kind: GiftCardEntryKind
    amount_minor: int
    balance_after_minor: int
    order_id: uuid.UUID | None
    order_number: int | None
    note: str
    created_at: datetime


class GiftCardDetail(_Strict):
    card: GiftCardOut
    entries: list[GiftCardEntryOut]


class GiftCardPage(_Strict):
    cards: list[GiftCardOut]
    next_cursor: str | None


class GiftCardFilters(_Strict):
    # The last four characters of a code, or (part of) the recipient's email.
    q: Annotated[str, Trimmed(max_length=120)] | None = None
    status: GiftCardStatus | None = None
    cursor: Annotated[str, Field(max_length=200)] | None = None


class GiftCardRestoreIn(_Strict):
    amount_minor: Annotated[int, Field(gt=0, le=MAX_VALUE_MINOR)]
    reason: Annotated[str, Trimmed(min_length=3, max_length=300)]


class GiftCardCodeIn(_Strict):
    code: Annotated[str, Trimmed(min_length=1, max_length=40)]


class GiftCardRestoreOut(_Strict):
    id: uuid.UUID
    order_id: uuid.UUID
    gift_card_id: uuid.UUID
    status: GiftCardRestoreStatus
    amount_minor: int
    reason: str
    requested_by: str
    decided_by: str | None
    decision_note: str | None
    created_at: datetime
    decided_at: datetime | None
    # Whether the caller may approve or reject it (four eyes, permission).
    can_decide: bool


class OrderGiftCardOut(_Strict):
    """The gift card side of an order: what it paid, and what can still go back."""

    gift_card_id: uuid.UUID | None
    code_last4: str | None
    currency: str
    paid_minor: int
    # Paid by card, not yet restored, and not already asked for.
    restorable_minor: int
    restores: list[GiftCardRestoreOut]
