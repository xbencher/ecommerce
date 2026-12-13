"""Admin gift cards: issue, find, review a card's ledger, cancel and re-enable; and the gift
card side of an order, where a refund to the card is asked by one admin and approved by another.

The shopper's side (adding a code to the bag) lives with the cart routes.
"""

import uuid
from enum import Enum
from typing import Annotated, Final

from fastapi import APIRouter, Depends, Path, Query, status

from commerce_api.auth.deps import admin_ip_allowed
from commerce_api.backoffice import ERRORS, GiftCardsManage
from commerce_api.giftcards import service
from commerce_api.giftcards.schemas import (
    GiftCardDetail,
    GiftCardFilters,
    GiftCardIssued,
    GiftCardIssueIn,
    GiftCardPage,
    GiftCardRestoreIn,
    OrderGiftCardOut,
)
from commerce_api.orders.deps import OrderId, OrdersRead, RefundsApprove, RefundsInitiate
from commerce_api.orders.schemas import RefundDecisionIn, RefundRejectIn

router = APIRouter(prefix="/admin", dependencies=[Depends(admin_ip_allowed)])

_CARDS: Final[list[str | Enum]] = ["admin-gift-cards"]
CardId = Annotated[uuid.UUID, Path()]
RestoreId = Annotated[uuid.UUID, Path()]


@router.get("/gift-cards", tags=_CARDS, responses=ERRORS, summary="Gift cards, newest first")
async def list_gift_cards(
    ctx: GiftCardsManage, filters: Annotated[GiftCardFilters, Query()]
) -> GiftCardPage:
    return await service.list_cards(ctx.db, filters)


@router.post(
    "/gift-cards",
    tags=_CARDS,
    responses=ERRORS,
    status_code=status.HTTP_201_CREATED,
    summary="Issue a gift card; its code is returned once and never stored",
)
async def issue_gift_card(body: GiftCardIssueIn, ctx: GiftCardsManage) -> GiftCardIssued:
    return await service.issue(ctx, body)


@router.get(
    "/gift-cards/{card_id}", tags=_CARDS, responses=ERRORS, summary="A gift card and its ledger"
)
async def gift_card(card_id: CardId, ctx: GiftCardsManage) -> GiftCardDetail:
    return await service.detail(ctx.db, card_id)


@router.post(
    "/gift-cards/{card_id}/disable",
    tags=_CARDS,
    responses=ERRORS,
    summary="Cancel a gift card: it can no longer be added to a bag",
)
async def disable_gift_card(card_id: CardId, ctx: GiftCardsManage) -> GiftCardDetail:
    return await service.set_disabled(ctx, card_id, disabled=True)


@router.post(
    "/gift-cards/{card_id}/enable",
    tags=_CARDS,
    responses=ERRORS,
    summary="Re-enable a cancelled gift card",
)
async def enable_gift_card(card_id: CardId, ctx: GiftCardsManage) -> GiftCardDetail:
    return await service.set_disabled(ctx, card_id, disabled=False)


@router.get(
    "/orders/{order_id}/gift-card",
    tags=_CARDS,
    responses=ERRORS,
    summary="What an order paid by gift card, and its refunds to the card",
)
async def order_gift_card(order_id: OrderId, ctx: OrdersRead) -> OrderGiftCardOut:
    return await service.order_view(ctx, order_id)


@router.post(
    "/orders/{order_id}/gift-card/restores",
    tags=_CARDS,
    responses=ERRORS,
    status_code=status.HTTP_201_CREATED,
    summary="Ask for part of the gift card payment to go back to the card (four eyes)",
)
async def request_gift_card_restore(
    order_id: OrderId, body: GiftCardRestoreIn, ctx: RefundsInitiate
) -> OrderGiftCardOut:
    return await service.request_restore(ctx, order_id, body)


@router.post(
    "/gift-card-restores/{restore_id}/approve",
    tags=_CARDS,
    responses=ERRORS,
    summary="Approve someone else's refund to a gift card; the card is credited at once",
)
async def approve_gift_card_restore(
    restore_id: RestoreId, body: RefundDecisionIn, ctx: RefundsApprove
) -> OrderGiftCardOut:
    return await service.approve_restore(ctx, restore_id, body.note)


@router.post(
    "/gift-card-restores/{restore_id}/reject",
    tags=_CARDS,
    responses=ERRORS,
    summary="Decline someone else's refund to a gift card",
)
async def reject_gift_card_restore(
    restore_id: RestoreId, body: RefundRejectIn, ctx: RefundsApprove
) -> OrderGiftCardOut:
    return await service.reject_restore(ctx, restore_id, body.note)
