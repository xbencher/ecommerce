"""Customisation engine units: the quote calculator, text moderation, the clamd protocol,
preview renditions and the upload settings. No database: ORM objects are built in memory."""

import io
import uuid
from datetime import date

import anyio
import pytest
from anyio.abc import SocketAttribute, SocketStream
from PIL import Image
from pydantic import ValidationError

from commerce_api.customization.quote import QuoteContext, compute
from commerce_api.customization.schemas import QuoteNote, QuoteOut
from commerce_api.db.enums import CustomizationKind
from commerce_api.db.models import (
    CustomerUpload,
    CustomizationOption,
    CustomizationOptionValue,
    CustomizationTemplate,
    Product,
    ProductVariant,
)
from commerce_api.domain.customization import DesignSpec
from commerce_api.domain.json import JsonArray, JsonObject
from commerce_api.domain.moderation import is_blocked
from commerce_api.media.images import (
    ImageFormat,
    ProcessedImage,
    card_rendition,
    preview_rendition,
)
from commerce_api.media.scanner import ClamdScanner, ScannerUnavailableError, Verdict, parse_reply
from tests.conftest import PRODUCTION_ENV, make_settings
from tests.support import EICAR

TODAY = date(2026, 12, 11)


# ---------------------------------------------------------------- quote fixtures


def _option(
    kind: CustomizationKind,
    code: str,
    *,
    config: JsonObject | None = None,
    required: bool = False,
    modifiers: tuple[int, int] = (0, 0),
) -> CustomizationOption:
    return CustomizationOption(
        id=uuid.uuid4(),
        kind=kind,
        code=code,
        label=code.title(),
        help_text=None,
        is_required=required,
        position=0,
        config=config or {},
        price_modifier_minor=modifiers[0],
        lead_time_modifier_days=modifiers[1],
    )


def _value(
    option: CustomizationOption,
    code: str,
    *,
    modifiers: tuple[int, int] = (0, 0),
    hex_color: str | None = None,
    active: bool = True,
) -> CustomizationOptionValue:
    return CustomizationOptionValue(
        id=uuid.uuid4(),
        option_id=option.id,
        code=code,
        label=code.title(),
        hex_color=hex_color,
        price_modifier_minor=modifiers[0],
        lead_time_modifier_days=modifiers[1],
        is_active=active,
        position=0,
    )


ZONES: JsonArray = [
    {
        "id": "centre",
        "label": "Centre",
        "side": "front",
        "x": 0.2,
        "y": 0.2,
        "width": 0.6,
        "height": 0.6,
        "methods": ["print"],
        "width_mm": 300,
    },
    {
        "id": "corner",
        "label": "Corner",
        "side": "front",
        "x": 0.7,
        "y": 0.7,
        "width": 0.2,
        "height": 0.2,
        "methods": ["embroidery"],
    },
]


