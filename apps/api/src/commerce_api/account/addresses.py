"""Saved addresses. They are validated as checkout validates them, kept per account (another
account's address is a 404, never a 403), soft-deleted, and capped at 20. Changes are audited
without the address itself: the log records that an address changed, not where people live."""

import uuid
from typing import Final

from sqlalchemy import func, select, update

from commerce_api import audit
from commerce_api.account.deps import Shopper
from commerce_api.account.problems import ADDRESS_LIMIT, ADDRESS_NOT_FOUND
from commerce_api.account.schemas import SavedAddress, SavedAddressIn
from commerce_api.catalog.common import now
from commerce_api.checkout.gst import STATES
from commerce_api.db.models import Address

MAX_ADDRESSES: Final = 20
_STATE_CODES: Final = {name: code for code, name in STATES.items()}
_ENTITY: Final = "address"


def _out(row: Address) -> SavedAddress:
    return SavedAddress(
        id=row.id,
        label=row.label,
        full_name=row.full_name,
        phone=row.phone,
        line1=row.line1,
        line2=row.line2,
        landmark=row.landmark,
        city=row.city,
        state=row.state,
        state_code=_STATE_CODES.get(row.state),
        postal_code=row.postal_code,
        country_code=row.country_code,
        delivery_instructions=row.delivery_instructions,
        default_shipping=row.is_default_shipping,
        default_billing=row.is_default_billing,
        updated_at=row.updated_at,
    )


async def list_addresses(shopper: Shopper) -> list[SavedAddress]:
    rows = await shopper.db.scalars(
        select(Address)
        .where(Address.user_id == shopper.user_id, Address.deleted_at.is_(None))
        .order_by(
            Address.is_default_shipping.desc(),
            Address.is_default_billing.desc(),
            Address.created_at.desc(),
        )
    )
    return [_out(row) for row in rows]


async def _owned(shopper: Shopper, address_id: uuid.UUID) -> Address:
    row = await shopper.db.scalar(
        select(Address)
        .where(
            Address.id == address_id,
            Address.user_id == shopper.user_id,
            Address.deleted_at.is_(None),
        )
        .with_for_update()
    )
    if row is None:
        raise ADDRESS_NOT_FOUND.error()
    return row


async def _clear_defaults(shopper: Shopper, body: SavedAddressIn, keep: uuid.UUID | None) -> None:
    """Only one default of each kind (a partial unique index enforces it too)."""
    for wanted, column in (
        (body.default_shipping, Address.is_default_shipping),
        (body.default_billing, Address.is_default_billing),
    ):
        if not wanted:
            continue
        statement = (
            update(Address)
            .where(Address.user_id == shopper.user_id, Address.deleted_at.is_(None), column)
            .values({column: False})
        )
        if keep is not None:
            statement = statement.where(Address.id != keep)
        await shopper.db.execute(statement)


def _apply(row: Address, body: SavedAddressIn) -> None:
    row.label = body.label
    row.full_name = body.full_name
    row.phone = body.e164_phone
    row.line1 = body.line1
    row.line2 = body.line2
    row.landmark = body.landmark
    row.city = body.city
    row.state = STATES[body.state_code]
    row.postal_code = body.postal_code
    row.country_code = body.country_code
    row.delivery_instructions = body.delivery_instructions
    row.is_default_shipping = body.default_shipping
    row.is_default_billing = body.default_billing


def _record(shopper: Shopper, action: str, row: Address) -> None:
    audit.record(
        shopper.db,
        shopper.meta,
        audit.AuditEvent(
            action=f"account.address_{action}",
            entity_type=_ENTITY,
            entity_id=row.id,
            actor_user_id=shopper.user_id,
        ),
    )


async def add_address(shopper: Shopper, body: SavedAddressIn) -> SavedAddress:
    db = shopper.db
    count = await db.scalar(
        select(func.count())
        .select_from(Address)
        .where(Address.user_id == shopper.user_id, Address.deleted_at.is_(None))
    )
    if (count or 0) >= MAX_ADDRESSES:
        raise ADDRESS_LIMIT.error()
    if count == 0:
        # The first address is the default until the customer says otherwise.
        body = body.model_copy(update={"default_shipping": True, "default_billing": True})
    await _clear_defaults(shopper, body, keep=None)
    row = Address(user_id=shopper.user_id)
    _apply(row, body)
    db.add(row)
    await db.flush()
    _record(shopper, "added", row)
    await db.commit()
    await db.refresh(row)
    return _out(row)


async def update_address(
    shopper: Shopper, address_id: uuid.UUID, body: SavedAddressIn
) -> SavedAddress:
    row = await _owned(shopper, address_id)
    await _clear_defaults(shopper, body, keep=row.id)
    _apply(row, body)
    _record(shopper, "changed", row)
    await shopper.db.commit()
    await shopper.db.refresh(row)
    return _out(row)


async def remove_address(shopper: Shopper, address_id: uuid.UUID) -> None:
    row = await _owned(shopper, address_id)
    row.deleted_at = now()
    row.is_default_shipping = False
    row.is_default_billing = False
    _record(shopper, "removed", row)
    await shopper.db.commit()
