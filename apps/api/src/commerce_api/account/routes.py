"""Account routes: the signed-in customer's own data under /account, the public review list,
and review moderation under /admin/reviews."""

import uuid
from enum import Enum
from typing import Annotated, Final

from fastapi import APIRouter, Depends, Path, Query, Response, status

from commerce_api.account import addresses, orders, reviews, wishlist
from commerce_api.account.deps import (
    ReviewsModerate,
    ReviewsRead,
    ReviewWriter,
    ShopperRead,
    ShopperWrite,
)
from commerce_api.account.schemas import (
    AdminReviewPage,
    NewReview,
    OrderHistory,
    ProductReviews,
    ReviewDecision,
    ReviewIn,
    ReviewOverview,
    SavedAddress,
    SavedAddressIn,
    Wishlist,
    WishlistState,
)
from commerce_api.auth.deps import Db, Res, admin_ip_allowed
from commerce_api.auth.routes_common import ERROR, Responses
from commerce_api.catalog.deps import public_read
from commerce_api.db.enums import ReviewStatus

account = APIRouter(prefix="/account")
public = APIRouter(prefix="/catalog", dependencies=[Depends(public_read)])
admin = APIRouter(prefix="/admin/reviews", dependencies=[Depends(admin_ip_allowed)])

_ACCOUNT: Final[list[str | Enum]] = ["account"]
_REVIEWS: Final[list[str | Enum]] = ["reviews"]
_NO_CONTENT: Final = status.HTTP_204_NO_CONTENT
ERRORS: Final[Responses] = {
    status.HTTP_401_UNAUTHORIZED: ERROR,
    status.HTTP_403_FORBIDDEN: ERROR,
    status.HTTP_404_NOT_FOUND: ERROR,
    status.HTTP_409_CONFLICT: ERROR,
    status.HTTP_422_UNPROCESSABLE_CONTENT: ERROR,
    status.HTTP_429_TOO_MANY_REQUESTS: ERROR,
}
_PUBLIC_ERRORS: Final[Responses] = {
    status.HTTP_404_NOT_FOUND: ERROR,
    status.HTTP_422_UNPROCESSABLE_CONTENT: ERROR,
    status.HTTP_429_TOO_MANY_REQUESTS: ERROR,
}

AddressId = Annotated[uuid.UUID, Path()]
ProductId = Annotated[uuid.UUID, Path()]
ReviewId = Annotated[uuid.UUID, Path()]
CursorQuery = Annotated[str | None, Query(max_length=200)]


# ---------------------------------------------------------------- orders


@account.get("/orders", tags=_ACCOUNT, responses=ERRORS, summary="Your orders, newest first")
async def order_history(shopper: ShopperRead, cursor: CursorQuery = None) -> OrderHistory:
    return await orders.order_history(shopper.db, shopper.user_id, cursor)


# ---------------------------------------------------------------- addresses


@account.get("/addresses", tags=_ACCOUNT, responses=ERRORS, summary="Your saved addresses")
async def list_addresses(shopper: ShopperRead) -> list[SavedAddress]:
    return await addresses.list_addresses(shopper)


@account.post(
    "/addresses",
    tags=_ACCOUNT,
    responses=ERRORS,
    status_code=status.HTTP_201_CREATED,
    summary="Save an address",
)
async def add_address(body: SavedAddressIn, shopper: ShopperWrite) -> SavedAddress:
    return await addresses.add_address(shopper, body)


@account.put("/addresses/{address_id}", tags=_ACCOUNT, responses=ERRORS, summary="Edit an address")
async def update_address(
    address_id: AddressId, body: SavedAddressIn, shopper: ShopperWrite
) -> SavedAddress:
    return await addresses.update_address(shopper, address_id, body)


@account.delete(
    "/addresses/{address_id}",
    tags=_ACCOUNT,
    responses=ERRORS,
    status_code=_NO_CONTENT,
    summary="Remove an address",
)
async def remove_address(address_id: AddressId, shopper: ShopperWrite) -> Response:
    await addresses.remove_address(shopper, address_id)
    return Response(status_code=_NO_CONTENT)


