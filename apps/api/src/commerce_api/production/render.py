"""Server-side drawing of a design: the customer's proof and the print-ready artwork.

The proof follows the storefront preview's rules exactly (`apps/web/src/lib/design.ts`,
`components/design-canvas.tsx`), so what the customer approves is what they designed:
- the mockup is tinted with the base colour by multiply, keeping the mockup's own alpha;
- a material's texture is laid over it the same way at 45% strength;
- each image is fitted inside its zone ("contain"), scaled, centred on its placement point,
  rotated about that centre and clipped to the zone;
- lettering is centred in its zone at the largest size where the lines fill at most 80% of
  the zone's height and 90% of its width, with 1.1 line spacing.

Print artwork draws the same zone content alone, at 300 DPI of the zone's physical size when
the template gives one (else at the artwork's native resolution), on a transparent canvas.
All inputs are bytes already in hand: nothing here touches the network or the database.
"""

import io
import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Final

from PIL import Image, ImageChops, ImageColor, ImageDraw, ImageFont

from commerce_api.domain.customization import Placement, Zone
from commerce_api.orders.production import Artwork, Lettering, ProductionSpec

FONTS: Final = Path(__file__).parent / "fonts"
PROOF_WIDTH: Final = 1600
PRINT_DPI: Final = 300
MM_PER_INCH: Final = 25.4
TEXTURE_STRENGTH: Final = 0.45
# Decoded size limit for any single input (the upload pipeline already bounds uploads).
MAX_PIXELS: Final = 60_000_000
# Print canvases above this are refused rather than allocated (about 2 m x 2 m at 300 DPI
# would be far beyond it; zones are capped at 2000 mm by the template schema).
MAX_PRINT_PIXELS: Final = 120_000_000
_IVORY: Final = (247, 243, 236)
# Stable failure codes, stored on the review row and shown to staff.
IMAGE_TOO_LARGE: Final = "image_too_large"
IMAGE_UNREADABLE: Final = "image_unreadable"
PRINT_TOO_LARGE: Final = "print_too_large"
ARTWORK_MISSING: Final = "artwork_missing"
_MIN_FONT: Final = 6

_FONT_FILES: Final[Mapping[str, tuple[str, int | None]]] = {
    "Cormorant Garamond": ("CormorantGaramond-Medium.ttf", None),
    "Bodoni Moda": ("BodoniModa-Medium.ttf", None),
    "Pinyon Script": ("PinyonScript-Regular.ttf", None),
    "Cinzel": ("Cinzel-Medium.ttf", None),
    # Shipped unmodified (Reserved Font Name): the weight is chosen here instead.
    "Playfair Display": ("PlayfairDisplay-Variable.ttf", 500),
    "Great Vibes": ("GreatVibes-Regular.ttf", None),
}


class RenderError(Exception):
    """An input cannot be drawn (missing, unreadable or too large). `code` is stable."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def open_image(data: bytes) -> Image.Image:
    """Decodes untrusted-but-scanned bytes with a hard pixel limit, fully loaded."""
    try:
        with Image.open(io.BytesIO(data)) as probe:
            if probe.width * probe.height > MAX_PIXELS:
                raise RenderError(IMAGE_TOO_LARGE)
            probe.load()
            return probe.convert("RGBA")
    except (OSError, Image.DecompressionBombError) as exc:
        raise RenderError(IMAGE_UNREADABLE) from exc


@lru_cache(maxsize=64)
def _font(family: str, size: int) -> ImageFont.FreeTypeFont:
    name, weight = _FONT_FILES.get(family, _FONT_FILES["Cormorant Garamond"])
    font = ImageFont.truetype(str(FONTS / name), size)
    if weight is not None:
        font.set_variation_by_axes([weight])
    return font


@dataclass(frozen=True, slots=True)
class Box:
    x: float
    y: float
    width: float
    height: float


def zone_box(zone: Zone, width: int, height: int) -> Box:
    return Box(zone.x * width, zone.y * height, zone.width * width, zone.height * height)


def placed_box(zone: Box, image_width: int, image_height: int, at: Placement) -> Box:
    fit = min(zone.width / image_width, zone.height / image_height) * at.scale
    width, height = image_width * fit, image_height * fit
    return Box(
        zone.x + at.x * zone.width - width / 2,
        zone.y + at.y * zone.height - height / 2,
        width,
        height,
    )


def fit_font_size(lines: list[str], box: Box, measure: Callable[[str, int], float]) -> int:
    by_height = (box.height * 0.8) / max(1, len(lines))
    size = max(_MIN_FONT, math.floor(by_height))
    while size > _MIN_FONT and any(measure(line, size) > box.width * 0.9 for line in lines):
        size -= 1
    return size


def _shade(base: Image.Image, fill: Image.Image) -> Image.Image:
    """`fill` multiplied into the mockup, inside the mockup's own silhouette."""
    shaded = ImageChops.multiply(base.convert("RGB"), fill.convert("RGB")).convert("RGBA")
    shaded.putalpha(base.getchannel("A"))
    return shaded


