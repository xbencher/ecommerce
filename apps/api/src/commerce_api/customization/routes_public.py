"""Shopper customisation endpoints, called by the storefront server (BFF) only."""

import uuid
from enum import Enum
from typing import Annotated, Final

from fastapi import APIRouter, Depends, Path, Query, Request, Response, status
from pydantic import BaseModel, ConfigDict

from commerce_api.auth.deps import CurrentCustomer, Db, Res
from commerce_api.auth.routes_common import ERROR, Responses
from commerce_api.catalog.deps import public_read
from commerce_api.catalog.public import shown_product
from commerce_api.catalog.schemas import Slug
from commerce_api.checkout.cart import merge_guest_cart
from commerce_api.checkout.orders import claim_guest_orders
from commerce_api.customization import designs, storefront, uploads
from commerce_api.customization.context import quote_for
from commerce_api.customization.deps import (
    QuoteOwner,
    ReadOwner,
    UploadOwner,
    WriteOwner,
    shared_read_limit,
)
from commerce_api.customization.owner import GuestHash
from commerce_api.customization.problems import UPLOAD_TOO_LARGE
from commerce_api.customization.schemas import (
    CustomizerOut,
    DesignCreate,
    DesignOut,
    DesignSave,
    DesignSummary,
    QuoteIn,
    QuoteOut,
    SharedDesignOut,
    ShareOut,
    UploadOut,
)
from commerce_api.media.body import read_capped
from commerce_api.media.images import CONTENT_TYPES

router = APIRouter(prefix="/customization")

_TAGS: Final[list[str | Enum]] = ["customization"]
ERRORS: Final[Responses] = {
    status.HTTP_401_UNAUTHORIZED: ERROR,
    status.HTTP_404_NOT_FOUND: ERROR,
    status.HTTP_422_UNPROCESSABLE_CONTENT: ERROR,
    status.HTTP_429_TOO_MANY_REQUESTS: ERROR,
}
UPLOAD_ERRORS: Final[Responses] = {
    **ERRORS,
    status.HTTP_409_CONFLICT: ERROR,
    status.HTTP_413_CONTENT_TOO_LARGE: ERROR,
    status.HTTP_503_SERVICE_UNAVAILABLE: ERROR,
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

ShareToken = Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{43}$")]


class Claimed(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    moved: int


@router.get(
    "/products/{category_slug}/{slug}",
    tags=_TAGS,
    responses=ERRORS,
    dependencies=[Depends(public_read)],
    summary="Customizer data for a product: mockups, zones, options, modifiers",
)
async def customizer(
    category_slug: Annotated[Slug, Path()], slug: Annotated[Slug, Path()], db: Db, resources: Res
) -> CustomizerOut:
    return await storefront.customizer(db, resources, category_slug, slug)


@router.post(
    "/quote",
    tags=_TAGS,
    responses=ERRORS,
    summary="Server-side price, production time and delivery window for a design",
)
async def quote(body: QuoteIn, owner: QuoteOwner, db: Db) -> QuoteOut:
    product, _ = await shown_product(db, body.product_id)
    return await quote_for(db, owner, product, body.variant_id, body.spec)


@router.post(
    "/uploads",
    tags=_TAGS,
    responses=UPLOAD_ERRORS,
    status_code=status.HTTP_201_CREATED,
    openapi_extra=_IMAGE_BODY,
    summary="Upload an image for a design: raw JPEG, PNG or WebP bytes as the body",
)
async def upload(
    request: Request,
    product_id: Annotated[uuid.UUID, Query()],
    owner: UploadOwner,
    db: Db,
    resources: Res,
) -> UploadOut:
    limit = await uploads.upload_limit(db, product_id)
    await db.rollback()
    data = await read_capped(request, limit, UPLOAD_TOO_LARGE.error(mb=limit // (1024 * 1024)))
    return await uploads.create_upload(db, resources, owner, limit, data)


@router.get("/uploads", tags=_TAGS, responses=ERRORS, summary="Your uploaded images")
async def list_uploads(owner: ReadOwner, db: Db, resources: Res) -> list[UploadOut]:
    return await uploads.list_uploads(db, resources.uploads, owner)


@router.delete(
    "/uploads/{upload_id}",
    tags=_TAGS,
    responses=ERRORS,
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete one of your uploaded images",
)
async def delete_upload(
    upload_id: uuid.UUID, owner: WriteOwner, db: Db, resources: Res
) -> Response:
    await uploads.delete_upload(db, resources.uploads, owner, upload_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/designs",
    tags=_TAGS,
    responses={**ERRORS, status.HTTP_409_CONFLICT: ERROR},
    status_code=status.HTTP_201_CREATED,
    summary="Save a design (validated and priced by the server)",
)
async def create_design(body: DesignCreate, owner: WriteOwner, db: Db, resources: Res) -> DesignOut:
    return await designs.create_design(db, resources, owner, body)


@router.get("/designs", tags=_TAGS, responses=ERRORS, summary="Your saved designs")
async def list_designs(owner: ReadOwner, db: Db) -> list[DesignSummary]:
    return await designs.list_designs(db, owner)


@router.get("/designs/{design_id}", tags=_TAGS, responses=ERRORS, summary="One of your designs")
async def get_design(design_id: uuid.UUID, owner: ReadOwner, db: Db, resources: Res) -> DesignOut:
    return await designs.get_design(db, resources, owner, design_id)


@router.put("/designs/{design_id}", tags=_TAGS, responses=ERRORS, summary="Update a design")
async def update_design(
    design_id: uuid.UUID, body: DesignSave, owner: WriteOwner, db: Db, resources: Res
) -> DesignOut:
    return await designs.update_design(db, resources, owner, design_id, body)


@router.delete(
    "/designs/{design_id}",
    tags=_TAGS,
    responses=ERRORS,
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a design (its share link stops working)",
)
async def delete_design(design_id: uuid.UUID, owner: WriteOwner, db: Db) -> Response:
    await designs.delete_design(db, owner, design_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/designs/{design_id}/share",
    tags=_TAGS,
    responses=ERRORS,
    summary="Create a fresh share link (any earlier link stops working)",
)
async def share_design(design_id: uuid.UUID, owner: WriteOwner, db: Db) -> ShareOut:
    return await designs.set_shared(db, owner, design_id, shared=True)


@router.delete(
    "/designs/{design_id}/share", tags=_TAGS, responses=ERRORS, summary="Revoke the share link"
)
async def unshare_design(design_id: uuid.UUID, owner: WriteOwner, db: Db) -> ShareOut:
    return await designs.set_shared(db, owner, design_id, shared=False)


@router.get(
    "/shared/{token}",
    tags=_TAGS,
    responses=ERRORS,
    dependencies=[Depends(shared_read_limit)],
    summary="A design opened from its share link (read-only)",
)
async def shared_design(token: ShareToken, db: Db, resources: Res) -> SharedDesignOut:
    return await designs.shared_design(db, resources, token)


@router.post(
    "/claim",
    tags=_TAGS,
    responses=ERRORS,
    summary="After sign-in: move the guest session's uploads, designs, bag and orders",
)
async def claim(claims: CurrentCustomer, guest: GuestHash, db: Db, resources: Res) -> Claimed:
    if guest is None:
        return Claimed(moved=0)
    # Designs first: bag lines that reference them then belong to the same owner.
    moved = await designs.claim_guest_work(db, claims.user_id, guest)
    moved += await merge_guest_cart(db, resources.redis, claims.user_id, guest)
    moved += await claim_guest_orders(db, claims.user_id, guest)
    return Claimed(moved=moved)
