"""Store settings, one section at a time. Each section is validated with the same model its
readers use (checkout, invoices, moderation), so a value that saves is a value that works;
saves are versioned (a stale editor is refused) and audited with before/after."""

from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Final

import structlog
from pydantic import BaseModel, ValidationError
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from commerce_api import audit
from commerce_api.catalog.common import Ctx
from commerce_api.catalog.problems import STALE
from commerce_api.checkout.gst import STATES
from commerce_api.checkout.store import (
    GIFT_WRAP_KEY,
    PAYMENT_WINDOW_KEY,
    SHIPPING_KEY,
    SHIPPING_ZONES_KEY,
    STORE_STATE_KEY,
    ShippingRates,
    ShippingZones,
)
from commerce_api.db.models import Setting
from commerce_api.domain.json import JsonObject, JsonValue
from commerce_api.orders.invoices import LEGAL_ENTITY_KEY, LegalEntity
from commerce_api.resources import Resources
from commerce_api.store_settings.schemas import (
    CheckoutOptions,
    GstState,
    Moderation,
    PaymentProviderStatus,
    Section,
    StoreContact,
    StoreSettings,
)

log = structlog.get_logger(__name__)

CONTACT_KEY: Final = "store.contact"
MODERATION_KEY: Final = "moderation.extra_terms"
_KEY_HINT_DIGITS: Final = 4
_ALL_KEYS: Final = (
    CONTACT_KEY,
    LEGAL_ENTITY_KEY,
    STORE_STATE_KEY,
    SHIPPING_KEY,
    SHIPPING_ZONES_KEY,
    GIFT_WRAP_KEY,
    PAYMENT_WINDOW_KEY,
    MODERATION_KEY,
)


class _Row(BaseModel):
    value: JsonValue
    updated_at: datetime


async def _rows(ctx: Ctx, keys: Sequence[str], *, lock: bool = False) -> dict[str, _Row]:
    query = select(Setting).where(Setting.key.in_(keys))
    if lock:
        query = query.with_for_update()
    return {
        s.key: _Row(value=s.value, updated_at=s.updated_at) for s in await ctx.db.scalars(query)
    }


def _version(rows: Mapping[str, _Row], keys: Sequence[str]) -> datetime | None:
    stamps = [rows[k].updated_at for k in keys if k in rows]
    return max(stamps) if stamps else None


def _section[T: BaseModel](
    model: type[T], value: object, rows: Mapping[str, _Row], keys: Sequence[str]
) -> Section[T]:
    """A stored value that no longer validates is shown as unset, so the editor fixes it."""
    try:
        parsed = None if value is None else model.model_validate(value)
    except ValidationError:
        parsed = None
    return Section[T](value=parsed, version=_version(rows, keys))


def _payments(resources: Resources) -> PaymentProviderStatus:
    key_id = resources.settings.RAZORPAY_KEY_ID
    if key_id is None:
        return PaymentProviderStatus(
            provider="razorpay", configured=False, mode=None, key_id_hint=None
        )
    return PaymentProviderStatus(
        provider="razorpay",
        configured=True,
        mode="test" if key_id.startswith("rzp_test_") else "live",
        key_id_hint=f"…{key_id[-_KEY_HINT_DIGITS:]}",
    )


async def read(ctx: Ctx) -> StoreSettings:
    rows = await _rows(ctx, _ALL_KEYS)

    def value(key: str) -> JsonValue:
        return rows[key].value if key in rows else None

    checkout_keys = (GIFT_WRAP_KEY, PAYMENT_WINDOW_KEY)
    checkout = (
        {
            "gift_wrap_minor": value(GIFT_WRAP_KEY),
            "payment_window_minutes": value(PAYMENT_WINDOW_KEY),
        }
        if all(k in rows for k in checkout_keys)
        else None
    )
    moderation = {"extra_terms": value(MODERATION_KEY)} if MODERATION_KEY in rows else None
    return StoreSettings(
        brand_name=ctx.resources.settings.BRAND_NAME,
        currency="INR",
        contact=_section(StoreContact, value(CONTACT_KEY), rows, [CONTACT_KEY]),
        legal_entity=_section(LegalEntity, value(LEGAL_ENTITY_KEY), rows, [LEGAL_ENTITY_KEY]),
        shipping=_section(ShippingRates, value(SHIPPING_KEY), rows, [SHIPPING_KEY]),
        shipping_zones=_section(
            ShippingZones, value(SHIPPING_ZONES_KEY), rows, [SHIPPING_ZONES_KEY]
        ),
        checkout=_section(CheckoutOptions, checkout, rows, checkout_keys),
        moderation=_section(Moderation, moderation, rows, [MODERATION_KEY]),
        payments=_payments(ctx.resources),
        gst_states=[
            GstState(code=code, name=name)
            for code, name in sorted(STATES.items(), key=lambda state: state[1])
        ],
    )


