"""Design review and proof approval (ADR 0016).

    awaiting_review --send proof--> proof_sent --customer approves--> approved
          ^                            |
          +----- changes_requested <---+ (customer asks for changes; atelier sends a revision)
    awaiting_review / changes_requested / proof_sent --reject--> rejected

The worker draws the proof as soon as the order is paid; the atelier can send it only once it
exists. Each send raises the revision, and the customer's decision names the revision they
saw, so an answer to an old proof can never approve a newer one. When every customised line
is approved, production starts by itself (if the material is in stock).
"""

import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from commerce_api.audit import AuditEvent, RequestMeta, record
from commerce_api.db.enums import DesignReviewAction, DesignReviewStatus, OrderStatus, ReviewParty
from commerce_api.db.ids import uuid7
from commerce_api.db.models import DesignReview, DesignReviewEvent, Order, OrderItem
from commerce_api.notifications import outbox
from commerce_api.notifications.messages import DesignRejected, OrderRef, ProofReady, Template
from commerce_api.orders.operations import order_ref, start_production_if_ready
from commerce_api.orders.problems import (
    NOTE_REQUIRED,
    PROOF_NOT_READY,
    REVIEW_NOT_FOUND,
    REVIEW_STATE,
)

S = DesignReviewStatus
_REVIEWABLE = frozenset({S.AWAITING_REVIEW, S.CHANGES_REQUESTED})
_REJECTABLE = frozenset({S.AWAITING_REVIEW, S.CHANGES_REQUESTED, S.PROOF_SENT})


@dataclass(frozen=True, slots=True)
class Locked:
    review: DesignReview
    order: Order
    item: OrderItem


async def _lock(
    db: AsyncSession, review_id: uuid.UUID, order_id: uuid.UUID | None = None
) -> Locked:
    """Locks the order first, then the review (the same order every writer uses)."""
    found = await db.scalar(select(DesignReview.order_id).where(DesignReview.id == review_id))
    if found is None or (order_id is not None and found != order_id):
        raise REVIEW_NOT_FOUND.error()
    order = await db.scalar(select(Order).where(Order.id == found).with_for_update())
    review = await db.scalar(
        select(DesignReview).where(DesignReview.id == review_id).with_for_update()
    )
    item = None if review is None else await db.get(OrderItem, review.order_item_id)
    if order is None or review is None or item is None:
        raise REVIEW_NOT_FOUND.error()
    if order.status is not OrderStatus.DESIGN_REVIEW:
        raise REVIEW_STATE.error()
    return Locked(review=review, order=order, item=item)


@dataclass(frozen=True, slots=True)
class By:
    """Who wrote a review entry, and what they said."""

    party: ReviewParty
    actor_id: uuid.UUID | None = None
    message: str | None = None


def _event(db: AsyncSession, review: DesignReview, action: DesignReviewAction, by: By) -> None:
    db.add(
        DesignReviewEvent(
            id=uuid7(),
            review_id=review.id,
            party=by.party,
            action=action,
            actor_user_id=by.actor_id,
            proof_revision=review.proof_revision,
            message=None if by.message is None else by.message.strip()[:1000] or None,
        )
    )


def _audit(
    db: AsyncSession, meta: RequestMeta, locked: Locked, action: str, actor: uuid.UUID | None
) -> None:
    record(
        db,
        meta,
        AuditEvent(
            action=f"design_review.{action}",
            entity_type="design_review",
            entity_id=locked.review.id,
            actor_user_id=actor,
            after={"status": locked.review.status.value, "revision": locked.review.proof_revision},
        ),
    )


@dataclass(frozen=True, slots=True)
class StaffAction:
    actor_id: uuid.UUID
    meta: RequestMeta
    expected: DesignReviewStatus
    message: str | None = None


def _expect(locked: Locked, expected: DesignReviewStatus, allowed: frozenset[S]) -> None:
    if locked.review.status is not expected or expected not in allowed:
        raise REVIEW_STATE.error()


async def send_proof(db: AsyncSession, review_id: uuid.UUID, action: StaffAction) -> None:
    """The atelier sends the (latest) proof to the customer. Commits."""
    locked = await _lock(db, review_id)
    _expect(locked, action.expected, _REVIEWABLE)
    review = locked.review
    if review.proof_key is None:
        raise PROOF_NOT_READY.error()
    review.status = S.PROOF_SENT
    review.proof_revision += 1
    _event(
        db,
        review,
        DesignReviewAction.PROOF_SENT,
        By(ReviewParty.ATELIER, action.actor_id, action.message),
    )
    await outbox.enqueue(
        db,
        Template.PROOF_READY,
        locked.order.email,
        ProofReady(
            **OrderRef.model_validate(order_ref(locked.order)).model_dump(),
            piece=locked.item.product_name[:120],
            revision=review.proof_revision,
            message=(action.message or "").strip()[:1000] or None,
        ),
        dedupe_key=f"proof_ready:{review.id}:{review.proof_revision}",
    )
    _audit(db, action.meta, locked, "proof_sent", action.actor_id)
    await db.commit()


