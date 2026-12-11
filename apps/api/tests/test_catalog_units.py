"""Catalog building blocks that need no live services: rich text, image handling, the
attribute-value rule, the error table and the cache's failure behaviour."""

import importlib.util
import io
import struct
import sys
import uuid
import zlib

import pytest
from arq.connections import ArqRedis
from PIL import Image
from pydantic import BaseModel

from commerce_api.catalog import problems
from commerce_api.catalog.cache import cached, invalidate
from commerce_api.catalog.product_links import _fits
from commerce_api.catalog.products import _escape_like
from commerce_api.catalog.schemas import ProductAttributeIn
from commerce_api.catalog.text import render_markdown
from commerce_api.db.enums import AttributeKind
from commerce_api.media import storage
from commerce_api.media.images import (
    MAX_EDGE_PIXELS,
    ImageFormat,
    ImageRejectedError,
    process_image,
    sniff,
)
from tests.support import image_bytes

# ================================================================ rich text


@pytest.mark.parametrize(
    ("source", "absent"),
    [
        ("<script>alert(1)</script>", "<script"),
        ('<img src=x onerror="alert(1)">', "<img"),
        # Refused link targets stay as inert text: no anchor is ever produced.
        ("[click](javascript:alert(1))", "<a"),
        ("[data](data:text/html;base64,PHNjcmlwdD4=)", "href="),
        ('<a href="javascript:alert(1)">x</a>', "<a"),
        ("![pixel](https://tracker.example/p.gif)", "<img"),
        ("# Title", "<h1"),
    ],
)
def test_markdown_never_emits_unsafe_markup(source: str, absent: str) -> None:
    assert absent not in render_markdown(source)


def test_markdown_keeps_the_allowed_structure() -> None:
    html = render_markdown(
        "## Care\n\n- Dry clean only\n- **Never** tumble dry\n\n"
        "| Size | cm |\n|---|---|\n| S | 90 |\n\n[Atelier](https://example.com/atelier)"
    )
    assert "<h2>Care</h2>" in html
    assert "<li><strong>Never</strong> tumble dry</li>" in html
    assert "<table>" in html
    assert '<a href="https://example.com/atelier" rel="noopener noreferrer nofollow">' in html


# ================================================================ images


def _jpeg_rotated(width: int, height: int) -> bytes:
    """A JPEG whose EXIF says "rotate 90°" (orientation 6), with a GPS-ish comment."""
    image = Image.new("RGB", (width, height), (10, 20, 30))
    exif = Image.Exif()
    exif[0x0112] = 6
    exif[0x010E] = "secret location"
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", exif=exif.tobytes())
    return buffer.getvalue()


