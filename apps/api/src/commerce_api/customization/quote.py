"""The server-side price and lead-time calculator.

The client never states a price: every quote, saved design and (CP-7) cart line is priced
here from the product, the chosen base variant and the admin-defined modifiers of the options
used. A design is checked against the product's current template; problems are returned as
`issues` (the design cannot be saved or ordered) and soft concerns, such as a low-resolution
image, as `warnings`.
"""

import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Final

from pydantic import ValidationError

from commerce_api.customization.schemas import QuoteLine, QuoteNote, QuoteOut
from commerce_api.db.enums import CustomizationKind
from commerce_api.db.models import (
    CustomerUpload,
    CustomizationOption,
    CustomizationOptionValue,
    CustomizationTemplate,
    Product,
    ProductVariant,
)
from commerce_api.domain.customization import (
    ColorSelection,
    DesignSpec,
    FontSelection,
    ImageConfig,
    ImageSelection,
    MaterialSelection,
    Selection,
    TextConfig,
    TextSelection,
    Zone,
    parse_option_config,
    parse_zones,
    validate_custom_text,
)
from commerce_api.domain.moderation import is_blocked

MM_PER_INCH: Final = 25.4


@dataclass(frozen=True, slots=True)
class QuoteContext:
    """Everything a quote is computed from, loaded by the caller."""

    product: Product
    # The live variants of the product, and the one chosen (if any, and if it is one of them).
    variants: list[ProductVariant]
    variant_id: uuid.UUID | None
    template: CustomizationTemplate
    options: list[CustomizationOption]
    values: dict[uuid.UUID, list[CustomizationOptionValue]]
    # The requester's own uploads referenced by the design.
    uploads: dict[uuid.UUID, CustomerUpload]
    # Courier transit after dispatch, in days (the store's shipping settings, as checkout).
    transit_days: tuple[int, int]
    # Words the store refuses in custom text on top of the built-in list (settings).
    blocked_terms: frozenset[str] = frozenset()


@dataclass(slots=True)
class _Tally:
    issues: list[QuoteNote] = field(default_factory=list)
    warnings: list[QuoteNote] = field(default_factory=list)
    # Per option code: extra amount and days contributed by the values chosen.
    value_amount: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    value_days: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    value_labels: dict[str, list[str]] = field(default_factory=lambda: defaultdict(list))

    def issue(self, option: str | None, message: str) -> None:
        self.issues.append(QuoteNote(option=option, message=message))

    def warn(self, option: str | None, message: str) -> None:
        self.warnings.append(QuoteNote(option=option, message=message))


@dataclass(frozen=True, slots=True)
class _Check:
    ctx: QuoteContext
    zones: dict[str, Zone]
    palette: set[str]
    tally: _Tally

    def value(self, option: CustomizationOption, code: str) -> CustomizationOptionValue | None:
        for value in self.ctx.values.get(option.id, []):
            if value.code == code and value.is_active:
                return value
        self.tally.issue(option.code, f"That {option.label.lower()} is no longer available.")
        return None

    def take(self, option: CustomizationOption, value: CustomizationOptionValue) -> None:
        self.tally.value_amount[option.code] += value.price_modifier_minor
        self.tally.value_days[option.code] += value.lead_time_modifier_days
        self.tally.value_labels[option.code].append(value.label)

    def zone(self, option: CustomizationOption, zone_ids: list[str], zone_id: str) -> Zone | None:
        zone = self.zones.get(zone_id)
        if zone is None or zone_id not in zone_ids:
            self.tally.issue(option.code, f"{option.label} cannot be placed there.")
            return None
        return zone

    def color(self, option: CustomizationOption, selection: ColorSelection) -> None:
        if selection.value is not None:
            if (value := self.value(option, selection.value)) is not None:
                self.take(option, value)
        elif not self.ctx.template.allow_custom_hex:
            self.tally.issue(option.code, "Choose one of the colours offered.")
        else:
            self.tally.value_labels[option.code].append("Custom colour")

    def choice(
        self, option: CustomizationOption, selection: MaterialSelection | FontSelection
    ) -> None:
        if (value := self.value(option, selection.value)) is not None:
            self.take(option, value)

    def text(self, option: CustomizationOption, selection: TextSelection) -> None:
        config = parse_option_config(option.kind, option.config)
        if not isinstance(config, TextConfig):
            self.tally.issue(option.code, f"{option.label} is not available.")
            return
        self.zone(option, config.zone_ids, selection.zone)
        try:
            text = validate_custom_text(selection.text, config)
        except ValueError as exc:
            self.tally.issue(option.code, f"{option.label}: {exc}.")
            return
        if is_blocked(text, self.ctx.blocked_terms):
            self.tally.issue(option.code, "This wording can't be used. Please choose another.")
        hex_color = selection.color_hex
        if (
            hex_color is not None
            and not self.ctx.template.allow_custom_hex
            and hex_color.lower() not in self.palette
        ):
            self.tally.issue(option.code, "Choose a lettering colour from the palette.")

    def image(
        self, option: CustomizationOption, selection: ImageSelection, placed: dict[str, int]
    ) -> None:
        config = parse_option_config(option.kind, option.config)
        if not isinstance(config, ImageConfig):
            self.tally.issue(option.code, f"{option.label} is not available.")
            return
        placed[option.code] += 1
        if placed[option.code] > config.max_images:
            self.tally.issue(option.code, f"Use at most {config.max_images} image(s).")
            return
        zone = self.zone(option, config.zone_ids, selection.zone)
        if zone is not None and "print" not in zone.methods:
            self.tally.issue(option.code, "Images can only be printed, not embroidered, there.")
        upload = self.ctx.uploads.get(selection.upload_id)
        if upload is None:
            self.tally.issue(option.code, "Upload your image again: we could not find it.")
            return
        if zone is not None and zone.width_mm is not None:
            printed_inches = zone.width_mm * selection.placement.scale / MM_PER_INCH
            dpi = round(upload.width / printed_inches)
            minimum = self.ctx.template.min_upload_dpi
            if dpi < minimum:
                self.tally.warn(
                    option.code,
                    f"Your image will print at about {dpi} DPI; {minimum} DPI or more gives a "
                    "crisp result. Try a larger image or a smaller size.",
                )


