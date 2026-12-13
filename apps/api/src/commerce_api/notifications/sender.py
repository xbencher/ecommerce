"""Delivering the outbox (run by the worker).

One row per transaction, claimed with FOR UPDATE SKIP LOCKED so workers never send the same
email twice. Links are made here, at send time: order emails carry a signed order link, account
emails a single-use token minted in the same transaction as the row is marked sent, so a token
exists only if its email went out. A failed send is retried with exponential backoff, then
given up and kept for 90 days so support can see what failed.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from email.errors import HeaderParseError
from email.headerregistry import Address
from email.message import EmailMessage
from email.utils import format_datetime, make_msgid
from typing import TYPE_CHECKING, Final, Protocol
from urllib.parse import quote

import structlog
from pydantic import ValidationError
from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from commerce_api.auth import account_tokens
from commerce_api.auth.accounts import account_usable
from commerce_api.db.enums import (
    AuthRealm,
    CampaignStatus,
    EmailStatus,
    SubscriberStatus,
    SuppressionReason,
    UserTokenPurpose,
)
from commerce_api.db.models import (
    EmailOutbox,
    EmailSuppression,
    NewsletterCampaign,
    NewsletterSubscriber,
    User,
)
from commerce_api.marketing import links as newsletter_links
from commerce_api.notifications.messages import (
    MARKETING_TEMPLATES,
    STAFF_TEMPLATES,
    AccountMessage,
    CampaignMessage,
    GiftCardMessage,
    NewsletterMessage,
    OrderRef,
    Template,
    parse,
)
from commerce_api.notifications.outbox import FAILED_RETENTION_DAYS, SENT_RETENTION_DAYS
from commerce_api.notifications.render import Links, Rendered, render
from commerce_api.orders import access

if TYPE_CHECKING:
    # Typed headers: the standard library's default leaves them as Any.
    Email = EmailMessage[str, str]

log = structlog.get_logger(__name__)

MAX_ATTEMPTS: Final = 8
_BASE_DELAY: Final = timedelta(minutes=1)
_MAX_DELAY: Final = timedelta(hours=6)
ACCOUNT_UNUSABLE: Final = "account_unusable"
BAD_CONTEXT: Final = "bad_context"
# Confirmed or unsubscribed before the email went out: nothing to confirm.
NOT_PENDING: Final = "not_pending"
# Marketing email that must not go: the address is suppressed, the subscriber left, or the
# campaign was cancelled before this row's turn.
SUPPRESSED: Final = "suppressed"
NOT_SUBSCRIBED: Final = "not_subscribed"
CAMPAIGN_STOPPED: Final = "campaign_stopped"
BAD_RECIPIENT: Final = "bad_recipient"
_LIVE_CAMPAIGN: Final = frozenset({CampaignStatus.SENDING, CampaignStatus.SENT})
_MAX_PARAGRAPHS: Final = 200
_MINTED: Final[dict[Template, UserTokenPurpose]] = {
    Template.VERIFY_EMAIL: UserTokenPurpose.VERIFY_EMAIL,
    Template.ACCOUNT_RECOVERY: UserTokenPurpose.ACCOUNT_RECOVERY,
    Template.ADMIN_INVITE: UserTokenPurpose.ADMIN_INVITE,
}
# Where each minted link lands. In the fragment: browsers never send it to a server.
_LANDING: Final[dict[UserTokenPurpose, str]] = {
    UserTokenPurpose.VERIFY_EMAIL: "/account/verify-email",
    UserTokenPurpose.ACCOUNT_RECOVERY: "/account/reset-password",
    UserTokenPurpose.ADMIN_INVITE: "/accept-invite",
}


class DeliveryError(Exception):
    """The mail server did not take the message. `permanent` when retrying cannot help."""

    def __init__(self, reason: str, *, permanent: bool) -> None:
        super().__init__(reason)
        self.reason = reason[:100]
        self.permanent = permanent


class Mailer(Protocol):
    async def send(self, message: "Email") -> None: ...


@dataclass(frozen=True, slots=True)
class SenderConfig:
    brand: str
    from_address: str
    storefront_url: str
    admin_url: str
    order_link_secret: bytes


def backoff(attempts: int) -> timedelta:
    """1, 2, 4 ... minutes after each failure, at most 6 hours."""
    return min(_BASE_DELAY * (1 << min(attempts - 1, 12)), _MAX_DELAY)


class _UndeliverableError(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


async def _newsletter_links(
    db: AsyncSession, model: NewsletterMessage, config: SenderConfig, store: str, now: datetime
) -> Links:
    subscriber = await db.get(NewsletterSubscriber, model.subscriber_id)
    if subscriber is None or subscriber.status is not SubscriberStatus.PENDING:
        raise _UndeliverableError(NOT_PENDING)
    secret = config.order_link_secret
    confirm = newsletter_links.CONFIRM.sign(secret, subscriber.id, now)
    leave = newsletter_links.UNSUBSCRIBE.sign(secret, subscriber.id, now)
    return Links(
        config.brand,
        store,
        action=f"{store}/newsletter/confirm#token={confirm}",
        unsubscribe=f"{store}/newsletter/unsubscribe#token={leave}",
    )


async def _account_links(
    db: AsyncSession, model: AccountMessage, template: Template, config: SenderConfig, now: datetime
) -> Links:
    store = config.storefront_url.rstrip("/")
    staff = template in STAFF_TEMPLATES
    realm = AuthRealm.ADMIN if staff else AuthRealm.CUSTOMER
    user = await db.get(User, model.user_id)
    if user is None or not account_usable(user, realm):
        raise _UndeliverableError(ACCOUNT_UNUSABLE)
    base = config.admin_url.rstrip("/") if staff else store
    purpose = _MINTED.get(template)
    if purpose is None:
        # Staff have no self-service recovery: the notice points at sign-in.
        fallback = "/login" if staff else "/account/forgot-password"
        return Links(config.brand, store, action=f"{base}{fallback}")
    token = account_tokens.mint(db, user.id, purpose, now)
    return Links(config.brand, store, action=f"{base}{_LANDING[purpose]}#token={token}")


async def _campaign_links(
    db: AsyncSession, model: CampaignMessage, config: SenderConfig, store: str, now: datetime
) -> Links:
    if model.subscriber_id is None:
        # A test send to staff: no list to leave.
        return Links(config.brand, store)
    subscriber = await db.get(NewsletterSubscriber, model.subscriber_id)
    if subscriber is None or subscriber.status is not SubscriberStatus.SUBSCRIBED:
        raise _UndeliverableError(NOT_SUBSCRIBED)
    leave = newsletter_links.UNSUBSCRIBE.sign(config.order_link_secret, subscriber.id, now)
    return Links(
        config.brand,
        store,
        unsubscribe=f"{store}/newsletter/unsubscribe#token={leave}",
        one_click=f"{store}/newsletter/unsubscribe/one-click?token={quote(leave)}",
    )


async def _links(
    db: AsyncSession, row: EmailOutbox, template: Template, config: SenderConfig, now: datetime
) -> Links:
    store = config.storefront_url.rstrip("/")
    model = parse(template, row.context)
    if isinstance(model, OrderRef):
        token = access.sign(config.order_link_secret, model.order_id, now)
        return Links(config.brand, store, order=f"{store}/orders/link/{quote(token)}")
    if isinstance(model, NewsletterMessage):
        return await _newsletter_links(db, model, config, store, now)
    if isinstance(model, AccountMessage):
        return await _account_links(db, model, template, config, now)
    if isinstance(model, CampaignMessage):
        return await _campaign_links(db, model, config, store, now)
    if isinstance(model, GiftCardMessage):
        return Links(config.brand, store, action=f"{store}/")
    return Links(config.brand, store, action=f"{config.admin_url.rstrip('/')}/inventory?low=1")


def paragraphs(body: str) -> list[str]:
    """A campaign's text as paragraphs: blank lines separate them; a single line break, or any
    run of spaces, reads as one space."""
    parts = [" ".join(part.split()) for part in body.replace("\r\n", "\n").split("\n\n")]
    return [part for part in parts if part][:_MAX_PARAGRAPHS]


async def _context(db: AsyncSession, row: EmailOutbox, template: Template) -> object:
    """The context to render: as stored, except a campaign's words, read now. Marketing email
    to a suppressed address is refused here."""
    if template in MARKETING_TEMPLATES and await _suppressed(db, row.recipient):
        raise _UndeliverableError(SUPPRESSED)
    if template is not Template.NEWSLETTER_CAMPAIGN:
        return row.context
    model = parse(template, row.context)
    if not isinstance(model, CampaignMessage):
        raise _UndeliverableError(BAD_CONTEXT)
    campaign = await db.get(NewsletterCampaign, model.campaign_id)
    if campaign is None:
        raise _UndeliverableError(CAMPAIGN_STOPPED)
    # Subscribers get it only while the campaign is live; a staff test goes out from a draft.
    if model.subscriber_id is not None and campaign.status not in _LIVE_CAMPAIGN:
        raise _UndeliverableError(CAMPAIGN_STOPPED)
    filled = model.model_copy(
        update={"subject": campaign.subject, "paragraphs": paragraphs(campaign.body)}
    )
    return filled.model_dump(mode="json")


async def _suppressed(db: AsyncSession, email: str) -> bool:
    found = await db.scalar(select(EmailSuppression.id).where(EmailSuppression.email == email))
    return found is not None


async def suppress(db: AsyncSession, email: str, reason: SuppressionReason, detail: str) -> None:
    """Stops marketing email to `email` (kept if already suppressed). Does not commit."""
    await db.execute(
        insert(EmailSuppression)
        .values(email=email.strip().lower(), reason=reason, detail=detail[:200])
        .on_conflict_do_nothing(index_elements=[EmailSuppression.email])
    )


def compose(
    rendered: Rendered,
    recipient: str,
    config: SenderConfig,
    now: datetime,
    *,
    one_click: str | None = None,
) -> "Email":
    message: Email = EmailMessage()
    # Address objects quote the display name, so a brand with "." "," "[" or "&" still makes a
    # header that mail servers (and the SMTP envelope) can parse.
    message["From"] = str(Address(display_name=config.brand, addr_spec=config.from_address))
    message["To"] = str(Address(addr_spec=recipient))
    message["Subject"] = rendered.subject
    message["Date"] = format_datetime(now)
    message["Message-ID"] = make_msgid(domain=config.from_address.rpartition("@")[2])
    # Tells mail clients and auto-responders this is automated (RFC 3834).
    message["Auto-Submitted"] = "auto-generated"
    if one_click is not None:
        # RFC 8058: mail clients show an unsubscribe button that POSTs here, no page needed.
        message["List-Unsubscribe"] = f"<{one_click}>"
        message["List-Unsubscribe-Post"] = "List-Unsubscribe=One-Click"
    message.set_content(rendered.text)
    message.add_alternative(rendered.html, subtype="html")
    return message


async def _claim(db: AsyncSession, now: datetime) -> EmailOutbox | None:
    return await db.scalar(
        select(EmailOutbox)
        .where(EmailOutbox.status == EmailStatus.PENDING, EmailOutbox.next_attempt_at <= now)
        # Transactional email first: a sign-in link never waits behind a newsletter send.
        .order_by(
            EmailOutbox.template.in_(sorted(MARKETING_TEMPLATES)),
            EmailOutbox.next_attempt_at,
            EmailOutbox.id,
        )
        .limit(1)
        .with_for_update(skip_locked=True)
    )


async def _give_up(db: AsyncSession, row: EmailOutbox, reason: str) -> None:
    row.status = EmailStatus.FAILED
    row.attempts += 1
    row.last_error = reason[:100]
    await db.commit()
    log.warning("email.failed", email=str(row.id), template=row.template, reason=reason)


async def _retry_later(
    sessions: async_sessionmaker[AsyncSession], row_id: uuid.UUID, reason: str, now: datetime
) -> None:
    session: AsyncSession
    async with sessions() as session:
        row = await session.get(EmailOutbox, row_id, with_for_update=True)
        if row is None or row.status is not EmailStatus.PENDING:
            return
        row.attempts += 1
        row.last_error = reason[:100]
        if row.attempts >= MAX_ATTEMPTS:
            row.status = EmailStatus.FAILED
            log.error("email.gave_up", email=str(row.id), template=row.template, reason=reason)
        else:
            row.next_attempt_at = now + backoff(row.attempts)
            log.warning("email.retry", email=str(row.id), attempts=row.attempts, reason=reason)
        await session.commit()


def _message(
    rendered: Rendered, recipient: str, config: SenderConfig, now: datetime, one_click: str | None
) -> "Email":
    try:
        return compose(rendered, recipient, config, now, one_click=one_click)
    except (ValueError, HeaderParseError) as exc:
        # An address no mail header can carry: fail this email, never the whole queue.
        raise _UndeliverableError(BAD_RECIPIENT) from exc


async def _one(
    sessions: async_sessionmaker[AsyncSession], mailer: Mailer, config: SenderConfig, now: datetime
) -> bool:
    session: AsyncSession
    async with sessions() as session:
        row = await _claim(session, now)
        if row is None:
            return False
        row_id = row.id
        try:
            template = Template(row.template)
            context = await _context(session, row, template)
            links = await _links(session, row, template, config, now)
            rendered = render(template, context, links)
            message = _message(rendered, row.recipient, config, now, links.one_click)
        except _UndeliverableError as exc:
            await _give_up(session, row, exc.reason)
            return True
        except (ValueError, ValidationError):
            await _give_up(session, row, BAD_CONTEXT)
            return True
        try:
            await mailer.send(message)
        except DeliveryError as exc:
            if exc.permanent:
                await session.rollback()
                row = await session.get_one(EmailOutbox, row_id, with_for_update=True)
                # A hard bounce: no more marketing email to this address.
                await suppress(session, row.recipient, SuppressionReason.BOUNCE, exc.reason)
                await _give_up(session, row, exc.reason)
                return True
            # Roll back first: a token minted for an email that did not go out must not exist.
            await session.rollback()
            failure = exc.reason
        else:
            row.status = EmailStatus.SENT
            row.sent_at = now
            row.attempts += 1
            row.last_error = None
            await session.commit()
            log.info("email.sent", email=str(row_id), template=template.value)
            return True
    await _retry_later(sessions, row_id, failure, now)
    return True


async def deliver_due(
    sessions: async_sessionmaker[AsyncSession],
    mailer: Mailer,
    config: SenderConfig,
    now: datetime,
    *,
    limit: int = 50,
) -> int:
    """Sends up to `limit` due emails; returns how many rows were handled."""
    handled = 0
    while handled < limit and await _one(sessions, mailer, config, now):
        handled += 1
    return handled


async def purge(db: AsyncSession, now: datetime) -> int:
    """Deletes sent rows after 30 days and failed ones after 90 (they hold personal data)."""
    expired = or_(
        and_(
            EmailOutbox.status == EmailStatus.SENT,
            EmailOutbox.sent_at < now - timedelta(days=SENT_RETENTION_DAYS),
        ),
        and_(
            EmailOutbox.status == EmailStatus.FAILED,
            EmailOutbox.updated_at < now - timedelta(days=FAILED_RETENTION_DAYS),
        ),
    )
    gone = delete(EmailOutbox).where(expired).returning(EmailOutbox.id).cte("gone")
    # Counted in the database: the deleted ids never travel back to the worker.
    removed = await db.scalar(select(func.count()).select_from(gone)) or 0
    await db.commit()
    return removed