def _tile(texture: Image.Image, width: int, height: int) -> Image.Image:
    tiled = Image.new("RGBA", (width, height))
    for top in range(0, height, texture.height):
        for left in range(0, width, texture.width):
            tiled.paste(texture, (left, top))
    return tiled


def _draw_artwork(canvas: Image.Image, box: Box, picture: Image.Image, at: Placement) -> None:
    placed = placed_box(box, picture.width, picture.height, at)
    size = (max(1, round(placed.width)), max(1, round(placed.height)))
    scaled = picture.resize(size, Image.Resampling.LANCZOS)
    # Positive rotation is clockwise on a canvas, counter-clockwise in Pillow.
    turned = scaled.rotate(-at.rotation, resample=Image.Resampling.BICUBIC, expand=True)
    centre_x, centre_y = placed.x + placed.width / 2, placed.y + placed.height / 2
    layer = Image.new("RGBA", canvas.size)
    layer.paste(turned, (round(centre_x - turned.width / 2), round(centre_y - turned.height / 2)))
    clip = Image.new("L", canvas.size, 0)
    ImageDraw.Draw(clip).rectangle(
        (box.x, box.y, box.x + box.width - 1, box.y + box.height - 1), fill=255
    )
    layer.putalpha(ImageChops.multiply(layer.getchannel("A"), clip))
    canvas.alpha_composite(layer)


def _draw_lettering(canvas: Image.Image, box: Box, text: Lettering) -> None:
    def measure(line: str, size: int) -> float:
        return _font(text.font_family, size).getlength(line)

    size = fit_font_size(text.lines, box, measure)
    font = _font(text.font_family, size)
    draw = ImageDraw.Draw(canvas)
    top = box.y + box.height / 2 - ((len(text.lines) - 1) * size * 1.1) / 2
    for index, line in enumerate(text.lines):
        draw.text(
            (box.x + box.width / 2, top + index * size * 1.1),
            line,
            font=font,
            fill=ImageColor.getrgb(text.color_hex),
            anchor="mm",
        )


@dataclass(frozen=True, slots=True)
class Assets:
    """Decoded inputs: the mockups, the material texture, and each upload's image."""

    front: Image.Image
    back: Image.Image | None
    texture: Image.Image | None
    pictures: Mapping[str, Image.Image]


