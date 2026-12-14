"""Idempotent demo-catalog seed. Runs as the app role (DML only), never in production."""

import uuid
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from sqlalchemy import inspect, select
from sqlalchemy.ext.asyncio import AsyncSession

from commerce_api.db.base import Base
from commerce_api.db.enums import CustomizationKind, ProductStatus, StockMovementReason
from commerce_api.db.ids import uuid7
from commerce_api.db.models import (
    Attribute,
    AttributeValue,
    Category,
    CategoryAttribute,
    CustomizationOption,
    CustomizationOptionValue,
    CustomizationTemplate,
    InventoryItem,
    Product,
    ProductAttributeValue,
    ProductVariant,
    RawMaterial,
    StockMovement,
    VariantOption,
)
from commerce_api.domain.customization import (
    ColorConfig,
    FontConfig,
    ImageConfig,
    MaterialConfig,
    TextCharset,
    TextConfig,
    parse_zones,
)
from commerce_api.seed.catalog_data import (
    ATTRIBUTES,
    CATEGORIES,
    FONTS,
    RAW_MATERIALS,
    CategorySeed,
    CustomizationSeed,
    ProductSeed,
    SeedSummary,
)

if TYPE_CHECKING:
    from commerce_api.domain.json import JsonArray

PAISE_PER_RUPEE = 100
MOCKUP_WIDTH = 1200
MOCKUP_HEIGHT = 1500


def _paise(rupees: int) -> int:
    return rupees * PAISE_PER_RUPEE


def _initial_stock(index: int) -> int:
    """Deterministic, varied stock levels; every few variants start at or below threshold."""
    return (index * 7) % 13 + 1


@dataclass(frozen=True, slots=True)
class _ProductContext:
    product: Product
    category: CategorySeed
    spec: ProductSeed


@dataclass(frozen=True, slots=True)
class _OptionSpec:
    kind: CustomizationKind
    code: str
    label: str
    config: ColorConfig | MaterialConfig | ImageConfig | TextConfig | FontConfig
    required: bool = False
    price_inr: int = 0
    lead_days: int = 0


