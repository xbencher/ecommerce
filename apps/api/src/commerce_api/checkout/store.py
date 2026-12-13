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
from commerce_api.domain.text import Trimmed

log = structlog.get_logger(__name__)

STORE_STATE_KEY: Final = "store.gst_state_code"
SHIPPING_KEY: Final = "shipping.domestic"
# Optional: per-state zones; states in no zone use SHIPPING_KEY's rates.
SHIPPING_ZONES_KEY: Final = "shipping.zones"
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


MAX_ZONES: Final = 20


class ShippingZone(ShippingRates):
    """Rates for a group of states (GST state codes), e.g. the north-east or the islands."""

    name: Annotated[str, Trimmed(min_length=1, max_length=60)]
    states: Annotated[list[str], Field(min_length=1, max_length=len(STATES))]

    @model_validator(mode="after")
    def _states(self) -> Self:
        unknown = [code for code in self.states if code not in STATES]
        if unknown:
            msg = f"unknown GST state codes: {', '.join(unknown)}"
            raise ValueError(msg)
        if len(set(self.states)) != len(self.states):
            msg = "a state is listed twice"
            raise ValueError(msg)
        return self


class ShippingZones(_Strict):
    """Zones checked in order; a state belongs to at most one."""

    zones: Annotated[list[ShippingZone], Field(max_length=MAX_ZONES)]

    @model_validator(mode="after")
    def _disjoint(self) -> Self:
        seen: dict[str, str] = {}
        names: set[str] = set()
        for zone in self.zones:
            if zone.name.casefold() in names:
                msg = f"two zones are named {zone.name!r}"
                raise ValueError(msg)
            names.add(zone.name.casefold())
            for code in zone.states:
                if code in seen:
                    msg = f"{STATES[code]} is in both {seen[code]!r} and {zone.name!r}"
                    raise ValueError(msg)
                seen[code] = zone.name
        return self


NO_ZONES: Final = ShippingZones(zones=[])


class CommerceSettings(_Strict):
    store_state: str
    shipping: ShippingRates
    zones: ShippingZones = NO_ZONES
    gift_wrap_minor: Paise
    payment_window_minutes: Annotated[int, Field(ge=10, le=120)]

    def rates_for(self, state_code: str | None) -> tuple[ShippingRates, str | None]:
        """The rates for a delivery state and the zone's name; the domestic rates (no name)
        when the state is unknown yet or in no zone."""
        if state_code is not None:
            for zone in self.zones.zones:
                if state_code in zone.states:
                    return zone, zone.name
        return self.shipping, None

    @model_validator(mode="after")
    def _known_state(self) -> Self:
        if self.store_state not in STATES:
            msg = "store_state must be a GST state code"
            raise ValueError(msg)
        return self


async def commerce_settings(db: AsyncSession) -> CommerceSettings:
    rows = await db.execute(
        select(Setting.key, Setting.value).where(Setting.key.in_((*KEYS, SHIPPING_ZONES_KEY)))
    )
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
                "zones": values.get(SHIPPING_ZONES_KEY, {"zones": []}),
                "gift_wrap_minor": values[GIFT_WRAP_KEY],
                "payment_window_minutes": values[PAYMENT_WINDOW_KEY],
            }
        )
    except ValidationError as exc:
        log.exception("checkout.settings_invalid", errors=exc.error_count())
        raise CHECKOUT_UNAVAILABLE.error() from exc
