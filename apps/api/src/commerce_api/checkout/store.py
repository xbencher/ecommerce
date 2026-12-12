"""Store settings checkout depends on, read from the `settings` table (admin-editable in CP-9).

There are no built-in fallbacks: charging shipping or splitting GST with a guessed value would
be wrong on every invoice, so a missing or malformed setting makes checkout unavailable (503)
until an administrator fixes it. Each value is validated on every read.
"""

from typing import Annotated, Final, Self

import structlog
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from commerce_api.checkout.gst import STATES
from commerce_api.checkout.problems import CHECKOUT_UNAVAILABLE
from commerce_api.db.models import Setting

log = structlog.get_logger(__name__)

STORE_STATE_KEY: Final = "store.gst_state_code"
SHIPPING_KEY: Final = "shipping.domestic"
GIFT_WRAP_KEY: Final = "checkout.gift_wrap_minor"
PAYMENT_WINDOW_KEY: Final = "checkout.payment_window_minutes"
KEYS: Final = (STORE_STATE_KEY, SHIPPING_KEY, GIFT_WRAP_KEY, PAYMENT_WINDOW_KEY)

Paise = Annotated[int, Field(ge=0, le=10_000_000)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class ShippingRates(_Strict):
    """One domestic rate: a flat charge per order, waived from a threshold (after discounts)."""

    flat_rate_minor: Paise
    free_over_minor: Paise | None
    transit_days_min: Annotated[int, Field(ge=0, le=30)]
    transit_days_max: Annotated[int, Field(ge=0, le=60)]

    @model_validator(mode="after")
    def _window(self) -> Self:
        if self.transit_days_max < self.transit_days_min:
            msg = "transit_days_max must not be below transit_days_min"
            raise ValueError(msg)
        return self


class CommerceSettings(_Strict):
    store_state: str
    shipping: ShippingRates
    gift_wrap_minor: Paise
    payment_window_minutes: Annotated[int, Field(ge=10, le=120)]

    @model_validator(mode="after")
    def _known_state(self) -> Self:
        if self.store_state not in STATES:
            msg = "store_state must be a GST state code"
            raise ValueError(msg)
        return self


async def commerce_settings(db: AsyncSession) -> CommerceSettings:
    rows = await db.execute(select(Setting.key, Setting.value).where(Setting.key.in_(KEYS)))
    values = {row.key: row.value for row in rows}
    missing = [key for key in KEYS if key not in values]
    if missing:
        log.error("checkout.settings_missing", keys=missing)
        raise CHECKOUT_UNAVAILABLE.error()
    try:
        return CommerceSettings.model_validate(
            {
                "store_state": values[STORE_STATE_KEY],
                "shipping": values[SHIPPING_KEY],
                "gift_wrap_minor": values[GIFT_WRAP_KEY],
                "payment_window_minutes": values[PAYMENT_WINDOW_KEY],
            }
        )
    except ValidationError as exc:
        log.exception("checkout.settings_invalid", errors=exc.error_count())
        raise CHECKOUT_UNAVAILABLE.error() from exc
