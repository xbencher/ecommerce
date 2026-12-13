"""Admin order operations: the order list and page, fulfilment moves, shipping, invoices,
the design review queue, print-ready files and refunds (four-eyes).

Every route is permission-checked; moves needing a finer permission (cancel, return) are checked
again against the move itself, so the route's permission is never the only gate.
"""

import uuid
from enum import Enum
from typing import Annotated, Final

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy import select

from commerce_api.audit import AuditEvent, record
from commerce_api.auth.deps import admin_ip_allowed
from commerce_api.auth.routes_common import ERROR, Responses
from commerce_api.catalog.common import Ctx
from commerce_api.db.models import DesignReview, Order, OrderItem, Refund
from commerce_api.orders import operations, refunds, reviews, views
from commerce_api.orders.deps import (
    DesignsRead,
    DesignsReview,
    OrderId,
    OrdersAct,
    OrdersExport,
    OrdersInvoice,
    OrdersRead,
    RefundsApprove,
    RefundsInitiate,
    ShippingManage,
)
from commerce_api.orders.documents import invoice_filename, invoice_for
from commerce_api.orders.operations import Actor, Change, Dispatch
from commerce_api.orders.problems import (
    FILE_NOT_READY,
    FILE_PURGED,
    ORDER_NOT_FOUND,
    REFUND_NOT_FOUND,
    REVIEW_NOT_FOUND,
)
from commerce_api.orders.schemas import (
    FileLinkOut,
    OrderDetail,
    OrderFilters,
    OrderPage,
    RefundDecisionIn,
    RefundFilters,
    RefundIn,
    RefundOut,
    RefundPage,
    RefundRejectIn,
    ReviewActionIn,
    ReviewFilters,
    ReviewOut,
    ReviewPage,
    ShipIn,
    StatusChangeIn,
)

router = APIRouter(prefix="/admin", dependencies=[Depends(admin_ip_allowed)])

_ORDERS: Final[list[str | Enum]] = ["admin-orders"]
_DESIGNS: Final[list[str | Enum]] = ["admin-designs"]
_REFUNDS: Final[list[str | Enum]] = ["admin-refunds"]
ERRORS: Final[Responses] = {
    status.HTTP_401_UNAUTHORIZED: ERROR,
    status.HTTP_403_FORBIDDEN: ERROR,
    status.HTTP_404_NOT_FOUND: ERROR,
    status.HTTP_409_CONFLICT: ERROR,
    status.HTTP_422_UNPROCESSABLE_CONTENT: ERROR,
    status.HTTP_429_TOO_MANY_REQUESTS: ERROR,
}
_PDF: Final[dict[int | str, dict[str, object]]] = {
    status.HTTP_200_OK: {"content": {"application/pdf": {}}, "description": "The tax invoice"},
    **ERRORS,
}


def _actor(ctx: Ctx) -> Actor:
    return Actor(user_id=ctx.actor_id, permissions=ctx.permissions, meta=ctx.meta)


async def _detail(ctx: Ctx, order_id: uuid.UUID) -> OrderDetail:
    return await views.order_detail(
        ctx.db,
        ctx.resources.uploads,
        order_id,
        viewer=ctx.actor_id,
        permissions=ctx.permissions,
    )


def _pdf(body: bytes, filename: str) -> Response:
    return Response(
        body,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "private, no-store",
        },
    )


# ---------------------------------------------------------------- orders


@router.get("/orders", tags=_ORDERS, responses=ERRORS, summary="Orders, newest first")
async def list_orders(ctx: OrdersRead, filters: Annotated[OrderFilters, Query()]) -> OrderPage:
    return await views.order_page(ctx.db, filters)


@router.get("/orders/{order_id}", tags=_ORDERS, responses=ERRORS, summary="One order in full")
async def get_order(order_id: OrderId, ctx: OrdersRead) -> OrderDetail:
    return await _detail(ctx, order_id)


@router.post(
    "/orders/{order_id}/status",
    tags=_ORDERS,
    responses=ERRORS,
    summary="Move the order to another fulfilment state (each move has its own permission)",
)
async def change_status(order_id: OrderId, body: StatusChangeIn, ctx: OrdersAct) -> OrderDetail:
    change = Change(target=body.target, expected=body.expected_status, note=body.note)
    await operations.staff_move(ctx.db, order_id, change, _actor(ctx))
    return await _detail(ctx, order_id)


