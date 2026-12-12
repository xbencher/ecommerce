"""Refunds: support asks, finance approves, the provider pays out (ADR 0016).

Four eyes: whoever requests a refund cannot approve it (checked here, and refused by the
database's `four_eyes` CHECK if code ever gets it wrong). The amount is checked against what
is left of the payment under a lock on the payment row, so two refunds can never exceed it.

Approval commits before the provider is called, so a slow provider holds no locks. The call
carries our refund id; before any retry the provider's refunds for that payment are read back
and matched by that id, so a lost reply can never lead to paying out twice. The worker retries
approved refunds that were not submitted and polls the ones still processing; webhooks usually
settle them first.
"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Final

import structlog
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from commerce_api.audit import AuditEvent, RequestMeta, record
from commerce_api.db.enums import PaymentStatus, RefundStatus
from commerce_api.db.ids import uuid7
from commerce_api.db.models import Order, Payment, Refund
from commerce_api.domain.money import with_symbol
from commerce_api.errors import ApiError
from commerce_api.notifications import outbox
from commerce_api.notifications.messages import OrderRef, RefundProcessed, Template
from commerce_api.orders.operations import Actor, captured_payment, mark_refunded, order_ref
from commerce_api.orders.problems import (
    FOUR_EYES,
    NOTHING_TO_REFUND,
    ORDER_NOT_FOUND,
    REFUND_NOT_FOUND,
    REFUND_STATE,
    REFUND_TOO_LARGE,
)
from commerce_api.payments.gateway import GatewayError, PaymentGateway, ProviderRefund

log = structlog.get_logger(__name__)

# Refunds that count against what is left of a payment.
_LIVE: Final = (
    RefundStatus.REQUESTED,
    RefundStatus.APPROVED,
    RefundStatus.PROCESSING,
    RefundStatus.SUCCEEDED,
)
_SYNC_BATCH: Final = 20
_SUBMIT_GRACE: Final = timedelta(minutes=1)


async def _committed(
    db: AsyncSession, payment_id: uuid.UUID, *, excluding: uuid.UUID | None
) -> int:
    query = select(func.coalesce(func.sum(Refund.amount_minor), 0)).where(
        Refund.payment_id == payment_id, Refund.status.in_(_LIVE)
    )
    if excluding is not None:
        query = query.where(Refund.id != excluding)
    return int(await db.scalar(query) or 0)


async def refundable(db: AsyncSession, payment: Payment) -> int:
    return payment.amount_minor - await _committed(db, payment.id, excluding=None)


def _audit(
    db: AsyncSession, meta: RequestMeta, refund: Refund, action: str, actor: uuid.UUID | None
) -> None:
    record(
        db,
        meta,
        AuditEvent(
            action=f"refund.{action}",
            entity_type="refund",
            entity_id=refund.id,
            actor_user_id=actor,
            after={"status": refund.status.value, "amount_minor": refund.amount_minor},
        ),
    )


async def request(
    db: AsyncSession, order_id: uuid.UUID, amount_minor: int, reason: str, actor: Actor
) -> Refund:
    """Support asks for a refund. Commits."""
    order = await db.scalar(select(Order).where(Order.id == order_id).with_for_update())
    if order is None:
        raise ORDER_NOT_FOUND.error()
    found = await captured_payment(db, order.id)
    if found is None or found.provider_payment_id is None:
        raise NOTHING_TO_REFUND.error()
    payment = await db.scalar(select(Payment).where(Payment.id == found.id).with_for_update())
    if payment is None:
        raise NOTHING_TO_REFUND.error()
    available = await refundable(db, payment)
    if amount_minor > available:
        raise REFUND_TOO_LARGE.error(available=with_symbol(max(available, 0), payment.currency))
    refund = Refund(
        id=uuid7(),
        payment_id=payment.id,
        order_id=order.id,
        amount_minor=amount_minor,
        currency=payment.currency,
        reason=reason.strip()[:500],
        status=RefundStatus.REQUESTED,
        requested_by_id=actor.user_id,
    )
    db.add(refund)
    _audit(db, actor.meta, refund, "requested", actor.user_id)
    await db.commit()
    return refund


async def _lock(db: AsyncSession, refund_id: uuid.UUID) -> tuple[Refund, Payment]:
    """Payment first, then refund: the same order `request` takes its locks in."""
    payment_id = await db.scalar(select(Refund.payment_id).where(Refund.id == refund_id))
    if payment_id is None:
        raise REFUND_NOT_FOUND.error()
    payment = await db.scalar(select(Payment).where(Payment.id == payment_id).with_for_update())
    refund = await db.scalar(select(Refund).where(Refund.id == refund_id).with_for_update())
    if payment is None or refund is None:
        raise REFUND_NOT_FOUND.error()
    return refund, payment


async def approve(db: AsyncSession, refund_id: uuid.UUID, note: str | None, actor: Actor) -> Refund:
    """Finance approves. Commits; the caller then submits it (`submit`)."""
    refund, payment = await _lock(db, refund_id)
    if refund.status is not RefundStatus.REQUESTED:
        raise REFUND_STATE.error()
    if refund.requested_by_id == actor.user_id:
        log.warning("security.four_eyes_refused", user_id=str(actor.user_id), refund=str(refund.id))
        raise FOUR_EYES.error()
    available = payment.amount_minor - await _committed(db, payment.id, excluding=refund.id)
    if refund.amount_minor > available:
        raise REFUND_TOO_LARGE.error(available=with_symbol(max(available, 0), payment.currency))
    refund.status = RefundStatus.APPROVED
    refund.approved_by_id = actor.user_id
    refund.decided_at = datetime.now(UTC)
    refund.decision_note = None if note is None else note.strip()[:500] or None
    _audit(db, actor.meta, refund, "approved", actor.user_id)
    await db.commit()
    return refund


async def reject(db: AsyncSession, refund_id: uuid.UUID, note: str, actor: Actor) -> Refund:
    refund, _ = await _lock(db, refund_id)
    if refund.status is not RefundStatus.REQUESTED:
        raise REFUND_STATE.error()
    refund.status = RefundStatus.REJECTED
    refund.decided_at = datetime.now(UTC)
    refund.decision_note = note.strip()[:500]
    _audit(db, actor.meta, refund, "rejected", actor.user_id)
    await db.commit()
    return refund


def _match(refunds: list[ProviderRefund], refund: Refund) -> ProviderRefund | None:
    return next((r for r in refunds if r.reference == str(refund.id)), None)


async def submit(db: AsyncSession, gateway: PaymentGateway, refund_id: uuid.UUID) -> bool:
    """Sends an approved refund to the provider (once, ever). Returns whether it was sent or
    found already sent. Commits, or rolls back and returns False if the provider is down."""
    refund, payment = await _lock(db, refund_id)
    if refund.status is not RefundStatus.APPROVED or refund.provider_refund_id is not None:
        await db.rollback()
        return refund.provider_refund_id is not None
    if payment.provider_payment_id is None:
        await db.rollback()
        return False
    try:
        sent = _match(await gateway.refunds_of(payment.provider_payment_id), refund)
        if sent is None:
            sent = await gateway.refund(
                provider_payment_id=payment.provider_payment_id,
                amount_minor=refund.amount_minor,
                reference=str(refund.id),
            )
    except GatewayError:
        log.warning("refunds.submit_deferred", refund=str(refund.id))
        await db.rollback()
        return False
    refund.provider_refund_id = sent.id
    refund.status = RefundStatus.PROCESSING
    await _apply(db, refund, payment, sent)
    await db.commit()
    return True


async def _apply(db: AsyncSession, refund: Refund, payment: Payment, sent: ProviderRefund) -> None:
    """What the provider says about a refund we track. Rows locked by the caller."""
    if sent.amount_minor != refund.amount_minor:
        log.error("refunds.amount_mismatch", refund=str(refund.id))
        return
    if sent.state == "processed" and refund.status is RefundStatus.PROCESSING:
        refund.status = RefundStatus.SUCCEEDED
        refund.processed_at = datetime.now(UTC)
        await _settle(db, refund, payment)
    elif sent.state == "failed" and refund.status is RefundStatus.PROCESSING:
        refund.status = RefundStatus.FAILED
        refund.failure_reason = "The payment provider could not process this refund."
        log.error("refunds.failed", refund=str(refund.id))


async def _settle(db: AsyncSession, refund: Refund, payment: Payment) -> None:
    refunded = int(
        await db.scalar(
            select(func.coalesce(func.sum(Refund.amount_minor), 0)).where(
                Refund.payment_id == payment.id, Refund.status == RefundStatus.SUCCEEDED
            )
        )
        or 0
    )
    payment.status = (
        PaymentStatus.REFUNDED
        if refunded >= payment.amount_minor
        else PaymentStatus.PARTIALLY_REFUNDED
    )
    order = await db.scalar(select(Order).where(Order.id == refund.order_id).with_for_update())
    if order is None:
        return
    await outbox.enqueue(
        db,
        Template.REFUND_PROCESSED,
        order.email,
        RefundProcessed(
            **OrderRef.model_validate(order_ref(order)).model_dump(),
            amount_minor=refund.amount_minor,
            currency=refund.currency,
        ),
        dedupe_key=f"refund_processed:{refund.id}",
    )
    _audit(db, RequestMeta(ip=None, user_agent=None, request_id=None), refund, "succeeded", None)
    await mark_refunded(db, order, refunded)


async def apply_provider_refund(db: AsyncSession, sent: ProviderRefund) -> None:
    """A refund webhook (signature already verified). Does not commit."""
    refund_id = await db.scalar(select(Refund.id).where(Refund.provider_refund_id == sent.id))
    if refund_id is None and sent.reference is not None:
        try:
            refund_id = uuid.UUID(sent.reference)
        except ValueError:
            refund_id = None
    if refund_id is None:
        log.warning("refunds.webhook_unknown", provider_refund=sent.id)
        return
    try:
        refund, payment = await _lock(db, refund_id)
    except ApiError:
        log.warning("refunds.webhook_unknown", provider_refund=sent.id)
        return
    if refund.provider_refund_id is None and refund.status is RefundStatus.APPROVED:
        refund.provider_refund_id = sent.id
        refund.status = RefundStatus.PROCESSING
    if refund.provider_refund_id != sent.id:
        log.error("refunds.webhook_mismatch", refund=str(refund.id))
        return
    await _apply(db, refund, payment, sent)


async def sync(db: AsyncSession, gateway: PaymentGateway, now: datetime) -> int:
    """Worker: submit approved refunds that never reached the provider, and read back the ones
    still processing. Returns how many changed. Commits each."""
    changed = 0
    approved = list(
        await db.scalars(
            select(Refund.id)
            .where(
                Refund.status == RefundStatus.APPROVED,
                Refund.provider_refund_id.is_(None),
                Refund.decided_at <= now - _SUBMIT_GRACE,
            )
            .order_by(Refund.decided_at)
            .limit(_SYNC_BATCH)
        )
    )
    for refund_id in approved:
        changed += int(await submit(db, gateway, refund_id))
    processing = list(
        await db.scalars(
            select(Refund.id)
            .where(Refund.status == RefundStatus.PROCESSING)
            .order_by(Refund.updated_at)
            .limit(_SYNC_BATCH)
        )
    )
    for refund_id in processing:
        refund, payment = await _lock(db, refund_id)
        if payment.provider_payment_id is None:
            await db.rollback()
            continue
        try:
            sent = _match(await gateway.refunds_of(payment.provider_payment_id), refund)
        except GatewayError:
            await db.rollback()
            continue
        before = refund.status
        if sent is not None:
            await _apply(db, refund, payment, sent)
        changed += int(refund.status is not before)
        await db.commit()
    return changed
