"""Product reviews (ADR 0018).

- Only a customer who has received the piece may review it (verified purchase), once per piece.
- Every new or edited review waits for a moderator; only approved reviews are public.
- Text goes through the same abuse filter as custom lettering before it is stored.
- The public list shows a first name and last initial, never the full name or email.
"""

import math
import uuid
from typing import Final

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from commerce_api.account.deps import Shopper
from commerce_api.account.problems import (
    PRODUCT_NOT_FOUND,
    REVIEW_EXISTS,
    REVIEW_NOT_ELIGIBLE,
    REVIEW_NOT_FOUND,
    REVIEW_STALE,
    REVIEW_TEXT_REFUSED,
)
from commerce_api.account.schemas import (
    AdminReview,
    AdminReviewPage,
    MyReview,
    NewReview,
    ProductReviews,
    PublicReview,
    RatingBreakdown,
    ReviewDecision,
    ReviewIn,
    ReviewOverview,
)
from commerce_api.backoffice import Cursor
from commerce_api.catalog.cache import cached, invalidate
from commerce_api.catalog.common import Ctx, flush_unique, product_tag, visible_product
from commerce_api.catalog.public import cards_in_order
from commerce_api.db.enums import OrderStatus, ReviewStatus
from commerce_api.db.models import Order, OrderItem, Product, Review, User
from commerce_api.domain.moderation import is_blocked
from commerce_api.resources import Resources
from commerce_api.store_settings.service import extra_blocked_terms

PUBLIC_PAGE_SIZE: Final = 10
ADMIN_PAGE_SIZE: Final = 50
# Received pieces: a refund or return after delivery does not take the right to review away.
_RECEIVED: Final = (OrderStatus.DELIVERED, OrderStatus.RETURNED, OrderStatus.REFUNDED)
_ENTITY: Final = "review"


def display_name(full_name: str) -> str:
    """ "Asha Rao" → "Asha R."; a single name is shown as it is."""
    parts = full_name.split()
    if not parts:
        return "A customer"
    if len(parts) == 1:
        return parts[0]
    return f"{parts[0]} {parts[-1][0].upper()}."


async def _check_text(db: AsyncSession, body: ReviewIn) -> None:
    extra = await extra_blocked_terms(db)
    if is_blocked(body.title, extra) or is_blocked(body.body, extra):
        raise REVIEW_TEXT_REFUSED.error()


async def _received_item(db: AsyncSession, user_id: uuid.UUID, product_id: uuid.UUID) -> uuid.UUID:
    """The most recent delivered order line for this piece; refuses if there is none."""
    item_id = await db.scalar(
        select(OrderItem.id)
        .join(Order, Order.id == OrderItem.order_id)
        .where(
            Order.user_id == user_id,
            Order.status.in_(_RECEIVED),
            OrderItem.product_id == product_id,
        )
        .order_by(Order.created_at.desc())
        .limit(1)
    )
    if item_id is None:
        raise REVIEW_NOT_ELIGIBLE.error()
    return item_id


# ---------------------------------------------------------------- the customer's own


async def overview(shopper: Shopper) -> ReviewOverview:
    db = shopper.db
    rows = list(
        await db.execute(
            select(Review, Product.name)
            .join(Product, Product.id == Review.product_id)
            .where(Review.user_id == shopper.user_id)
            .order_by(Review.created_at.desc())
        )
    )
    reviewed = [review.product_id for review, _ in rows]
    cards = {
        card.id: card for card in await cards_in_order(db, shopper.resources.storage, reviewed)
    }
    received = list(
        await db.scalars(
            select(OrderItem.product_id)
            .join(Order, Order.id == OrderItem.order_id)
            .where(
                Order.user_id == shopper.user_id,
                Order.status.in_(_RECEIVED),
                OrderItem.product_id.is_not(None),
            )
            .group_by(OrderItem.product_id)
            .order_by(func.max(Order.created_at).desc())
        )
    )
    done = set(reviewed)
    pending = [
        product_id for product_id in received if product_id is not None and product_id not in done
    ]
    return ReviewOverview(
        reviews=[
            MyReview(
                id=review.id,
                product_id=review.product_id,
                product_name=name,
                product_path=card.path if (card := cards.get(review.product_id)) else None,
                rating=review.rating,
                title=review.title,
                body=review.body,
                status=review.status,
                created_at=review.created_at,
                updated_at=review.updated_at,
            )
            for review, name in rows
        ],
        to_review=await cards_in_order(db, shopper.resources.storage, pending),
    )


async def create(shopper: Shopper, body: NewReview) -> None:
    db = shopper.db
    item_id = await _received_item(db, shopper.user_id, body.product_id)
    await _check_text(db, body)
    db.add(
        Review(
            product_id=body.product_id,
            user_id=shopper.user_id,
            order_item_id=item_id,
            rating=body.rating,
            title=body.title,
            body=body.body,
        )
    )
    await flush_unique(db, REVIEW_EXISTS)
    await db.commit()


