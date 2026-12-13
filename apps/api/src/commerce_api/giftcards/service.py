"""Gift cards: admin-issued store credit, spent at checkout as a payment (ADR 0020).

A card is a multi-purpose voucher: GST is charged on the goods when it is spent, never when it
is issued, so redeeming it changes what the shopper pays through Razorpay, not the order's
prices or tax. The balance only moves together with a ledger entry; every change locks the
card row, so concurrent orders can never overspend it.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Final

import structlog
from sqlalchemy import Select, func, or_, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from commerce_api.backoffice import Cursor
from commerce_api.catalog.common import Ctx
from commerce_api.customization.context import ATELIER_TZ, atelier_today
from commerce_api.db.enums import (
    GiftCardEntryKind,
    GiftCardRestoreStatus,
    GiftCardStatus,
    OrderStatus,
)
from commerce_api.db.ids import uuid7
from commerce_api.db.models import GiftCard, GiftCardEntry, GiftCardRestore, Order, User
from commerce_api.domain.money import with_symbol
from commerce_api.giftcards import codes
from commerce_api.giftcards.problems import (
    ALREADY_IN_STATE,
    EMAIL_NEEDS_RECIPIENT,
    EXPIRY_OUT_OF_RANGE,
    GIFT_CARD_NOT_FOUND,
    NOTHING_TO_RESTORE,
    RESTORE_NOT_FOUND,
    RESTORE_STATE,
    RESTORE_TOO_LARGE,
    RESTORE_UNPAID,
)
from commerce_api.giftcards.schemas import (
    GiftCardDetail,
    GiftCardEntryOut,
    GiftCardFilters,
    GiftCardIssued,
    GiftCardIssueIn,
    GiftCardOut,
    GiftCardPage,
    GiftCardRestoreIn,
    GiftCardRestoreOut,
    OrderGiftCardOut,
)
from commerce_api.notifications import outbox
from commerce_api.notifications.messages import GiftCardMessage, Template
from commerce_api.orders.problems import FOUR_EYES, ORDER_NOT_FOUND

DEFAULT_VALIDITY: Final = timedelta(days=365)
MAX_VALIDITY: Final = timedelta(days=3 * 365)
# A card credited back after a refund stays usable at least this long.
RESTORED_VALIDITY: Final = timedelta(days=90)
PAGE_SIZE: Final = 50
_CODE_ATTEMPTS: Final = 3

log = structlog.get_logger(__name__)

# What the bag says about a code it cannot use. An unknown code says nothing more.
UNKNOWN: Final = "That gift card code is not valid."
DISABLED: Final = "This gift card has been cancelled."
EMPTY: Final = "This gift card has no balance left."
WRONG_CURRENCY: Final = "This gift card cannot be used for this bag."


def _end_of(day: date) -> datetime:
    """The first moment after `day` in India time: a card is valid through its last day."""
    return datetime.combine(day + timedelta(days=1), time(), ATELIER_TZ)


def unusable_reason(card: GiftCard, currency: str, now: datetime) -> str | None:
    if card.status is GiftCardStatus.DISABLED:
        return DISABLED
    if card.expires_at <= now:
        last_day = (card.expires_at.astimezone(ATELIER_TZ) - timedelta(seconds=1)).date()
        return f"This gift card expired on {last_day.day} {last_day:%B %Y}."
    if card.currency != currency:
        return WRONG_CURRENCY
    if card.balance_minor <= 0:
        return EMPTY
    return None


async def find_by_code(db: AsyncSession, raw: str) -> GiftCard | None:
    code = codes.normalise(raw)
    if code is None:
        return None
    return await db.scalar(select(GiftCard).where(GiftCard.code_hash == codes.code_hash(code)))


def _out(card: GiftCard, now: datetime) -> GiftCardOut:
    return GiftCardOut(
        id=card.id,
        code_last4=card.code_last4,
        currency=card.currency,
        initial_minor=card.initial_minor,
        balance_minor=card.balance_minor,
        status=card.status,
        expires_at=card.expires_at,
        expired=card.expires_at <= now,
        recipient_name=card.recipient_name,
        recipient_email=card.recipient_email,
        note=card.note,
        created_at=card.created_at,
        disabled_at=card.disabled_at,
    )


@dataclass(frozen=True, slots=True)
class _Source:
    """What a ledger entry answers to: an order, a staff member, and why."""

    order_id: uuid.UUID | None = None
    actor_id: uuid.UUID | None = None
    note: str = ""


def _entry(card: GiftCard, kind: GiftCardEntryKind, amount: int, source: _Source) -> GiftCardEntry:
    return GiftCardEntry(
        id=uuid7(),
        gift_card_id=card.id,
        kind=kind,
        amount_minor=amount,
        balance_after_minor=card.balance_minor,
        order_id=source.order_id,
        actor_user_id=source.actor_id,
        note=source.note[:300],
    )


# ---------------------------------------------------------------- admin


async def issue(ctx: Ctx, body: GiftCardIssueIn) -> GiftCardIssued:
    """Creates the card and its opening entry; emails the code if asked. Commits."""
    today = atelier_today()
    last_day = body.expires_on or today + DEFAULT_VALIDITY
    latest = today + MAX_VALIDITY
    if not today < last_day <= latest:
        raise EXPIRY_OUT_OF_RANGE.error(latest=f"{latest.day} {latest:%B %Y}")
    if body.send_email and body.recipient_email is None:
        raise EMAIL_NEEDS_RECIPIENT.error()
    code = codes.new_code()
    for _ in range(_CODE_ATTEMPTS):
        taken = await ctx.db.scalar(
            select(GiftCard.id).where(GiftCard.code_hash == codes.code_hash(code))
        )
        if taken is None:
            break
        code = codes.new_code()
    card = GiftCard(
        id=uuid7(),
        code_hash=codes.code_hash(code),
        code_last4=codes.last4(code),
        currency="INR",
        initial_minor=body.amount_minor,
        balance_minor=body.amount_minor,
        status=GiftCardStatus.ACTIVE,
        expires_at=_end_of(last_day),
        recipient_name=body.recipient_name,
        recipient_email=body.recipient_email,
        note=body.note,
        issued_by_id=ctx.actor_id,
    )
    ctx.db.add(card)
    await ctx.db.flush()
    ctx.db.add(
        _entry(
            card,
            GiftCardEntryKind.ISSUED,
            body.amount_minor,
            _Source(actor_id=ctx.actor_id, note=body.note),
        )
    )
    shown = codes.display(code)
    if body.send_email and body.recipient_email is not None:
        await outbox.enqueue(
            ctx.db,
            Template.GIFT_CARD,
            body.recipient_email,
            GiftCardMessage(
                gift_card_id=card.id,
                recipient_name=body.recipient_name,
                amount_minor=body.amount_minor,
                currency=card.currency,
                code=shown,
                expires_on=last_day,
                message=body.message,
            ),
            dedupe_key=f"gift_card:{card.id}",
        )
    # The audit trail never holds the code, only what identifies the card to staff.
    ctx.record(
        "gift_card.issued",
        "gift_card",
        card.id,
        after={
            "initial_minor": card.initial_minor,
            "code_last4": card.code_last4,
            "expires_on": last_day.isoformat(),
            "emailed": body.send_email,
        },
    )
    await ctx.db.commit()
    await ctx.db.refresh(card)
    return GiftCardIssued(card=_out(card, datetime.now(UTC)), code=shown, emailed=body.send_email)


def _filtered(filters: GiftCardFilters) -> Select[GiftCard]:
    query = select(GiftCard)
    if filters.status is not None:
        query = query.where(GiftCard.status == filters.status)
    if filters.q:
        needle = filters.q
        matches = [GiftCard.recipient_email.contains(needle.lower(), autoescape=True)]
        last4 = needle.upper()
        if len(last4) == len(codes.last4(codes.ALPHABET)) and all(
            char in codes.ALPHABET for char in last4
        ):
            matches.append(GiftCard.code_last4 == last4)
        query = query.where(or_(*matches))
    return query


async def list_cards(db: AsyncSession, filters: GiftCardFilters) -> GiftCardPage:
    query = _filtered(filters).order_by(GiftCard.created_at.desc(), GiftCard.id.desc())
    if filters.cursor is not None:
        after = Cursor.decode(filters.cursor)
        query = query.where(tuple_(GiftCard.created_at, GiftCard.id) < tuple_(after.at, after.id))
    rows = list(await db.scalars(query.limit(PAGE_SIZE + 1)))
    shown = rows[:PAGE_SIZE]
    now = datetime.now(UTC)
    last = shown[-1] if shown else None
    return GiftCardPage(
        cards=[_out(card, now) for card in shown],
        next_cursor=Cursor(last.created_at, last.id).encode()
        if last is not None and len(rows) > PAGE_SIZE
        else None,
    )


async def _card(db: AsyncSession, card_id: uuid.UUID, *, lock: bool = False) -> GiftCard:
    query = select(GiftCard).where(GiftCard.id == card_id)
    card = await db.scalar(query.with_for_update() if lock else query)
    if card is None:
        raise GIFT_CARD_NOT_FOUND.error()
    return card


async def detail(db: AsyncSession, card_id: uuid.UUID) -> GiftCardDetail:
    card = await _card(db, card_id)
    rows = await db.execute(
        select(GiftCardEntry, Order.number)
        .outerjoin(Order, Order.id == GiftCardEntry.order_id)
        .where(GiftCardEntry.gift_card_id == card.id)
        .order_by(GiftCardEntry.created_at.desc(), GiftCardEntry.id.desc())
    )
    return GiftCardDetail(
        card=_out(card, datetime.now(UTC)),
        entries=[
            GiftCardEntryOut(
                id=entry.id,
                kind=entry.kind,
                amount_minor=entry.amount_minor,
                balance_after_minor=entry.balance_after_minor,
                order_id=entry.order_id,
                order_number=number,
                note=entry.note,
                created_at=entry.created_at,
            )
            for entry, number in rows.all()
        ],
    )


async def set_disabled(ctx: Ctx, card_id: uuid.UUID, *, disabled: bool) -> GiftCardDetail:
    """Cancels a card (it cannot be spent; orders already placed keep what they used) or
    reinstates it. Commits."""
    card = await _card(ctx.db, card_id, lock=True)
    target = GiftCardStatus.DISABLED if disabled else GiftCardStatus.ACTIVE
    if card.status is target:
        raise ALREADY_IN_STATE.error(state="cancelled" if disabled else "active")
    card.status = target
    card.disabled_at = datetime.now(UTC) if disabled else None
    ctx.record(
        "gift_card.disabled" if disabled else "gift_card.enabled",
        "gift_card",
        card.id,
        after={"status": target.value, "balance_minor": card.balance_minor},
    )
    await ctx.db.commit()
    return await detail(ctx.db, card.id)


# ---------------------------------------------------------------- orders


async def lock_card(db: AsyncSession, card_id: uuid.UUID) -> GiftCard | None:
    return await db.scalar(select(GiftCard).where(GiftCard.id == card_id).with_for_update())


def redeem(db: AsyncSession, card: GiftCard, order: Order, amount: int) -> None:
    """Spends `amount` of a locked card on `order`. Does not commit."""
    if not 0 < amount <= card.balance_minor:
        msg = "a redemption must be positive and within the balance"
        raise ValueError(msg)
    card.balance_minor -= amount
    db.add(_entry(card, GiftCardEntryKind.REDEEMED, -amount, _Source(order_id=order.id)))


async def _outstanding(db: AsyncSession, order_id: uuid.UUID) -> int:
    """What the order took from its card and has not given back."""
    net = await db.scalar(
        select(func.coalesce(func.sum(GiftCardEntry.amount_minor), 0)).where(
            GiftCardEntry.order_id == order_id
        )
    )
    return -int(net or 0)


async def release(db: AsyncSession, order: Order) -> None:
    """An unpaid order was cancelled: whatever it took goes back to the card. Does not
    commit."""
    if order.gift_card_id is None or order.gift_card_minor == 0:
        return
    card = await lock_card(db, order.gift_card_id)
    if card is None:
        return
    amount = await _outstanding(db, order.id)
    if amount <= 0:
        return
    card.balance_minor += amount
    db.add(
        _entry(
            card,
            GiftCardEntryKind.RELEASED,
            amount,
            _Source(order_id=order.id, note="Order cancelled before payment"),
        )
    )


async def _pending(
    db: AsyncSession, order_id: uuid.UUID, *, excluding: uuid.UUID | None = None
) -> int:
    query = select(func.coalesce(func.sum(GiftCardRestore.amount_minor), 0)).where(
        GiftCardRestore.order_id == order_id,
        GiftCardRestore.status == GiftCardRestoreStatus.REQUESTED,
    )
    if excluding is not None:
        query = query.where(GiftCardRestore.id != excluding)
    return int(await db.scalar(query) or 0)


async def _restores_out(
    db: AsyncSession, rows: Sequence[GiftCardRestore], viewer: uuid.UUID, *, may_approve: bool
) -> list[GiftCardRestoreOut]:
    people = {r.requested_by_id for r in rows} | {
        r.decided_by_id for r in rows if r.decided_by_id is not None
    }
    names: dict[uuid.UUID, str] = (
        dict((await db.execute(select(User.id, User.full_name).where(User.id.in_(people)))).all())
        if people
        else {}
    )
    return [
        GiftCardRestoreOut(
            id=r.id,
            order_id=r.order_id,
            gift_card_id=r.gift_card_id,
            status=r.status,
            amount_minor=r.amount_minor,
            reason=r.reason,
            requested_by=names.get(r.requested_by_id, "Former staff"),
            decided_by=None
            if r.decided_by_id is None
            else names.get(r.decided_by_id, "Former staff"),
            decision_note=r.decision_note,
            created_at=r.created_at,
            decided_at=r.decided_at,
            can_decide=may_approve
            and r.status is GiftCardRestoreStatus.REQUESTED
            and r.requested_by_id != viewer,
        )
        for r in rows
    ]


async def order_view(ctx: Ctx, order_id: uuid.UUID) -> OrderGiftCardOut:
    order = await ctx.db.scalar(select(Order).where(Order.id == order_id))
    if order is None:
        raise ORDER_NOT_FOUND.error()
    card = (
        None
        if order.gift_card_id is None
        else await ctx.db.scalar(select(GiftCard).where(GiftCard.id == order.gift_card_id))
    )
    rows = list(
        await ctx.db.scalars(
            select(GiftCardRestore)
            .where(GiftCardRestore.order_id == order.id)
            .order_by(GiftCardRestore.created_at.desc(), GiftCardRestore.id.desc())
        )
    )
    restorable = 0
    if card is not None and order.status is not OrderStatus.PENDING_PAYMENT:
        restorable = max(await _outstanding(ctx.db, order.id) - await _pending(ctx.db, order.id), 0)
    return OrderGiftCardOut(
        gift_card_id=order.gift_card_id,
        code_last4=None if card is None else card.code_last4,
        currency=order.currency,
        paid_minor=order.gift_card_minor,
        restorable_minor=restorable,
        restores=await _restores_out(
            ctx.db, rows, ctx.actor_id, may_approve="refunds:approve" in ctx.permissions
        ),
    )


def _restore_audit(ctx: Ctx, restore: GiftCardRestore, action: str) -> None:
    ctx.record(
        f"gift_card_restore.{action}",
        "order",
        restore.order_id,
        after={
            "restore_id": str(restore.id),
            "gift_card_id": str(restore.gift_card_id),
            "amount_minor": restore.amount_minor,
            "status": restore.status.value,
        },
    )


async def request_restore(
    ctx: Ctx, order_id: uuid.UUID, body: GiftCardRestoreIn
) -> OrderGiftCardOut:
    """Support asks for part of the gift card payment to go back to the card (needs
    `refunds:initiate`); someone else with `refunds:approve` decides. Commits."""
    order = await ctx.db.scalar(select(Order).where(Order.id == order_id).with_for_update())
    if order is None:
        raise ORDER_NOT_FOUND.error()
    if order.gift_card_id is None:
        raise NOTHING_TO_RESTORE.error()
    if order.status is OrderStatus.PENDING_PAYMENT:
        raise RESTORE_UNPAID.error()
    available = await _outstanding(ctx.db, order.id) - await _pending(ctx.db, order.id)
    if available <= 0:
        raise NOTHING_TO_RESTORE.error()
    if body.amount_minor > available:
        raise RESTORE_TOO_LARGE.error(available=with_symbol(available, order.currency))
    restore = GiftCardRestore(
        id=uuid7(),
        order_id=order.id,
        gift_card_id=order.gift_card_id,
        amount_minor=body.amount_minor,
        reason=body.reason,
        status=GiftCardRestoreStatus.REQUESTED,
        requested_by_id=ctx.actor_id,
    )
    ctx.db.add(restore)
    await ctx.db.flush()
    _restore_audit(ctx, restore, "requested")
    await ctx.db.commit()
    return await order_view(ctx, order.id)


async def _lock_restore(ctx: Ctx, restore_id: uuid.UUID) -> GiftCardRestore:
    restore = await ctx.db.scalar(
        select(GiftCardRestore).where(GiftCardRestore.id == restore_id).with_for_update()
    )
    if restore is None:
        raise RESTORE_NOT_FOUND.error()
    if restore.status is not GiftCardRestoreStatus.REQUESTED:
        raise RESTORE_STATE.error()
    return restore


async def approve_restore(ctx: Ctx, restore_id: uuid.UUID, note: str | None) -> OrderGiftCardOut:
    """A second admin approves: the amount goes back on the card at once, and an expired card
    stays usable for RESTORED_VALIDITY. Commits."""
    restore = await _lock_restore(ctx, restore_id)
    if restore.requested_by_id == ctx.actor_id:
        log.warning(
            "security.four_eyes_refused",
            user_id=str(ctx.actor_id),
            gift_card_restore=str(restore.id),
        )
        raise FOUR_EYES.error()
    card = await lock_card(ctx.db, restore.gift_card_id)
    if card is None:
        raise GIFT_CARD_NOT_FOUND.error()
    available = await _outstanding(ctx.db, restore.order_id) - await _pending(
        ctx.db, restore.order_id, excluding=restore.id
    )
    if restore.amount_minor > available:
        raise RESTORE_TOO_LARGE.error(available=with_symbol(max(available, 0), card.currency))
    now = datetime.now(UTC)
    card.balance_minor += restore.amount_minor
    card.expires_at = max(card.expires_at, now + RESTORED_VALIDITY)
    restore.status = GiftCardRestoreStatus.APPROVED
    restore.decided_by_id = ctx.actor_id
    restore.decided_at = now
    restore.decision_note = None if note is None else note.strip()[:300] or None
    ctx.db.add(
        _entry(
            card,
            GiftCardEntryKind.RESTORED,
            restore.amount_minor,
            _Source(order_id=restore.order_id, actor_id=ctx.actor_id, note=restore.reason),
        )
    )
    _restore_audit(ctx, restore, "approved")
    await ctx.db.commit()
    return await order_view(ctx, restore.order_id)


async def reject_restore(ctx: Ctx, restore_id: uuid.UUID, note: str) -> OrderGiftCardOut:
    """A second admin declines; the card is untouched. Commits."""
    restore = await _lock_restore(ctx, restore_id)
    # Every decision is four-eyed (the database refuses otherwise), rejections included.
    if restore.requested_by_id == ctx.actor_id:
        raise FOUR_EYES.error()
    restore.status = GiftCardRestoreStatus.REJECTED
    restore.decided_by_id = ctx.actor_id
    restore.decided_at = datetime.now(UTC)
    restore.decision_note = note.strip()[:300]
    _restore_audit(ctx, restore, "rejected")
    await ctx.db.commit()
    return await order_view(ctx, restore.order_id)