@dataclass(slots=True)
class _Builder:
    rows: list[Base] = field(default_factory=list)
    attribute_ids: dict[str, uuid.UUID] = field(default_factory=dict)
    value_ids: dict[tuple[str, str], uuid.UUID] = field(default_factory=dict)
    raw_material_ids: dict[str, uuid.UUID] = field(default_factory=dict)
    variant_count: int = 0
    template_count: int = 0

    def add(self, row: Base) -> None:
        self.rows.append(row)

    def receive_stock(self, item: InventoryItem, quantity: int, note: str) -> None:
        self.add(item)
        self.add(
            StockMovement(
                id=uuid7(),
                inventory_item_id=item.id,
                delta=quantity,
                reason=StockMovementReason.RECEIPT,
                note=note,
            )
        )

    async def load_existing(self, session: AsyncSession) -> set[str]:
        """Remembers what an earlier run inserted, so a re-run only adds what is missing.
        Returns the slugs of the categories already there."""
        for attribute_id, code in await session.execute(select(Attribute.id, Attribute.code)):
            self.attribute_ids[code] = attribute_id
        values = await session.execute(
            select(AttributeValue.id, Attribute.code, AttributeValue.code).join(
                Attribute, Attribute.id == AttributeValue.attribute_id
            )
        )
        for value_id, attribute_code, value_code in values:
            self.value_ids[attribute_code, value_code] = value_id
        for material_id, code in await session.execute(select(RawMaterial.id, RawMaterial.code)):
            self.raw_material_ids[code] = material_id
        return set(await session.scalars(select(Category.slug)))

    def attributes(self) -> int:
        """Adds missing attributes and values; returns how many attributes were new."""
        added = 0
        for spec in ATTRIBUTES:
            attribute_id = self.attribute_ids.get(spec.code)
            if attribute_id is None:
                attribute = Attribute(
                    id=uuid7(),
                    code=spec.code,
                    name=spec.name,
                    kind=spec.kind,
                    is_variant_axis=spec.is_variant_axis,
                    is_filterable=spec.is_filterable,
                )
                self.add(attribute)
                attribute_id = self.attribute_ids[spec.code] = attribute.id
                added += 1
            for position, (code, label, hex_color) in enumerate(spec.values):
                if (spec.code, code) in self.value_ids:
                    continue
                value = AttributeValue(
                    id=uuid7(),
                    attribute_id=attribute_id,
                    code=code,
                    label=label,
                    hex_color=hex_color,
                    position=position,
                )
                self.add(value)
                self.value_ids[spec.code, code] = value.id
        return added

    def raw_materials(self) -> int:
        """Adds missing raw materials with opening stock; returns how many were new."""
        added = 0
        for spec in RAW_MATERIALS:
            if spec.code in self.raw_material_ids:
                continue
            material = RawMaterial(id=uuid7(), code=spec.code, name=spec.name, unit=spec.unit)
            self.add(material)
            self.raw_material_ids[spec.code] = material.id
            item = InventoryItem(
                id=uuid7(),
                raw_material_id=material.id,
                on_hand=spec.on_hand,
                low_stock_threshold=spec.low_stock_threshold,
            )
            self.receive_stock(item, spec.on_hand, "Opening stock (seed)")
            added += 1
        return added

    def category(self, position: int, spec: CategorySeed) -> None:
        category = Category(
            id=uuid7(),
            slug=spec.slug,
            name=spec.name,
            description=spec.description,
            position=position,
        )
        self.add(category)
        axis = ("color", spec.size_attribute)
        for attr_position, code in enumerate((*axis, *spec.extra_attributes)):
            self.add(
                CategoryAttribute(
                    category_id=category.id,
                    attribute_id=self.attribute_ids[code],
                    is_required=code in axis or code == "material",
                    position=attr_position,
                )
            )
        for product_spec in spec.products:
            self.product(category.id, spec, product_spec)

    def product(self, category_id: uuid.UUID, category: CategorySeed, spec: ProductSeed) -> None:
        product = Product(
            id=uuid7(),
            category_id=category_id,
            slug=spec.slug,
            name=spec.name,
            subtitle=spec.subtitle,
            description=spec.description,
            care_instructions=category.care_instructions,
            size_guide=category.size_guide,
            status=ProductStatus.PUBLISHED,
            currency="INR",
            base_price_minor=_paise(spec.price_inr),
            compare_at_price_minor=(
                None if spec.compare_at_inr is None else _paise(spec.compare_at_inr)
            ),
            is_ready_stock=spec.ready_stock,
            is_customizable=spec.customizable,
            lead_time_days=spec.lead_time_days,
            hsn_code=category.hsn_code,
            gst_rate_bps=category.gst_rate_bps,
        )
        self.add(product)
        descriptive = [("material", spec.material)]
        if spec.hardware is not None:
            descriptive.append(("hardware", spec.hardware))
        for attribute_code, value_code in descriptive:
            self.add(
                ProductAttributeValue(
                    id=uuid7(),
                    product_id=product.id,
                    attribute_id=self.attribute_ids[attribute_code],
                    attribute_value_id=self.value_ids[attribute_code, value_code],
                )
            )
        context = _ProductContext(product, category, spec)
        variant_position = 0
        for color in spec.colors:
            for size in spec.sizes:
                self.variant(context, color, size, variant_position)
                variant_position += 1
        if spec.customizable:
            self.template(product.id, category.customization)

    def variant(self, context: _ProductContext, color: str, size: str, position: int) -> None:
        product, category, spec = context.product, context.category, context.spec
        surcharge = category.size_surcharge_inr[size]
        variant = ProductVariant(
            id=uuid7(),
            product_id=product.id,
            sku=f"{category.sku_prefix}-{spec.code}-{color.upper()}-{size.upper()}",
            price_minor=None if surcharge == 0 else _paise(spec.price_inr + surcharge),
            position=position,
        )
        self.add(variant)
        for attribute_code, value_code in (("color", color), (category.size_attribute, size)):
            self.add(
                VariantOption(
                    variant_id=variant.id,
                    attribute_id=self.attribute_ids[attribute_code],
                    attribute_value_id=self.value_ids[attribute_code, value_code],
                )
            )
        self.variant_count += 1
        quantity = _initial_stock(self.variant_count)
        item = InventoryItem(
            id=uuid7(), variant_id=variant.id, on_hand=quantity, low_stock_threshold=3
        )
        self.receive_stock(item, quantity, "Opening stock (seed)")

    def template(self, product_id: uuid.UUID, spec: CustomizationSeed) -> None:
        zones = parse_zones(
            [
                {
                    "id": z.id,
                    "label": z.label,
                    "side": z.side,
                    "x": z.x,
                    "y": z.y,
                    "width": z.width,
                    "height": z.height,
                    "methods": list(z.methods),
                    **({} if z.width_mm is None else {"width_mm": z.width_mm}),
                }
                for z in spec.zones
            ]
        )
        zones_json: JsonArray = [zone.model_dump(mode="json") for zone in zones]
        template = CustomizationTemplate(
            id=uuid7(),
            product_id=product_id,
            mockup_front_key=f"seed/mockups/{product_id}-front.png",
            mockup_back_key=(
                f"seed/mockups/{product_id}-back.png"
                if any(zone.side == "back" for zone in zones)
                else None
            ),
            mockup_width=MOCKUP_WIDTH,
            mockup_height=MOCKUP_HEIGHT,
            zones=zones_json,
            allow_custom_hex=spec.allow_custom_hex,
        )
        self.add(template)
        self.template_count += 1
        options = _Options(self, template.id)
        options.colour()
        options.material(spec)
        options.monogram(spec)
        if spec.message_zone is not None:
            options.message(spec.message_zone)
        options.font()
        if spec.image_zone is not None:
            options.image(spec.image_zone, spec.image_price_inr)