class Shop:
    """A product with colour (required), material, monogram, artwork and font options."""

    def __init__(self, *, variants: int = 0, allow_custom_hex: bool = False) -> None:
        self.product = Product(
            id=uuid.uuid4(),
            name="Carré",
            currency="INR",
            base_price_minor=1_000_000,
            lead_time_days=7,
            is_customizable=True,
        )
        self.variants = [
            ProductVariant(
                id=uuid.uuid4(), sku=f"V{i}", price_minor=1_200_000 + i * 100_000, is_active=True
            )
            for i in range(variants)
        ]
        self.template = CustomizationTemplate(
            id=uuid.uuid4(),
            is_enabled=True,
            zones=ZONES,
            allow_custom_hex=allow_custom_hex,
            min_upload_dpi=150,
        )
        self.colour = _option(CustomizationKind.COLOR, "colour", required=True)
        self.material = _option(CustomizationKind.MATERIAL, "material")
        self.monogram = _option(
            CustomizationKind.TEXT,
            "monogram",
            config={"zone_ids": ["corner"], "max_length": 3, "charset": "monogram"},
            modifiers=(150_000, 2),
        )
        self.artwork = _option(
            CustomizationKind.IMAGE,
            "artwork",
            config={"zone_ids": ["centre"], "max_images": 1},
            modifiers=(250_000, 5),
        )
        self.font = _option(CustomizationKind.FONT, "font")
        self.values = {
            self.colour.id: [
                _value(self.colour, "noir", hex_color="#111111"),
                _value(self.colour, "bordeaux", hex_color="#5a1e2b", modifiers=(50_000, 0)),
                _value(self.colour, "retired", hex_color="#ffffff", active=False),
            ],
            self.material.id: [_value(self.material, "heavy-silk", modifiers=(180_000, 2))],
            self.font.id: [_value(self.font, "script")],
        }
        self.uploads: dict[uuid.UUID, CustomerUpload] = {}

    def upload(self, width: int) -> str:
        upload = CustomerUpload(id=uuid.uuid4(), width=width, height=width)
        self.uploads[upload.id] = upload
        return str(upload.id)

    def quote(self, selections: JsonArray, variant_id: uuid.UUID | None = None) -> QuoteOut:
        context = QuoteContext(
            product=self.product,
            variants=self.variants,
            variant_id=variant_id,
            template=self.template,
            options=[self.colour, self.material, self.monogram, self.artwork, self.font],
            values=self.values,
            uploads=self.uploads,
            transit_days=(2, 6),
        )
        return compute(context, DesignSpec.model_validate({"selections": selections}), TODAY)


def _messages(notes: list[QuoteNote]) -> list[str]:
    return [note.message for note in notes]


NOIR: JsonObject = {"kind": "color", "option": "colour", "value": "noir"}


# ---------------------------------------------------------------- quote


def test_quote_adds_option_and_value_modifiers_and_lead_times() -> None:
    shop = Shop()
    upload = shop.upload(width=4000)
    quote = shop.quote(
        [
            {"kind": "color", "option": "colour", "value": "bordeaux"},
            {"kind": "material", "option": "material", "value": "heavy-silk"},
            {"kind": "text", "option": "monogram", "zone": "corner", "text": "a.k"},
            {"kind": "image", "option": "artwork", "zone": "centre", "upload_id": upload},
        ]
    )
    assert quote.valid
    # ₹10,000 base + ₹500 colour + ₹1,800 material + ₹1,500 monogram + ₹2,500 artwork.
    assert quote.total_minor == 1_000_000 + 50_000 + 180_000 + 150_000 + 250_000
    # 7 base + 2 material + 2 monogram + 5 artwork.
    assert quote.production_days == 16
    assert quote.ships_by == date(2026, 12, 27)
    assert (quote.delivery_from, quote.delivery_to) == (date(2026, 12, 29), date(2027, 1, 2))
    assert [line.label for line in quote.lines] == [
        "Colour: Bordeaux",
        "Material: Heavy-Silk",
        "Monogram",
        "Artwork",
    ]
    assert quote.warnings == []


def test_quote_reports_every_issue_without_trusting_the_client() -> None:
    quote = Shop().quote(
        [
            {"kind": "color", "option": "colour", "value": "retired"},
            {"kind": "text", "option": "monogram", "zone": "centre", "text": "ABCD"},
            {"kind": "font", "option": "lettering", "value": "script"},
            {
                "kind": "image",
                "option": "artwork",
                "zone": "centre",
                "upload_id": str(uuid.uuid4()),
            },
        ]
    )
    assert not quote.valid
    messages = _messages(quote.issues)
    assert "That colour is no longer available." in messages
    assert "Monogram cannot be placed there." in messages
    assert any("at most 3 characters" in m for m in messages)
    assert "This option is no longer available." in messages
    assert "Upload your image again: we could not find it." in messages


def test_required_options_and_custom_colours() -> None:
    assert "Choose colour." in _messages(Shop().quote([]).issues)
    custom: JsonArray = [{"kind": "color", "option": "colour", "custom_hex": "#123456"}]
    assert "Choose one of the colours offered." in _messages(Shop().quote(custom).issues)
    allowed = Shop(allow_custom_hex=True).quote(custom)
    assert allowed.valid
    assert [line.label for line in allowed.lines] == ["Colour: Custom colour"]


