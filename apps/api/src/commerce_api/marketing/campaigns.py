"""Newsletter campaigns and the marketing suppression list (ADR 0020).

A campaign is written as plain text and sent once. Sending only marks it; the worker then
queues one outbox email per confirmed, unsuppressed subscriber, a batch at a time, resuming
after the last subscriber it queued. Each email is checked again when it goes out (still
subscribed, not suppressed, campaign not cancelled), and carries one-click unsubscribe.
"""

import uuid
from datetime import UTC, datetime
from typing import Final

import structlog
from sqlalchemy import ColumnElement, exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from commerce_api.catalog.common import Ctx, check_version
from commerce_api.db.enums import CampaignStatus, EmailStatus, SubscriberStatus, SuppressionReason
from commerce_api.db.ids import uuid7
from commerce_api.db.models import (
    EmailOutbox,
    EmailSuppression,
    NewsletterCampaign,
    NewsletterSubscriber,
    User,
)
from commerce_api.marketing.problems import (
    CAMPAIGN_NOT_FOUND,
    CAMPAIGN_STATE,
    SUPPRESSION_NOT_FOUND,
)
from commerce_api.marketing.schemas import (
    CampaignDelivery,
    CampaignIn,
    CampaignOut,
    CampaignSummary,
    SuppressionIn,
    SuppressionOut,
)
from commerce_api.notifications.messages import CampaignMessage, Template
from commerce_api.notifications.outbox import enqueue
from commerce_api.notifications.sender import suppress

log = structlog.get_logger(__name__)

BATCH: Final = 500
LIST_LIMIT: Final = 100
SUPPRESSION_LIMIT: Final = 200


def _reachable() -> list[ColumnElement[bool]]:
    """Confirmed subscribers whose address is not suppressed."""
    return [
        NewsletterSubscriber.status == SubscriberStatus.SUBSCRIBED,
        ~exists().where(EmailSuppression.email == NewsletterSubscriber.email),
    ]


async def _campaign(
    db: AsyncSession, campaign_id: uuid.UUID, *, lock: bool = False
) -> NewsletterCampaign:
    query = select(NewsletterCampaign).where(NewsletterCampaign.id == campaign_id)
    campaign = await db.scalar(query.with_for_update() if lock else query)
    if campaign is None:
        raise CAMPAIGN_NOT_FOUND.error()
    return campaign


async def _delivery(db: AsyncSession, campaign: NewsletterCampaign) -> CampaignDelivery:
    counts = dict(
        (
            await db.execute(
                select(EmailOutbox.status, func.count())
                .where(
                    EmailOutbox.template == Template.NEWSLETTER_CAMPAIGN.value,
                    EmailOutbox.dedupe_key.startswith(f"campaign:{campaign.id}:", autoescape=True),
                )
                .group_by(EmailOutbox.status)
            )
        ).all()
    )
    return CampaignDelivery(
        queued=campaign.queued_count,
        pending=counts.get(EmailStatus.PENDING, 0),
        sent=counts.get(EmailStatus.SENT, 0),
        failed=counts.get(EmailStatus.FAILED, 0),
    )


async def _out(db: AsyncSession, campaign: NewsletterCampaign) -> CampaignOut:
    audience = await db.scalar(
        select(func.count()).select_from(NewsletterSubscriber).where(*_reachable())
    )
    sender = None if campaign.sent_by_id is None else await db.get(User, campaign.sent_by_id)
    return CampaignOut(
        id=campaign.id,
        subject=campaign.subject,
        body=campaign.body,
        status=campaign.status,
        created_at=campaign.created_at,
        updated_at=campaign.updated_at,
        sending_started_at=campaign.sending_started_at,
        finished_at=campaign.finished_at,
        sent_by=None if sender is None else sender.full_name,
        audience=audience or 0,
        delivery=await _delivery(db, campaign),
    )


