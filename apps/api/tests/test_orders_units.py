"""Pure rules of order operations: the state machine, signed order links, GST invoice numbering
and checks, amounts in words, email delivery details and the proof renderer."""

import io
import uuid
from datetime import UTC, datetime, timedelta
from email import message_from_bytes, policy
from itertools import pairwise

import pytest
from PIL import Image

from commerce_api.auth.account_tokens import TTL
from commerce_api.customization.uploads import ABSOLUTE_MAX_BYTES
from commerce_api.db.enums import OrderStatus as S
from commerce_api.db.enums import UserTokenPurpose
from commerce_api.domain.customization import Placement, Zone
from commerce_api.notifications.messages import Template
from commerce_api.notifications.render import Links, render
from commerce_api.notifications.sender import MAX_ATTEMPTS, SenderConfig, backoff, compose
from commerce_api.orders import access, states
from commerce_api.orders.invoices import financial_year, gstin_valid, invoice_number
from commerce_api.orders.production import Artwork, ProductionSpec
from commerce_api.orders.states import OrderShape
from commerce_api.production.pdf import amount_in_words
from commerce_api.production.render import Assets, RenderError, open_image, proof_images

READY = OrderShape(customised=False, made_to_order=False)
MADE = OrderShape(customised=False, made_to_order=True)
CUSTOM = OrderShape(customised=True, made_to_order=True)
APPROVED = OrderShape(customised=True, made_to_order=True, proofs_approved=True)
EVERYTHING = frozenset(
    {"orders:update_status", "orders:cancel", "shipping:manage", "returns:manage"}
)


# ---------------------------------------------------------------- state machine


def _targets(source: S, shape: OrderShape, permissions: frozenset[str] = EVERYTHING) -> list[S]:
    return [move.target for move in states.staff_moves(source, shape, permissions)]


def test_each_kind_of_order_takes_its_own_route() -> None:
    assert states.after_payment(CUSTOM) is S.DESIGN_REVIEW
    assert states.after_payment(MADE) is None
    assert states.after_payment(READY) is None
    assert _targets(S.PAID, READY) == [S.QUALITY_CHECK, S.CANCELLED]
    assert _targets(S.PAID, MADE) == [S.IN_PRODUCTION, S.CANCELLED]
    # Customised pieces cannot skip design review, by hand or otherwise.
    assert _targets(S.PAID, CUSTOM) == [S.CANCELLED]
    assert _targets(S.DESIGN_REVIEW, CUSTOM) == [S.CANCELLED]
    assert _targets(S.DESIGN_REVIEW, APPROVED) == [S.IN_PRODUCTION, S.CANCELLED]


def test_staff_see_only_the_moves_their_permissions_allow() -> None:
    assert _targets(S.QUALITY_CHECK, READY, frozenset({"orders:update_status"})) == [
        S.IN_PRODUCTION
    ]
    assert _targets(S.QUALITY_CHECK, READY, frozenset({"shipping:manage"})) == [S.SHIPPED]
    assert _targets(S.DELIVERED, READY, frozenset({"orders:cancel"})) == []
    assert _targets(S.DELIVERED, READY) == [S.RETURNED]


def test_final_states_have_no_staff_moves_and_sensitive_moves_need_a_note() -> None:
    for final in (S.CANCELLED, S.RETURNED, S.REFUNDED):
        assert _targets(final, READY) == []
    for source in (S.PAID, S.DESIGN_REVIEW, S.IN_PRODUCTION, S.QUALITY_CHECK):
        cancel = states.find(source, S.CANCELLED, "staff")
        assert cancel is not None
        assert cancel.note_required
    # The system alone marks orders paid or refunded.
    assert states.find(S.PENDING_PAYMENT, S.PAID, "staff") is None
    assert states.find(S.CANCELLED, S.REFUNDED, "staff") is None
    assert states.find(S.SHIPPED, S.CANCELLED, "staff") is None


def test_every_staff_move_names_a_permission() -> None:
    for move in states.MOVES:
        assert (move.permission is None) == (move.actor == "system")


# ---------------------------------------------------------------- order links

SECRET = b"s" * 32
NOW = datetime(2026, 12, 12, 10, 0, tzinfo=UTC)


