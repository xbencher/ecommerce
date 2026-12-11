"""Schemas for the customisation JSONB columns. Nothing is written to those columns without
passing through these models, and the same models validate data read back."""

import re
import unicodedata
import uuid
from enum import StrEnum
from typing import Annotated, Literal, Self, get_args

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, model_validator

from commerce_api.db.enums import CustomizationKind

Code = Annotated[str, Field(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$", max_length=64)]
HexColor = Annotated[str, Field(pattern=r"^#[0-9A-Fa-f]{6}$")]
Fraction = Annotated[float, Field(ge=0, le=1)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


# ------------------------------------------------------------------ template zones


class Zone(_Strict):
    """A print/embroidery area on the mockup, in fractions of the mockup size (0-1)."""

    id: Code
    label: Annotated[str, Field(min_length=1, max_length=60)]
    side: Literal["front", "back"]
    x: Fraction
    y: Fraction
    width: Annotated[float, Field(gt=0, le=1)]
    height: Annotated[float, Field(gt=0, le=1)]
    methods: Annotated[list[Literal["print", "embroidery"]], Field(min_length=1, max_length=2)]
    # Physical size on the finished piece, for the artwork resolution (DPI) check. Optional:
    # without it the check is skipped for this zone.
    width_mm: Annotated[int, Field(ge=5, le=2000)] | None = None
    height_mm: Annotated[int, Field(ge=5, le=2000)] | None = None

    @model_validator(mode="after")
    def _inside_mockup(self) -> Self:
        if self.x + self.width > 1 or self.y + self.height > 1:
            msg = "zone must lie inside the mockup"
            raise ValueError(msg)
        if len(set(self.methods)) != len(self.methods):
            msg = "methods must be unique"
            raise ValueError(msg)
        return self


_zones_adapter = TypeAdapter(list[Zone])


def parse_zones(value: object) -> list[Zone]:
    zones = _zones_adapter.validate_python(value)
    ids = [zone.id for zone in zones]
    if len(set(ids)) != len(ids):
        msg = "zone ids must be unique"
        raise ValueError(msg)
    return zones


# ------------------------------------------------------------------ fonts

# Lettering fonts the atelier can produce and the storefront self-hosts for the live preview.
# A closed list: an admin picks from it, so the preview never depends on a font the site does
# not ship (and the CSP never has to allow a font host).
FontFamily = Literal[
    "Cormorant Garamond",
    "Bodoni Moda",
    "Pinyon Script",
    "Cinzel",
    "Playfair Display",
    "Great Vibes",
]
FONT_FAMILIES: tuple[str, ...] = get_args(FontFamily)


# ------------------------------------------------------------------ option config


class TextCharset(StrEnum):
    """Allowed characters for custom text. Named sets instead of admin-supplied regexes:
    no ReDoS, no surprises, and the storefront can show the rule in words."""

    MONOGRAM = "monogram"  # A-Z and full stops: "A.K."
    LATIN_TEXT = "latin_text"  # letters, digits, space and . , ' & - ! ?


_CHARSET_PATTERNS: dict[TextCharset, re.Pattern[str]] = {
    TextCharset.MONOGRAM: re.compile(r"[A-Za-z.]+"),
    TextCharset.LATIN_TEXT: re.compile(r"[A-Za-z0-9 .,'&!?-]+"),
}


class ColorConfig(_Strict):
    applies_to: Literal["base", "trim", "thread"] = "base"


class MaterialConfig(_Strict):
    pass


class ImageConfig(_Strict):
    zone_ids: Annotated[list[Code], Field(min_length=1)]
    max_images: Annotated[int, Field(ge=1, le=4)] = 1


class TextConfig(_Strict):
    zone_ids: Annotated[list[Code], Field(min_length=1)]
    max_length: Annotated[int, Field(ge=1, le=60)]
    # JSON stores the enum as its string value.
    charset: Annotated[TextCharset, Field(strict=False)]
    max_lines: Annotated[int, Field(ge=1, le=3)] = 1
    uppercase: bool = False


class FontConfig(_Strict):
    pass


type OptionConfig = ColorConfig | MaterialConfig | ImageConfig | TextConfig | FontConfig

_CONFIG_MODELS: dict[CustomizationKind, type[_Strict]] = {
    CustomizationKind.COLOR: ColorConfig,
    CustomizationKind.MATERIAL: MaterialConfig,
    CustomizationKind.IMAGE: ImageConfig,
    CustomizationKind.TEXT: TextConfig,
    CustomizationKind.FONT: FontConfig,
}


def parse_option_config(kind: CustomizationKind, value: object) -> _Strict:
    """Validates a `customization_options.config` object for its option kind."""
    return _CONFIG_MODELS[kind].model_validate(value)


def validate_custom_text(text: str, config: TextConfig) -> str:
    """Normalises (NFC, trimmed) and checks custom text against the option's rules."""
    normalised = unicodedata.normalize("NFC", text).strip()
    lines = normalised.split("\n")
    if not normalised:
        msg = "text is empty"
        raise ValueError(msg)
    if len(lines) > config.max_lines:
        msg = f"at most {config.max_lines} line(s)"
        raise ValueError(msg)
    if len(normalised.replace("\n", "")) > config.max_length:
        msg = f"at most {config.max_length} characters"
        raise ValueError(msg)
    pattern = _CHARSET_PATTERNS[config.charset]
    if not all(pattern.fullmatch(line) for line in lines):
        msg = f"only {config.charset.value} characters are allowed"
        raise ValueError(msg)
    return normalised.upper() if config.uppercase else normalised


# ------------------------------------------------------------------ design spec


class ColorSelection(_Strict):
    kind: Literal["color"]
    option: Code
    value: Code | None = None
    custom_hex: HexColor | None = None

    @model_validator(mode="after")
    def _one_choice(self) -> Self:
        if (self.value is None) == (self.custom_hex is None):
            msg = "choose exactly one of value or custom_hex"
            raise ValueError(msg)
        return self


class MaterialSelection(_Strict):
    kind: Literal["material"]
    option: Code
    value: Code


class FontSelection(_Strict):
    kind: Literal["font"]
    option: Code
    value: Code


class Placement(_Strict):
    """Where an image sits inside its zone, relative to the zone (0-1)."""

    x: Fraction = 0.5
    y: Fraction = 0.5
    scale: Annotated[float, Field(gt=0, le=4)] = 1.0
    rotation: Annotated[float, Field(ge=-180, le=180)] = 0.0


class ImageSelection(_Strict):
    kind: Literal["image"]
    option: Code
    zone: Code
    # Reference to a scanned, re-encoded upload (CP-6); never a URL.
    upload_id: Annotated[uuid.UUID, Field(strict=False)]
    placement: Placement = Placement()


class TextSelection(_Strict):
    kind: Literal["text"]
    option: Code
    zone: Code
    text: Annotated[str, Field(min_length=1, max_length=200)]
    color_hex: HexColor | None = None


type Selection = Annotated[
    ColorSelection | MaterialSelection | FontSelection | ImageSelection | TextSelection,
    Field(discriminator="kind"),
]


class DesignSpec(_Strict):
    """Version 1 of `designs.spec`. Checked against the product's template in CP-6."""

    version: Literal[1] = 1
    selections: Annotated[list[Selection], Field(max_length=20)]

    @model_validator(mode="after")
    def _single_choice_options(self) -> Self:
        single = [s.option for s in self.selections if s.kind in {"color", "material", "font"}]
        if len(set(single)) != len(single):
            msg = "colour, material and font options can be chosen once each"
            raise ValueError(msg)
        return self