async def list_campaigns(db: AsyncSession) -> list[CampaignSummary]:
    rows = await db.scalars(
        select(NewsletterCampaign)
        .order_by(NewsletterCampaign.created_at.desc(), NewsletterCampaign.id.desc())
        .limit(LIST_LIMIT)
    )
    return [
        CampaignSummary(
            id=c.id,
            subject=c.subject,
            status=c.status,
            created_at=c.created_at,
            finished_at=c.finished_at,
            queued=c.queued_count,
        )
        for c in rows
    ]


async def detail(db: AsyncSession, campaign_id: uuid.UUID) -> CampaignOut:
    return await _out(db, await _campaign(db, campaign_id))


def _record(ctx: Ctx, campaign: NewsletterCampaign, action: str) -> None:
    ctx.record(
        f"newsletter_campaign.{action}",
        "newsletter_campaign",
        campaign.id,
        after={"subject": campaign.subject, "status": campaign.status.value},
    )


async def create(ctx: Ctx, body: CampaignIn) -> CampaignOut:
    campaign = NewsletterCampaign(
        id=uuid7(),
        subject=body.subject,
        body=body.body,
        status=CampaignStatus.DRAFT,
        created_by_id=ctx.actor_id,
    )
    ctx.db.add(campaign)
    await ctx.db.flush()
    _record(ctx, campaign, "created")
    await ctx.db.commit()
    await ctx.db.refresh(campaign)
    return await _out(ctx.db, campaign)


def _draft_only(campaign: NewsletterCampaign, what: str) -> None:
    if campaign.status is not CampaignStatus.DRAFT:
        raise CAMPAIGN_STATE.error(state=campaign.status.value, what=what)


async def update(
    ctx: Ctx, campaign_id: uuid.UUID, body: CampaignIn, version: datetime
) -> CampaignOut:
    campaign = await _campaign(ctx.db, campaign_id, lock=True)
    _draft_only(campaign, "only drafts can be edited")
    check_version(campaign.updated_at, version)
    campaign.subject, campaign.body = body.subject, body.body
    _record(ctx, campaign, "updated")
    await ctx.db.commit()
    await ctx.db.refresh(campaign)
    return await _out(ctx.db, campaign)


async def delete_draft(ctx: Ctx, campaign_id: uuid.UUID) -> None:
    campaign = await _campaign(ctx.db, campaign_id, lock=True)
    _draft_only(campaign, "only drafts can be deleted")
    _record(ctx, campaign, "deleted")
    await ctx.db.delete(campaign)
    await ctx.db.commit()


async def send_test(ctx: Ctx, campaign_id: uuid.UUID) -> CampaignOut:
    """One copy to the admin's own address, without an unsubscribe link. Commits."""
    campaign = await _campaign(ctx.db, campaign_id)
    me = await ctx.db.get(User, ctx.actor_id)
    if me is None:
        raise CAMPAIGN_NOT_FOUND.error()
    await enqueue(
        ctx.db,
        Template.NEWSLETTER_CAMPAIGN,
        me.email,
        CampaignMessage(campaign_id=campaign.id, subscriber_id=None),
    )
    _record(ctx, campaign, "test_sent")
    await ctx.db.commit()
    return await _out(ctx.db, campaign)


async def send(ctx: Ctx, campaign_id: uuid.UUID, version: datetime) -> CampaignOut:
    """Starts sending exactly the version the admin reviewed; the worker queues it. Commits."""
    campaign = await _campaign(ctx.db, campaign_id, lock=True)
    _draft_only(campaign, "it has already been sent")
    check_version(campaign.updated_at, version)
    campaign.status = CampaignStatus.SENDING
    campaign.sent_by_id = ctx.actor_id
    campaign.sending_started_at = datetime.now(UTC)
    _record(ctx, campaign, "sending")
    await ctx.db.commit()
    await ctx.db.refresh(campaign)
    return await _out(ctx.db, campaign)