async def _own(shopper: Shopper, review_id: uuid.UUID) -> Review:
    review = await shopper.db.scalar(
        select(Review)
        .where(Review.id == review_id, Review.user_id == shopper.user_id)
        .with_for_update()
    )
    if review is None:
        raise REVIEW_NOT_FOUND.error()
    return review


async def edit(shopper: Shopper, review_id: uuid.UUID, body: ReviewIn) -> None:
    review = await _own(shopper, review_id)
    await _check_text(shopper.db, body)
    was_public = review.status is ReviewStatus.APPROVED
    review.rating = body.rating
    review.title = body.title
    review.body = body.body
    # Edited text is new text: it is checked again before it is shown.
    review.status = ReviewStatus.PENDING
    await shopper.db.commit()
    if was_public:
        await invalidate(shopper.resources.redis, {product_tag(review.product_id)})


async def remove(shopper: Shopper, review_id: uuid.UUID) -> None:
    review = await _own(shopper, review_id)
    was_public = review.status is ReviewStatus.APPROVED
    product_id = review.product_id
    await shopper.db.delete(review)
    await shopper.db.commit()
    if was_public:
        await invalidate(shopper.resources.redis, {product_tag(product_id)})


# ---------------------------------------------------------------- public


async def product_reviews(
    db: AsyncSession, resources: Resources, product_id: uuid.UUID, page: int
) -> ProductReviews:
    async def load() -> ProductReviews:
        on_sale = await db.scalar(
            select(Product.id).where(Product.id == product_id, visible_product())
        )
        if on_sale is None:
            raise PRODUCT_NOT_FOUND.error()
        approved = and_(Review.product_id == product_id, Review.status == ReviewStatus.APPROVED)
        stars = [0, 0, 0, 0, 0]
        for rating, count in await db.execute(
            select(Review.rating, func.count()).where(approved).group_by(Review.rating)
        ):
            stars[rating - 1] = count
        total = sum(stars)
        rows = await db.execute(
            select(Review, User.full_name)
            .join(User, User.id == Review.user_id)
            .where(approved)
            .order_by(Review.created_at.desc(), Review.id.desc())
            .offset((page - 1) * PUBLIC_PAGE_SIZE)
            .limit(PUBLIC_PAGE_SIZE)
        )
        return ProductReviews(
            summary=None
            if total == 0
            else RatingBreakdown(
                average=round(sum((i + 1) * n for i, n in enumerate(stars)) / total, 1),
                count=total,
                stars=stars,
            ),
            reviews=[
                PublicReview(
                    id=review.id,
                    author=display_name(name),
                    verified_purchase=review.order_item_id is not None,
                    rating=review.rating,
                    title=review.title,
                    body=review.body,
                    created_at=review.created_at,
                )
                for review, name in rows
            ],
            page=page,
            pages=max(1, math.ceil(total / PUBLIC_PAGE_SIZE)),
        )

    return await cached(
        resources.redis,
        f"reviews:{product_id}:{page}",
        ProductReviews,
        load,
        lambda _: [product_tag(product_id)],
    )


# ---------------------------------------------------------------- moderation


async def moderation_queue(ctx: Ctx, status: ReviewStatus, cursor: str | None) -> AdminReviewPage:
    query = (
        select(Review, Product.name, User.full_name, User.email)
        .join(Product, Product.id == Review.product_id)
        .join(User, User.id == Review.user_id)
        .where(Review.status == status)
    )
    if cursor is not None:
        after = Cursor.decode(cursor)
        query = query.where(
            or_(
                Review.created_at < after.at,
                and_(Review.created_at == after.at, Review.id < after.id),
            )
        )
    rows = list(
        await ctx.db.execute(
            query.order_by(Review.created_at.desc(), Review.id.desc()).limit(ADMIN_PAGE_SIZE + 1)
        )
    )
    page, more = rows[:ADMIN_PAGE_SIZE], len(rows) > ADMIN_PAGE_SIZE
    last = page[-1][0] if more and page else None
    return AdminReviewPage(
        reviews=[
            AdminReview(
                id=review.id,
                product_id=review.product_id,
                product_name=product_name,
                author_name=full_name,
                author_email=email,
                verified_purchase=review.order_item_id is not None,
                rating=review.rating,
                title=review.title,
                body=review.body,
                status=review.status,
                created_at=review.created_at,
                updated_at=review.updated_at,
            )
            for review, product_name, full_name, email in page
        ],
        next_cursor=None if last is None else Cursor(last.created_at, last.id).encode(),
    )


async def decide(ctx: Ctx, review_id: uuid.UUID, body: ReviewDecision) -> None:
    review = await ctx.db.scalar(select(Review).where(Review.id == review_id).with_for_update())
    if review is None:
        raise REVIEW_NOT_FOUND.error()
    # The customer may have edited it since the moderator loaded it.
    if review.updated_at != body.expected_updated_at:
        raise REVIEW_STALE.error()
    before = review.status
    review.status = body.status
    ctx.record(
        f"review.{body.status.value}",
        _ENTITY,
        review.id,
        before={"status": before.value},
        after={"status": body.status.value},
    )
    await ctx.commit_and_invalidate(product_tag(review.product_id))