# ---------------------------------------------------------------- wishlist


@account.get("/wishlist", tags=_ACCOUNT, responses=ERRORS, summary="Your wishlist")
async def get_wishlist(shopper: ShopperRead) -> Wishlist:
    return await wishlist.wishlist(shopper)


@account.get(
    "/wishlist/{product_id}", tags=_ACCOUNT, responses=ERRORS, summary="Whether a piece is saved"
)
async def wishlist_state(product_id: ProductId, shopper: ShopperRead) -> WishlistState:
    return await wishlist.is_saved(shopper, product_id)


@account.put(
    "/wishlist/{product_id}",
    tags=_ACCOUNT,
    responses=ERRORS,
    status_code=_NO_CONTENT,
    summary="Save a piece (saving twice is fine)",
)
async def save_to_wishlist(product_id: ProductId, shopper: ShopperWrite) -> Response:
    await wishlist.save(shopper, product_id)
    return Response(status_code=_NO_CONTENT)


@account.delete(
    "/wishlist/{product_id}",
    tags=_ACCOUNT,
    responses=ERRORS,
    status_code=_NO_CONTENT,
    summary="Remove a piece",
)
async def remove_from_wishlist(product_id: ProductId, shopper: ShopperWrite) -> Response:
    await wishlist.remove(shopper, product_id)
    return Response(status_code=_NO_CONTENT)


# ---------------------------------------------------------------- reviews


@account.get(
    "/reviews", tags=_ACCOUNT, responses=ERRORS, summary="Your reviews, and pieces to review"
)
async def my_reviews(shopper: ShopperRead) -> ReviewOverview:
    return await reviews.overview(shopper)


@account.post(
    "/reviews",
    tags=_ACCOUNT,
    responses=ERRORS,
    status_code=_NO_CONTENT,
    summary="Review a piece you received (shown once approved)",
)
async def write_review(body: NewReview, shopper: ReviewWriter) -> Response:
    await reviews.create(shopper, body)
    return Response(status_code=_NO_CONTENT)


@account.put(
    "/reviews/{review_id}",
    tags=_ACCOUNT,
    responses=ERRORS,
    status_code=_NO_CONTENT,
    summary="Edit your review (it is checked again before it is shown)",
)
async def edit_review(review_id: ReviewId, body: ReviewIn, shopper: ReviewWriter) -> Response:
    await reviews.edit(shopper, review_id, body)
    return Response(status_code=_NO_CONTENT)


@account.delete(
    "/reviews/{review_id}",
    tags=_ACCOUNT,
    responses=ERRORS,
    status_code=_NO_CONTENT,
    summary="Delete your review",
)
async def delete_review(review_id: ReviewId, shopper: ShopperWrite) -> Response:
    await reviews.remove(shopper, review_id)
    return Response(status_code=_NO_CONTENT)


@public.get(
    "/product-reviews/{product_id}",
    tags=_REVIEWS,
    responses=_PUBLIC_ERRORS,
    summary="Approved reviews of a piece, newest first",
)
async def product_reviews(
    product_id: ProductId,
    db: Db,
    resources: Res,
    page: Annotated[int, Query(ge=1, le=500)] = 1,
) -> ProductReviews:
    return await reviews.product_reviews(db, resources, product_id, page)


# ---------------------------------------------------------------- moderation


@admin.get("", tags=_REVIEWS, responses=ERRORS, summary="Reviews by status, newest first")
async def moderation_queue(
    ctx: ReviewsRead,
    review_status: Annotated[ReviewStatus, Query(alias="status")] = ReviewStatus.PENDING,
    cursor: CursorQuery = None,
) -> AdminReviewPage:
    return await reviews.moderation_queue(ctx, review_status, cursor)


@admin.put(
    "/{review_id}/status",
    tags=_REVIEWS,
    responses=ERRORS,
    status_code=_NO_CONTENT,
    summary="Approve or reject a review",
)
async def decide_review(
    review_id: ReviewId, body: ReviewDecision, ctx: ReviewsModerate
) -> Response:
    await reviews.decide(ctx, review_id, body)
    return Response(status_code=_NO_CONTENT)