def test_abusive_text_is_refused() -> None:
    quote = Shop().quote(
        [NOIR, {"kind": "text", "option": "monogram", "zone": "corner", "text": "FAG"}]
    )
    assert "This wording can't be used. Please choose another." in _messages(quote.issues)


def test_low_resolution_artwork_is_a_warning_not_an_error() -> None:
    shop = Shop()
    small = shop.upload(width=800)  # 800 px over 300 mm is about 68 DPI
    quote = shop.quote(
        [NOIR, {"kind": "image", "option": "artwork", "zone": "centre", "upload_id": small}]
    )
    assert quote.valid
    assert any("about 68 DPI" in m for m in _messages(quote.warnings))


def test_images_go_only_to_print_zones_and_within_the_limit() -> None:
    shop = Shop()
    shop.artwork.config = {"zone_ids": ["centre", "corner"], "max_images": 1}
    first, second = shop.upload(4000), shop.upload(4000)
    quote = shop.quote(
        [
            NOIR,
            {"kind": "image", "option": "artwork", "zone": "corner", "upload_id": first},
            {"kind": "image", "option": "artwork", "zone": "centre", "upload_id": second},
        ]
    )
    messages = _messages(quote.issues)
    assert "Images can only be printed, not embroidered, there." in messages
    assert "Use at most 1 image(s)." in messages


def test_variant_prices_the_base_and_is_required_when_there_are_variants() -> None:
    shop = Shop(variants=2)
    chosen = shop.quote([NOIR], variant_id=shop.variants[1].id)
    assert chosen.base_minor == 1_300_000
    assert chosen.valid
    missing = shop.quote([NOIR])
    assert "Choose a size and base to customise." in _messages(missing.issues)


def test_text_once_per_area_and_lettering_colour_from_the_palette() -> None:
    shop = Shop()
    twice = shop.quote(
        [
            NOIR,
            {"kind": "text", "option": "monogram", "zone": "corner", "text": "AK"},
            {"kind": "text", "option": "monogram", "zone": "corner", "text": "BK"},
        ]
    )
    assert "Monogram can be added once per area." in _messages(twice.issues)
    off_palette = shop.quote(
        [
            NOIR,
            {
                "kind": "text",
                "option": "monogram",
                "zone": "corner",
                "text": "AK",
                "color_hex": "#00FF00",
            },
        ]
    )
    assert "Choose a lettering colour from the palette." in _messages(off_palette.issues)
    on_palette = shop.quote(
        [
            NOIR,
            {
                "kind": "text",
                "option": "monogram",
                "zone": "corner",
                "text": "AK",
                "color_hex": "#5A1E2B",
            },
        ]
    )
    assert on_palette.valid


# ---------------------------------------------------------------- moderation


@pytest.mark.parametrize(
    "text",
    ["fuck", "F U C K", "f.u.c.k", "FUUUCK off", "sh1t", "b1tch please", "Chutiya", "N I G G E R"],
)
def test_blocked_wording(text: str) -> None:
    assert is_blocked(text)


@pytest.mark.parametrize(
    "text", ["A.K.", "Scunthorpe", "Dickens", "Cocktail hour", "Assassin's creed", "With love"]
)
def test_innocent_wording_is_not_blocked(text: str) -> None:
    assert not is_blocked(text)


# ---------------------------------------------------------------- clamd protocol


@pytest.mark.parametrize(
    ("reply", "verdict"),
    [(b"stream: OK\0", Verdict.CLEAN), (b"stream: Eicar-Signature FOUND\0", Verdict.INFECTED)],
)
def test_parse_reply(reply: bytes, verdict: Verdict) -> None:
    assert parse_reply(reply) is verdict


def test_unexpected_reply_fails_closed() -> None:
    with pytest.raises(ScannerUnavailableError):
        parse_reply(b"INSTREAM size limit exceeded. ERROR\0")


def _instream_body(buffer: bytes) -> bytes | None:
    """The scanned bytes once the terminating zero-length chunk has arrived, else None."""
    command = b"zINSTREAM\0"
    if not buffer.startswith(command):
        return None
    rest, body = buffer[len(command) :], b""
    while len(rest) >= 4:
        size = int.from_bytes(rest[:4], "big")
        if size == 0:
            return body
        if len(rest) < 4 + size:
            return None
        body, rest = body + rest[4 : 4 + size], rest[4 + size :]
    return None


