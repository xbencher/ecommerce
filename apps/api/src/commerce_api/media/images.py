"""Validate and re-encode uploaded catalog images.

Trust nothing from the client: the format comes from magic bytes, not the filename or the
declared content type; the image is fully decoded (catching truncated or malicious files) under
a pixel limit, then re-encoded, which drops EXIF/GPS, ICC tricks and anything appended to the
file. Only the re-encoded bytes are stored.
"""

import io
import warnings
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_UPLOAD_BYTES: Final = 15 * 1024 * 1024
MAX_EDGE_PIXELS: Final = 8000
MIN_EDGE_PIXELS: Final = 200
# Decompression-bomb guard: Pillow refuses anything larger before decoding.
MAX_PIXELS: Final = 40_000_000
Image.MAX_IMAGE_PIXELS = MAX_PIXELS


class ImageFormat(StrEnum):
    JPEG = "jpeg"
    PNG = "png"
    WEBP = "webp"


CONTENT_TYPES: Final = {
    ImageFormat.JPEG: "image/jpeg",
    ImageFormat.PNG: "image/png",
    ImageFormat.WEBP: "image/webp",
}
EXTENSIONS: Final = {ImageFormat.JPEG: "jpg", ImageFormat.PNG: "png", ImageFormat.WEBP: "webp"}


class ImageRejectedError(Exception):
    """The upload is not an acceptable image; the message is safe to show the uploader."""


@dataclass(frozen=True, slots=True)
class ProcessedImage:
    data: bytes
    format: ImageFormat
    width: int
    height: int

    @property
    def content_type(self) -> str:
        return CONTENT_TYPES[self.format]

    @property
    def extension(self) -> str:
        return EXTENSIONS[self.format]


def sniff(data: bytes) -> ImageFormat | None:
    if data.startswith(b"\xff\xd8\xff"):
        return ImageFormat.JPEG
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ImageFormat.PNG
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ImageFormat.WEBP
    return None


def process_image(data: bytes, *, max_bytes: int = MAX_UPLOAD_BYTES) -> ProcessedImage:
    """CPU-bound: call from a worker thread."""
    if len(data) > max_bytes:
        msg = f"Images must be {max_bytes // (1024 * 1024)} MB or smaller."
        raise ImageRejectedError(msg)
    fmt = sniff(data)
    if fmt is None:
        msg = "Upload a JPEG, PNG or WebP image."
        raise ImageRejectedError(msg)
    try:
        with warnings.catch_warnings():
            # Over the pixel limit is a rejection everywhere, not a log line.
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            source = Image.open(io.BytesIO(data), formats=[fmt.value.upper()])
        with source:
            if source.width > MAX_EDGE_PIXELS or source.height > MAX_EDGE_PIXELS:
                msg = f"Images can be at most {MAX_EDGE_PIXELS} pixels on each side."
                raise ImageRejectedError(msg)
            # Pillow only warns between MAX_IMAGE_PIXELS and twice that: refuse explicitly,
            # from the header, before any pixel data is decoded.
            if source.width * source.height > MAX_PIXELS:
                msg = f"Images can be at most {MAX_PIXELS // 1_000_000} megapixels."
                raise ImageRejectedError(msg)
            if min(source.width, source.height) < MIN_EDGE_PIXELS:
                msg = f"Images must be at least {MIN_EDGE_PIXELS} pixels on each side."
                raise ImageRejectedError(msg)
            # Apply the EXIF orientation before the metadata is dropped.
            image = ImageOps.exif_transpose(source)
            image.load()
    except (Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        msg = f"Images can be at most {MAX_PIXELS // 1_000_000} megapixels."
        raise ImageRejectedError(msg) from exc
    except (UnidentifiedImageError, OSError, SyntaxError) as exc:
        msg = "This image could not be read. Export it again and retry."
        raise ImageRejectedError(msg) from exc
    return _encode(image, fmt)


def _encode(image: Image.Image, fmt: ImageFormat) -> ProcessedImage:
    out = io.BytesIO()
    if fmt is ImageFormat.JPEG:
        image.convert("RGB").save(out, "JPEG", quality=90, optimize=True, progressive=True)
    elif fmt is ImageFormat.PNG:
        keep_alpha = image.mode in {"RGBA", "LA", "P"}
        image.convert("RGBA" if keep_alpha else "RGB").save(out, "PNG", optimize=True)
    else:
        keep_alpha = image.mode in {"RGBA", "LA", "P"}
        image.convert("RGBA" if keep_alpha else "RGB").save(out, "WEBP", quality=90, method=6)
    return ProcessedImage(data=out.getvalue(), format=fmt, width=image.width, height=image.height)


PREVIEW_EDGE_PIXELS: Final = 1600


def preview_rendition(image: ProcessedImage) -> ProcessedImage:
    """A screen-size copy for live previews: at most 1600 px on the long edge, same format
    (PNG keeps transparency for artwork). CPU-bound: call from a worker thread."""
    with Image.open(io.BytesIO(image.data)) as source:
        source.load()
        copy = source.copy()
    copy.thumbnail((PREVIEW_EDGE_PIXELS, PREVIEW_EDGE_PIXELS), Image.Resampling.LANCZOS)
    return _encode(copy, image.format)


CARD_EDGE_PIXELS: Final = 1200


def card_rendition(image: ProcessedImage) -> ProcessedImage | None:
    """A JPEG copy of a WebP photo, at most 1200 px on the long edge, for social share cards:
    the card renderer and several link-preview crawlers read only JPEG and PNG. None for JPEG
    and PNG, which are used as they are. CPU-bound: call from a worker thread."""
    if image.format is not ImageFormat.WEBP:
        return None
    with Image.open(io.BytesIO(image.data), formats=["WEBP"]) as source:
        source.load()
        copy = source.copy()
    copy.thumbnail((CARD_EDGE_PIXELS, CARD_EDGE_PIXELS), Image.Resampling.LANCZOS)
    if copy.mode in {"RGBA", "LA", "P"}:
        # JPEG has no transparency: flatten onto white, as the storefront shows it.
        rgba = copy.convert("RGBA")
        flat = Image.new("RGB", rgba.size, (255, 255, 255))
        flat.paste(rgba, mask=rgba.getchannel("A"))
        copy = flat
    return _encode(copy, ImageFormat.JPEG)