async def reject(db: AsyncSession, review_id: uuid.UUID, action: StaffAction) -> None:
    """The atelier cannot make this design. The customer is told why; the order stays in
    review until staff cancel and refund it. Commits."""
    locked = await _lock(db, review_id)
    _expect(locked, action.expected, _REJECTABLE)
    message = (action.message or "").strip()
    if not message:
        raise REVIEW_STATE.error()
    locked.review.status = S.REJECTED
    _event(
        db,
        locked.review,
        DesignReviewAction.REJECTED,
        By(ReviewParty.ATELIER, action.actor_id, message),
    )
    await outbox.enqueue(
        db,
        Template.DESIGN_REJECTED,
        locked.order.email,
        DesignRejected(
            **OrderRef.model_validate(order_ref(locked.order)).model_dump(),
            piece=locked.item.product_name[:120],
            message=message[:1000],
        ),
        dedupe_key=f"design_rejected:{locked.review.id}",
    )
    _audit(db, action.meta, locked, "rejected", action.actor_id)
    await db.commit()


async def message(db: AsyncSession, review_id: uuid.UUID, action: StaffAction) -> None:
    """A note to the customer without changing the review's state. Commits."""
    locked = await _lock(db, review_id)
    if locked.review.status is not action.expected:
        raise REVIEW_STATE.error()
    text = (action.message or "").strip()
    if not text:
        raise REVIEW_STATE.error()
    _event(
        db,
        locked.review,
        DesignReviewAction.MESSAGE,
        By(ReviewParty.ATELIER, action.actor_id, text),
    )
    _audit(db, action.meta, locked, "message", action.actor_id)
    await db.commit()


async def redraw(db: AsyncSession, review_id: uuid.UUID, action: StaffAction) -> None:
    """Asks the worker to draw the proof (and print file) again, e.g. after a failure."""
    locked = await _lock(db, review_id)
    if locked.review.status is not action.expected or action.expected is S.REJECTED:
        raise REVIEW_STATE.error()
    review = locked.review
    review.proof_key = None if review.status in _REVIEWABLE else review.proof_key
    review.print_file_key = None
    review.render_error = None
    _audit(db, action.meta, locked, "redraw", action.actor_id)
    await db.commit()


# ---------------------------------------------------------------- the customer


@dataclass(frozen=True, slots=True)
class CustomerDecision:
    order_id: uuid.UUID
    # The proof revision the customer was looking at.
    revision: int
    meta: RequestMeta
    message: str | None = None


async def _customer_lock(
    db: AsyncSession, review_id: uuid.UUID, decision: CustomerDecision
) -> Locked:
    locked = await _lock(db, review_id, decision.order_id)
    review = locked.review
    if review.status is not S.PROOF_SENT or review.proof_revision != decision.revision:
        raise REVIEW_STATE.error()
    return locked


async def approve(db: AsyncSession, review_id: uuid.UUID, decision: CustomerDecision) -> None:
    """The customer approves the proof they saw. Commits."""
    locked = await _customer_lock(db, review_id, decision)
    locked.review.status = S.APPROVED
    _event(db, locked.review, DesignReviewAction.APPROVED, By(ReviewParty.CUSTOMER))
    _audit(db, decision.meta, locked, "approved", locked.order.user_id)
    await db.flush()
    await start_production_if_ready(db, locked.order.id)
    await db.commit()


async def request_changes(
    db: AsyncSession, review_id: uuid.UUID, decision: CustomerDecision
) -> None:
    """The customer asks the atelier to change something. Commits."""
    text = (decision.message or "").strip()
    if not text:
        raise NOTE_REQUIRED.error()
    locked = await _customer_lock(db, review_id, decision)
    locked.review.status = S.CHANGES_REQUESTED
    _event(
        db,
        locked.review,
        DesignReviewAction.CHANGES_REQUESTED,
        By(ReviewParty.CUSTOMER, message=text),
    )
    _audit(db, decision.meta, locked, "changes_requested", locked.order.user_id)
    await db.commit()