def _png_header_only(width: int, height: int) -> bytes:
    """A PNG that claims huge dimensions but holds no pixel data."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
        )

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IEND", b"")


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        (image_bytes(fmt="PNG"), ImageFormat.PNG),
        (image_bytes(fmt="JPEG"), ImageFormat.JPEG),
        (image_bytes(fmt="WEBP"), ImageFormat.WEBP),
        (b"GIF89a....", None),
        (b"RIFF", None),
        (b"", None),
    ],
)
def test_sniff_uses_magic_bytes(data: bytes, expected: ImageFormat | None) -> None:
    assert sniff(data) is expected


def test_reencoding_applies_orientation_and_drops_metadata() -> None:
    processed = process_image(_jpeg_rotated(400, 300))
    assert (processed.width, processed.height) == (300, 400)
    assert processed.content_type == "image/jpeg"
    assert processed.extension == "jpg"
    assert b"secret location" not in processed.data
    with Image.open(io.BytesIO(processed.data)) as reopened:
        assert not reopened.getexif()


def test_trailing_payloads_are_not_kept() -> None:
    polyglot = image_bytes() + b"<?php system($_GET['c']); ?>"
    assert b"<?php" not in process_image(polyglot).data


@pytest.mark.parametrize(
    ("data", "reason"),
    [
        (image_bytes(100, 400), "at least 200 pixels"),
        (_png_header_only(MAX_EDGE_PIXELS + 1, 400), "at most 8000 pixels"),
        (_png_header_only(7000, 7000), "megapixels"),
        (image_bytes()[:200], "could not be read"),
        (b"not an image at all", "JPEG, PNG or WebP"),
    ],
)
def test_unacceptable_images_are_rejected(data: bytes, reason: str) -> None:
    with pytest.raises(ImageRejectedError, match=reason):
        process_image(data)


# ================================================================ attribute values


def _given(**fields: object) -> ProductAttributeIn:
    return ProductAttributeIn.model_validate({"attribute_id": str(uuid.uuid4()), **fields})


@pytest.mark.parametrize(
    ("kind", "fields", "fits"),
    [
        (AttributeKind.SELECT, {"value_ids": [str(uuid.uuid4())]}, True),
        (AttributeKind.SELECT, {"value_ids": [str(uuid.uuid4()), str(uuid.uuid4())]}, False),
        (AttributeKind.COLOR, {"value_ids": []}, False),
        (AttributeKind.MULTISELECT, {"value_ids": [str(uuid.uuid4()), str(uuid.uuid4())]}, True),
        (AttributeKind.TEXT, {"text": "Made in Lyon"}, True),
        (AttributeKind.TEXT, {"text": ""}, False),
        (AttributeKind.TEXT, {"text": "x", "number": 1}, False),
        (AttributeKind.NUMBER, {"number": 0}, True),
        (AttributeKind.NUMBER, {"boolean": True}, False),
        (AttributeKind.BOOLEAN, {"boolean": False}, True),
        (AttributeKind.BOOLEAN, {"value_ids": [str(uuid.uuid4())], "boolean": True}, False),
    ],
)
def test_attribute_value_must_match_its_kind(
    kind: AttributeKind, fields: dict[str, object], *, fits: bool
) -> None:
    assert _fits(kind, _given(**fields)) is fits


def test_repeated_choices_do_not_fit() -> None:
    value = str(uuid.uuid4())
    assert not _fits(AttributeKind.MULTISELECT, _given(value_ids=[value, value]))


# ================================================================ misc


def test_like_wildcards_are_escaped() -> None:
    assert _escape_like(r"50%_off\now") == r"50\%\_off\\now"


def test_every_problem_code_is_stable_and_formatted() -> None:
    table = [v for v in vars(problems).values() if isinstance(v, problems.Problem)]
    assert len(table) > 30
    for problem in table:
        assert problem.code.replace("_", "").isalpha()
        assert 400 <= problem.status < 600
    assert problems.REQUIRED.error(field="name").detail == "name cannot be empty."
    assert problems.STALE.error().status_code == 409


class _Down(ArqRedis):
    """A Redis client whose server is unreachable."""

    def __init__(self) -> None:
        super().__init__(host="127.0.0.1", port=1, socket_connect_timeout=0.05)


class _Value(BaseModel):
    n: int


async def test_cache_degrades_to_direct_reads_when_redis_is_down() -> None:
    calls = 0

    async def load() -> _Value:
        nonlocal calls
        calls += 1
        return _Value(n=calls)

    redis = _Down()
    try:
        first = await cached(redis, "k", _Value, load, lambda _: ["t"])
        second = await cached(redis, "k", _Value, load, lambda _: ["t"])
        assert (first.n, second.n) == (1, 2)
        await invalidate(redis, {"t"})  # Logged, never raised: the change is already saved.
    finally:
        await redis.aclose()


def test_storage_loads_without_dev_only_type_stubs(monkeypatch: pytest.MonkeyPatch) -> None:
    """Production images ship without dev dependencies such as boto3-stubs."""
    for name in ("mypy_boto3_s3", "mypy_boto3_s3.client"):
        monkeypatch.setitem(sys.modules, name, None)
    spec = importlib.util.spec_from_file_location("storage_without_stubs", storage.__file__)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, module)  # dataclasses look their module up
    spec.loader.exec_module(module)
    assert module.IMMUTABLE_CACHE == storage.IMMUTABLE_CACHE
