"""Newsletter sign-up with double opt-in, one-click unsubscribe, and the admin list (ADR 0017).

Sign-up always answers the same way, whether the address is new, pending, subscribed or
unsubscribed, so the form cannot be used to learn who is on the list. Only a confirmed
address counts as subscribed. Sending campaigns is CP-12.
"""

import uuid
from datetime import UTC, datetime
from typing import Final

from sqlalchemy import ColumnElement, func, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from commerce_api.audit import AuditEvent, RequestMeta, record
from commerce_api.auth.ratelimit import Limit, RateLimiter
from commerce_api.auth.turnstile import verify_turnstile
from commerce_api.backoffice import Cursor, spreadsheet_csv
from commerce_api.catalog.common import Ctx
from commerce_api.db.enums import SubscriberStatus
from commerce_api.db.models import NewsletterSubscriber
from commerce_api.marketing import links
from commerce_api.marketing.problems import CHALLENGE_FAILED, LINK_INVALID
from commerce_api.marketing.schemas import (
    SubscribeRequest,
    SubscriberFilters,
    SubscriberOut,
    SubscriberPage,
)
from commerce_api.notifications.messages import Template
from commerce_api.notifications.outbox import enqueue
from commerce_api.resources import Resources

# Stored with each address: what the visitor agreed to, in the words they saw.
CONSENT_TEXT: Final = (
    "Send me news of new collections, events and offers. I can unsubscribe at any time."
)
SUBSCRIBE_PER_IP: Final = Limit("newsletter-ip", 10, 600)
# Bounds confirmation emails to any one inbox, so the form cannot be used to flood a stranger.
SUBSCRIBE_PER_EMAIL: Final = Limit("newsletter-email", 3, 3600)
LINK_PER_IP: Final = Limit("newsletter-link-ip", 30, 600)
PAGE_SIZE: Final = 50
EXPORT_LIMIT: Final = 50_000


def _secret(resources: Resources) -> bytes:
    return resources.settings.ORDER_LINK_SECRET.get_secret_value().encode()


def _escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


async def subscribe(
    db: AsyncSession, resources: Resources, meta: RequestMeta, body: SubscribeRequest
) -> None:
    limiter = RateLimiter(resources.redis)
    await limiter.hit(SUBSCRIBE_PER_IP, meta.ip or "unknown")
    passed = await verify_turnstile(
        resources.http,
        secret=resources.settings.TURNSTILE_SECRET_KEY.get_secret_value(),
        token=body.turnstile_token,
        remote_ip=meta.ip,
        action="newsletter",
    )
    if not passed:
        raise CHALLENGE_FAILED.error()
    email = body.email.strip().lower()
    await limiter.hit(SUBSCRIBE_PER_EMAIL, email)
    subscriber = await db.scalar(
        select(NewsletterSubscriber).where(NewsletterSubscriber.email == email).with_for_update()
    )
    if subscriber is not None and subscriber.status is SubscriberStatus.SUBSCRIBED:
        # Already on the list: nothing to send, and the answer does not say so.
        return
    if subscriber is None:
        subscriber = NewsletterSubscriber(
            email=email,
            status=SubscriberStatus.PENDING,
            source=body.source,
            consent_text=CONSENT_TEXT,
        )
        db.add(subscriber)
        await db.flush()
    else:
        # Pending (send the link again) or unsubscribed (opting back in needs a new confirm).
        subscriber.status = SubscriberStatus.PENDING
        subscriber.source = body.source
        subscriber.consent_text = CONSENT_TEXT
    await enqueue(db, Template.NEWSLETTER_CONFIRM, email, {"subscriber_id": str(subscriber.id)})
    await db.commit()


async def _from_link(
    db: AsyncSession, resources: Resources, meta: RequestMeta, subscriber_id: uuid.UUID | None
) -> NewsletterSubscriber:
    await RateLimiter(resources.redis).hit(LINK_PER_IP, meta.ip or "unknown")
    if subscriber_id is None:
        raise LINK_INVALID.error()
    subscriber = await db.get(NewsletterSubscriber, subscriber_id, with_for_update=True)
    if subscriber is None:
        raise LINK_INVALID.error()
    return subscriber


def _audit(db: AsyncSession, meta: RequestMeta, action: str, subscriber_id: uuid.UUID) -> None:
    record(
        db,
        meta,
        AuditEvent(
            action=action,
            entity_type="newsletter_subscriber",
            entity_id=subscriber_id,
            actor_user_id=None,
        ),
    )