def _base(ctx: QuoteContext, tally: _Tally) -> int:
    if not ctx.variants:
        return ctx.product.base_price_minor
    variant = next((v for v in ctx.variants if v.id == ctx.variant_id), None)
    if variant is None:
        tally.issue(None, "Choose a size and base to customise.")
        variant = ctx.variants[0]
    return ctx.product.base_price_minor if variant.price_minor is None else variant.price_minor


def compute(ctx: QuoteContext, spec: DesignSpec, today: date) -> QuoteOut:
    """CPU only, no I/O: every quote, save and checkout calls this same function."""
    tally = _Tally()
    by_code = {option.code: option for option in ctx.options}
    palette = {
        value.hex_color.lower()
        for option in ctx.options
        for value in ctx.values.get(option.id, [])
        if value.hex_color is not None and value.is_active
    }
    try:
        zones = {zone.id: zone for zone in parse_zones(ctx.template.zones)}
    except (ValidationError, ValueError):
        zones = {}
        tally.issue(None, "This product cannot be customised right now.")
    check = _Check(ctx=ctx, zones=zones, palette=palette, tally=tally)
    base = _base(ctx, tally)

    used: dict[str, CustomizationOption] = {}
    placed: dict[str, int] = defaultdict(int)
    texts: set[tuple[str, str]] = set()
    for selection in spec.selections:
        option = by_code.get(selection.option)
        if option is None or option.kind.value != selection.kind:
            tally.issue(selection.option, "This option is no longer available.")
            continue
        used[option.code] = option
        _apply(check, option, selection, placed, texts)

    for option in ctx.options:
        if option.is_required and option.code not in used:
            tally.issue(option.code, f"Choose {option.label.lower()}.")

    lines = [
        QuoteLine(
            label=_line_label(option, tally.value_labels.get(option.code, [])),
            amount_minor=option.price_modifier_minor + tally.value_amount.get(option.code, 0),
            lead_time_days=option.lead_time_modifier_days + tally.value_days.get(option.code, 0),
        )
        for option in ctx.options
        if option.code in used
    ]
    production_days = ctx.product.lead_time_days + sum(line.lead_time_days for line in lines)
    ships_by = today + timedelta(days=production_days)
    return QuoteOut(
        valid=not tally.issues,
        currency=ctx.product.currency,
        base_minor=base,
        lines=lines,
        total_minor=base + sum(line.amount_minor for line in lines),
        production_days=production_days,
        ships_by=ships_by,
        delivery_from=ships_by + timedelta(days=ctx.transit_days[0]),
        delivery_to=ships_by + timedelta(days=ctx.transit_days[1]),
        issues=tally.issues,
        warnings=tally.warnings,
    )


def normalise(options: list[CustomizationOption], spec: DesignSpec) -> DesignSpec:
    """The spec as it will be produced: custom text in its checked form (trimmed, NFC, and
    upper-cased where the option says so). Saved designs store this, never the raw input."""
    by_code = {option.code: option for option in options}

    def produced(selection: Selection) -> Selection:
        option = by_code.get(selection.option)
        if not isinstance(selection, TextSelection) or option is None:
            return selection
        if option.kind is not CustomizationKind.TEXT:
            return selection
        config = parse_option_config(option.kind, option.config)
        if not isinstance(config, TextConfig):
            return selection
        try:
            text = validate_custom_text(selection.text, config)
        except ValueError:
            return selection
        return selection.model_copy(update={"text": text})

    return spec.model_copy(update={"selections": [produced(s) for s in spec.selections]})


def _apply(
    check: _Check,
    option: CustomizationOption,
    selection: Selection,
    placed: dict[str, int],
    texts: set[tuple[str, str]],
) -> None:
    match selection:
        case ColorSelection():
            check.color(option, selection)
        case MaterialSelection() | FontSelection():
            check.choice(option, selection)
        case TextSelection():
            if (option.code, selection.zone) in texts:
                check.tally.issue(option.code, f"{option.label} can be added once per area.")
                return
            texts.add((option.code, selection.zone))
            check.text(option, selection)
        case ImageSelection():
            check.image(option, selection, placed)


def _line_label(option: CustomizationOption, value_labels: list[str]) -> str:
    return f"{option.label}: {', '.join(value_labels)}" if value_labels else option.label
