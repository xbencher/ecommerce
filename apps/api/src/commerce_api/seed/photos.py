"""Demo product photos for the seeded catalog (development and staging only).

Each seeded product gets two studio-style renders: the cover (laid flat, in its first colour)
and a second view (styled, in its second colour when it has one), which product cards fade to
on hover. They go through the same pipeline as an admin upload (re-encoded, with a JPEG share
card copy for WebP), so pages, share cards and the gallery behave as with real photography.
Products that already have any photo are left alone, so real uploads are never replaced.
"""

import io
import math
import random
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Final

import anyio
from PIL import Image, ImageChops, ImageDraw, ImageFilter
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from commerce_api.catalog.products import visibility_tags
from commerce_api.db.enums import MediaKind
from commerce_api.db.ids import uuid7
from commerce_api.db.models import Category, Product, ProductMedia
from commerce_api.media.images import ProcessedImage, card_rendition, process_image
from commerce_api.media.storage import ObjectStorage
from commerce_api.seed.catalog_data import ATTRIBUTES, CATEGORIES

WIDTH: Final = 1200
HEIGHT: Final = 1600
_IMAGE_WORK: Final = anyio.CapacityLimiter(1)
# Luma (0-255) below which a material counts as near-black, and as dark.
_NEAR_BLACK: Final = 40
_DARK: Final = 120

RGB = tuple[int, int, int]
Painter = Callable[[Image.Image, RGB, RGB, random.Random], None]

_COLOURS: Final[dict[str, tuple[str, str]]] = {
    code: (label, hex_color)
    for attribute in ATTRIBUTES
    if attribute.code == "color"
    for code, label, hex_color in attribute.values
    if hex_color is not None
}


def _rgb(hex_color: str) -> RGB:
    value = hex_color.lstrip("#")
    return (int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16))


def _mix(a: RGB, b: RGB, amount: float) -> RGB:
    """`amount` of b mixed into a."""
    return (
        round(a[0] + (b[0] - a[0]) * amount),
        round(a[1] + (b[1] - a[1]) * amount),
        round(a[2] + (b[2] - a[2]) * amount),
    )


def _luma(c: RGB) -> float:
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def _edge(c: RGB, amount: float = 0.22) -> RGB:
    """Seams and shading: darker on light materials, lighter on near-black ones."""
    if _luma(c) < _NEAR_BLACK:
        return _mix(c, (255, 255, 255), amount * 0.9)
    return _mix(c, (0, 0, 0), amount)


def _contrast_tone(c: RGB) -> RGB:
    """A pattern colour that reads on the base: lighter on dark cloth, darker on light."""
    return _mix(c, (255, 255, 255), 0.45) if _luma(c) < _DARK else _mix(c, (20, 18, 16), 0.35)


# ---------------------------------------------------------------- studio


def _backdrop(tint: RGB) -> Image.Image:
    """A sweep from wall to floor, lightly tinted towards the product colour."""
    top = _mix((238, 236, 233), tint, 0.06)
    bottom = _mix((214, 210, 204), tint, 0.1)
    image = Image.new("RGB", (WIDTH, HEIGHT))
    draw = ImageDraw.Draw(image)
    for y in range(HEIGHT):
        draw.line((0, y, WIDTH, y), _mix(top, bottom, (y / HEIGHT) ** 1.6))
    return image


def _shadow(image: Image.Image, box: tuple[int, int, int, int], strength: int = 110) -> None:
    mask = Image.new("L", image.size, 0)
    ImageDraw.Draw(mask).ellipse(box, fill=strength)
    mask = mask.filter(ImageFilter.GaussianBlur(45))
    image.paste((40, 34, 28), (0, 0), mask)


def _texture(layer: Image.Image, amount: int = 14) -> Image.Image:
    """Fine grain so flat fills read as cloth or leather."""
    noise = Image.effect_noise(layer.size, 40).convert("RGB")
    return Image.blend(layer.convert("RGB"), noise, amount / 255)


def _place(image: Image.Image, layer: Image.Image, mask: Image.Image) -> None:
    textured = _texture(layer)
    mask = mask.filter(ImageFilter.GaussianBlur(1.5))
    image.paste(textured, (0, 0), mask)


