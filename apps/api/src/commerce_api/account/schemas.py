import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from commerce_api.catalog.public_schemas import ProductCard
from commerce_api.checkout.schemas import AddressIn
from commerce_api.db.enums import OrderStatus, ReviewStatus

Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
Instructions = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)
]
Rating = Annotated[int, Field(ge=1, le=5)]
ReviewTitle = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
ReviewBody = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=10, max_length=5000)
]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


# ---------------------------------------------------------------- orders


class OrderSummary(_Strict):
    id: uuid.UUID
    number: int
    status: OrderStatus
    placed_at: datetime | None
    created_at: datetime
    currency: str
    total_minor: int
    item_count: int
    # Up to three product names, for the list ("Silk bandana, Cashmere muffler and 2 more").
    item_names: list[str]


class OrderHistory(_Strict):
    orders: list[OrderSummary]
    next_cursor: str | None


# ---------------------------------------------------------------- addresses


class SavedAddressIn(AddressIn):
    """A checkout address plus what makes it reusable. Validated exactly as at checkout, so a
    saved address is always one checkout accepts."""

    label: Label | None = None
    delivery_instructions: Instructions | None = None
    default_shipping: bool = False
    default_billing: bool = False


class SavedAddress(_Strict):
    id: uuid.UUID
    label: str | None
    full_name: str
    phone: str
    line1: str
    line2: str | None
    landmark: str | None
    city: str
    state: str
    # Null only for an address whose state is no longer a GST state code (it cannot be used
    # at checkout until edited).
    state_code: str | None
    postal_code: str
    country_code: str
    delivery_instructions: str | None
    default_shipping: bool
    default_billing: bool
    updated_at: datetime


# ---------------------------------------------------------------- wishlist


class Wishlist(_Strict):
    # Newest first; pieces no longer on sale are left out.
    products: list[ProductCard]


class WishlistState(_Strict):
    saved: bool


# ---------------------------------------------------------------- reviews


class ReviewIn(_Strict):
    rating: Rating
    title: ReviewTitle
    body: ReviewBody


class NewReview(ReviewIn):
    product_id: uuid.UUID


class MyReview(_Strict):
    id: uuid.UUID
    product_id: uuid.UUID
    product_name: str
    # Null when the piece is no longer on sale.
    product_path: str | None
    rating: int
    title: str
    body: str
    status: ReviewStatus
    created_at: datetime
    updated_at: datetime


class ReviewOverview(_Strict):
    reviews: list[MyReview]
    # Pieces delivered to this customer that they have not reviewed yet.
    to_review: list[ProductCard]


class PublicReview(_Strict):
    id: uuid.UUID
    # First name and last initial ("Asha R."); never the full name or email.
    author: str
    verified_purchase: bool
    rating: int
    title: str
    body: str
    created_at: datetime


class RatingBreakdown(_Strict):
    average: float
    count: int
    # Index 0 is one star, index 4 five stars.
    stars: list[int]


class ProductReviews(_Strict):
    summary: RatingBreakdown | None
    reviews: list[PublicReview]
    page: int
    pages: int


class AdminReview(_Strict):
    id: uuid.UUID
    product_id: uuid.UUID
    product_name: str
    author_name: str
    author_email: str
    verified_purchase: bool
    rating: int
    title: str
    body: str
    status: ReviewStatus
    created_at: datetime
    updated_at: datetime


class AdminReviewPage(_Strict):
    reviews: list[AdminReview]
    next_cursor: str | None


class ReviewDecision(_Strict):
    status: Literal[ReviewStatus.APPROVED, ReviewStatus.REJECTED]
    # The status the moderator was looking at: a review edited since is refused (409).
    expected_updated_at: datetime
