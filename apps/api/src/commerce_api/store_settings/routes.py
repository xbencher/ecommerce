"""Store settings, a section per route, each with its own permission: tax details need
`taxes:manage`; the rest `settings:update`. Payment keys are never editable here."""

from enum import Enum
from typing import Final

from fastapi import APIRouter, Depends, Response, status

from commerce_api.auth.deps import admin_ip_allowed
from commerce_api.backoffice import ERRORS, SettingsRead, SettingsUpdate, TaxesManage
from commerce_api.checkout.store import ShippingRates, ShippingZones
from commerce_api.notifications.messages import Template
from commerce_api.orders.invoices import LegalEntity
from commerce_api.store_settings import previews, service
from commerce_api.store_settings.schemas import (
    CheckoutOptions,
    Moderation,
    Save,
    StoreContact,
    StoreSettings,
    TemplatePreview,
)

router = APIRouter(prefix="/admin/settings", dependencies=[Depends(admin_ip_allowed)])
_TAGS: Final[list[str | Enum]] = ["admin-settings"]
_NO_CONTENT: Final = status.HTTP_204_NO_CONTENT


@router.get("", tags=_TAGS, responses=ERRORS, summary="Every settings section and its version")
async def read(ctx: SettingsRead) -> StoreSettings:
    return await service.read(ctx)


@router.put("/contact", tags=_TAGS, status_code=_NO_CONTENT, responses=ERRORS, summary="Contact")
async def save_contact(body: Save[StoreContact], ctx: SettingsUpdate) -> Response:
    await service.save_contact(ctx, body.value, body.version)
    return Response(status_code=_NO_CONTENT)


@router.put(
    "/legal-entity",
    tags=_TAGS,
    status_code=_NO_CONTENT,
    responses=ERRORS,
    summary="The seller on tax invoices (GSTIN checked); also sets the store's GST state",
)
async def save_legal_entity(body: Save[LegalEntity], ctx: TaxesManage) -> Response:
    await service.save_legal_entity(ctx, body.value, body.version)
    return Response(status_code=_NO_CONTENT)


@router.put(
    "/shipping", tags=_TAGS, status_code=_NO_CONTENT, responses=ERRORS, summary="Flat shipping"
)
async def save_shipping(body: Save[ShippingRates], ctx: SettingsUpdate) -> Response:
    await service.save_shipping(ctx, body.value, body.version)
    return Response(status_code=_NO_CONTENT)


@router.put(
    "/shipping-zones",
    tags=_TAGS,
    status_code=_NO_CONTENT,
    responses=ERRORS,
    summary="Shipping zones: rates by delivery state; other states use the flat rates",
)
async def save_shipping_zones(body: Save[ShippingZones], ctx: SettingsUpdate) -> Response:
    await service.save_shipping_zones(ctx, body.value, body.version)
    return Response(status_code=_NO_CONTENT)


@router.put(
    "/checkout",
    tags=_TAGS,
    status_code=_NO_CONTENT,
    responses=ERRORS,
    summary="Gift wrap price and payment window",
)
async def save_checkout(body: Save[CheckoutOptions], ctx: SettingsUpdate) -> Response:
    await service.save_checkout(ctx, body.value, body.version)
    return Response(status_code=_NO_CONTENT)


@router.put(
    "/moderation",
    tags=_TAGS,
    status_code=_NO_CONTENT,
    responses=ERRORS,
    summary="Words refused in custom text, added to the built-in list",
)
async def save_moderation(body: Save[Moderation], ctx: SettingsUpdate) -> Response:
    await service.save_moderation(ctx, body.value, body.version)
    return Response(status_code=_NO_CONTENT)


@router.get(
    "/email-templates/{template}",
    tags=_TAGS,
    responses=ERRORS,
    summary="Preview a transactional email with sample data",
)
async def preview_email(template: Template, ctx: SettingsRead) -> TemplatePreview:
    return previews.preview(template, ctx.resources.settings.BRAND_NAME)