@dataclass(slots=True)
class _Options:
    builder: _Builder
    template_id: uuid.UUID
    position: int = 0

    def _option(self, spec: _OptionSpec) -> uuid.UUID:
        option = CustomizationOption(
            id=uuid7(),
            template_id=self.template_id,
            kind=spec.kind,
            code=spec.code,
            label=spec.label,
            is_required=spec.required,
            position=self.position,
            config=spec.config.model_dump(mode="json"),
            price_modifier_minor=_paise(spec.price_inr),
            lead_time_modifier_days=spec.lead_days,
        )
        self.builder.add(option)
        self.position += 1
        return option.id

    def colour(self) -> None:
        option_id = self._option(
            _OptionSpec(CustomizationKind.COLOR, "colour", "Colour", ColorConfig(), required=True)
        )
        colours = next(a for a in ATTRIBUTES if a.code == "color").values
        for position, (code, label, hex_color) in enumerate(colours):
            self.builder.add(
                CustomizationOptionValue(
                    id=uuid7(),
                    option_id=option_id,
                    code=code,
                    label=label,
                    hex_color=hex_color,
                    position=position,
                )
            )

    def material(self, spec: CustomizationSeed) -> None:
        option_id = self._option(
            _OptionSpec(
                CustomizationKind.MATERIAL, "material", "Material", MaterialConfig(), required=True
            )
        )
        for position, choice in enumerate(spec.materials):
            self.builder.add(
                CustomizationOptionValue(
                    id=uuid7(),
                    option_id=option_id,
                    code=choice.code,
                    label=choice.label,
                    raw_material_id=self.builder.raw_material_ids[choice.raw_material],
                    raw_material_quantity=choice.quantity,
                    price_modifier_minor=_paise(choice.price_inr),
                    lead_time_modifier_days=choice.lead_days,
                    position=position,
                )
            )

    def monogram(self, spec: CustomizationSeed) -> None:
        config = TextConfig(
            zone_ids=[spec.monogram_zone],
            max_length=3,
            charset=TextCharset.MONOGRAM,
            uppercase=True,
        )
        self._option(
            _OptionSpec(
                CustomizationKind.TEXT,
                "monogram",
                "Monogram",
                config,
                price_inr=spec.monogram_price_inr,
                lead_days=3,
            )
        )

    def message(self, zone: str) -> None:
        config = TextConfig(
            zone_ids=[zone], max_length=24, charset=TextCharset.LATIN_TEXT, max_lines=2
        )
        self._option(
            _OptionSpec(
                CustomizationKind.TEXT, "message", "Message", config, price_inr=900, lead_days=2
            )
        )

    def font(self) -> None:
        option_id = self._option(
            _OptionSpec(CustomizationKind.FONT, "font", "Lettering", FontConfig())
        )
        for position, (code, label, family) in enumerate(FONTS):
            self.builder.add(
                CustomizationOptionValue(
                    id=uuid7(),
                    option_id=option_id,
                    code=code,
                    label=label,
                    font_family=family,
                    position=position,
                )
            )

    def image(self, zone: str, price_inr: int) -> None:
        self._option(
            _OptionSpec(
                CustomizationKind.IMAGE,
                "artwork",
                "Your artwork",
                ImageConfig(zone_ids=[zone]),
                price_inr=price_inr,
                lead_days=5,
            )
        )


async def seed_catalog(session: AsyncSession) -> SeedSummary:
    """Inserts whatever part of the demo catalog is missing, in the caller's transaction.

    Categories that already exist are left exactly as they are (admin edits survive), so a
    re-run on a seeded database only adds categories, attributes or values introduced since.
    """
    builder = _Builder()
    existing = await builder.load_existing(session)
    attributes = builder.attributes()
    raw_materials = builder.raw_materials()
    added = [
        (position, category)
        for position, category in enumerate(CATEGORIES)
        if category.slug not in existing
    ]
    for position, category in added:
        builder.category(position, category)
    if not builder.rows:
        return SeedSummary(skipped=True, notes=("the demo catalog is already complete",))
    # Insert table by table in foreign-key order: most links here are plain FKs without ORM
    # relationships, so the unit of work cannot infer the order on its own.
    for table in Base.metadata.sorted_tables:
        rows = [row for row in builder.rows if inspect(row).mapper.local_table is table]
        if rows:
            session.add_all(rows)
            await session.flush()
    return SeedSummary(
        categories=len(added),
        attributes=attributes,
        products=sum(len(category.products) for _, category in added),
        variants=builder.variant_count,
        templates=builder.template_count,
        raw_materials=raw_materials,
        notes=("product media and mockup images are added with the media pipeline (CP-4)",),
    )
