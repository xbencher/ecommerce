"""Admin customisation builder: per product, the mockups, zones and rules of the template, its
options (colour, material, image, text, font) and their values, with price and lead-time
modifiers.

Every change is permission-checked by the route (`customization:*`), audited in the same
transaction, and expires the product's cache tag so the customizer updates at once. Changing a
price modifier also needs `pricing:update`, as product prices do.
"""

import uuid
from collections.abc import Iterable
from typing import Final, Literal

import anyio
import structlog
from pydantic import ValidationError
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from commerce_api.catalog.common import Ctx, check_version, flush_unique, product_tag
from commerce_api.catalog.gallery import STORAGE_ERRORS, process_upload
from commerce_api.catalog.problems import (
    ORDER_MISMATCH,
    PRICING_FORBIDDEN,
    STORAGE_FAILED,
)
from commerce_api.catalog.products import live_product
from commerce_api.customization.context import options_of
from commerce_api.customization.problems import (
    BACK_IN_USE,
    BACK_MOCKUP_MISSING,
    CODE_TAKEN,
    FONT_REQUIRED,
    MOCKUP_SHAPE,
    OPTION_NOT_FOUND,
    RAW_MATERIAL_NOT_FOUND,
    RULES_MISMATCH,
    TEMPLATE_NOT_FOUND,
    UNKNOWN_ZONE,
    VALUE_NOT_FOUND,
    VALUES_NOT_ALLOWED,
    ZONE_IN_USE,
)
from commerce_api.customization.schemas import (
    CustomizationAdminOut,
    OptionAdminOut,
    OptionCreate,
    OptionRules,
    OptionUpdate,
    TemplateAdminOut,
    TemplateUpdate,
    ValueAdminOut,
    ValueCreate,
    ValueUpdate,
    check_rules,
)
from commerce_api.customization.storefront import mockups, option_rules
from commerce_api.db.enums import CustomizationKind
from commerce_api.db.ids import uuid7
from commerce_api.db.models import (
    CustomizationOption,
    CustomizationOptionValue,
    CustomizationTemplate,
    RawMaterial,
)
from commerce_api.domain.customization import Zone, parse_zones
from commerce_api.domain.json import JsonObject
from commerce_api.media.images import ProcessedImage
from commerce_api.media.storage import ObjectStorage

log = structlog.get_logger(__name__)

Side = Literal["front", "back"]
# Front and back share one coordinate space: their shapes must match.
_ASPECT_TOLERANCE: Final = 0.02
_TAKES_VALUES: Final = frozenset(
    {CustomizationKind.COLOR, CustomizationKind.MATERIAL, CustomizationKind.FONT}
)


# ---------------------------------------------------------------- reads


async def _template(db: AsyncSession, product_id: uuid.UUID) -> CustomizationTemplate | None:
    return await db.scalar(
        select(CustomizationTemplate).where(CustomizationTemplate.product_id == product_id)
    )


async def _required_template(
    db: AsyncSession, product_id: uuid.UUID, *, lock: bool = False
) -> CustomizationTemplate:
    query = select(CustomizationTemplate).where(CustomizationTemplate.product_id == product_id)
    template = await db.scalar(query.with_for_update() if lock else query)
    if template is None:
        raise TEMPLATE_NOT_FOUND.error()
    return template


def _value_out(storage: ObjectStorage, value: CustomizationOptionValue) -> ValueAdminOut:
    return ValueAdminOut(
        id=value.id,
        code=value.code,
        label=value.label,
        hex_color=value.hex_color,
        swatch_url=None
        if value.swatch_image_key is None
        else storage.public_url(value.swatch_image_key),
        font_family=value.font_family,
        raw_material_id=value.raw_material_id,
        raw_material_quantity=value.raw_material_quantity,
        price_modifier_minor=value.price_modifier_minor,
        lead_time_modifier_days=value.lead_time_modifier_days,
        is_active=value.is_active,
        position=value.position,
        updated_at=value.updated_at,
    )


