"""Queueing email in the caller's transaction (transactional outbox, ADR 0016).

The row commits or rolls back with the change it reports, so a customer is never told about
an order that did not happen, and a committed change is never left unannounced. A dedupe key
makes a retried event queue its email once.
"""

from typing import Final

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from commerce_api.db.ids import uuid7
from commerce_api.db.models import EmailOutbox
from commerce_api.notifications.messages import CONTEXTS, Template

# Sent rows hold PII (names, addresses in context): kept briefly for support, then purged.
SENT_RETENTION_DAYS: Final = 30
FAILED_RETENTION_DAYS: Final = 90


async def enqueue(
    db: AsyncSession,
    template: Template,
    recipient: str,
    context: object,
    *,
    dedupe_key: str | None = None,
) -> None:
    """Validates the context for its template and queues the email. Does not commit."""
    model = CONTEXTS[template].model_validate(context)
    await db.execute(
        insert(EmailOutbox)
        .values(
            id=uuid7(),
            recipient=recipient.strip().lower(),
            template=template.value,
            context=model.model_dump(mode="json"),
            dedupe_key=dedupe_key,
        )
        .on_conflict_do_nothing(index_elements=[EmailOutbox.dedupe_key])
    )