async def _save(
    ctx: Ctx,
    section: str,
    values: Mapping[str, JsonValue],
    version: datetime | None,
    *,
    versioned: Sequence[str] | None = None,
) -> None:
    """Writes every key of one section, or none: refused if the keys the editor saw
    (`versioned`, by default all of them) changed since `version`."""
    keys = list(values)
    rows = await _rows(ctx, keys, lock=True)
    if _version(rows, versioned or keys) != version:
        raise STALE.error()
    now = await ctx.db.scalar(select(func.now()))
    for key, new in values.items():
        await ctx.db.execute(
            insert(Setting)
            .values(key=key, value=new, updated_at=now, updated_by_id=ctx.actor_id)
            .on_conflict_do_update(
                index_elements=[Setting.key],
                set_={"value": new, "updated_at": now, "updated_by_id": ctx.actor_id},
            )
        )
    before: JsonObject = {k: rows[k].value for k in keys if k in rows}
    after: JsonObject = dict(values)
    audit.record(
        ctx.db,
        ctx.meta,
        audit.AuditEvent(
            action=f"settings.{section}_changed",
            entity_type="settings",
            entity_id=section,
            actor_user_id=ctx.actor_id,
            before=before,
            after=after,
        ),
    )
    await ctx.db.commit()


def _json(model: BaseModel) -> JsonObject:
    dumped: JsonObject = model.model_dump(mode="json")
    return dumped


async def save_contact(ctx: Ctx, value: StoreContact, version: datetime | None) -> None:
    await _save(ctx, "contact", {CONTACT_KEY: _json(value)}, version)


async def save_legal_entity(ctx: Ctx, value: LegalEntity, version: datetime | None) -> None:
    """The store's GST state is the registration's state: saved together, never apart."""
    await _save(
        ctx,
        "legal_entity",
        {LEGAL_ENTITY_KEY: _json(value), STORE_STATE_KEY: value.state_code},
        version,
        versioned=[LEGAL_ENTITY_KEY],
    )


async def save_shipping(ctx: Ctx, value: ShippingRates, version: datetime | None) -> None:
    await _save(ctx, "shipping", {SHIPPING_KEY: _json(value)}, version)


async def save_shipping_zones(ctx: Ctx, value: ShippingZones, version: datetime | None) -> None:
    await _save(ctx, "shipping_zones", {SHIPPING_ZONES_KEY: _json(value)}, version)


async def save_checkout(ctx: Ctx, value: CheckoutOptions, version: datetime | None) -> None:
    await _save(
        ctx,
        "checkout",
        {
            GIFT_WRAP_KEY: value.gift_wrap_minor,
            PAYMENT_WINDOW_KEY: value.payment_window_minutes,
        },
        version,
    )


async def save_moderation(ctx: Ctx, value: Moderation, version: datetime | None) -> None:
    terms: list[JsonValue] = [*sorted(set(value.extra_terms))]
    await _save(ctx, "moderation", {MODERATION_KEY: terms}, version)


async def extra_blocked_terms(db: AsyncSession) -> frozenset[str]:
    """The admin-added words. One primary-key read, so it is fresh on every quote."""
    value = await db.scalar(select(Setting.value).where(Setting.key == MODERATION_KEY))
    if value is None:
        return frozenset()
    try:
        return frozenset(Moderation.model_validate({"extra_terms": value}).extra_terms)
    except ValidationError:
        log.exception("settings.moderation_invalid")
        return frozenset()
