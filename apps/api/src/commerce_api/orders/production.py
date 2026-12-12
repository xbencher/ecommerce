"""What the atelier needs to make a customised piece, frozen when the order is placed.

The design spec says what the customer chose ("value `ivory` of option `colour`"). The
production spec resolves that against the template as it was at purchase: zones and mockups,
labels and colours, the lettering font, the artwork files, and the raw material each unit
consumes. Proofs, print files, the spec sheet and material deduction all read it, so a later
edit to the product's customisation cannot change an order already placed (ADR 0016).
"""

import uuid
from collections import defaultdict
from dataclasses import dataclass
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from commerce_api.customization.context import options_of, owned_uploads, template_of, upload_ids
from commerce_api.customization.owner import Owner
from commerce_api.db.enums import CustomizationKind, MaterialUnit
from commerce_api.db.models import (
    CustomerUpload,
    CustomizationOption,
    CustomizationOptionValue,
    CustomizationTemplate,
    Product,
    RawMaterial,
)
from commerce_api.domain.customization import (
    ColorConfig,
    DesignSpec,
    HexColor,
    Placement,
    TextConfig,
    Zone,
    parse_option_config,
    parse_zones,
)
from commerce_api.domain.json import JsonObject

UNIT_LABELS: dict[MaterialUnit, str] = {
    MaterialUnit.METER: "m",
    MaterialUnit.SQUARE_METER: "m²",
    MaterialUnit.GRAM: "g",
    MaterialUnit.PIECE: "pcs",
}
DEFAULT_FONT = "Cormorant Garamond"
DEFAULT_INK = "#1f1a17"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Choice(_Strict):
    """One line of the spec sheet: "Colour: Ivory (#F4EFE6)"."""

    option: str
    option_label: str
    kind: CustomizationKind
    value_label: str
    hex: HexColor | None = None


class Artwork(_Strict):
    option: str
    zone: str
    upload_id: uuid.UUID
    # Full-resolution, re-encoded file in the private uploads bucket (CP-6).
    storage_key: str
    preview_key: str
    width: int
    height: int
    placement: Placement


class Lettering(_Strict):
    option: str
    zone: str
    lines: list[str]
    color_hex: HexColor
    font_family: str


class MaterialUse(_Strict):
    raw_material_id: uuid.UUID
    code: str
    name: str
    unit: MaterialUnit
    # Whole units of the material used by one piece.
    per_piece: Annotated[int, Field(gt=0)]


class ProductionSpec(_Strict):
    version: Literal[1] = 1
    mockup_front_key: str
    mockup_back_key: str | None
    mockup_width: int
    mockup_height: int
    zones: list[Zone]
    choices: list[Choice]
    # Fill for the piece itself, and for its texture (material swatch), as the preview draws.
    base_hex: HexColor | None
    texture_key: str | None
    artworks: list[Artwork]
    lettering: list[Lettering]
    materials: list[MaterialUse]

    def zone(self, zone_id: str) -> Zone | None:
        return next((zone for zone in self.zones if zone.id == zone_id), None)


def _value(
    values: dict[uuid.UUID, list[CustomizationOptionValue]],
    option: CustomizationOption,
    code: str,
) -> CustomizationOptionValue | None:
    return next((v for v in values.get(option.id, []) if v.code == code), None)


class _Resolver:
    def __init__(
        self,
        options: list[CustomizationOption],
        values: dict[uuid.UUID, list[CustomizationOptionValue]],
        materials: dict[uuid.UUID, RawMaterial],
    ) -> None:
        self.by_code = {option.code: option for option in options}
        self.values = values
        self.materials = materials
        self.choices: list[Choice] = []
        self.base_hex: str | None = None
        self.thread_hex: str | None = None
        self.texture_key: str | None = None
        self.font_family = DEFAULT_FONT
        self.per_piece: dict[uuid.UUID, int] = defaultdict(int)

    def _consume(self, value: CustomizationOptionValue) -> None:
        if value.raw_material_id is not None and value.raw_material_quantity is not None:
            self.per_piece[value.raw_material_id] += value.raw_material_quantity

    def colour(self, option: CustomizationOption, code: str | None, custom: str | None) -> None:
        config = parse_option_config(option.kind, option.config)
        applies_to = config.applies_to if isinstance(config, ColorConfig) else "base"
        value = None if code is None else _value(self.values, option, code)
        hex_value = custom if value is None else value.hex_color
        label = "Custom colour" if value is None else value.label
        if value is not None:
            self._consume(value)
        self.choices.append(
            Choice(
                option=option.code,
                option_label=option.label,
                kind=option.kind,
                value_label=label,
                hex=hex_value.upper() if hex_value else None,
            )
        )
        if applies_to == "base":
            self.base_hex = hex_value
        elif applies_to == "thread":
            self.thread_hex = hex_value

    def pick(self, option: CustomizationOption, code: str) -> None:
        value = _value(self.values, option, code)
        if value is None:
            msg = f"value {code!r} of option {option.code!r} is gone"
            raise ValueError(msg)
        self._consume(value)
        if option.kind is CustomizationKind.FONT and value.font_family:
            self.font_family = value.font_family
        if option.kind is CustomizationKind.MATERIAL and value.swatch_image_key:
            self.texture_key = value.swatch_image_key
        self.choices.append(
            Choice(
                option=option.code,
                option_label=option.label,
                kind=option.kind,
                value_label=value.label,
                hex=value.hex_color.upper() if value.hex_color else None,
            )
        )

    def material_uses(self) -> list[MaterialUse]:
        uses: list[MaterialUse] = []
        for material_id, quantity in sorted(self.per_piece.items(), key=lambda kv: str(kv[0])):
            material = self.materials.get(material_id)
            if material is None:
                msg = f"raw material {material_id} is gone"
                raise ValueError(msg)
            uses.append(
                MaterialUse(
                    raw_material_id=material.id,
                    code=material.code,
                    name=material.name,
                    unit=material.unit,
                    per_piece=quantity,
                )
            )
        return uses


