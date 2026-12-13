"""Checkout units: GST arithmetic, coupon rules and the Razorpay client's HTTP contract.
No database and no network: coupons are built in memory and Razorpay is a mock transport."""

import base64
import hashlib
import hmac
import json
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import httpx2
import pytest
from pydantic import ValidationError

from commerce_api.checkout.coupons import (
    EXHAUSTED,
    EXPIRED,
    FIRST_ORDER,
    INVALID,
    NOT_ELIGIBLE,
    USED,
    CouponLine,
    CouponRefusedError,
    Usage,
    evaluate,
    rupees,
)
from commerce_api.checkout.gst import allocate, included_tax, split
from commerce_api.checkout.store import CommerceSettings, ShippingRates, ShippingZones
from commerce_api.db.enums import DiscountType
from commerce_api.db.models import Coupon
from commerce_api.payments.gateway import GatewayError, ProviderPayment
from commerce_api.payments.razorpay import RazorpayGateway

NOW = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)
FRESH = Usage(total=0, by_customer=0, prior_orders=0)
STOLE, SHAWL = uuid.uuid4(), uuid.uuid4()
STOLES, SHAWLS = uuid.uuid4(), uuid.uuid4()
BAG = [
    CouponLine(product_id=STOLE, category_id=STOLES, amount_minor=400_000),
    CouponLine(product_id=SHAWL, category_id=SHAWLS, amount_minor=600_000),
]

# ---------------------------------------------------------------- GST


@pytest.mark.parametrize(
    ("gross", "rate", "tax"),
    [
        (112_000, 1_200, 12_000),  # ₹1,120 at 12% holds exactly ₹120
        (105_000, 500, 5_000),
        (100, 1_800, 15),  # 15.25 paise rounds down
        (1, 1_200, 0),
        (0, 1_800, 0),
        (99_999, 0, 0),
    ],
)
def test_included_tax_is_taken_out_of_inclusive_prices(gross: int, rate: int, tax: int) -> None:
    assert included_tax(gross, rate) == tax


def test_included_tax_rounds_half_up() -> None:
    # At a 100% rate half of the gross is tax, so odd amounts land exactly on a half paisa.
    assert included_tax(1, 10_000) == 1
    assert included_tax(3, 10_000) == 2
    assert included_tax(4, 10_000) == 2
    assert included_tax(210, 500) == 10


@pytest.mark.parametrize(("gross", "rate"), [(-1, 1_200), (100, -1), (100, 10_001)])
def test_included_tax_refuses_nonsense(gross: int, rate: int) -> None:
    with pytest.raises(ValueError, match="non-negative"):
        included_tax(gross, rate)


def test_tax_splits_by_place_of_supply() -> None:
    within = split(88_393, store_state="27", place_of_supply="27")
    assert (within.cgst_minor, within.sgst_minor, within.igst_minor) == (44_196, 44_197, 0)
    across = split(88_393, store_state="27", place_of_supply="29")
    assert (across.cgst_minor, across.sgst_minor, across.igst_minor) == (0, 0, 88_393)
    assert within.total_minor == across.total_minor == 88_393


def test_allocation_is_exact_and_proportional() -> None:
    assert allocate(100, [1, 1, 1]) == [34, 33, 33]
    assert allocate(10_000, [400_000, 600_000]) == [4_000, 6_000]
    assert sum(allocate(99_999, [7, 13, 29, 51])) == 99_999
    assert allocate(0, [5, 5]) == [0, 0]
    assert allocate(0, [0, 0]) == [0, 0]
    with pytest.raises(ValueError, match="over nothing"):
        allocate(1, [0, 0])
    with pytest.raises(ValueError, match="non-negative"):
        allocate(-1, [1])


# ---------------------------------------------------------------- coupons


def make_coupon(**values: object) -> Coupon:
    coupon = Coupon(
        code="TEST10",
        discount_type=DiscountType.PERCENTAGE,
        value=1_000,
        is_active=True,
        rules={},
        currency=None,
        starts_at=None,
        ends_at=None,
        deleted_at=None,
        usage_limit=None,
        per_customer_limit=None,
        min_subtotal_minor=None,
        max_discount_minor=None,
    )
    for name, value in values.items():
        setattr(coupon, name, value)
    return coupon


