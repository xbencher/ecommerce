"""Public customisation reads: the customizer's bootstrap data for one product."""

from sqlalchemy.ext.asyncio import AsyncSession

from commerce_api.catalog.cache import cached
from commerce_api.catalog.common import CATALOG_TAG, product_path, product_tag
from commerce_api.catalog.public import public_variants, shown_product_at
from commerce_api.customization.context import options_of, template_of
from commerce_api.customization.schemas import (
    CustomizerOut,
    Mockup,
    OptionRules,
    PublicOption,
    PublicOptionValue,
)
from commerce_api.db.models import CustomizationOption, CustomizationTemplate
from commerce_api.domain.customization import (
    ColorConfig,
    ImageConfig,
    TextConfig,
    parse_option_config,
    parse_zones,
)
from commerce_api.media.storage import ObjectStorage
from commerce_api.resources import Resources


def option_rules(option: CustomizationOption) -> OptionRules:
    config = parse_option_config(option.kind, option.config)
    return OptionRules(
        color=config if isinstance(config, ColorConfig) else None,
        image=config if isinstance(config, ImageConfig) else None,
        text=config if isinstance(config, TextConfig) else None,
    )


def mockups(
    storage: ObjectStorage, template: CustomizationTemplate
) -> tuple[Mockup, Mockup | None]:
    size = {"width": template.mockup_width, "height": template.mockup_height}
    front = Mockup(url=storage.public_url(template.mockup_front_key), **size)
    back_key = template.mockup_back_key
    back = None if back_key is None else Mockup(url=storage.public_url(back_key), **size)
    return front, back


async def customizer(
    db: AsyncSession, resources: Resources, category_slug: str, slug: str
) -> CustomizerOut:
    async def load() -> CustomizerOut:
        product, category = await shown_product_at(db, category_slug, slug)
        template = await template_of(db, product)
        options, values = await options_of(db, template.id)
        storage = resources.storage
        front, back = mockups(storage, template)
        return CustomizerOut(
            product_id=product.id,
            name=product.name,
            path=product_path(category, product),
            currency=product.currency,
            price_minor=product.base_price_minor,
            lead_time_days=product.lead_time_days,
            variants=await public_variants(db, product),
            front=front,
            back=back,
            zones=parse_zones(template.zones),
            allow_custom_hex=template.allow_custom_hex,
            min_upload_dpi=template.min_upload_dpi,
            max_upload_bytes=template.max_upload_bytes,
            options=[
                PublicOption(
                    code=option.code,
                    kind=option.kind,
                    label=option.label,
                    help_text=option.help_text,
                    is_required=option.is_required,
                    rules=option_rules(option),
                    price_modifier_minor=option.price_modifier_minor,
                    lead_time_modifier_days=option.lead_time_modifier_days,
                    values=[
                        PublicOptionValue(
                            code=value.code,
                            label=value.label,
                            hex_color=value.hex_color,
                            swatch_url=None
                            if value.swatch_image_key is None
                            else storage.public_url(value.swatch_image_key),
                            font_family=value.font_family,
                            price_modifier_minor=value.price_modifier_minor,
                            lead_time_modifier_days=value.lead_time_modifier_days,
                        )
                        for value in values.get(option.id, [])
                        if value.is_active
                    ],
                )
                for option in options
            ],
        )

    return await cached(
        resources.redis,
        f"customizer:{category_slug}/{slug}",
        CustomizerOut,
        load,
        lambda value: [CATALOG_TAG, product_tag(value.product_id)],
    )
