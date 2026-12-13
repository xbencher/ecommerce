"""Newsletter campaigns end to end (ADR 0020): drafts, a test send, sending to confirmed
subscribers only, one-click unsubscribe headers, cancelling mid-send, and the suppression
list fed by hard bounces and by staff."""

import re
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import TYPE_CHECKING, override

import httpx2
import pytest
from sqlalchemy import insert, select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from commerce_api.db.enums import (
    CampaignStatus,
    EmailStatus,
    SubscriberStatus,
    SuppressionReason,
)
from commerce_api.db.models import (
    EmailOutbox,
    EmailSuppression,
    NewsletterCampaign,
    NewsletterSubscriber,
)
from commerce_api.marketing.campaigns import fan_out
from commerce_api.notifications.sender import DeliveryError, deliver_due
from commerce_api.resources import Overrides
from commerce_api.settings import Settings
from tests.conftest import make_settings
from tests.shops import Caller, JsonDict, obj, rows
from tests.support import MemoryStorage, Running, admin_headers, new_email
from tests.test_orders_api import SENDER, Inbox

if TYPE_CHECKING:
    from email.message import EmailMessage

    Email = EmailMessage[str, str]

BODY = "Hand-loomed pashmina in five new colours.\n\nEvery piece can carry your monogram."


@pytest.fixture
def settings(database_url: str, redis_url: str) -> Settings:
    return make_settings(DATABASE_URL=database_url, REDIS_URL=redis_url)


@pytest.fixture
async def api(settings: Settings) -> AsyncIterator[httpx2.AsyncClient]:
    async with Running(settings, Overrides(storage=MemoryStorage())) as client:
        yield client


@dataclass
class Bouncing(Inbox):
    """Takes every message except those to `refused`, which the server rejects for good."""

    refused: set[str] = field(default_factory=set)

    @override
    async def send(self, message: "Email") -> None:
        if message["To"] in self.refused:
            reason = "smtp_550"
            raise DeliveryError(reason, permanent=True)
        await super().send(message)


async def subscriber(
    engine: AsyncEngine, status: SubscriberStatus = SubscriberStatus.SUBSCRIBED
) -> str:
    email = new_email()
    now = datetime.now(UTC)
    async with engine.begin() as conn:
        await conn.execute(
            insert(NewsletterSubscriber).values(
                email=email,
                status=status,
                consent_text="Send me news.",
                confirmed_at=None if status is SubscriberStatus.PENDING else now,
            )
        )
    return email


async def deliver(engine: AsyncEngine, settings: Settings, inbox: Inbox) -> None:
    sender = replace(
        SENDER, order_link_secret=settings.ORDER_LINK_SECRET.get_secret_value().encode()
    )
    await deliver_due(
        async_sessionmaker(engine, expire_on_commit=False),
        inbox,
        sender,
        datetime.now(UTC),
        limit=2_000,
    )


async def queue(engine: AsyncEngine) -> None:
    async with AsyncSession(engine, expire_on_commit=False) as db:
        await fan_out(db, datetime.now(UTC), batches=200)


def received(inbox: Inbox, address: str) -> list["Email"]:
    return [message for message in inbox.sent if message["To"] == address]


def plain(message: "Email") -> str:
    body = message.get_body(preferencelist=("plain",))
    assert body is not None
    content = body.get_content()
    assert isinstance(content, str)
    return content


async def draft(marketer: Caller, subject: str) -> JsonDict:
    return await marketer.json(
        "POST", "/admin/marketing/campaigns", 201, json={"subject": subject, "body": BODY}
    )


async def sent(marketer: Caller, campaign: JsonDict) -> JsonDict:
    return await marketer.json(
        "POST",
        f"/admin/marketing/campaigns/{campaign['id']}/send",
        json={"version": campaign["updated_at"]},
    )