def _highlight(image: Image.Image, mask: Image.Image, strength: int = 60) -> None:
    """A soft key light from the top left, clipped to the product."""
    light = Image.new("L", image.size, 0)
    ImageDraw.Draw(light).ellipse(
        (-WIDTH // 3, -HEIGHT // 4, WIDTH // 1.4, HEIGHT // 1.8), fill=strength
    )
    light = ImageChops.multiply(light.filter(ImageFilter.GaussianBlur(160)), mask)
    image.paste((255, 255, 255), (0, 0), light)


# ---------------------------------------------------------------- bandanas


def _paisley(draw: ImageDraw.ImageDraw, x: float, y: float, size: float, colour: RGB) -> None:
    draw.ellipse((x - size, y - size * 0.7, x + size, y + size * 0.7), outline=colour, width=6)
    draw.ellipse((x - size * 0.45, y - size * 0.3, x + size * 0.45, y + size * 0.3), fill=colour)
    draw.line((x + size * 0.8, y - size * 0.4, x + size * 1.4, y - size * 1.1), colour, 6)


def _bandana_flat(image: Image.Image, base: RGB, accent: RGB, rng: random.Random) -> None:
    cx, cy, half = WIDTH // 2, int(HEIGHT * 0.46), int(WIDTH * 0.4)
    diamond = [(cx, cy - half), (cx + half, cy), (cx, cy + half), (cx - half, cy)]
    _shadow(image, (cx - half, cy + half - 60, cx + half, cy + half + 90))
    layer = Image.new("RGB", image.size, base)
    draw = ImageDraw.Draw(layer)
    tone = _contrast_tone(base)
    # Border band in the accent colour, then a paisley field.
    inset = [(cx, cy - half + 70), (cx + half - 70, cy), (cx, cy + half - 70), (cx - half + 70, cy)]
    draw.polygon(diamond, fill=accent)
    draw.polygon(inset, fill=base)
    for row in range(-8, 9):
        for col in range(-8, 9):
            x = cx + col * 92 + (46 if row % 2 else 0)
            y = cy + row * 84
            if abs(x - cx) + abs(y - cy) < half - 150:
                _paisley(draw, x, y, 26 + rng.random() * 8, tone)
    mask = Image.new("L", image.size, 0)
    ImageDraw.Draw(mask).polygon(diamond, fill=255)
    _place(image, layer, mask)
    _highlight(image, mask)


def _bandana_styled(image: Image.Image, base: RGB, accent: RGB, _rng: random.Random) -> None:
    """Folded into a triangle and knotted, as worn."""
    cx, top = WIDTH // 2, int(HEIGHT * 0.28)
    tri = [(cx - 440, top), (cx + 440, top), (cx, top + 620)]
    _shadow(image, (cx - 420, top + 560, cx + 420, top + 760))
    layer = Image.new("RGB", image.size, base)
    draw = ImageDraw.Draw(layer)
    tone = _contrast_tone(base)
    for i in range(14):
        y = top + 40 + i * 44
        draw.line((cx - 420 + i * 30, y, cx + 420 - i * 30, y), tone, 5)
    draw.line((cx - 440, top + 8, cx + 440, top + 8), accent, 26)
    # The knot and its two tails.
    draw.ellipse((cx - 70, top - 70, cx + 70, top + 60), fill=_mix(base, (0, 0, 0), 0.15))
    draw.polygon([(cx - 40, top), (cx - 260, top - 210), (cx - 180, top - 250)], fill=base)
    draw.polygon([(cx + 40, top), (cx + 280, top - 190), (cx + 210, top - 240)], fill=base)
    mask = Image.new("L", image.size, 0)
    m = ImageDraw.Draw(mask)
    m.polygon(tri, fill=255)
    m.ellipse((cx - 70, top - 70, cx + 70, top + 60), fill=255)
    m.polygon([(cx - 40, top), (cx - 260, top - 210), (cx - 180, top - 250)], fill=255)
    m.polygon([(cx + 40, top), (cx + 280, top - 190), (cx + 210, top - 240)], fill=255)
    _place(image, layer, mask)
    _highlight(image, mask)


# ---------------------------------------------------------------- mufflers


def _muffler_draped(image: Image.Image, base: RGB, accent: RGB, rng: random.Random) -> None:
    """Hung in a long drape with fringed ends."""
    left, right = int(WIDTH * 0.34), int(WIDTH * 0.66)
    top, bottom = int(HEIGHT * 0.08), int(HEIGHT * 0.86)
    _shadow(image, (left - 120, bottom - 30, right + 120, bottom + 120), 90)
    sway = [(left + math.sin(t / 7) * 24, top + t * (bottom - top) / 60) for t in range(61)]
    outline = [*sway, *[(x + (right - left), y) for x, y in reversed(sway)]]
    layer = Image.new("RGB", image.size, base)
    draw = ImageDraw.Draw(layer)
    tone = _contrast_tone(base)
    for y in range(top + 160, bottom - 80, 150):
        draw.rectangle((0, y, WIDTH, y + 26), fill=accent)
        draw.rectangle((0, y + 44, WIDTH, y + 52), fill=tone)
    for x in range(0, WIDTH, 14):
        draw.line((x, top, x, bottom), _mix(base, tone, 0.12), 2)
    mask = Image.new("L", image.size, 0)
    m = ImageDraw.Draw(mask)
    m.polygon(outline, fill=255)
    end = sway[-1][0]
    for x in range(int(end) + 6, int(end + right - left) - 4, 18):
        m.line((x, bottom, x + rng.randint(-6, 6), bottom + 70 + rng.randint(-10, 10)), 255, 7)
    _place(image, layer, mask)
    _highlight(image, mask, 50)


def _muffler_folded(image: Image.Image, base: RGB, accent: RGB, _rng: random.Random) -> None:
    """Folded and stacked, showing the weave and the stripe."""
    left, right = int(WIDTH * 0.16), int(WIDTH * 0.84)
    top = int(HEIGHT * 0.34)
    _shadow(image, (left - 40, top + 600, right + 40, top + 760))
    layer = Image.new("RGB", image.size, base)
    draw = ImageDraw.Draw(layer)
    tone = _contrast_tone(base)
    mask = Image.new("L", image.size, 0)
    m = ImageDraw.Draw(mask)
    for fold in range(4):
        y0 = top + fold * 160
        shade = _mix(base, (0, 0, 0), 0.04 * fold)
        draw.rounded_rectangle((left, y0, right, y0 + 170), 40, fill=shade)
        draw.rectangle((left + 60, y0 + 70, right - 60, y0 + 92), fill=accent)
        for x in range(left, right, 12):
            draw.line((x, y0 + 8, x, y0 + 160), _mix(shade, tone, 0.15), 2)
        m.rounded_rectangle((left, y0, right, y0 + 170), 40, fill=255)
    _place(image, layer, mask)
    _highlight(image, mask, 45)


# ---------------------------------------------------------------- handbags


def _bag_front(image: Image.Image, base: RGB, accent: RGB, _rng: random.Random) -> None:
    body = (int(WIDTH * 0.16), int(HEIGHT * 0.38), int(WIDTH * 0.84), int(HEIGHT * 0.8))
    handle = (int(WIDTH * 0.3), int(HEIGHT * 0.2), int(WIDTH * 0.7), int(HEIGHT * 0.5))
    _shadow(image, (body[0] - 30, body[3] - 40, body[2] + 30, body[3] + 110))
    hardware = (198, 166, 98) if accent == base else _mix(accent, (210, 180, 110), 0.5)
    layer = Image.new("RGB", image.size, base)
    draw = ImageDraw.Draw(layer)
    dark = _edge(base)
    draw.rounded_rectangle(body, 60, fill=base, outline=dark, width=8)
    flap_bottom = int(HEIGHT * 0.56)
    draw.rounded_rectangle((body[0], body[1], body[2], flap_bottom), 60, fill=dark)
    draw.rounded_rectangle(
        (body[0] + 18, body[1] + 18, body[2] - 18, flap_bottom - 18), 48, fill=base
    )
    # Stitching just inside the edge.
    for x in range(body[0] + 50, body[2] - 50, 28):
        draw.line((x, body[3] - 36, x + 12, body[3] - 36), dark, 3)
    clasp = (WIDTH // 2 - 46, flap_bottom - 30, WIDTH // 2 + 46, flap_bottom + 30)
    draw.rounded_rectangle(clasp, 14, fill=hardware)
    mask = Image.new("L", image.size, 0)
    m = ImageDraw.Draw(mask)
    m.rounded_rectangle(body, 60, fill=255)
    m.arc(handle, 180, 360, 255, 34)
    handle_layer = Image.new("RGB", image.size, dark)
    _place(image, handle_layer, mask)
    body_mask = Image.new("L", image.size, 0)
    ImageDraw.Draw(body_mask).rounded_rectangle(body, 60, fill=255)
    _place(image, layer, body_mask)
    _highlight(image, body_mask, 70)


def _bag_angle(image: Image.Image, base: RGB, accent: RGB, _rng: random.Random) -> None:
    """Three-quarter view: the gusset shows on the right."""
    front = [(260, 640), (820, 600), (840, 1260), (240, 1290)]
    side = [(820, 600), (990, 660), (1000, 1210), (840, 1260)]
    _shadow(image, (200, 1210, 1060, 1380))
    dark = _edge(base, 0.25)
    layer = Image.new("RGB", image.size, base)
    draw = ImageDraw.Draw(layer)
    draw.polygon(front, fill=base)
    draw.polygon(side, fill=_edge(base, 0.14))
    draw.line((260, 820, 820, 790), dark, 10)
    draw.rectangle((500, 900, 600, 940), fill=_mix(accent, (210, 180, 110), 0.5))
    mask = Image.new("L", image.size, 0)
    m = ImageDraw.Draw(mask)
    m.polygon(front, fill=255)
    m.polygon(side, fill=255)
    strap = Image.new("L", image.size, 0)
    ImageDraw.Draw(strap).arc((380, 330, 860, 900), 195, 350, 255, 30)
    _place(image, Image.new("RGB", image.size, dark), strap)
    _place(image, layer, mask)
    _highlight(image, mask, 70)


# ---------------------------------------------------------------- t-shirts


def _tee_outline(cx: int, top: int, scale: float) -> list[tuple[float, float]]:
    """A flat-laid crew-neck tee, clockwise from the left of the collar."""
    points = [
        (-160, 0),
        (-350, 60),
        (-520, 280),
        (-380, 400),
        (-300, 290),
        (-300, 940),
        (300, 940),
        (300, 290),
        (380, 400),
        (520, 280),
        (350, 60),
        (160, 0),
    ]
    neck = [(160 * math.cos(t / 10 * math.pi), 80 * math.sin(t / 10 * math.pi)) for t in range(11)]
    return [(cx + x * scale, top + y * scale) for x, y in (*points, *neck[1:-1])]


def _tee_front(image: Image.Image, base: RGB, accent: RGB, _rng: random.Random) -> None:
    cx, top = WIDTH // 2, int(HEIGHT * 0.2)
    outline = _tee_outline(cx, top, 1.0)
    _shadow(image, (cx - 360, top + 880, cx + 360, top + 1040), 90)
    layer = Image.new("RGB", image.size, base)
    draw = ImageDraw.Draw(layer)
    dark = _edge(base, 0.18)
    # Collar rib, sleeve hems and a few soft folds.
    draw.arc((cx - 175, top - 95, cx + 175, top + 95), 0, 180, dark, 22)
    draw.line((cx - 520, top + 280, cx - 380, top + 400), dark, 10)
    draw.line((cx + 520, top + 280, cx + 380, top + 400), dark, 10)
    draw.line((cx - 300, top + 915, cx + 300, top + 915), dark, 6)
    # Chest graphic in the accent colour: a ring and a wordmark bar.
    graphic = accent if abs(_luma(accent) - _luma(base)) > _NEAR_BLACK else _contrast_tone(base)
    draw.ellipse((cx - 110, top + 230, cx + 110, top + 450), outline=graphic, width=16)
    draw.rounded_rectangle((cx - 150, top + 490, cx + 150, top + 520), 15, fill=graphic)
    mask = Image.new("L", image.size, 0)
    ImageDraw.Draw(mask).polygon(outline, fill=255)
    _place(image, layer, mask)
    _highlight(image, mask, 55)


def _tee_folded(image: Image.Image, base: RGB, accent: RGB, _rng: random.Random) -> None:
    """Folded on a stack: the second colour peeks out underneath."""
    left, right, top = int(WIDTH * 0.2), int(WIDTH * 0.8), int(HEIGHT * 0.36)
    _shadow(image, (left - 40, top + 640, right + 40, top + 800))
    for offset, colour in ((70, accent), (0, base)):
        box = (left, top + offset + 40, right, top + offset + 640)
        layer = Image.new("RGB", image.size, colour)
        draw = ImageDraw.Draw(layer)
        dark = _edge(colour, 0.2)
        draw.line((box[0] + 120, box[1], box[0] + 120, box[3]), _edge(colour, 0.08), 8)
        draw.line((box[2] - 120, box[1], box[2] - 120, box[3]), _edge(colour, 0.08), 8)
        cx = WIDTH // 2
        draw.arc((cx - 150, box[1] - 60, cx + 150, box[1] + 110), 0, 180, dark, 20)
        draw.chord((cx - 130, box[1] - 60, cx + 130, box[1] + 90), 0, 180, _edge(colour, 0.35))
        draw.line((box[0] + 30, box[3] - 30, box[2] - 30, box[3] - 30), dark, 5)
        mask = Image.new("L", image.size, 0)
        ImageDraw.Draw(mask).rounded_rectangle(box, 36, fill=255)
        _place(image, layer, mask)
        _highlight(image, mask, 45)


_VIEWS: Final[dict[str, tuple[tuple[Painter, str], tuple[Painter, str]]]] = {
    "bandanas": ((_bandana_flat, "laid flat"), (_bandana_styled, "folded and knotted")),
    "mufflers": ((_muffler_draped, "draped"), (_muffler_folded, "folded")),
    "handbags": ((_bag_front, "from the front"), (_bag_angle, "at a three-quarter angle")),
    "t-shirts": ((_tee_front, "laid flat"), (_tee_folded, "folded on a stack")),
}


def render_photo(category_slug: str, view: int, base: str, accent: str, seed: str) -> bytes:
    """A 3:4 studio render (PNG) of one view of a product in its colours."""
    base_rgb, accent_rgb = _rgb(base), _rgb(accent)
    painter = _VIEWS.get(category_slug, _VIEWS["bandanas"])[view][0]
    rng = random.Random(f"{seed}:{view}")  # noqa: S311 - decoration, not security
    image = _backdrop(base_rgb)
    painter(image, base_rgb, accent_rgb, rng)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", optimize=True)
    return buffer.getvalue()


# ---------------------------------------------------------------- storing


@dataclass(frozen=True, slots=True)
class _Shot:
    view: int
    colour_code: str
    accent_code: str


def _shots(colours: tuple[str, ...]) -> list[_Shot]:
    first = colours[0] if colours else "noir"
    second = colours[1] if len(colours) > 1 else first
    # Each view's accent is the other colour, so a two-colour product shows both.
    return [_Shot(0, first, second), _Shot(1, second, first)]


async def _store(
    storage: ObjectStorage, product_id: uuid.UUID, png: bytes
) -> tuple[str, str | None, ProcessedImage]:
    image = await anyio.to_thread.run_sync(process_image, png, limiter=_IMAGE_WORK)
    card = await anyio.to_thread.run_sync(card_rendition, image, limiter=_IMAGE_WORK)
    key = f"products/{product_id}/{uuid7()}.{image.extension}"
    await storage.put(key, image.data, image.content_type)
    card_key = None
    if card is not None:
        card_key = f"products/{product_id}/{uuid7()}-card.jpg"
        await storage.put(card_key, card.data, card.content_type)
    return key, card_key, image


async def store_seed_photos(session: AsyncSession, storage: ObjectStorage) -> tuple[int, set[str]]:
    """Two photos for each seeded product that has none; the number written and the cache tags
    of the products that changed."""
    written = 0
    tags: set[str] = set()
    for category in CATEGORIES:
        for spec in category.products:
            row = await session.execute(
                select(Product, Category.slug)
                .join(Category, Category.id == Product.category_id)
                .where(Product.slug == spec.slug, Category.slug == category.slug)
            )
            found = row.first()
            if found is None:
                continue
            product, category_slug = found
            existing = await session.scalar(
                select(func.count()).where(ProductMedia.product_id == product.id)
            )
            if existing:
                continue
            for position, shot in enumerate(_shots(spec.colors)):
                label, base = _COLOURS.get(shot.colour_code, ("Noir", "#0B0B0C"))
                _, accent = _COLOURS.get(shot.accent_code, (label, base))
                description = _VIEWS.get(category_slug, _VIEWS["bandanas"])[shot.view][1]
                png = render_photo(category_slug, shot.view, base, accent, spec.slug)
                key, card_key, image = await _store(storage, product.id, png)
                session.add(
                    ProductMedia(
                        product_id=product.id,
                        kind=MediaKind.IMAGE,
                        storage_key=key,
                        card_key=card_key,
                        alt_text=f"{product.name} in {label}, {description}",
                        width=image.width,
                        height=image.height,
                        position=position,
                    )
                )
                written += 1
            await session.commit()
            tags.update(visibility_tags(product, product.category_id))
    return written, tags