@router.post(
    "/orders/{order_id}/ship",
    tags=_ORDERS,
    responses=ERRORS,
    summary="Record the dispatch, issue the tax invoice and tell the customer",
)
async def ship_order(order_id: OrderId, body: ShipIn, ctx: ShippingManage) -> OrderDetail:
    dispatch = Dispatch(
        carrier=body.carrier,
        tracking_number=body.tracking_number,
        tracking_url=None if body.tracking_url is None else str(body.tracking_url),
    )
    await operations.ship(
        ctx.db, order_id, dispatch, actor=_actor(ctx), expected=body.expected_status
    )
    return await _detail(ctx, order_id)


@router.get(
    "/orders/{order_id}/invoice",
    tags=_ORDERS,
    responses=_PDF,
    response_class=Response,
    summary="The order's tax invoice as PDF",
)
async def order_invoice(order_id: OrderId, ctx: OrdersInvoice) -> Response:
    order = await ctx.db.scalar(select(Order).where(Order.id == order_id))
    if order is None:
        raise ORDER_NOT_FOUND.error()
    invoice, body = await invoice_for(ctx.db, order, ctx.resources.settings)
    return _pdf(body, invoice_filename(invoice))


@router.post(
    "/orders/{order_id}/refunds",
    tags=_ORDERS,
    responses=ERRORS,
    status_code=status.HTTP_201_CREATED,
    summary="Request a refund; a different admin with refunds:approve must approve it",
)
async def request_refund(order_id: OrderId, body: RefundIn, ctx: RefundsInitiate) -> OrderDetail:
    await refunds.request(ctx.db, order_id, body.amount_minor, body.reason, _actor(ctx))
    return await _detail(ctx, order_id)


# ---------------------------------------------------------------- design reviews


async def _review(ctx: Ctx, review_id: uuid.UUID) -> ReviewOut:
    review = await ctx.db.scalar(select(DesignReview).where(DesignReview.id == review_id))
    if review is None:
        raise REVIEW_NOT_FOUND.error()
    out = await views.reviews_out(ctx.db, ctx.resources.uploads, [review], staff=True)
    return out[0]


def _staff_action(ctx: Ctx, body: ReviewActionIn) -> reviews.StaffAction:
    return reviews.StaffAction(
        actor_id=ctx.actor_id, meta=ctx.meta, expected=body.expected_status, message=body.message
    )


@router.get("/designs", tags=_DESIGNS, responses=ERRORS, summary="The design review queue")
async def design_queue(ctx: DesignsRead, filters: Annotated[ReviewFilters, Query()]) -> ReviewPage:
    return await views.review_queue(ctx.db, ctx.resources.uploads, filters)


@router.get("/designs/{review_id}", tags=_DESIGNS, responses=ERRORS, summary="One design")
async def get_design(review_id: uuid.UUID, ctx: DesignsRead) -> ReviewOut:
    return await _review(ctx, review_id)


@router.post(
    "/designs/{review_id}/proof",
    tags=_DESIGNS,
    responses=ERRORS,
    summary="Send the rendered proof to the customer for approval",
)
async def send_proof(review_id: uuid.UUID, body: ReviewActionIn, ctx: DesignsReview) -> ReviewOut:
    await reviews.send_proof(ctx.db, review_id, _staff_action(ctx, body))
    return await _review(ctx, review_id)


@router.post(
    "/designs/{review_id}/reject",
    tags=_DESIGNS,
    responses=ERRORS,
    summary="Reject a design that cannot be produced (the customer is told why)",
)
async def reject_design(
    review_id: uuid.UUID, body: ReviewActionIn, ctx: DesignsReview
) -> ReviewOut:
    await reviews.reject(ctx.db, review_id, _staff_action(ctx, body))
    return await _review(ctx, review_id)


@router.post(
    "/designs/{review_id}/messages",
    tags=_DESIGNS,
    responses=ERRORS,
    summary="Write to the customer about the design",
)
async def message_customer(
    review_id: uuid.UUID, body: ReviewActionIn, ctx: DesignsReview
) -> ReviewOut:
    await reviews.message(ctx.db, review_id, _staff_action(ctx, body))
    return await _review(ctx, review_id)