def test_order_links_open_one_order_for_thirty_days() -> None:
    order_id = uuid.uuid4()
    token = access.sign(SECRET, order_id, NOW)
    assert len(token) <= 64
    assert access.verify(SECRET, token, NOW) == order_id
    assert access.verify(SECRET, token, NOW + timedelta(days=29)) == order_id
    assert access.verify(SECRET, token, NOW + timedelta(days=31)) is None
    assert access.verify(b"t" * 32, token, NOW) is None


@pytest.mark.parametrize("token", ["", "x", "!" * 40, "A" * 64, "A" * 200])
def test_malformed_order_links_are_refused(token: str) -> None:
    assert access.verify(SECRET, token, NOW) is None


def test_a_changed_byte_breaks_the_link() -> None:
    token = access.sign(SECRET, uuid.uuid4(), NOW)
    flipped = token[:10] + ("A" if token[10] != "A" else "B") + token[11:]
    assert access.verify(SECRET, flipped, NOW) is None


# ---------------------------------------------------------------- GST invoices


@pytest.mark.parametrize(
    ("moment", "year"),
    [
        (datetime(2027, 3, 31, 18, 29, tzinfo=UTC), "2026-27"),  # 23:59 IST, 31 March
        (datetime(2027, 3, 31, 18, 31, tzinfo=UTC), "2027-28"),  # 00:01 IST, 1 April
        (datetime(2099, 12, 1, tzinfo=UTC), "2099-00"),
    ],
)
def test_financial_years_turn_over_on_1_april_india_time(moment: datetime, year: str) -> None:
    assert financial_year(moment) == year


def test_invoice_numbers_are_short_and_sortable() -> None:
    assert invoice_number("2026-27", 7) == "INV/26-27/00007"
    assert len(invoice_number("2026-27", 99_999)) <= 16


@pytest.mark.parametrize(
    ("gstin", "valid"),
    [
        ("27AAACM0000Q1ZP", True),
        ("27AAACM0000Q1ZQ", False),  # wrong check character
        ("27aaacm0000q1zp", False),
        ("27AAACM0000Q1Z", False),
        ("", False),
    ],
)
def test_gstin_check_digit(gstin: str, *, valid: bool) -> None:
    assert gstin_valid(gstin) is valid


@pytest.mark.parametrize(
    ("minor", "words"),
    [
        (0, "Rupees Zero Only"),
        (10_050, "Rupees One Hundred and Fifty Paise Only"),
        (2_460_000, "Rupees Twenty-Four Thousand Six Hundred Only"),
        (
            123_456_789,
            (
                "Rupees Twelve Lakh Thirty-Four Thousand Five Hundred Sixty-Seven and Eighty-Nine "
                "Paise Only"
            ),
        ),
    ],
)
def test_amounts_are_written_the_indian_way(minor: int, words: str) -> None:
    assert amount_in_words(minor) == words


# ---------------------------------------------------------------- email


def test_retries_back_off_up_to_six_hours() -> None:
    delays = [backoff(attempt) for attempt in range(1, MAX_ATTEMPTS + 4)]
    assert delays[0] == timedelta(minutes=1)
    assert all(a <= b for a, b in pairwise(delays))
    assert delays[-1] == timedelta(hours=6)


def test_messages_are_multipart_automated_and_escape_what_customers_typed() -> None:
    config = SenderConfig(
        brand="Maison Test",
        from_address="orders@example.com",
        storefront_url="https://shop.example.com",
        admin_url="https://admin.example.com",
        order_link_secret=SECRET,
    )
    order_id = uuid.uuid4()
    rendered = render(
        Template.DESIGN_REJECTED,
        {
            "order_id": str(order_id),
            "number": 100_123,
            "customer_name": "<script>alert(1)</script>",
            "piece": "Pashmina shawl",
            "message": "Artwork is too small to print",
        },
        Links("Maison Test", "https://shop.example.com", order="https://shop.example.com/o"),
    )
    assert "<script>" not in rendered.html
    assert "&lt;script&gt;" in rendered.html
    # Plain text is never markup, so it is not escaped.
    assert "<script>alert(1)</script>" in rendered.text
    message = compose(rendered, "asha@example.com", config, NOW)
    parsed = message_from_bytes(message.as_bytes(), policy=policy.default)
    assert parsed["Auto-Submitted"] == "auto-generated"
    assert parsed["From"] == "Maison Test <orders@example.com>"
    assert str(parsed["Message-ID"]).endswith("@example.com>")
    assert parsed.get_content_type() == "multipart/alternative"
    assert "\n" not in str(parsed["Subject"])