def refusal(coupon: Coupon, usage: Usage = FRESH, lines: list[CouponLine] = BAG) -> str:
    with pytest.raises(CouponRefusedError) as caught:
        evaluate(coupon, lines, "INR", usage, NOW)
    return caught.value.reason


def test_percentage_and_fixed_discounts() -> None:
    assert evaluate(make_coupon(), BAG, "INR", FRESH, NOW).discount_minor == 100_000
    capped = make_coupon(max_discount_minor=25_000)
    assert evaluate(capped, BAG, "INR", FRESH, NOW).discount_minor == 25_000
    fixed = make_coupon(discount_type=DiscountType.FIXED_AMOUNT, value=150_000)
    assert evaluate(fixed, BAG, "INR", FRESH, NOW).discount_minor == 150_000
    # A fixed amount never exceeds what it applies to.
    huge = make_coupon(discount_type=DiscountType.FIXED_AMOUNT, value=5_000_000)
    assert evaluate(huge, BAG, "INR", FRESH, NOW).discount_minor == 1_000_000
    ship = evaluate(
        make_coupon(discount_type=DiscountType.FREE_SHIPPING, value=0), BAG, "INR", FRESH, NOW
    )
    assert ship.free_shipping is True
    assert ship.discount_minor == 0


def test_percentage_rounds_in_the_store_favour() -> None:
    odd = [CouponLine(product_id=STOLE, category_id=STOLES, amount_minor=999)]
    assert evaluate(make_coupon(value=1_250), odd, "INR", FRESH, NOW).discount_minor == 124


def test_rules_limit_the_discount_to_eligible_pieces() -> None:
    stoles_only = make_coupon(rules={"category_ids": [str(STOLES)]})
    assert evaluate(stoles_only, BAG, "INR", FRESH, NOW).discount_minor == 40_000
    one_piece = make_coupon(rules={"product_ids": [str(SHAWL)]})
    assert evaluate(one_piece, BAG, "INR", FRESH, NOW).discount_minor == 60_000
    elsewhere = make_coupon(rules={"category_ids": [str(uuid.uuid4())]})
    assert refusal(elsewhere) == NOT_ELIGIBLE
    # Unknown rule keys make the coupon unusable rather than silently wider.
    assert refusal(make_coupon(rules={"everything": True})) == INVALID


def test_coupon_windows_and_state() -> None:
    assert refusal(make_coupon(is_active=False)) == INVALID
    assert refusal(make_coupon(deleted_at=NOW)) == INVALID
    assert refusal(make_coupon(starts_at=NOW + timedelta(seconds=1))) == INVALID
    assert refusal(make_coupon(ends_at=NOW)) == EXPIRED
    assert refusal(make_coupon(currency="USD")) == INVALID
    opened = make_coupon(starts_at=NOW, ends_at=NOW + timedelta(days=1), currency="INR")
    assert evaluate(opened, BAG, "INR", FRESH, NOW).discount_minor == 100_000


def test_coupon_usage_limits() -> None:
    assert refusal(make_coupon(usage_limit=5), Usage(5, 0, 0)) == EXHAUSTED
    assert refusal(make_coupon(per_customer_limit=1), Usage(1, 1, 3)) == USED
    first = make_coupon(rules={"first_order_only": True})
    assert refusal(first, Usage(0, 0, 1)) == FIRST_ORDER
    # A guest not yet known passes the per-customer checks until checkout.
    unknown = Usage(total=0, by_customer=None, prior_orders=None)
    limited = make_coupon(per_customer_limit=1, rules={"first_order_only": True})
    assert evaluate(limited, BAG, "INR", unknown, NOW).discount_minor == 100_000


def test_minimum_spend_names_the_amount() -> None:
    reason = refusal(make_coupon(min_subtotal_minor=1_250_000))
    assert reason == "Spend ₹12,500 to use this code."


@pytest.mark.parametrize(
    ("minor", "text"),
    [
        (0, "₹0"),
        (99_900, "₹999"),
        (100_000, "₹1,000"),
        (12_500_000, "₹1,25,000"),
        (1_234_567_850, "₹1,23,45,678.50"),
    ],
)
def test_rupees_use_indian_grouping(minor: int, text: str) -> None:
    assert rupees(minor) == text