async def confirm(db: AsyncSession, resources: Resources, meta: RequestMeta, token: str) -> None:
    now = datetime.now(UTC)
    subscriber_id = links.CONFIRM.verify(_secret(resources), token, now)
    subscriber = await _from_link(db, resources, meta, subscriber_id)
    if subscriber.status is SubscriberStatus.SUBSCRIBED:
        return
    if subscriber.status is SubscriberStatus.UNSUBSCRIBED:
        # They left after this email was sent: an old link must not sign them back up.
        raise LINK_INVALID.error()
    subscriber.status = SubscriberStatus.SUBSCRIBED
    subscriber.confirmed_at = now
    subscriber.unsubscribed_at = None
    _audit(db, meta, "newsletter.confirmed", subscriber.id)
    await db.commit()


async def unsubscribe(
    db: AsyncSession, resources: Resources, meta: RequestMeta, token: str
) -> None:
    """Works however many times it is followed, and without signing in."""
    now = datetime.now(UTC)
    subscriber_id = links.UNSUBSCRIBE.verify(_secret(resources), token, now)
    subscriber = await _from_link(db, resources, meta, subscriber_id)
    if subscriber.status is SubscriberStatus.UNSUBSCRIBED:
        return
    subscriber.status = SubscriberStatus.UNSUBSCRIBED
    subscriber.unsubscribed_at = now
    _audit(db, meta, "newsletter.unsubscribed", subscriber.id)
    await db.commit()


# ---------------------------------------------------------------- admin


def _where(filters: SubscriberFilters) -> list[ColumnElement[bool]]:
    where: list[ColumnElement[bool]] = []
    if filters.status is not None:
        where.append(NewsletterSubscriber.status == filters.status)
    if filters.q:
        pattern = f"%{_escape_like(filters.q.lower())}%"
        where.append(NewsletterSubscriber.email.like(pattern, escape="\\"))
    return where


def _out(row: NewsletterSubscriber) -> SubscriberOut:
    return SubscriberOut(
        id=row.id,
        email=row.email,
        status=row.status,
        source=row.source,
        created_at=row.created_at,
        confirmed_at=row.confirmed_at,
        unsubscribed_at=row.unsubscribed_at,
    )


async def list_subscribers(db: AsyncSession, filters: SubscriberFilters) -> SubscriberPage:
    query = (
        select(NewsletterSubscriber)
        .where(*_where(filters))
        .order_by(NewsletterSubscriber.created_at.desc(), NewsletterSubscriber.id.desc())
    )
    if filters.cursor is not None:
        after = Cursor.decode(filters.cursor)
        query = query.where(
            tuple_(NewsletterSubscriber.created_at, NewsletterSubscriber.id)
            < tuple_(after.at, after.id)
        )
    rows = list(await db.scalars(query.limit(PAGE_SIZE + 1)))
    shown = rows[:PAGE_SIZE]
    counts = dict.fromkeys(SubscriberStatus, 0)
    for row in await db.execute(
        select(NewsletterSubscriber.status, func.count().label("n")).group_by(
            NewsletterSubscriber.status
        )
    ):
        counts[row.status] = row.n
    last = shown[-1] if shown else None
    return SubscriberPage(
        subscribers=[_out(r) for r in shown],
        counts=counts,
        next_cursor=Cursor(last.created_at, last.id).encode()
        if last is not None and len(rows) > PAGE_SIZE
        else None,
    )


async def export_csv(ctx: Ctx, filters: SubscriberFilters) -> tuple[bytes, int]:
    """Matching addresses, newest first, with the consent each one gave. Audited."""
    rows = list(
        await ctx.db.scalars(
            select(NewsletterSubscriber)
            .where(*_where(filters))
            .order_by(NewsletterSubscriber.created_at.desc())
            .limit(EXPORT_LIMIT)
        )
    )
    body = spreadsheet_csv(
        [
            "email",
            "status",
            "source",
            "signed_up_at",
            "confirmed_at",
            "unsubscribed_at",
            "consent_text",
        ],
        (
            [
                r.email,
                r.status.value,
                r.source,
                r.created_at.isoformat(),
                None if r.confirmed_at is None else r.confirmed_at.isoformat(),
                None if r.unsubscribed_at is None else r.unsubscribed_at.isoformat(),
                r.consent_text,
            ]
            for r in rows
        ),
    )
    ctx.record(
        "newsletter.exported",
        "newsletter",
        ctx.actor_id,
        after={
            "rows": len(rows),
            "filters": {
                "status": None if filters.status is None else filters.status.value,
                "q": filters.q,
            },
        },
    )
    await ctx.db.commit()
    return body, len(rows)
