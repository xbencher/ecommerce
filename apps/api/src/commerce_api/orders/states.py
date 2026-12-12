"""The order state machine (ADR 0016). Pure: no I/O, so every rule is unit-tested directly.

    pending_payment -> paid -> design_review -> in_production -> quality_check -> shipped
                                                                                -> delivered
    plus cancelled, returned and refunded.

Some moves belong to the system alone: payment (paid), the start of design review when a paid
order holds a customised piece, and "refunded" once refunds cover the payment. Production
starts by itself once the customer has approved every proof; staff can start it by hand only
when that is already true (for example after more material arrived). Staff make the rest,
each behind its own permission. An order whose pieces are all ready stock skips production
and goes straight to quality check.
"""

from dataclasses import dataclass
from typing import Final, Literal

from commerce_api.db.enums import OrderStatus as S

Actor = Literal["system", "staff"]


@dataclass(frozen=True, slots=True)
class OrderShape:
    """What the order contains, which decides the route it takes."""

    customised: bool
    made_to_order: bool
    # Every customised piece has a proof the customer approved.
    proofs_approved: bool = False


@dataclass(frozen=True, slots=True)
class Move:
    source: S
    target: S
    actor: Actor
    # The permission a member of staff needs (None for system moves).
    permission: str | None = None
    note_required: bool = False


MOVES: Final[tuple[Move, ...]] = (
    Move(S.PENDING_PAYMENT, S.PAID, "system"),
    Move(S.PENDING_PAYMENT, S.CANCELLED, "system"),
    Move(S.PAID, S.DESIGN_REVIEW, "system"),
    Move(S.DESIGN_REVIEW, S.IN_PRODUCTION, "system"),
    # When approval could not start production by itself (e.g. materials were short).
    Move(S.DESIGN_REVIEW, S.IN_PRODUCTION, "staff", "orders:update_status"),
    Move(S.PAID, S.IN_PRODUCTION, "staff", "orders:update_status"),
    Move(S.PAID, S.QUALITY_CHECK, "staff", "orders:update_status"),
    Move(S.IN_PRODUCTION, S.QUALITY_CHECK, "staff", "orders:update_status"),
    # A piece that fails inspection goes back to the workshop.
    Move(S.QUALITY_CHECK, S.IN_PRODUCTION, "staff", "orders:update_status", note_required=True),
    Move(S.QUALITY_CHECK, S.SHIPPED, "staff", "shipping:manage"),
    Move(S.SHIPPED, S.DELIVERED, "staff", "shipping:manage"),
    Move(S.DELIVERED, S.RETURNED, "staff", "returns:manage", note_required=True),
    *(
        Move(source, S.CANCELLED, "staff", "orders:cancel", note_required=True)
        for source in (S.PAID, S.DESIGN_REVIEW, S.IN_PRODUCTION, S.QUALITY_CHECK)
    ),
    Move(S.CANCELLED, S.REFUNDED, "system"),
    Move(S.RETURNED, S.REFUNDED, "system"),
)

_BY_PAIR: Final = {(move.source, move.target, move.actor): move for move in MOVES}

# States in which the customer has paid and the atelier has not yet handed the parcel over.
OPEN: Final = frozenset({S.PAID, S.DESIGN_REVIEW, S.IN_PRODUCTION, S.QUALITY_CHECK})
# States from which no further move is possible.
FINAL: Final = frozenset({S.REFUNDED})


def find(source: S, target: S, actor: Actor) -> Move | None:
    return _BY_PAIR.get((source, target, actor))


def fits(move: Move, shape: OrderShape) -> bool:
    """Shape rules on top of the graph: customised pieces must pass design review, made-to-order
    pieces must be produced, and ready-stock orders skip production."""
    if move.source is S.PAID and move.target is S.IN_PRODUCTION:
        return shape.made_to_order and not shape.customised
    if move.source is S.PAID and move.target is S.QUALITY_CHECK:
        return not shape.made_to_order and not shape.customised
    if move.source is S.PAID and move.target is S.DESIGN_REVIEW:
        return shape.customised
    if move.source is S.DESIGN_REVIEW and move.target is S.IN_PRODUCTION:
        return shape.proofs_approved
    return True


def after_payment(shape: OrderShape) -> S | None:
    """Where a newly paid order goes by itself, if anywhere."""
    return S.DESIGN_REVIEW if shape.customised else None


def staff_moves(source: S, shape: OrderShape, permissions: frozenset[str]) -> list[Move]:
    """The moves this member of staff can make from here, for the admin's action buttons."""
    return [
        move
        for move in MOVES
        if move.source is source
        and move.actor == "staff"
        and move.permission in permissions
        and fits(move, shape)
    ]