async def get_customization(ctx: Ctx, product_id: uuid.UUID) -> CustomizationAdminOut:
    await live_product(ctx.db, product_id)
    template = await _template(ctx.db, product_id)
    if template is None:
        return CustomizationAdminOut(template=None)
    storage = ctx.resources.storage
    options, values = await options_of(ctx.db, template.id)
    front, back = mockups(storage, template)
    return CustomizationAdminOut(
        template=TemplateAdminOut(
            id=template.id,
            product_id=product_id,
            is_enabled=template.is_enabled,
            front=front,
            back=back,
            zones=parse_zones(template.zones),
            allow_custom_hex=template.allow_custom_hex,
            max_upload_bytes=template.max_upload_bytes,
            min_upload_dpi=template.min_upload_dpi,
            options=[
                OptionAdminOut(
                    id=option.id,
                    kind=option.kind,
                    code=option.code,
                    label=option.label,
                    help_text=option.help_text,
                    is_required=option.is_required,
                    position=option.position,
                    rules=option_rules(option),
                    price_modifier_minor=option.price_modifier_minor,
                    lead_time_modifier_days=option.lead_time_modifier_days,
                    values=[_value_out(storage, v) for v in values.get(option.id, [])],
                    updated_at=option.updated_at,
                )
                for option in options
            ],
            updated_at=template.updated_at,
        )
    )


async def _done(ctx: Ctx, product_id: uuid.UUID) -> CustomizationAdminOut:
    await ctx.commit_and_invalidate(product_tag(product_id))
    return await get_customization(ctx, product_id)


def _template_audit(template: CustomizationTemplate) -> JsonObject:
    return {
        "is_enabled": template.is_enabled,
        "mockup_front_key": template.mockup_front_key,
        "mockup_back_key": template.mockup_back_key,
        "zones": template.zones,
        "allow_custom_hex": template.allow_custom_hex,
        "max_upload_bytes": template.max_upload_bytes,
        "min_upload_dpi": template.min_upload_dpi,
    }


# ---------------------------------------------------------------- images


async def _store(ctx: Ctx, key: str, image: ProcessedImage) -> None:
    try:
        await ctx.resources.storage.put(key, image.data, image.content_type)
    except STORAGE_ERRORS as exc:
        log.exception("customization.image_store_failed", key=key)
        raise STORAGE_FAILED.error() from exc


async def _discard(ctx: Ctx, key: str | None) -> None:
    if key is None:
        return
    with anyio.CancelScope(shield=True):
        try:
            await ctx.resources.storage.delete(key)
        except STORAGE_ERRORS:
            log.exception("customization.image_orphaned", key=key)


def _same_shape(template: CustomizationTemplate, image: ProcessedImage) -> bool:
    expected = template.mockup_width / template.mockup_height
    return abs(image.width / image.height - expected) / expected <= _ASPECT_TOLERANCE


async def _place_mockup(
    ctx: Ctx, product_id: uuid.UUID, side: Side, key: str, image: ProcessedImage
) -> str | None:
    """Points the template at the new mockup; returns the key it replaced."""
    template = await _template(ctx.db, product_id)
    if template is None:
        if side == "back":
            raise TEMPLATE_NOT_FOUND.error()
        template = CustomizationTemplate(
            product_id=product_id,
            is_enabled=False,
            mockup_front_key=key,
            mockup_width=image.width,
            mockup_height=image.height,
            zones=[],
        )
        ctx.db.add(template)
        await ctx.db.flush()
        ctx.record(
            "customization.template.create",
            "customization_template",
            template.id,
            after=_template_audit(template),
        )
        return None
    before = _template_audit(template)
    has_back = template.mockup_back_key is not None
    if (side == "back" or has_back) and not _same_shape(template, image):
        raise MOCKUP_SHAPE.error()
    replaced: str | None
    if side == "front":
        replaced = template.mockup_front_key
        template.mockup_front_key = key
        template.mockup_width, template.mockup_height = image.width, image.height
    else:
        replaced = template.mockup_back_key
        template.mockup_back_key = key
    ctx.record(
        "customization.template.mockup",
        "customization_template",
        template.id,
        before=before,
        after=_template_audit(template),
    )
    return replaced


async def upload_mockup(
    ctx: Ctx, product_id: uuid.UUID, side: Side, data: bytes
) -> CustomizationAdminOut:
    """The first front mockup creates the (disabled) template; later uploads replace it."""
    await live_product(ctx.db, product_id)
    await ctx.db.rollback()
    image = await process_upload(data)
    key = f"customization/{product_id}/{side}-{uuid7()}.{image.extension}"
    await _store(ctx, key, image)
    try:
        replaced = await _place_mockup(ctx, product_id, side, key, image)
        out = await _done(ctx, product_id)
    except BaseException:
        await _discard(ctx, key)
        raise
    await _discard(ctx, replaced)
    return out