async def cancel(ctx: Ctx, campaign_id: uuid.UUID) -> CampaignOut:
    """Stops a send: nothing more is queued, and queued emails not yet sent are dropped."""
    campaign = await _campaign(ctx.db, campaign_id, lock=True)
    if campaign.status is not CampaignStatus.SENDING:
        raise CAMPAIGN_STATE.error(
            state=campaign.status.value, what="only a send in progress can be stopped"
        )
    campaign.status = CampaignStatus.CANCELLED
    campaign.finished_at = datetime.now(UTC)
    _record(ctx, campaign, "cancelled")
    await ctx.db.commit()
    await ctx.db.refresh(campaign)
    return await _out(ctx.db, campaign)


# ---------------------------------------------------------------- worker


async def _queue_batch(db: AsyncSession, campaign: NewsletterCampaign) -> int:
    query = (
        select(NewsletterSubscriber.id, NewsletterSubscriber.email)
        .where(*_reachable())
        .order_by(NewsletterSubscriber.id)
        .limit(BATCH)
    )
    if campaign.cursor_id is not None:
        query = query.where(NewsletterSubscriber.id > campaign.cursor_id)
    batch = (await db.execute(query)).all()
    for subscriber_id, email in batch:
        await enqueue(
            db,
            Template.NEWSLETTER_CAMPAIGN,
            email,
            CampaignMessage(campaign_id=campaign.id, subscriber_id=subscriber_id),
            dedupe_key=f"campaign:{campaign.id}:{subscriber_id}",
        )
    if batch:
        campaign.cursor_id = batch[-1][0]
        campaign.queued_count += len(batch)
    return len(batch)


async def fan_out(db: AsyncSession, now: datetime, *, batches: int = 20) -> int:
    """Worker: queues campaigns being sent, a batch per transaction (so a crash loses nothing
    and repeats nothing: the cursor and the dedupe key move with the rows). Returns how many
    emails were queued."""
    queued = 0
    for _ in range(batches):
        campaign = await db.scalar(
            select(NewsletterCampaign)
            .where(NewsletterCampaign.status == CampaignStatus.SENDING)
            .order_by(NewsletterCampaign.sending_started_at)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if campaign is None:
            break
        count = await _queue_batch(db, campaign)
        queued += count
        if count < BATCH:
            campaign.status = CampaignStatus.SENT
            campaign.finished_at = now
            log.info("campaign.queued", campaign=str(campaign.id), emails=campaign.queued_count)
        await db.commit()
    return queued


# ---------------------------------------------------------------- suppressions


def _suppression_out(row: EmailSuppression) -> SuppressionOut:
    return SuppressionOut(
        id=row.id, email=row.email, reason=row.reason, detail=row.detail, created_at=row.created_at
    )


async def list_suppressions(db: AsyncSession, q: str | None) -> list[SuppressionOut]:
    query = select(EmailSuppression).order_by(
        EmailSuppression.created_at.desc(), EmailSuppression.id.desc()
    )
    if q:
        query = query.where(EmailSuppression.email.contains(q.strip().lower(), autoescape=True))
    return [_suppression_out(row) for row in await db.scalars(query.limit(SUPPRESSION_LIMIT))]


async def add_suppression(ctx: Ctx, body: SuppressionIn) -> list[SuppressionOut]:
    """Staff stop marketing email to an address (a complaint reported to them, or a request)."""
    email = body.email.strip().lower()
    await suppress(ctx.db, email, SuppressionReason.MANUAL, body.detail)
    added = await ctx.db.scalar(select(EmailSuppression.id).where(EmailSuppression.email == email))
    if added is not None:
        ctx.record("email_suppression.added", "email_suppression", added, after={"email": email})
    await ctx.db.commit()
    return await list_suppressions(ctx.db, None)


async def remove_suppression(ctx: Ctx, suppression_id: uuid.UUID) -> None:
    row = await ctx.db.scalar(
        select(EmailSuppression).where(EmailSuppression.id == suppression_id).with_for_update()
    )
    if row is None:
        raise SUPPRESSION_NOT_FOUND.error()
    ctx.record(
        "email_suppression.removed",
        "email_suppression",
        row.id,
        before={"email": row.email, "reason": row.reason.value},
    )
    await ctx.db.delete(row)
    await ctx.db.commit()
