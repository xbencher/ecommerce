"""Gift card codes and the reasons a card cannot pay, without a database."""

import uuid
from datetime import UTC, datetime, timedelta

from commerce_api.db.enums import GiftCardStatus
from commerce_api.db.models import GiftCard
from commerce_api.giftcards import codes
from commerce_api.giftcards.service import DISABLED, EMPTY, WRONG_CURRENCY, unusable_reason

NOW = datetime(2026, 12, 13, 12, tzinfo=UTC)


def card(**values: object) -> GiftCard:
    fields: dict[str, object] = {
        "id": uuid.uuid4(),
        "currency": "INR",
        "initial_minor": 10_000,
        "balance_minor": 10_000,
        "status": GiftCardStatus.ACTIVE,
        "expires_at": NOW + timedelta(days=30),
        **values,
    }
    return GiftCard(**fields)


def test_codes_are_long_random_and_readable() -> None:
    made = {codes.new_code() for _ in range(200)}
    assert len(made) == 200
    for code in made:
        assert len(code) == codes.LENGTH
        assert set(code) <= set(codes.ALPHABET)
    assert codes.display("ABCDEFGHJKMNPQRS") == "ABCD-EFGH-JKMN-PQRS"
    assert codes.last4("ABCDEFGHJKMNPQRS") == "PQRS"


def test_typed_codes_are_forgiven_but_never_guessed() -> None:
    assert codes.normalise("abcd-efgh-jkmn-pqrs") == "ABCDEFGHJKMNPQRS"
    assert codes.normalise(" 1o2i 3l45 6789 ABCD ") == "102131456789ABCD"
    assert codes.normalise("ABCD-EFGH-JKMN-PQR") is None
    assert codes.normalise("ABCD-EFGH-JKMN-PQRSU") is None
    # U is not in Crockford's alphabet; nothing else is guessed for it.
    assert codes.normalise("ABCD-EFGH-JKMN-PQRU") is None
    assert codes.code_hash("ABCDEFGHJKMNPQRS") != codes.code_hash("ABCDEFGHJKMNPQRT")
    assert len(codes.code_hash("ABCDEFGHJKMNPQRS")) == 32


def test_reasons_a_card_cannot_pay() -> None:
    assert unusable_reason(card(), "INR", NOW) is None
    assert unusable_reason(card(status=GiftCardStatus.DISABLED), "INR", NOW) == DISABLED
    assert unusable_reason(card(balance_minor=0), "INR", NOW) == EMPTY
    assert unusable_reason(card(), "USD", NOW) == WRONG_CURRENCY
    expired = unusable_reason(card(expires_at=NOW - timedelta(hours=1)), "INR", NOW)
    assert expired is not None
    assert "expired" in expired