# ---------------------------------------------------------------- Razorpay client

KEY_ID = "rzp_test_UNITKEY00001"
SIGNING_PHRASE = "unit-key-material-0001"
HOOK_PHRASE = "unit-hook-material-0001"
Handler = Callable[[httpx2.Request], httpx2.Response]


def gateway(handler: Handler) -> RazorpayGateway:
    http = httpx2.AsyncClient(transport=httpx2.MockTransport(handler))
    return RazorpayGateway(
        http, key_id=KEY_ID, key_secret=SIGNING_PHRASE, webhook_secret=HOOK_PHRASE
    )


def payment_json(state: str = "captured", amount: int = 825_000) -> dict[str, object]:
    return {
        "id": "pay_UNIT0000000001",
        "entity": "payment",
        "order_id": "order_UNIT000000001",
        "status": state,
        "amount": amount,
        "currency": "INR",
        "method": "upi",
        "error_code": None,
        "error_description": None,
        "captured": state == "captured",
    }


async def test_razorpay_creates_orders_with_basic_auth() -> None:
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        body = json.loads(request.content)
        reply = {"id": "order_UNIT000000001", "entity": "order", **body, "status": "created"}
        return httpx2.Response(200, json=reply)

    order = await gateway(handler).create_order(
        amount_minor=825_000, currency="INR", receipt="100042", notes={"order": "x"}
    )
    assert order.id == "order_UNIT000000001"
    assert order.amount_minor == 825_000
    request = seen[0]
    assert request.method == "POST"
    assert str(request.url) == "https://api.razorpay.com/v1/orders"
    token = base64.b64encode(f"{KEY_ID}:{SIGNING_PHRASE}".encode()).decode()
    assert request.headers["Authorization"] == f"Basic {token}"
    assert json.loads(request.content) == {
        "amount": 825_000,
        "currency": "INR",
        "receipt": "100042",
        "notes": {"order": "x"},
    }


async def test_razorpay_refuses_an_order_for_another_amount() -> None:
    def handler(_: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, json={"id": "order_X", "amount": 1, "currency": "INR"})

    with pytest.raises(GatewayError):
        await gateway(handler).create_order(
            amount_minor=825_000, currency="INR", receipt="1", notes={}
        )


@pytest.mark.parametrize(
    "reply",
    [
        httpx2.Response(500, json={"error": {"code": "SERVER_ERROR"}}),
        httpx2.Response(401, json={"error": {"code": "BAD_REQUEST_ERROR"}}),
        httpx2.Response(200, content=b"<html>not json</html>"),
        httpx2.Response(200, json={"items": [{"id": "pay_1", "status": "teleported"}]}),
    ],
)
async def test_razorpay_failures_become_gateway_errors(reply: httpx2.Response) -> None:
    with pytest.raises(GatewayError):
        await gateway(lambda _: reply).payments_of("order_UNIT000000001")


async def test_razorpay_network_errors_become_gateway_errors() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        reason = "refused"
        raise httpx2.ConnectError(reason, request=request)

    with pytest.raises(GatewayError):
        await gateway(handler).payments_of("order_UNIT000000001")


async def test_razorpay_reads_and_captures_payments() -> None:
    calls: list[tuple[str, str]] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        calls.append((request.method, request.url.path))
        if request.method == "GET":
            items = [payment_json("authorized"), payment_json("failed")]
            return httpx2.Response(200, json={"entity": "collection", "count": 2, "items": items})
        assert json.loads(request.content) == {"amount": 825_000, "currency": "INR"}
        return httpx2.Response(200, json=payment_json("captured"))

    client = gateway(handler)
    attempts = await client.payments_of("order_UNIT000000001")
    assert [a.state for a in attempts] == ["authorized", "failed"]
    captured = await client.capture(attempts[0])
    assert captured.state == "captured"
    assert calls == [
        ("GET", "/v1/orders/order_UNIT000000001/payments"),
        ("POST", "/v1/payments/pay_UNIT0000000001/capture"),
    ]


