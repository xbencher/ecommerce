"""Loading what quotes and the customizer are computed from."""

import uuid
from collections import defaultdict
from datetime import date, datetime
from typing import Final
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from commerce_api.catalog.public import live_variant
from commerce_api.checkout.store import commerce_settings
from commerce_api.customization.owner import Owner
from commerce_api.customization.problems import NOT_CUSTOMIZABLE
from commerce_api.customization.quote import QuoteContext, compute, normalise
from commerce_api.customization.schemas import QuoteOut
from commerce_api.db.models import (
    CustomerUpload,
    CustomizationOption,
    CustomizationOptionValue,
    CustomizationTemplate,
    Product,
    ProductVariant,
)
from commerce_api.domain.customization import DesignSpec, ImageSelection
from commerce_api.store_settings.service import extra_blocked_terms

# Production and dispatch dates follow the atelier's calendar.
ATELIER_TZ: Final = ZoneInfo("Asia/Kolkata")


def atelier_today() -> date:
    return datetime.now(ATELIER_TZ).date()


async def template_of(db: AsyncSession, product: Product) -> CustomizationTemplate:
    """The product's enabled template; 404 when the product is not customisable."""
    template = await db.scalar(
        select(CustomizationTemplate).where(CustomizationTemplate.product_id == product.id)
    )
    if template is None or not template.is_enabled or not product.is_customizable:
        raise NOT_CUSTOMIZABLE.error()
    return template


async def options_of(
    db: AsyncSession, template_id: uuid.UUID
) -> tuple[list[CustomizationOption], dict[uuid.UUID, list[CustomizationOptionValue]]]:
    options = list(
        await db.scalars(
            select(CustomizationOption)
            .where(CustomizationOption.template_id == template_id)
            .order_by(CustomizationOption.position, CustomizationOption.code)
        )
    )
    values: dict[uuid.UUID, list[CustomizationOptionValue]] = defaultdict(list)
    if options:
        rows = await db.scalars(
            select(CustomizationOptionValue)
            .where(CustomizationOptionValue.option_id.in_([o.id for o in options]))
            .order_by(CustomizationOptionValue.position, CustomizationOptionValue.code)
        )
        for value in rows:
            values[value.option_id].append(value)
    return options, values


async def live_variants(db: AsyncSession, product_id: uuid.UUID) -> list[ProductVariant]:
    return list(
        await db.scalars(
            select(ProductVariant)
            .where(ProductVariant.product_id == product_id, live_variant())
            .order_by(ProductVariant.position, ProductVariant.sku)
        )
    )


def upload_ids(spec: DesignSpec) -> set[uuid.UUID]:
    return {s.upload_id for s in spec.selections if isinstance(s, ImageSelection)}


async def owned_uploads(
    db: AsyncSession, owner: Owner, ids: set[uuid.UUID]
) -> dict[uuid.UUID, CustomerUpload]:
    if not ids:
        return {}
    rows = await db.scalars(
        select(CustomerUpload).where(
            CustomerUpload.id.in_(ids),
            CustomerUpload.deleted_at.is_(None),
            owner.matches(CustomerUpload.user_id, CustomerUpload.guest_token_hash),
        )
    )
    return {upload.id: upload for upload in rows}


async def check_design(
    db: AsyncSession,
    owner: Owner,
    product: Product,
    variant_id: uuid.UUID | None,
    spec: DesignSpec,
) -> tuple[QuoteOut, DesignSpec]:
    """The quote for a design, and the design as it would be saved and produced."""
    template = await template_of(db, product)
    options, values = await options_of(db, template.id)
    shipping = (await commerce_settings(db)).shipping
    context = QuoteContext(
        product=product,
        variants=await live_variants(db, product.id),
        variant_id=variant_id,
        template=template,
        options=options,
        values=values,
        uploads=await owned_uploads(db, owner, upload_ids(spec)),
        transit_days=(shipping.transit_days_min, shipping.transit_days_max),
        blocked_terms=await extra_blocked_terms(db),
    )
    return compute(context, spec, atelier_today()), normalise(options, spec)


async def quote_for(
    db: AsyncSession,
    owner: Owner,
    product: Product,
    variant_id: uuid.UUID | None,
    spec: DesignSpec,
) -> QuoteOut:
    quote, _ = await check_design(db, owner, product, variant_id, spec)
    return quote
