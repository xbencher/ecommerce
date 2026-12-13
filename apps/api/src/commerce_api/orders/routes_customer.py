"""The customer's order page: progress, proofs to approve, tracking and the tax invoice.

Reached as the order's owner, or through the signed link in an order email (see deps)."""

import uuid
from datetime import UTC, datetime
from enum import Enum
from typing import Annotated, Final

from fastapi import APIRouter, Depends, Path, Response, status

from commerce_api.auth.deps import Res
from commerce_api.auth.routes_common import ERROR, Responses
from commerce_api.db.models import Order
from commerce_api.orders import access, reviews, views
from commerce_api.orders.deps import (
    OrderDecider,
    OrderId,
    OrderReader,
    Viewer,
    documents_limit,
    link_exchange_limit,
)
from commerce_api.orders.documents import invoice_filename, invoice_for
from commerce_api.orders.problems import ORDER_NOT_FOUND
from commerce_api.orders.schemas import (
    CustomerDecisionIn,
    CustomerOrderOut,
    OrderLinkIn,
    OrderLinkOut,
)

router = APIRouter()

_TAGS: Final[list[str | Enum]] = ["orders"]
ERRORS: Final[Responses] = {
    status.HTTP_401_UNAUTHORIZED: ERROR,
    status.HTTP_404_NOT_FOUND: ERROR,
    status.HTTP_409_CONFLICT: ERROR,
    status.HTTP_422_UNPROCESSABLE_CONTENT: ERROR,
    status.HTTP_429_TOO_MANY_REQUESTS: ERROR,
}
_PDF: Final[Responses] = {
    status.HTTP_200_OK: {"content": {"application/pdf": {}}, "description": "The tax invoice"},
    **ERRORS,
}

ReviewId = Annotated[uuid.UUID, Path()]


async def _order(viewer: Viewer, order_id: uuid.UUID) -> Order:
    """The order again, fresh from the database (access was proven by the dependency)."""
    order = await viewer.db.get(Order, order_id, populate_existing=True)
    if order is None:
        raise ORDER_NOT_FOUND.error()
    return order


async def _page(viewer: Viewer, order_id: uuid.UUID) -> CustomerOrderOut:
    order = await _order(viewer, order_id)
    return await views.customer_order(viewer.db, viewer.resources.uploads, order)


def _decision(
    viewer: Viewer, order_id: uuid.UUID, body: CustomerDecisionIn
) -> reviews.CustomerDecision:
    return reviews.CustomerDecision(
        order_id=order_id, revision=body.revision, meta=viewer.meta, message=body.message
    )


@router.post(
    "/orders/link",
    tags=_TAGS,
    responses=ERRORS,
    dependencies=[Depends(link_exchange_limit)],
    summary="Check an order-email link; the storefront then keeps it in a cookie for that order",
)
async def open_link(body: OrderLinkIn, resources: Res) -> OrderLinkOut:
    secret = resources.settings.ORDER_LINK_SECRET.get_secret_value().encode()
    order_id = access.verify(secret, body.token, datetime.now(UTC))
    if order_id is None:
        raise ORDER_NOT_FOUND.error()
    return OrderLinkOut(order_id=order_id)


@router.get("/orders/{order_id:uuid}", tags=_TAGS, responses=ERRORS, summary="The order page")
async def get_order(order_id: OrderId, viewer: OrderReader) -> CustomerOrderOut:
    return await _page(viewer, order_id)


@router.post(
    "/orders/{order_id:uuid}/designs/{review_id}/approve",
    tags=_TAGS,
    responses=ERRORS,
    summary="Approve the proof; production starts when every design is approved",
)
async def approve_proof(
    order_id: OrderId, review_id: ReviewId, body: CustomerDecisionIn, viewer: OrderDecider
) -> CustomerOrderOut:
    await reviews.approve(viewer.db, review_id, _decision(viewer, order_id, body))
    return await _page(viewer, order_id)


@router.post(
    "/orders/{order_id:uuid}/designs/{review_id}/changes",
    tags=_TAGS,
    responses=ERRORS,
    summary="Ask the atelier to change the design",
)
async def request_changes(
    order_id: OrderId, review_id: ReviewId, body: CustomerDecisionIn, viewer: OrderDecider
) -> CustomerOrderOut:
    await reviews.request_changes(viewer.db, review_id, _decision(viewer, order_id, body))
    return await _page(viewer, order_id)


@router.get(
    "/orders/{order_id:uuid}/invoice",
    tags=_TAGS,
    responses=_PDF,
    response_class=Response,
    dependencies=[Depends(documents_limit)],
    summary="The tax invoice as PDF, once the order has shipped",
)
async def order_invoice(order_id: OrderId, viewer: OrderReader) -> Response:
    order = await _order(viewer, order_id)
    invoice, body = await invoice_for(viewer.db, order, viewer.resources.settings)
    return Response(
        body,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{invoice_filename(invoice)}"',
            "Cache-Control": "private, no-store",
        },
    )