async def upload_swatch(
    ctx: Ctx, product_id: uuid.UUID, value_id: uuid.UUID, data: bytes
) -> CustomizationAdminOut:
    await _value(ctx.db, product_id, value_id)
    await ctx.db.rollback()
    image = await process_upload(data)
    key = f"customization/{product_id}/swatch-{uuid7()}.{image.extension}"
    await _store(ctx, key, image)
    try:
        value = await _value(ctx.db, product_id, value_id)
        replaced = value.swatch_image_key
        value.swatch_image_key = key
        ctx.record(
            "customization.value.swatch",
            "customization_option_value",
            value.id,
            before={"swatch_image_key": replaced},
            after={"swatch_image_key": key},
        )
        out = await _done(ctx, product_id)
    except BaseException:
        await _discard(ctx, key)
        raise
    await _discard(ctx, replaced)
    return out


# ---------------------------------------------------------------- template settings


def _zone_ids_used(options: Iterable[CustomizationOption]) -> dict[str, str]:
    """zone id → an option code using it."""
    used: dict[str, str] = {}
    for option in options:
        rules = option_rules(option)
        config = rules.image or rules.text
        for zone_id in config.zone_ids if config is not None else []:
            used.setdefault(zone_id, option.code)
    return used


async def update_template(
    ctx: Ctx, product_id: uuid.UUID, body: TemplateUpdate
) -> CustomizationAdminOut:
    await live_product(ctx.db, product_id)
    template = await _required_template(ctx.db, product_id, lock=True)
    check_version(template.updated_at, body.expected_updated_at)
    before = _template_audit(template)
    zones = body.zones if body.zones is not None else parse_zones(template.zones)
    if body.zones is not None:
        try:
            parse_zones([zone.model_dump() for zone in zones])
        except (ValidationError, ValueError) as exc:
            raise UNKNOWN_ZONE.error(zone="(duplicate id)") from exc
        options, _ = await options_of(ctx.db, template.id)
        present = {zone.id for zone in zones}
        for zone_id, option_code in _zone_ids_used(options).items():
            if zone_id not in present:
                raise ZONE_IN_USE.error(zone=zone_id, option=option_code)
    has_back_zones = any(zone.side == "back" for zone in zones)
    removed_back: str | None = None
    if body.remove_back:
        if has_back_zones:
            raise BACK_IN_USE.error()
        removed_back, template.mockup_back_key = template.mockup_back_key, None
    elif has_back_zones and template.mockup_back_key is None:
        raise BACK_MOCKUP_MISSING.error()
    template.zones = [zone.model_dump(mode="json") for zone in zones]
    for name in ("is_enabled", "allow_custom_hex", "max_upload_bytes", "min_upload_dpi"):
        new = getattr(body, name)
        if new is not None:
            setattr(template, name, new)
    ctx.record(
        "customization.template.update",
        "customization_template",
        template.id,
        before=before,
        after=_template_audit(template),
    )
    out = await _done(ctx, product_id)
    await _discard(ctx, removed_back)
    return out


# ---------------------------------------------------------------- options


def _option_audit(option: CustomizationOption) -> JsonObject:
    return {
        "kind": option.kind.value,
        "code": option.code,
        "label": option.label,
        "is_required": option.is_required,
        "config": option.config,
        "price_modifier_minor": option.price_modifier_minor,
        "lead_time_modifier_days": option.lead_time_modifier_days,
    }


def _check_zones(template: CustomizationTemplate, rules: OptionRules) -> None:
    zones: dict[str, Zone] = {zone.id: zone for zone in parse_zones(template.zones)}
    config = rules.image or rules.text
    for zone_id in config.zone_ids if config is not None else []:
        if zone_id not in zones:
            raise UNKNOWN_ZONE.error(zone=zone_id)


def _config(kind: CustomizationKind, rules: OptionRules) -> JsonObject:
    chosen = {
        CustomizationKind.COLOR: rules.color,
        CustomizationKind.IMAGE: rules.image,
        CustomizationKind.TEXT: rules.text,
    }.get(kind)
    return {} if chosen is None else chosen.model_dump(mode="json")


def _pricing(ctx: Ctx, *amounts: int | None) -> None:
    if any(amount for amount in amounts):
        ctx.require("pricing:update", PRICING_FORBIDDEN)


async def _option(
    db: AsyncSession, template: CustomizationTemplate, option_id: uuid.UUID
) -> CustomizationOption:
    option = await db.scalar(
        select(CustomizationOption).where(
            CustomizationOption.id == option_id,
            CustomizationOption.template_id == template.id,
        )
    )
    if option is None:
        raise OPTION_NOT_FOUND.error()
    return option