@router.post(
    "/designs/{review_id}/redraw",
    tags=_DESIGNS,
    responses=ERRORS,
    summary="Render the proof and print file again",
)
async def redraw_design(
    review_id: uuid.UUID, body: ReviewActionIn, ctx: DesignsReview
) -> ReviewOut:
    await reviews.redraw(ctx.db, review_id, _staff_action(ctx, body))
    return await _review(ctx, review_id)


@router.post(
    "/designs/{review_id}/print-file",
    tags=_DESIGNS,
    responses={**ERRORS, status.HTTP_410_GONE: ERROR},
    summary="A short-lived download link for the print-ready bundle (audited)",
)
async def print_file(review_id: uuid.UUID, ctx: OrdersExport) -> FileLinkOut:
    found = (
        await ctx.db.execute(
            select(DesignReview, Order.number, OrderItem.sku)
            .join(Order, Order.id == DesignReview.order_id)
            .join(OrderItem, OrderItem.id == DesignReview.order_item_id)
            .where(DesignReview.id == review_id)
        )
    ).first()
    if found is None:
        raise REVIEW_NOT_FOUND.error()
    review, number, sku = found
    if review.print_file_purged_at is not None:
        raise FILE_PURGED.error()
    if review.print_file_key is None:
        raise FILE_NOT_READY.error()
    record(
        ctx.db,
        ctx.meta,
        AuditEvent(
            action="design_review.print_file_downloaded",
            entity_type="design_review",
            entity_id=review.id,
            actor_user_id=ctx.actor_id,
            after={"revision": review.proof_revision},
        ),
    )
    await ctx.db.commit()
    storage = ctx.resources.uploads
    return FileLinkOut(
        url=storage.signed_download_url(review.print_file_key, f"order-{number}-{sku}.zip"),
        expires_in=ctx.resources.settings.UPLOAD_URL_TTL_SECONDS,
    )


# ---------------------------------------------------------------- refunds


async def _refund(ctx: Ctx, refund_id: uuid.UUID) -> RefundOut:
    refund = await ctx.db.scalar(select(Refund).where(Refund.id == refund_id))
    if refund is None:
        raise REFUND_NOT_FOUND.error()
    may_approve = "refunds:approve" in ctx.permissions
    out = await views.refunds_out(ctx.db, [refund], ctx.actor_id, may_approve=may_approve)
    return out[0]


@router.get("/refunds", tags=_REFUNDS, responses=ERRORS, summary="Refunds, awaiting decision first")
async def list_refunds(ctx: OrdersRead, filters: Annotated[RefundFilters, Query()]) -> RefundPage:
    may_approve = "refunds:approve" in ctx.permissions
    return await views.refund_page(ctx.db, filters, ctx.actor_id, may_approve=may_approve)


@router.post(
    "/refunds/{refund_id}/approve",
    tags=_REFUNDS,
    responses={**ERRORS, status.HTTP_503_SERVICE_UNAVAILABLE: ERROR},
    summary="Approve someone else's refund request and send it to the payment provider",
)
async def approve_refund(
    refund_id: uuid.UUID, body: RefundDecisionIn, ctx: RefundsApprove
) -> RefundOut:
    await refunds.approve(ctx.db, refund_id, body.note, _actor(ctx))
    gateway = ctx.resources.payments
    # Approval is committed first. If the provider is down (or unconfigured) the refund stays
    # approved and the worker's refund sync sends it later; it is never sent twice.
    if gateway is not None:
        await refunds.submit(ctx.db, gateway, refund_id)
    return await _refund(ctx, refund_id)


@router.post(
    "/refunds/{refund_id}/reject",
    tags=_REFUNDS,
    responses=ERRORS,
    summary="Reject a refund request, with the reason",
)
async def reject_refund(
    refund_id: uuid.UUID, body: RefundRejectIn, ctx: RefundsApprove
) -> RefundOut:
    await refunds.reject(ctx.db, refund_id, body.note, _actor(ctx))
    return await _refund(ctx, refund_id)
