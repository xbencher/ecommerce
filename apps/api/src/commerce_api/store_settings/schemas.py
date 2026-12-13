from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from commerce_api.auth.schemas import Email
from commerce_api.checkout.store import Paise, ShippingRates, ShippingZones
from commerce_api.orders.invoices import LegalEntity

BlockedTerm = Annotated[str, Field(pattern=r"^[a-z]{2,40}$")]
Phone = Annotated[str, Field(pattern=r"^\+?[0-9 ]{8,20}$")]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class StoreContact(_Strict):
    support_email: Email
    support_phone: Phone | None = None


class CheckoutOptions(_Strict):
    gift_wrap_minor: Paise
    payment_window_minutes: Annotated[int, Field(ge=10, le=120)]


class Moderation(_Strict):
    """Words refused in custom text, on top of the built-in list (which cannot be removed)."""

    extra_terms: Annotated[list[BlockedTerm], Field(max_length=500)]


class PaymentProviderStatus(_Strict):
    """Payment keys live in the secret store, never in the database: this is read-only."""

    provider: Literal["razorpay"]
    configured: bool
    mode: Literal["test", "live"] | None
    key_id_hint: str | None


class GstState(_Strict):
    code: str
    name: str


class Section[T: BaseModel](_Strict):
    """A settings section with the version to send back when saving it."""

    value: T | None
    version: datetime | None


class StoreSettings(_Strict):
    brand_name: str
    currency: Literal["INR"]
    contact: Section[StoreContact]
    legal_entity: Section[LegalEntity]
    shipping: Section[ShippingRates]
    shipping_zones: Section[ShippingZones]
    checkout: Section[CheckoutOptions]
    moderation: Section[Moderation]
    payments: PaymentProviderStatus
    # Every state and union territory by GST code, by name: for zone and address pickers.
    gst_states: list[GstState]


class Save[T: BaseModel](_Strict):
    """`version` is what the editor loaded (null for a section never saved); a change made
    by someone else in between is refused, not overwritten."""

    value: T
    version: datetime | None


class TemplatePreview(_Strict):
    template: str
    subject: str
    text: str
    html: str