def test_razorpay_signatures() -> None:
    client = gateway(lambda _: httpx2.Response(500))
    good = hmac.new(
        SIGNING_PHRASE.encode(), b"order_UNIT000000001|pay_UNIT0000000001", hashlib.sha256
    ).hexdigest()
    assert client.checkout_signature_valid("order_UNIT000000001", "pay_UNIT0000000001", good)
    assert not client.checkout_signature_valid("order_UNIT000000002", "pay_UNIT0000000001", good)
    body = json.dumps({"event": "payment.captured", "payload": {}}).encode()
    signed = hmac.new(HOOK_PHRASE.encode(), body, hashlib.sha256).hexdigest()
    assert client.webhook_signature_valid(body, signed)
    assert not client.webhook_signature_valid(body + b" ", signed)
    # The checkout secret does not sign webhooks.
    wrong_key = hmac.new(SIGNING_PHRASE.encode(), body, hashlib.sha256).hexdigest()
    assert not client.webhook_signature_valid(body, wrong_key)


def test_razorpay_parses_webhooks() -> None:
    client = gateway(lambda _: httpx2.Response(500))
    body = json.dumps(
        {
            "entity": "event",
            "event": "payment.failed",
            "payload": {"payment": {"entity": payment_json("failed")}},
        }
    ).encode()
    event = client.parse_webhook(body)
    assert event.event_type == "payment.failed"
    assert event.payment == ProviderPayment(
        id="pay_UNIT0000000001",
        order_id="order_UNIT000000001",
        state="failed",
        amount_minor=825_000,
        currency="INR",
        method="upi",
        error_code=None,
        error_description=None,
    )
    other = client.parse_webhook(json.dumps({"event": "refund.created", "payload": {}}).encode())
    assert other.payment is None
    with pytest.raises(GatewayError):
        client.parse_webhook(b"{")


# ---------------------------------------------------------------- shipping zones

DOMESTIC = ShippingRates(
    flat_rate_minor=25_000, free_over_minor=1_000_000, transit_days_min=2, transit_days_max=6
)


def zone(name: str, states: list[str], rate: int = 49_900) -> dict[str, object]:
    return {
        "name": name,
        "states": states,
        "flat_rate_minor": rate,
        "free_over_minor": None,
        "transit_days_min": 4,
        "transit_days_max": 9,
    }


def with_zones(*zones: dict[str, object]) -> CommerceSettings:
    return CommerceSettings(
        store_state="27",
        shipping=DOMESTIC,
        zones=ShippingZones.model_validate({"zones": list(zones)}),
        gift_wrap_minor=0,
        payment_window_minutes=30,
    )


def test_rates_follow_the_delivery_state() -> None:
    settings = with_zones(zone("North-east", ["18", "13"]), zone("Islands", ["35", "31"], 79_900))
    assam, name = settings.rates_for("18")
    assert (assam.flat_rate_minor, name) == (49_900, "North-east")
    islands, name = settings.rates_for("35")
    assert (islands.flat_rate_minor, name) == (79_900, "Islands")
    assert settings.rates_for("27") == (DOMESTIC, None)
    assert settings.rates_for(None) == (DOMESTIC, None)


@pytest.mark.parametrize(
    "zones",
    [
        [zone("A", ["18"]), zone("B", ["18"])],
        [zone("A", ["18"]), zone("a", ["13"])],
        [zone("A", ["18", "18"])],
        [zone("A", ["99"])],
        [zone("A", [])],
        [zone(" ", ["18"])],
        [
            zone(f"Z{i}", [code])
            for i, code in enumerate(
                [
                    "01",
                    "02",
                    "03",
                    "04",
                    "05",
                    "06",
                    "07",
                    "08",
                    "09",
                    "10",
                    "11",
                    "12",
                    "13",
                    "14",
                    "15",
                    "16",
                    "17",
                    "18",
                    "19",
                    "20",
                    "21",
                ]
            )
        ],
    ],
)
def test_zones_refuse_overlaps_unknown_states_and_too_many(zones: list[dict[str, object]]) -> None:
    with pytest.raises(ValidationError):
        ShippingZones.model_validate({"zones": zones})