async def create_option(
    ctx: Ctx, product_id: uuid.UUID, body: OptionCreate
) -> CustomizationAdminOut:
    template = await _required_template(ctx.db, product_id, lock=True)
    _check_zones(template, body.rules)
    _pricing(ctx, body.price_modifier_minor)
    options, _ = await options_of(ctx.db, template.id)
    if any(option.code == body.code for option in options):
        raise CODE_TAKEN.error()
    option = CustomizationOption(
        template_id=template.id,
        kind=body.kind,
        code=body.code,
        label=body.label,
        help_text=body.help_text,
        is_required=body.is_required,
        position=len(options),
        config=_config(body.kind, body.rules),
        price_modifier_minor=body.price_modifier_minor,
        lead_time_modifier_days=body.lead_time_modifier_days,
    )
    ctx.db.add(option)
    await flush_unique(ctx.db, CODE_TAKEN)
    ctx.record(
        "customization.option.create",
        "customization_option",
        option.id,
        after=_option_audit(option),
    )
    return await _done(ctx, product_id)


async def update_option(
    ctx: Ctx, product_id: uuid.UUID, option_id: uuid.UUID, body: OptionUpdate
) -> CustomizationAdminOut:
    template = await _required_template(ctx.db, product_id, lock=True)
    option = await _option(ctx.db, template, option_id)
    check_version(option.updated_at, body.expected_updated_at)
    before = _option_audit(option)
    changed = body.model_fields_set
    if (
        "price_modifier_minor" in changed
        and body.price_modifier_minor != option.price_modifier_minor
    ):
        _pricing(ctx, 1)
    if body.rules is not None:
        try:
            check_rules(option.kind, body.rules)
        except ValueError as exc:
            raise RULES_MISMATCH.error(reason=str(exc)) from exc
        _check_zones(template, body.rules)
        option.config = _config(option.kind, body.rules)
    for name in ("label", "is_required", "price_modifier_minor", "lead_time_modifier_days"):
        new = getattr(body, name)
        if name in changed and new is not None:
            setattr(option, name, new)
    if "help_text" in changed:
        option.help_text = body.help_text
    ctx.record(
        "customization.option.update",
        "customization_option",
        option.id,
        before=before,
        after=_option_audit(option),
    )
    return await _done(ctx, product_id)


async def delete_option(
    ctx: Ctx, product_id: uuid.UUID, option_id: uuid.UUID
) -> CustomizationAdminOut:
    """Saved designs that used it report the option as no longer available; orders already
    placed keep their snapshot (CP-7)."""
    template = await _required_template(ctx.db, product_id, lock=True)
    option = await _option(ctx.db, template, option_id)
    before = _option_audit(option)
    await ctx.db.execute(
        delete(CustomizationOptionValue).where(CustomizationOptionValue.option_id == option.id)
    )
    await ctx.db.delete(option)
    ctx.record("customization.option.delete", "customization_option", option_id, before=before)
    return await _done(ctx, product_id)


async def reorder_options(
    ctx: Ctx, product_id: uuid.UUID, ids: list[uuid.UUID]
) -> CustomizationAdminOut:
    template = await _required_template(ctx.db, product_id, lock=True)
    options, _ = await options_of(ctx.db, template.id)
    if sorted(ids) != sorted(option.id for option in options):
        raise ORDER_MISMATCH.error()
    by_id = {option.id: option for option in options}
    for position, option_id in enumerate(ids):
        by_id[option_id].position = position
    ctx.record(
        "customization.option.reorder",
        "customization_template",
        template.id,
        after={"order": [str(i) for i in ids]},
    )
    return await _done(ctx, product_id)


# ---------------------------------------------------------------- values


def _value_audit(value: CustomizationOptionValue) -> JsonObject:
    return {
        "code": value.code,
        "label": value.label,
        "hex_color": value.hex_color,
        "font_family": value.font_family,
        "raw_material_id": None if value.raw_material_id is None else str(value.raw_material_id),
        "raw_material_quantity": value.raw_material_quantity,
        "price_modifier_minor": value.price_modifier_minor,
        "lead_time_modifier_days": value.lead_time_modifier_days,
        "is_active": value.is_active,
    }


async def _value(
    db: AsyncSession, product_id: uuid.UUID, value_id: uuid.UUID
) -> CustomizationOptionValue:
    value = await db.scalar(
        select(CustomizationOptionValue)
        .join(CustomizationOption, CustomizationOption.id == CustomizationOptionValue.option_id)
        .join(CustomizationTemplate, CustomizationTemplate.id == CustomizationOption.template_id)
        .where(
            CustomizationOptionValue.id == value_id,
            CustomizationTemplate.product_id == product_id,
        )
    )
    if value is None:
        raise VALUE_NOT_FOUND.error()
    return value


async def _check_material(db: AsyncSession, raw_material_id: uuid.UUID | None) -> None:
    if raw_material_id is None:
        return
    found = await db.scalar(
        select(RawMaterial.id).where(
            RawMaterial.id == raw_material_id, RawMaterial.deleted_at.is_(None)
        )
    )
    if found is None:
        raise RAW_MATERIAL_NOT_FOUND.error()