def _side(spec: ProductionSpec, assets: Assets, side: str, width: int) -> Image.Image:
    mockup = assets.front if side == "front" or assets.back is None else assets.back
    height = round(width * spec.mockup_height / spec.mockup_width)
    base = mockup.resize((width, height), Image.Resampling.LANCZOS)
    canvas = Image.new("RGBA", (width, height), (*_IVORY, 255))
    piece = (
        base
        if spec.base_hex is None
        else _shade(base, Image.new("RGB", base.size, ImageColor.getrgb(spec.base_hex)))
    )
    canvas.alpha_composite(piece)
    if assets.texture is not None:
        textured = _shade(base, _tile(assets.texture, width, height))
        alpha = textured.getchannel("A").point(lambda v: round(v * TEXTURE_STRENGTH))
        textured.putalpha(alpha)
        canvas.alpha_composite(textured)
    zones = {zone.id: zone for zone in spec.zones if zone.side == side}
    for art in spec.artworks:
        zone = zones.get(art.zone)
        picture = assets.pictures.get(str(art.upload_id))
        if zone is not None and picture is not None:
            _draw_artwork(canvas, zone_box(zone, width, height), picture, art.placement)
    for text in spec.lettering:
        zone = zones.get(text.zone)
        if zone is not None:
            _draw_lettering(canvas, zone_box(zone, width, height), text)
    return canvas


def sides_used(spec: ProductionSpec) -> list[str]:
    used = {zone.side for zone in spec.zones} & {
        zone.side
        for zone in spec.zones
        if any(a.zone == zone.id for a in spec.artworks)
        or any(t.zone == zone.id for t in spec.lettering)
    }
    if spec.mockup_back_key is None:
        used.discard("back")
    return ["front", *(["back"] if "back" in used else [])]


def proof_images(
    spec: ProductionSpec, assets: Assets, width: int = PROOF_WIDTH
) -> list[Image.Image]:
    return [_side(spec, assets, side, width) for side in sides_used(spec)]


def proof_jpeg(images: list[Image.Image]) -> bytes:
    """Front and back side by side, on ivory, as one JPEG."""
    gap = 40
    width = sum(image.width for image in images) + gap * (len(images) - 1)
    height = max(image.height for image in images)
    sheet = Image.new("RGB", (width, height), _IVORY)
    left = 0
    for image in images:
        sheet.paste(image.convert("RGB"), (left, 0))
        left += image.width + gap
    out = io.BytesIO()
    sheet.save(out, format="JPEG", quality=86, optimize=True, progressive=True)
    return out.getvalue()


def _print_size(zone: Zone, spec: ProductionSpec, art_scale: float) -> tuple[int, int]:
    if zone.width_mm is not None and zone.height_mm is not None:
        return (
            round(zone.width_mm / MM_PER_INCH * PRINT_DPI),
            round(zone.height_mm / MM_PER_INCH * PRINT_DPI),
        )
    # No physical size: the zone at the mockup's resolution, enlarged to the artwork's own.
    return (
        max(1, round(zone.width * spec.mockup_width * art_scale)),
        max(1, round(zone.height * spec.mockup_height * art_scale)),
    )


def print_artwork(spec: ProductionSpec, zone: Zone, pictures: Mapping[str, Image.Image]) -> bytes:
    """One zone's content alone, print resolution, transparent background, as PNG."""
    arts: list[Artwork] = [a for a in spec.artworks if a.zone == zone.id]
    letters = [t for t in spec.lettering if t.zone == zone.id]
    zone_px_w = zone.width * spec.mockup_width
    scale = max(
        [
            1.0,
            *(
                pictures[str(a.upload_id)].width / zone_px_w
                for a in arts
                if str(a.upload_id) in pictures
            ),
        ]
    )
    width, height = _print_size(zone, spec, scale)
    if width * height > MAX_PRINT_PIXELS:
        raise RenderError(PRINT_TOO_LARGE)
    canvas = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    whole = Box(0, 0, width, height)
    for art in arts:
        picture = pictures.get(str(art.upload_id))
        if picture is None:
            raise RenderError(ARTWORK_MISSING)
        _draw_artwork(canvas, whole, picture, art.placement)
    for text in letters:
        _draw_lettering(canvas, whole, text)
    out = io.BytesIO()
    canvas.save(out, format="PNG", dpi=(PRINT_DPI, PRINT_DPI), optimize=True)
    return out.getvalue()