@dataclass(frozen=True, slots=True)
class Sources:
    """The template and the rows a design refers to, loaded by the caller."""

    template: CustomizationTemplate
    options: list[CustomizationOption]
    values: dict[uuid.UUID, list[CustomizationOptionValue]]
    uploads: dict[uuid.UUID, CustomerUpload]
    materials: dict[uuid.UUID, RawMaterial]


def build(sources: Sources, spec: DesignSpec) -> ProductionSpec:
    """Resolves a validated, normalised design against its template. Raises ValueError if the
    design no longer matches it (checkout has just validated it, so this means a race)."""
    template, uploads = sources.template, sources.uploads
    resolver = _Resolver(sources.options, sources.values, sources.materials)
    artworks: list[Artwork] = []
    texts: list[tuple[CustomizationOption, str, str, str | None]] = []
    for selection in spec.selections:
        option = resolver.by_code.get(selection.option)
        if option is None:
            msg = f"option {selection.option!r} is gone"
            raise ValueError(msg)
        match selection.kind:
            case "color":
                resolver.colour(option, selection.value, selection.custom_hex)
            case "material" | "font":
                resolver.pick(option, selection.value)
            case "image":
                upload = uploads.get(selection.upload_id)
                if upload is None:
                    msg = f"upload {selection.upload_id} is not available"
                    raise ValueError(msg)
                artworks.append(
                    Artwork(
                        option=option.code,
                        zone=selection.zone,
                        upload_id=upload.id,
                        storage_key=upload.storage_key,
                        preview_key=upload.preview_key,
                        width=upload.width,
                        height=upload.height,
                        placement=selection.placement,
                    )
                )
            case "text":
                texts.append((option, selection.zone, selection.text, selection.color_hex))
    ink = resolver.thread_hex or DEFAULT_INK
    lettering = []
    for option, zone, text, colour in texts:
        config = parse_option_config(option.kind, option.config)
        upper = isinstance(config, TextConfig) and config.uppercase
        content = text.strip().upper() if upper else text.strip()
        lettering.append(
            Lettering(
                option=option.code,
                zone=zone,
                lines=content.split("\n"),
                color_hex=(colour or ink).upper(),
                font_family=resolver.font_family,
            )
        )
    return ProductionSpec(
        mockup_front_key=template.mockup_front_key,
        mockup_back_key=template.mockup_back_key,
        mockup_width=template.mockup_width,
        mockup_height=template.mockup_height,
        zones=parse_zones(template.zones),
        choices=resolver.choices,
        base_hex=resolver.base_hex,
        texture_key=resolver.texture_key,
        artworks=artworks,
        lettering=lettering,
        materials=resolver.material_uses(),
    )


async def load_sources(
    db: AsyncSession, owner: Owner, product: Product, spec: DesignSpec
) -> Sources:
    template = await template_of(db, product)
    options, values = await options_of(db, template.id)
    material_ids = {
        value.raw_material_id
        for option_values in values.values()
        for value in option_values
        if value.raw_material_id is not None
    }
    materials = (
        {
            m.id: m
            for m in await db.scalars(select(RawMaterial).where(RawMaterial.id.in_(material_ids)))
        }
        if material_ids
        else {}
    )
    return Sources(
        template=template,
        options=options,
        values=values,
        uploads=await owned_uploads(db, owner, upload_ids(spec)),
        materials=materials,
    )


def parse(snapshot: JsonObject) -> ProductionSpec | None:
    """The production spec stored in an order line's snapshot, if it has one."""
    raw = snapshot.get("production")
    return None if raw is None else ProductionSpec.model_validate(raw)