async def test_campaigns_reach_confirmed_subscribers_only(
    api: httpx2.AsyncClient, engine: AsyncEngine, settings: Settings
) -> None:
    marketer = Caller(api, await admin_headers(api, engine, "marketing_manager"))
    reader, leaver = await subscriber(engine), await subscriber(engine)
    unconfirmed = await subscriber(engine, SubscriberStatus.PENDING)
    suppressed = await subscriber(engine)
    async with engine.begin() as conn:
        await conn.execute(
            insert(EmailSuppression).values(email=suppressed, reason=SuppressionReason.COMPLAINT)
        )

    campaign = await draft(marketer, "The winter edit")
    path = f"/admin/marketing/campaigns/{campaign['id']}"
    assert campaign["status"] == "draft"
    assert isinstance(campaign["audience"], int)
    assert campaign["audience"] >= 2
    edit: JsonDict = {"value": {"subject": "The winter edit is here", "body": BODY}}
    campaign = await marketer.json("PUT", path, json={**edit, "version": campaign["updated_at"]})
    await sent(marketer, campaign)
    await queue(engine)
    queued = await marketer.json("GET", path)
    assert queued["status"] == "sent"
    delivery = obj(queued["delivery"])
    assert isinstance(delivery["queued"], int)
    assert delivery["queued"] >= 2
    # Someone leaves between queueing and sending: their email is dropped.
    async with engine.begin() as conn:
        await conn.execute(
            update(NewsletterSubscriber)
            .where(NewsletterSubscriber.email == leaver)
            .values(status=SubscriberStatus.UNSUBSCRIBED, unsubscribed_at=datetime.now(UTC))
        )
    inbox = Inbox()
    await deliver(engine, settings, inbox)
    [mine] = received(inbox, reader)
    assert received(inbox, leaver) == []
    assert received(inbox, unconfirmed) == []
    assert received(inbox, suppressed) == []
    assert mine["Subject"] == "The winter edit is here"
    text = plain(mine)
    assert "Hand-loomed pashmina in five new colours." in text
    assert "Every piece can carry your monogram." in text
    # One-click unsubscribe (RFC 8058), and the link in the body; both leave the list.
    assert mine["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"
    header = re.fullmatch(
        r"<http://localhost:3000/newsletter/unsubscribe/one-click\?token=([A-Za-z0-9_-]+)>",
        str(mine["List-Unsubscribe"]),
    )
    assert header is not None
    leave = await api.post("/newsletter/unsubscribe", json={"token": header.group(1)})
    assert leave.status_code == 204
    async with engine.connect() as conn:
        status = await conn.scalar(
            select(NewsletterSubscriber.status).where(NewsletterSubscriber.email == reader)
        )
        outcomes = dict(
            (
                await conn.execute(
                    select(EmailOutbox.recipient, EmailOutbox.last_error).where(
                        EmailOutbox.recipient.in_([leaver, reader])
                    )
                )
            ).all()
        )
    assert status is SubscriberStatus.UNSUBSCRIBED
    assert outcomes == {reader: None, leaver: "not_subscribed"}
    done = await marketer.json("GET", path)
    assert obj(done["delivery"])["failed"] == 1
    listed = await marketer.items("/admin/marketing/campaigns")
    assert campaign["id"] in [c["id"] for c in listed]


async def test_only_the_reviewed_version_is_sent_once(
    api: httpx2.AsyncClient, engine: AsyncEngine
) -> None:
    marketer = Caller(api, await admin_headers(api, engine, "marketing_manager"))
    campaign = await draft(marketer, "The winter edit")
    path = f"/admin/marketing/campaigns/{campaign['id']}"
    # Edits are versioned: a stale editor cannot overwrite someone else's change.
    edit: JsonDict = {"value": {"subject": "The winter edit is here", "body": BODY}}
    campaign = await marketer.json("PUT", path, json={**edit, "version": campaign["updated_at"]})
    assert (
        await marketer.error("PUT", path, 409, json={**edit, "version": "2020-01-01T00:00:00Z"})
        == "stale"
    )

    # Sending: only the version reviewed, and only once.
    stale = {"version": "2020-01-01T00:00:00Z"}
    assert await marketer.error("POST", f"{path}/send", 409, json=stale) == "stale"
    started = await sent(marketer, campaign)
    assert started["status"] == "sending"
    assert await marketer.error(
        "PUT", path, 409, json={**edit, "version": started["updated_at"]}
    ) == ("campaign_state")
    assert (
        await marketer.error("POST", f"{path}/send", 409, json={"version": started["updated_at"]})
        == "campaign_state"
    )


async def test_a_test_copy_goes_to_the_admin_alone(
    api: httpx2.AsyncClient, engine: AsyncEngine, settings: Settings
) -> None:
    marketer = Caller(api, await admin_headers(api, engine, "marketing_manager"))
    reader = await subscriber(engine)
    campaign = await draft(marketer, "Proofreading copy")
    path = f"/admin/marketing/campaigns/{campaign['id']}"
    # A test copy goes to the admin alone, without an unsubscribe link.
    await marketer.json("POST", f"{path}/test")
    inbox = Inbox()
    await deliver(engine, settings, inbox)
    tests = [m for m in inbox.sent if m["Subject"] == "Proofreading copy"]
    assert len(tests) == 1
    assert tests[0]["List-Unsubscribe"] is None
    assert "Test send" in plain(tests[0])
    assert received(inbox, reader) == []

    assert (await marketer.json("GET", path))["status"] == "draft"


async def test_a_cancelled_send_stops_and_drafts_can_go(
    api: httpx2.AsyncClient, engine: AsyncEngine, settings: Settings
) -> None:
    marketer = Caller(api, await admin_headers(api, engine, "marketing_manager"))
    reader = await subscriber(engine)
    campaign = await draft(marketer, "Went out")
    path = f"/admin/marketing/campaigns/{campaign['id']}"
    # Only a send in progress can be stopped.
    assert await marketer.error("POST", f"{path}/cancel", 409) == "campaign_state"
    await sent(marketer, campaign)
    await queue(engine)
    # Stopped before anything was queued: nothing is.
    early = await draft(marketer, "Stopped early")
    early_path = f"/admin/marketing/campaigns/{early['id']}"
    await sent(marketer, early)
    stopped = await marketer.json("POST", f"{early_path}/cancel")
    assert stopped["status"] == "cancelled"
    await queue(engine)
    assert obj((await marketer.json("GET", early_path))["delivery"])["queued"] == 0
    # Stopped after queueing, before sending: the queued emails are dropped when their turn
    # comes.
    late = await draft(marketer, "Stopped late")
    await sent(marketer, late)
    await queue(engine)
    async with engine.begin() as conn:
        await conn.execute(
            update(NewsletterCampaign)
            .where(NewsletterCampaign.id == uuid.UUID(str(late["id"])))
            .values(status=CampaignStatus.CANCELLED)
        )
    inbox = Inbox()
    await deliver(engine, settings, inbox)
    # (Other tests' campaigns may reach this subscriber too; only these three are ours.)
    subjects = {m["Subject"] for m in received(inbox, reader)}
    assert "Went out" in subjects
    assert not subjects & {"Stopped early", "Stopped late"}
    # Drafts can be deleted; sent campaigns cannot.
    never = await draft(marketer, "Never sent")
    never_path = f"/admin/marketing/campaigns/{never['id']}"
    await marketer.call("DELETE", never_path, 204)
    assert await marketer.error("GET", never_path, 404) == "not_found"
    assert await marketer.error("DELETE", path, 409) == "campaign_state"


async def test_bounces_and_staff_fill_the_suppression_list(
    api: httpx2.AsyncClient, engine: AsyncEngine, settings: Settings
) -> None:
    marketer = Caller(api, await admin_headers(api, engine, "marketing_manager"))
    bouncing = await subscriber(engine)
    campaign = await draft(marketer, "Bounce check")
    await sent(marketer, campaign)
    await queue(engine)
    await deliver(engine, settings, Bouncing(refused={bouncing}))
    listed = await marketer.items(f"/admin/marketing/suppressions?q={bouncing}")
    assert [(s["email"], s["reason"], s["detail"]) for s in listed] == [
        (bouncing, "bounce", "smtp_550")
    ]
    async with engine.connect() as conn:
        failed = await conn.scalar(
            select(EmailOutbox.status).where(EmailOutbox.recipient == bouncing)
        )
    assert failed is EmailStatus.FAILED
    # Staff add one (a complaint passed on to them) and take one off again.
    asked = new_email()
    added = await marketer.call(
        "POST",
        "/admin/marketing/suppressions",
        201,
        json={"email": asked.upper(), "detail": "Asked by phone"},
    )
    entry = next(s for s in rows(added.json()) if s["email"] == asked)
    assert (entry["reason"], entry["detail"]) == ("manual", "Asked by phone")
    await marketer.call("DELETE", f"/admin/marketing/suppressions/{entry['id']}", 204)
    assert (
        await marketer.error("DELETE", f"/admin/marketing/suppressions/{entry['id']}", 404)
        == "not_found"
    )
    # Campaigns are for marketing staff only.
    viewer = Caller(api, await admin_headers(api, engine, "viewer"))
    assert await viewer.error("GET", "/admin/marketing/campaigns", 403) == "forbidden"
    assert await viewer.error("GET", "/admin/marketing/suppressions", 403) == "forbidden"