async def _fake_clamd(stream: SocketStream) -> None:
    """Answers one INSTREAM command the way clamd does."""
    buffer = b""
    async with stream:
        while (body := _instream_body(buffer)) is None:
            buffer += await stream.receive()
        found = EICAR in body
        await stream.send(b"stream: Eicar-Signature FOUND\0" if found else b"stream: OK\0")


async def test_clamd_scanner_speaks_instream() -> None:
    listener = await anyio.create_tcp_listener(local_host="127.0.0.1")
    port = listener.extra_attributes[SocketAttribute.local_port]()
    async with listener, anyio.create_task_group() as group:
        group.start_soon(listener.serve, _fake_clamd)
        scanner = ClamdScanner("127.0.0.1", port)
        # Larger than one 64 KiB chunk, to exercise the framing.
        assert await scanner.scan(b"x" * 200_000) is Verdict.CLEAN
        assert await scanner.scan(b"y" * 70_000 + EICAR) is Verdict.INFECTED
        group.cancel_scope.cancel()


async def test_unreachable_clamd_fails_closed() -> None:
    listener = await anyio.create_tcp_listener(local_host="127.0.0.1")
    port = listener.extra_attributes[SocketAttribute.local_port]()
    await listener.aclose()
    with pytest.raises(ScannerUnavailableError):
        await ClamdScanner("127.0.0.1", port).scan(b"data")


# ---------------------------------------------------------------- images and settings


def test_preview_rendition_shrinks_and_keeps_transparency() -> None:
    buffer = io.BytesIO()
    Image.new("RGBA", (4000, 2000), (10, 20, 30, 0)).save(buffer, "PNG")
    full = ProcessedImage(buffer.getvalue(), ImageFormat.PNG, 4000, 2000)
    preview = preview_rendition(full)
    assert (preview.width, preview.height) == (1600, 800)
    assert preview.format is ImageFormat.PNG
    with Image.open(io.BytesIO(preview.data)) as image:
        assert image.mode == "RGBA"


def test_card_rendition_is_a_flattened_jpeg_of_webp_only() -> None:
    buffer = io.BytesIO()
    Image.new("RGBA", (2400, 1200), (10, 20, 30, 0)).save(buffer, "WEBP", lossless=True)
    webp = ProcessedImage(buffer.getvalue(), ImageFormat.WEBP, 2400, 1200)
    card = card_rendition(webp)
    assert card is not None
    assert (card.format, card.width, card.height) == (ImageFormat.JPEG, 1200, 600)
    with Image.open(io.BytesIO(card.data)) as image:
        assert image.format == "JPEG"
        assert image.mode == "RGB"
        # Transparent pixels come out white, as the storefront shows them.
        assert image.getpixel((600, 300)) == (255, 255, 255)
    jpeg = io.BytesIO()
    Image.new("RGB", (800, 600)).save(jpeg, "JPEG")
    assert card_rendition(ProcessedImage(jpeg.getvalue(), ImageFormat.JPEG, 800, 600)) is None


def test_uploads_bucket_must_be_separate_from_public_media() -> None:
    with pytest.raises(ValidationError, match="separate, private bucket"):
        make_settings(UPLOADS_BUCKET="catalog-media")


def test_signed_upload_urls_are_https_when_deployed() -> None:
    with pytest.raises(ValidationError, match="signed upload URLs must be https"):
        make_settings(**PRODUCTION_ENV, S3_PRESIGN_ENDPOINT_URL="http://media.local:8333")
    settings = make_settings(**PRODUCTION_ENV)
    assert settings.presign_endpoint == "https://account.r2.example.com"


def test_presign_endpoint_defaults_to_the_storage_endpoint() -> None:
    settings = make_settings(S3_PRESIGN_ENDPOINT_URL="http://localhost:8333")
    assert settings.presign_endpoint == "http://localhost:8333"
    assert make_settings().presign_endpoint == "http://127.0.0.1:1"
