"""Admin customisation builder endpoints."""

import uuid
from enum import Enum
from typing import Annotated, Final

from fastapi import APIRouter, Depends, Path, Request, status

from commerce_api.auth.deps import admin_ip_allowed
from commerce_api.auth.routes_common import ERROR, Responses
from commerce_api.catalog.problems import IMAGE_TOO_LARGE
from commerce_api.customization import builder
from commerce_api.customization.deps import (
    CustomizationImages,
    CustomizationManage,
    CustomizationRead,
)
from commerce_api.customization.schemas import (
    CustomizationAdminOut,
    OptionCreate,
    OptionUpdate,
    Reorder,
    TemplateUpdate,
    ValueCreate,
    ValueUpdate,
)
from commerce_api.media.body import read_capped
from commerce_api.media.images import CONTENT_TYPES, MAX_UPLOAD_BYTES

router = APIRouter(
    prefix="/admin/catalog/products/{product_id}/customization",
    dependencies=[Depends(admin_ip_allowed)],
)

_TAGS: Final[list[str | Enum]] = ["admin-customization"]
ERRORS: Final[Responses] = {
    status.HTTP_401_UNAUTHORIZED: ERROR,
    status.HTTP_403_FORBIDDEN: ERROR,
    status.HTTP_404_NOT_FOUND: ERROR,
    status.HTTP_409_CONFLICT: ERROR,
    status.HTTP_422_UNPROCESSABLE_CONTENT: ERROR,
    status.HTTP_429_TOO_MANY_REQUESTS: ERROR,
}
IMAGE_ERRORS: Final[Responses] = {
    **ERRORS,
    status.HTTP_413_CONTENT_TOO_LARGE: ERROR,
    status.HTTP_415_UNSUPPORTED_MEDIA_TYPE: ERROR,
    status.HTTP_502_BAD_GATEWAY: ERROR,
}
_IMAGE_BODY: Final[dict[str, object]] = {
    "requestBody": {
        "required": True,
        "content": {
            content_type: {"schema": {"type": "string", "format": "binary"}}
            for content_type in sorted(CONTENT_TYPES.values())
        },
    }
}

Side = Annotated[builder.Side, Path()]


async def _image(request: Request) -> bytes:
    return await read_capped(request, MAX_UPLOAD_BYTES, IMAGE_TOO_LARGE.error())


@router.get("", tags=_TAGS, responses=ERRORS, summary="The product's customisation builder state")
async def get_customization(product_id: uuid.UUID, ctx: CustomizationRead) -> CustomizationAdminOut:
    return await builder.get_customization(ctx, product_id)


@router.put("", tags=_TAGS, responses=ERRORS, summary="Update template settings and zones")
async def update_template(
    product_id: uuid.UUID, body: TemplateUpdate, ctx: CustomizationManage
) -> CustomizationAdminOut:
    return await builder.update_template(ctx, product_id, body)


@router.post(
    "/mockups/{side}",
    tags=_TAGS,
    responses=IMAGE_ERRORS,
    openapi_extra=_IMAGE_BODY,
    summary="Upload the front or back mockup (the first front upload creates the template)",
)
async def upload_mockup(
    product_id: uuid.UUID, side: Side, request: Request, ctx: CustomizationImages
) -> CustomizationAdminOut:
    return await builder.upload_mockup(ctx, product_id, side, await _image(request))


@router.post("/options", tags=_TAGS, responses=ERRORS, summary="Add an option")
async def create_option(
    product_id: uuid.UUID, body: OptionCreate, ctx: CustomizationManage
) -> CustomizationAdminOut:
    return await builder.create_option(ctx, product_id, body)


@router.put("/options/order", tags=_TAGS, responses=ERRORS, summary="Reorder options")
async def reorder_options(
    product_id: uuid.UUID, body: Reorder, ctx: CustomizationManage
) -> CustomizationAdminOut:
    return await builder.reorder_options(ctx, product_id, body.ids)


@router.patch("/options/{option_id:uuid}", tags=_TAGS, responses=ERRORS, summary="Edit an option")
async def update_option(
    product_id: uuid.UUID, option_id: uuid.UUID, body: OptionUpdate, ctx: CustomizationManage
) -> CustomizationAdminOut:
    return await builder.update_option(ctx, product_id, option_id, body)


@router.delete(
    "/options/{option_id:uuid}", tags=_TAGS, responses=ERRORS, summary="Remove an option"
)
async def delete_option(
    product_id: uuid.UUID, option_id: uuid.UUID, ctx: CustomizationManage
) -> CustomizationAdminOut:
    return await builder.delete_option(ctx, product_id, option_id)


@router.post(
    "/options/{option_id:uuid}/values", tags=_TAGS, responses=ERRORS, summary="Add a value"
)
async def create_value(
    product_id: uuid.UUID, option_id: uuid.UUID, body: ValueCreate, ctx: CustomizationManage
) -> CustomizationAdminOut:
    return await builder.create_value(ctx, product_id, option_id, body)


@router.put(
    "/options/{option_id:uuid}/values/order", tags=_TAGS, responses=ERRORS, summary="Reorder values"
)
async def reorder_values(
    product_id: uuid.UUID, option_id: uuid.UUID, body: Reorder, ctx: CustomizationManage
) -> CustomizationAdminOut:
    return await builder.reorder_values(ctx, product_id, option_id, body.ids)


@router.patch("/values/{value_id}", tags=_TAGS, responses=ERRORS, summary="Edit a value")
async def update_value(
    product_id: uuid.UUID, value_id: uuid.UUID, body: ValueUpdate, ctx: CustomizationManage
) -> CustomizationAdminOut:
    return await builder.update_value(ctx, product_id, value_id, body)


@router.delete("/values/{value_id}", tags=_TAGS, responses=ERRORS, summary="Remove a value")
async def delete_value(
    product_id: uuid.UUID, value_id: uuid.UUID, ctx: CustomizationManage
) -> CustomizationAdminOut:
    return await builder.delete_value(ctx, product_id, value_id)


@router.post(
    "/values/{value_id}/swatch",
    tags=_TAGS,
    responses=IMAGE_ERRORS,
    openapi_extra=_IMAGE_BODY,
    summary="Upload a swatch image (texture) for a value",
)
async def upload_swatch(
    product_id: uuid.UUID, value_id: uuid.UUID, request: Request, ctx: CustomizationImages
) -> CustomizationAdminOut:
    return await builder.upload_swatch(ctx, product_id, value_id, await _image(request))