@pytest.mark.parametrize("brand", ["[BRAND_NAME]", "Maison & Co., Ltd.", 'Atelier "Nuit"'])
def test_sender_names_with_punctuation_stay_parseable(brand: str) -> None:
    config = SenderConfig(
        brand=brand,
        from_address="orders@example.com",
        storefront_url="https://shop.example.com",
        admin_url="https://admin.example.com",
        order_link_secret=SECRET,
    )
    rendered = render(
        Template.DESIGN_REJECTED,
        {
            "order_id": str(uuid.uuid4()),
            "number": 100_124,
            "customer_name": "Asha",
            "piece": "Silk bandana",
            "message": "Artwork is too small to print",
        },
        Links(brand, "https://shop.example.com", order="https://shop.example.com/o"),
    )
    parsed = message_from_bytes(
        compose(rendered, "asha@example.com", config, NOW).as_bytes(), policy=policy.default
    )
    sender = parsed["From"].addresses[0]
    assert sender.addr_spec == "orders@example.com"
    assert sender.display_name == brand
    assert parsed["To"].addresses[0].addr_spec == "asha@example.com"


@pytest.mark.parametrize(
    ("template", "purpose", "wording"),
    [
        (Template.VERIFY_EMAIL, UserTokenPurpose.VERIFY_EMAIL, "{hours} hours"),
        (Template.ACCOUNT_RECOVERY, UserTokenPurpose.ACCOUNT_RECOVERY, "{hours} hour"),
    ],
)
def test_account_emails_state_the_real_link_lifetime(
    template: Template, purpose: UserTokenPurpose, wording: str
) -> None:
    hours = int(TTL[purpose].total_seconds() // 3600)
    rendered = render(
        template,
        {"user_id": str(uuid.uuid4()), "customer_name": "Asha"},
        Links("Maison Test", "https://shop.example.com", action="https://shop.example.com/a"),
    )
    promise = f"expires in {wording.format(hours=hours)}"
    assert promise in rendered.text
    assert promise in rendered.html


# ---------------------------------------------------------------- proof rendering


def _png(width: int, height: int, colour: tuple[int, int, int, int]) -> bytes:
    out = io.BytesIO()
    Image.new("RGBA", (width, height), colour).save(out, format="PNG")
    return out.getvalue()


def test_proofs_draw_the_artwork_inside_its_zone() -> None:
    upload = uuid.uuid4()
    zone = Zone(
        id="chest",
        label="Chest",
        side="front",
        x=0.25,
        y=0.25,
        width=0.5,
        height=0.5,
        methods=["print"],
    )
    spec = ProductionSpec(
        mockup_front_key="m.png",
        mockup_back_key=None,
        mockup_width=400,
        mockup_height=400,
        zones=[zone],
        choices=[],
        base_hex=None,
        texture_key=None,
        artworks=[
            Artwork(
                option="art",
                zone="chest",
                upload_id=upload,
                storage_key="u.png",
                preview_key="p.png",
                width=100,
                height=100,
                placement=Placement(),
            )
        ],
        lettering=[],
        materials=[],
    )
    assets = Assets(
        front=open_image(_png(400, 400, (255, 255, 255, 255))),
        back=None,
        texture=None,
        pictures={str(upload): open_image(_png(100, 100, (200, 0, 0, 255)))},
    )
    (front,) = proof_images(spec, assets, width=400)
    centre = front.getpixel((200, 200))
    corner = front.getpixel((10, 10))
    assert isinstance(centre, tuple)
    assert isinstance(corner, tuple)
    assert centre[:3] == (200, 0, 0)
    assert corner[:3] != (200, 0, 0)


def test_unreadable_artwork_is_a_render_error_not_a_crash() -> None:
    with pytest.raises(RenderError) as caught:
        open_image(b"not an image" * 10)
    assert caught.value.code == "image_unreadable"
    assert ABSOLUTE_MAX_BYTES > 0