async def create_value(
    ctx: Ctx, product_id: uuid.UUID, option_id: uuid.UUID, body: ValueCreate
) -> CustomizationAdminOut:
    template = await _required_template(ctx.db, product_id, lock=True)
    option = await _option(ctx.db, template, option_id)
    if option.kind not in _TAKES_VALUES:
        raise VALUES_NOT_ALLOWED.error(kind=option.label)
    if option.kind is CustomizationKind.FONT and body.font_family is None:
        raise FONT_REQUIRED.error()
    _pricing(ctx, body.price_modifier_minor)
    await _check_material(ctx.db, body.raw_material_id)
    _options, values = await options_of(ctx.db, template.id)
    existing = values.get(option.id, [])
    if any(value.code == body.code for value in existing):
        raise CODE_TAKEN.error()
    value = CustomizationOptionValue(
        option_id=option.id,
        code=body.code,
        label=body.label,
        hex_color=body.hex_color,
        font_family=body.font_family if option.kind is CustomizationKind.FONT else None,
        raw_material_id=body.raw_material_id,
        raw_material_quantity=body.raw_material_quantity,
        price_modifier_minor=body.price_modifier_minor,
        lead_time_modifier_days=body.lead_time_modifier_days,
        is_active=body.is_active,
        position=len(existing),
    )
    ctx.db.add(value)
    await flush_unique(ctx.db, CODE_TAKEN)
    ctx.record(
        "customization.value.create",
        "customization_option_value",
        value.id,
        after=_value_audit(value),
    )
    return await _done(ctx, product_id)


async def update_value(
    ctx: Ctx, product_id: uuid.UUID, value_id: uuid.UUID, body: ValueUpdate
) -> CustomizationAdminOut:
    await _required_template(ctx.db, product_id, lock=True)
    value = await _value(ctx.db, product_id, value_id)
    check_version(value.updated_at, body.expected_updated_at)
    before = _value_audit(value)
    changed = body.model_fields_set
    if (
        "price_modifier_minor" in changed
        and body.price_modifier_minor != value.price_modifier_minor
    ):
        _pricing(ctx, 1)
    if "raw_material_id" in changed or "raw_material_quantity" in changed:
        material = body.raw_material_id if "raw_material_id" in changed else value.raw_material_id
        quantity = (
            body.raw_material_quantity
            if "raw_material_quantity" in changed
            else value.raw_material_quantity
        )
        if (material is None) != (quantity is None):
            raise RAW_MATERIAL_NOT_FOUND.error()
        await _check_material(ctx.db, material)
        value.raw_material_id, value.raw_material_quantity = material, quantity
    for name in ("label", "price_modifier_minor", "lead_time_modifier_days", "is_active"):
        new = getattr(body, name)
        if name in changed and new is not None:
            setattr(value, name, new)
    if "hex_color" in changed:
        value.hex_color = body.hex_color
    if "font_family" in changed and body.font_family is not None:
        value.font_family = body.font_family
    ctx.record(
        "customization.value.update",
        "customization_option_value",
        value.id,
        before=before,
        after=_value_audit(value),
    )
    return await _done(ctx, product_id)


async def delete_value(
    ctx: Ctx, product_id: uuid.UUID, value_id: uuid.UUID
) -> CustomizationAdminOut:
    await _required_template(ctx.db, product_id, lock=True)
    value = await _value(ctx.db, product_id, value_id)
    before = _value_audit(value)
    swatch = value.swatch_image_key
    await ctx.db.delete(value)
    ctx.record("customization.value.delete", "customization_option_value", value_id, before=before)
    out = await _done(ctx, product_id)
    await _discard(ctx, swatch)
    return out


async def reorder_values(
    ctx: Ctx, product_id: uuid.UUID, option_id: uuid.UUID, ids: list[uuid.UUID]
) -> CustomizationAdminOut:
    template = await _required_template(ctx.db, product_id, lock=True)
    option = await _option(ctx.db, template, option_id)
    _options, values = await options_of(ctx.db, template.id)
    existing = values.get(option.id, [])
    if sorted(ids) != sorted(value.id for value in existing):
        raise ORDER_MISMATCH.error()
    by_id = {value.id: value for value in existing}
    for position, value_id in enumerate(ids):
        by_id[value_id].position = position
    ctx.record(
        "customization.value.reorder",
        "customization_option",
        option.id,
        after={"order": [str(i) for i in ids]},
    )
    return await _done(ctx, product_id)
