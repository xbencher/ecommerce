"""Cancels unpaid orders past their payment deadline, giving their stock back (ADR 0014).

Runs every minute. Before cancelling an order that opened a payment, it asks the provider
whether money arrived; if the provider cannot be asked, the order is left for the next run.
"""

from collections.abc import Mapping
from datetime import UTC, datetime

import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from commerce_api.checkout.orders import expire_unpaid
from commerce_api.payments.gateway import PaymentGateway

log = structlog.get_logger(__name__)


async def expire_unpaid_orders(ctx: Mapping[str, object]) -> int:
    sessions = ctx.get("sessions")
    if not isinstance(sessions, async_sessionmaker):
        msg = "arq context is missing its database sessions"
        raise TypeError(msg)
    gateway = ctx.get("payments")
    payments: PaymentGateway | None = None
    if isinstance(gateway, PaymentGatewayHolder):
        payments = gateway.gateway
    session: AsyncSession
    async with sessions() as session:
        settled = await expire_unpaid(session, payments, datetime.now(UTC))
    if settled:
        log.info("orders.expired", settled=settled)
    return settled


class PaymentGatewayHolder:
    """Keeps the configured gateway (or none) in the arq context with a checkable type."""

    def __init__(self, gateway: PaymentGateway | None) -> None:
        self.gateway = gateway
