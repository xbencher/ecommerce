"""Customers as the admin sees them. Spend and segments are computed from orders and refunds
on read (no stored counters to drift); lists page by (created_at, id), never OFFSET."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Final

from fastapi import status
from sqlalchemy import ColumnElement, Select, and_, func, or_, select, tuple_
from sqlalchemy.orm import aliased

from commerce_api.auth.sessions import RevokeReason, SessionStore, utcnow
from commerce_api.backoffice import Cursor
from commerce_api.catalog.common import Ctx
from commerce_api.catalog.problems import Problem
from commerce_api.customers.schemas import (
    AddressOut,
    BlockChange,
    CustomerDetail,
    CustomerFilters,
    CustomerPage,
    CustomerSummary,
    CustomerUpdate,
    DesignLine,
    NoteIn,
    NoteOut,
    OrderLine,
    Segment,
)
from commerce_api.db.enums import AuthRealm, OrderStatus, RefundStatus, UserKind
from commerce_api.db.ids import uuid7
from commerce_api.db.models import Address, CustomerNote, Design, Order, Refund, User

if TYPE_CHECKING:
    from commerce_api.domain.json import JsonObject

PAGE_SIZE: Final = 50
# A customer whose net spend reaches this is "high value" (₹50,000).
HIGH_VALUE_MINOR: Final = 5_000_000
# No paid order for this long: "dormant".
DORMANT_AFTER: Final = timedelta(days=180)
_RECENT: Final = 20
_REPEAT_FROM: Final = 2
# Orders that were paid for and not cancelled or reversed.
PAID: Final = (
    OrderStatus.PAID,
    OrderStatus.DESIGN_REVIEW,
    OrderStatus.IN_PRODUCTION,
    OrderStatus.QUALITY_CHECK,
    OrderStatus.SHIPPED,
    OrderStatus.DELIVERED,
)
CUSTOMER_NOT_FOUND: Final = Problem(status.HTTP_404_NOT_FOUND, "not_found", "Customer not found.")
_CUSTOMER = "customer"

_orders = (
    select(
        Order.user_id.label("user_id"),
        func.count(Order.id).label("orders"),
        func.sum(Order.total_minor).label("gross"),
        func.max(Order.created_at).label("last_order_at"),
    )
    .where(Order.user_id.is_not(None), Order.status.in_(PAID))
    .group_by(Order.user_id)
    .subquery("order_stats")
)
_refunded_order = aliased(Order)
_refunds = (
    select(
        _refunded_order.user_id.label("user_id"),
        func.sum(Refund.amount_minor).label("refunded"),
    )
    .join(_refunded_order, _refunded_order.id == Refund.order_id)
    .where(Refund.status == RefundStatus.SUCCEEDED, _refunded_order.status.in_(PAID))
    .group_by(_refunded_order.user_id)
    .subquery("refund_stats")
)
_COUNT = func.coalesce(_orders.c.orders, 0)
_SPEND = func.coalesce(_orders.c.gross, 0) - func.coalesce(_refunds.c.refunded, 0)


def _segment(segment: Segment, now: datetime) -> ColumnElement[bool]:
    match segment:
        case "new":
            return _COUNT == 0
        case "first_order":
            return _COUNT == 1
        case "repeat":
            return _COUNT >= _REPEAT_FROM
        case "high_value":
            return _SPEND >= HIGH_VALUE_MINOR
        case "dormant":
            return and_(_COUNT > 0, _orders.c.last_order_at < now - DORMANT_AFTER)
        case "blocked":
            return User.blocked_at.is_not(None)


def segments_of(orders: int, spend: int, last: datetime | None, *, blocked: bool) -> list[Segment]:
    found: list[Segment] = []
    if orders == 0:
        found.append("new")
    elif orders == 1:
        found.append("first_order")
    else:
        found.append("repeat")
    if spend >= HIGH_VALUE_MINOR:
        found.append("high_value")
    if last is not None and last < datetime.now(UTC) - DORMANT_AFTER:
        found.append("dormant")
    if blocked:
        found.append("blocked")
    return found


def _summary(user: User, orders: int, spend: int, last: datetime | None) -> CustomerSummary:
    blocked = user.blocked_at is not None
    return CustomerSummary(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        phone=user.phone,
        created_at=user.created_at,
        email_verified=user.email_verified_at is not None,
        blocked=blocked,
        orders=orders,
        net_spend_minor=spend,
        last_order_at=last,
        segments=segments_of(orders, spend, last, blocked=blocked),
    )


def _base() -> Select[User, int, int, datetime]:
    # last_order_at is NULL for customers without a paid order (outer join).
    return (
        select(User, _COUNT, _SPEND, _orders.c.last_order_at)
        .outerjoin(_orders, _orders.c.user_id == User.id)
        .outerjoin(_refunds, _refunds.c.user_id == User.id)
        .where(User.kind == UserKind.CUSTOMER, User.deleted_at.is_(None))
    )


async def search(ctx: Ctx, filters: CustomerFilters) -> CustomerPage:
    query = _base().order_by(User.created_at.desc(), User.id.desc())
    if filters.q:
        # The text is matched literally: % and _ typed by staff are not wildcards.
        literal = filters.q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{literal}%"
        query = query.where(
            or_(
                User.email.ilike(pattern, escape="\\"),
                User.full_name.ilike(pattern, escape="\\"),
            )
        )
    if filters.segment is not None:
        query = query.where(_segment(filters.segment, utcnow()))
    if filters.cursor is not None:
        after = Cursor.decode(filters.cursor)
        query = query.where(tuple_(User.created_at, User.id) < tuple_(after.at, after.id))
    found = list(await ctx.db.execute(query.limit(PAGE_SIZE + 1)))
    customers = [_summary(u, n, s, last) for u, n, s, last in found[:PAGE_SIZE]]
    tail = customers[-1] if len(found) > PAGE_SIZE else None
    return CustomerPage(
        customers=customers,
        next_cursor=None if tail is None else Cursor(tail.created_at, tail.id).encode(),
    )


async def _customer(ctx: Ctx, customer_id: uuid.UUID, *, lock: bool = False) -> User:
    user = await ctx.db.get(User, customer_id, with_for_update=lock)
    if user is None or user.kind is not UserKind.CUSTOMER or user.deleted_at is not None:
        raise CUSTOMER_NOT_FOUND.error()
    return user


async def detail(ctx: Ctx, customer_id: uuid.UUID) -> CustomerDetail:
    user = await _customer(ctx, customer_id)
    row = (await ctx.db.execute(_base().where(User.id == user.id))).one()
    _, orders, spend, last = row
    addresses = await ctx.db.scalars(
        select(Address)
        .where(Address.user_id == user.id, Address.deleted_at.is_(None))
        .order_by(Address.is_default_shipping.desc(), Address.created_at.desc())
    )
    recent = await ctx.db.scalars(
        select(Order)
        .where(Order.user_id == user.id)
        .order_by(Order.created_at.desc())
        .limit(_RECENT)
    )
    designs = await ctx.db.scalars(
        select(Design)
        .where(Design.user_id == user.id, Design.deleted_at.is_(None))
        .order_by(Design.updated_at.desc())
        .limit(_RECENT)
    )
    author = aliased(User)
    notes = await ctx.db.execute(
        select(CustomerNote, author.full_name)
        .outerjoin(author, author.id == CustomerNote.author_id)
        .where(CustomerNote.customer_id == user.id)
        .order_by(CustomerNote.created_at.desc())
    )
    return CustomerDetail(
        **_summary(user, orders, spend, last).model_dump(),
        addresses=[
            AddressOut(
                id=a.id,
                label=a.label,
                full_name=a.full_name,
                line1=a.line1,
                line2=a.line2,
                city=a.city,
                state=a.state,
                postal_code=a.postal_code,
                phone=a.phone,
                is_default_shipping=a.is_default_shipping,
            )
            for a in addresses
        ],
        recent_orders=[
            OrderLine(
                id=o.id,
                number=o.number,
                status=o.status.value,
                total_minor=o.total_minor,
                currency=o.currency,
                created_at=o.created_at,
            )
            for o in recent
        ],
        designs=[
            DesignLine(id=d.id, name=d.name, product_id=d.product_id, updated_at=d.updated_at)
            for d in designs
        ],
        notes=[
            NoteOut(id=n.id, body=n.body, author_name=name, created_at=n.created_at)
            for n, name in notes
        ],
        totp_enabled=user.totp_enabled_at is not None,
        last_login_at=user.last_login_at,
    )


async def update(ctx: Ctx, customer_id: uuid.UUID, body: CustomerUpdate) -> CustomerDetail:
    user = await _customer(ctx, customer_id, lock=True)
    before: JsonObject = {"full_name": user.full_name, "phone": user.phone}
    if body.full_name is not None:
        user.full_name = body.full_name
    if "phone" in body.model_fields_set:
        user.phone = body.phone
    ctx.record(
        "customer.updated",
        _CUSTOMER,
        user.id,
        before=before,
        after={"full_name": user.full_name, "phone": user.phone},
    )
    await ctx.db.commit()
    return await detail(ctx, user.id)


async def add_note(ctx: Ctx, customer_id: uuid.UUID, body: NoteIn) -> NoteOut:
    user = await _customer(ctx, customer_id)
    note = CustomerNote(id=uuid7(), customer_id=user.id, author_id=ctx.actor_id, body=body.body)
    ctx.db.add(note)
    ctx.record("customer.note_added", _CUSTOMER, user.id, after={"note_id": str(note.id)})
    await ctx.db.commit()
    await ctx.db.refresh(note)
    author = await ctx.db.get(User, ctx.actor_id)
    return NoteOut(
        id=note.id,
        body=note.body,
        author_name=None if author is None else author.full_name,
        created_at=note.created_at,
    )


async def set_blocked(ctx: Ctx, customer_id: uuid.UUID, body: BlockChange) -> CustomerDetail:
    """Blocking ends every storefront session at once; sign-in is refused while blocked.
    Orders already paid for are untouched: fulfilment and refunds carry on."""
    user = await _customer(ctx, customer_id, lock=True)
    if (user.blocked_at is not None) != body.blocked:
        user.blocked_at = utcnow() if body.blocked else None
        verb = "Blocked" if body.blocked else "Unblocked"
        ctx.db.add(
            CustomerNote(
                id=uuid7(),
                customer_id=user.id,
                author_id=ctx.actor_id,
                body=f"{verb}: {body.reason}",
            )
        )
        ctx.record(
            "customer.blocked" if body.blocked else "customer.unblocked",
            _CUSTOMER,
            user.id,
            after={"reason": body.reason},
        )
        await ctx.db.commit()
        if body.blocked:
            await SessionStore(ctx.db, ctx.resources.redis).revoke_user(
                user.id, RevokeReason.ACCOUNT_DISABLED, realm=AuthRealm.CUSTOMER
            )
    return await detail(ctx, user.id)
