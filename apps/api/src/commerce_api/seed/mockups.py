"""Demo mockups for the seeded customisation templates (development and staging only).

Each template points at `seed/mockups/<product>-<side>.png`; this renders a plain silhouette of
the product type for those keys and stores it in the media bucket. The silhouettes are light,
neutral and on a transparent background so the storefront canvas can tint them to the chosen
colour. Real products get photographed mockups uploaded through the admin builder instead.
"""

import io
import math
from collections.abc import Callable
from typing import Final

from PIL import Image, ImageDraw, ImageFilter
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from commerce_api.db.models import Category, CustomizationTemplate, Product
from commerce_api.media.storage import ObjectStorage

_FILL: Final = (236, 232, 224, 255)
_EDGE: Final = (200, 194, 182, 255)
_SHADE: Final = (214, 208, 197, 255)

Painter = Callable[[ImageDraw.ImageDraw, int, int], None]


def _scarf(draw: ImageDraw.ImageDraw, width: int, height: int) -> None:
    side = int(width * 0.84)
    left, top = (width - side) // 2, (height - side) // 2
    draw.rounded_rectangle((left, top, left + side, top + side), 18, _FILL, _EDGE, 6)
    hem = 26
    draw.rounded_rectangle(
        (left + hem, top + hem, left + side - hem, top + side - hem), 10, None, _SHADE, 3
    )


def _muffler(draw: ImageDraw.ImageDraw, width: int, height: int) -> None:
    left, right = int(width * 0.04), int(width * 0.96)
    top, bottom = int(height * 0.06), int(height * 0.96)
    draw.rectangle((left, top, right, bottom - 40), _FILL, _EDGE, 6)
    for x in range(left + 12, right - 4, 22):
        draw.line((x, bottom - 40, x, bottom), _EDGE, 6)
    for y in range(top + 60, bottom - 60, 90):
        draw.line((left + 6, y, right - 6, y), _SHADE, 2)


def _bag(*, flap: bool) -> Painter:
    def paint(draw: ImageDraw.ImageDraw, width: int, height: int) -> None:
        body = (int(width * 0.12), int(height * 0.3), int(width * 0.88), int(height * 0.9))
        handle = (int(width * 0.3), int(height * 0.1), int(width * 0.7), int(height * 0.42))
        draw.arc(handle, 180, 360, _EDGE, 22)
        draw.rounded_rectangle(body, 40, _FILL, _EDGE, 6)
        if flap:
            draw.rounded_rectangle(
                (body[0], body[1], body[2], int(height * 0.48)), 40, _SHADE, _EDGE, 5
            )
            clasp = (width // 2 - 26, int(height * 0.45), width // 2 + 26, int(height * 0.51))
            draw.rounded_rectangle(clasp, 8, _EDGE)
        else:
            draw.line(
                (body[0] + 40, int(height * 0.36), body[2] - 40, int(height * 0.36)), _SHADE, 4
            )

    return paint


def _tee(draw: ImageDraw.ImageDraw, width: int, height: int) -> None:
    cx, top, scale = width / 2, height * 0.14, width / 1150
    points = [
        (-160, 0),
        (-350, 60),
        (-540, 300),
        (-390, 420),
        (-300, 300),
        (-300, 1000),
        (300, 1000),
        (300, 300),
        (390, 420),
        (540, 300),
        (350, 60),
        (160, 0),
    ]
    neck = [(160 * math.cos(t / 10 * math.pi), 80 * math.sin(t / 10 * math.pi)) for t in range(11)]
    outline = [(cx + x * scale, top + y * scale) for x, y in (*points, *neck[1:-1])]
    draw.polygon(outline, _FILL, _EDGE, 6)
    draw.arc(
        (cx - 175 * scale, top - 95 * scale, cx + 175 * scale, top + 95 * scale), 0, 180, _SHADE, 14
    )


_PAINTERS: Final[dict[str, tuple[Painter, Painter]]] = {
    "bandanas": (_scarf, _scarf),
    "mufflers": (_muffler, _muffler),
    "handbags": (_bag(flap=True), _bag(flap=False)),
    "t-shirts": (_tee, _tee),
}


def render_mockup(category_slug: str, side: str, width: int, height: int) -> bytes:
    """A PNG silhouette for the category's product type (plain card for anything else)."""
    image = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    front, back = _PAINTERS.get(category_slug, (_scarf, _scarf))
    (front if side == "front" else back)(ImageDraw.Draw(image), width, height)
    # A soft edge reads as fabric or leather rather than a flat vector shape.
    image = image.filter(ImageFilter.GaussianBlur(1.2))
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", optimize=True)
    return buffer.getvalue()


async def store_seed_mockups(session: AsyncSession, storage: ObjectStorage) -> int:
    """Renders and stores every seeded template's mockups; returns how many were written."""
    rows = await session.execute(
        select(CustomizationTemplate, Category.slug)
        .join(Product, Product.id == CustomizationTemplate.product_id)
        .join(Category, Category.id == Product.category_id)
        .where(CustomizationTemplate.mockup_front_key.startswith("seed/mockups/"))
    )
    written = 0
    for template, category_slug in rows:
        sides = [("front", template.mockup_front_key)]
        if template.mockup_back_key is not None:
            sides.append(("back", template.mockup_back_key))
        for side, key in sides:
            png = render_mockup(category_slug, side, template.mockup_width, template.mockup_height)
            await storage.put(key, png, "image/png")
            written += 1
    return written
