import uuid
from enum import Enum
from typing import Annotated, Final

from fastapi import APIRouter, Depends, Query, Request, Response, status

from commerce_api.auth.deps import admin_ip_allowed
from commerce_api.auth.routes_common import ERROR, Responses
from commerce_api.catalog import (
    attributes,
    categories,
    gallery,
    product_links,
    products,
    variants,
)
from commerce_api.catalog.common import category_tag
from commerce_api.catalog.deps import (
    AttributesManage,
    AttributesRead,
    CategoriesManage,
    CategoriesRead,
    MediaDelete,
    MediaUpload,
    ProductsCreate,
    ProductsDelete,
    ProductsPublish,
    ProductsRead,
    ProductsUpdate,
    SeoManage,
)
from commerce_api.catalog.problems import IMAGE_TOO_LARGE
from commerce_api.catalog.schemas import (
    AltText,
    AttributeCreate,
    AttributeOut,
    AttributeUpdate,
    AttributeValueIn,
    AttributeValueUpdate,
    CategoryAttributeOut,
    CategoryAttributesIn,
    CategoryCreate,
    CategoryOut,
    CategoryUpdate,
    MediaOut,
    MediaUpdate,
    ProductAttributeOut,
    ProductAttributesIn,
    ProductCreate,
    ProductDetail,
    ProductFilters,
    ProductPage,
    ProductSummary,
    ProductUpdate,
    PublishProblem,
    RelatedIn,
    Reorder,
    SeoIn,
    SeoOut,
    StatusChange,
    VariantCreate,
    VariantOut,
    VariantUpdate,
)
from commerce_api.catalog.seo import SeoTarget, get_seo, set_seo
from commerce_api.db.enums import SeoEntityType
from commerce_api.media.images import CONTENT_TYPES, MAX_UPLOAD_BYTES

router = APIRouter(prefix="/admin/catalog", dependencies=[Depends(admin_ip_allowed)])

_CATEGORIES: Final[list[str | Enum]] = ["admin-catalog-categories"]
_ATTRIBUTES: Final[list[str | Enum]] = ["admin-catalog-attributes"]
_PRODUCTS: Final[list[str | Enum]] = ["admin-catalog-products"]
_MEDIA: Final[list[str | Enum]] = ["admin-catalog-media"]

ERRORS: Final[Responses] = {
    status.HTTP_401_UNAUTHORIZED: ERROR,
    status.HTTP_403_FORBIDDEN: ERROR,
    status.HTTP_404_NOT_FOUND: ERROR,
    status.HTTP_409_CONFLICT: ERROR,
    status.HTTP_422_UNPROCESSABLE_CONTENT: ERROR,
    status.HTTP_429_TOO_MANY_REQUESTS: ERROR,
}
UPLOAD_ERRORS: Final[Responses] = {
    **ERRORS,
    status.HTTP_413_CONTENT_TOO_LARGE: ERROR,
    status.HTTP_415_UNSUPPORTED_MEDIA_TYPE: ERROR,
    status.HTTP_502_BAD_GATEWAY: ERROR,
}
NO_CONTENT: Final = status.HTTP_204_NO_CONTENT


# Categories ---------------------------------------------------------------------------------


@router.get("/categories", tags=_CATEGORIES, responses=ERRORS, summary="All categories")
async def list_categories(ctx: CategoriesRead) -> list[CategoryOut]:
    return await categories.list_categories(ctx.db)


@router.post(
    "/categories",
    tags=_CATEGORIES,
    responses=ERRORS,
    status_code=status.HTTP_201_CREATED,
    summary="Create a category",
)
async def create_category(body: CategoryCreate, ctx: CategoriesManage) -> CategoryOut:
    return await categories.create_category(ctx, body)


@router.get("/categories/{category_id}", tags=_CATEGORIES, responses=ERRORS, summary="One category")
async def get_category(category_id: uuid.UUID, ctx: CategoriesRead) -> CategoryOut:
    return await categories.get_category(ctx.db, category_id)


@router.patch(
    "/categories/{category_id}",
    tags=_CATEGORIES,
    responses=ERRORS,
    summary="Edit a category; a slug change adds 301 redirects",
)
async def update_category(
    category_id: uuid.UUID, body: CategoryUpdate, ctx: CategoriesManage
) -> CategoryOut:
    return await categories.update_category(ctx, category_id, body)


@router.delete(
    "/categories/{category_id}",
    tags=_CATEGORIES,
    responses=ERRORS,
    status_code=NO_CONTENT,
    summary="Delete an empty category",
)
async def delete_category(category_id: uuid.UUID, ctx: CategoriesManage) -> Response:
    await categories.delete_category(ctx, category_id)
    return Response(status_code=NO_CONTENT)


@router.put(
    "/categories/order",
    tags=_CATEGORIES,
    responses=ERRORS,
    status_code=NO_CONTENT,
    summary="Reorder the children of one parent (omit parent_id for top level)",
)
async def reorder_categories(
    body: Reorder,
    ctx: CategoriesManage,
    parent_id: Annotated[uuid.UUID | None, Query()] = None,
) -> Response:
    await categories.reorder_categories(ctx, parent_id, body.ids)
    return Response(status_code=NO_CONTENT)


@router.get(
    "/categories/{category_id}/attributes",
    tags=_CATEGORIES,
    responses=ERRORS,
    summary="Attributes products in this category use",
)
async def get_category_attributes(
    category_id: uuid.UUID, ctx: CategoriesRead
) -> list[CategoryAttributeOut]:
    return await categories.category_attributes(ctx.db, category_id)


@router.put(
    "/categories/{category_id}/attributes",
    tags=_CATEGORIES,
    responses=ERRORS,
    summary="Replace the category's attributes, in display order",
)
async def set_category_attributes(
    category_id: uuid.UUID, body: CategoryAttributesIn, ctx: CategoriesManage
) -> list[CategoryAttributeOut]:
    return await categories.set_category_attributes(ctx, category_id, body)


@router.get("/categories/{category_id}/seo", tags=_CATEGORIES, responses=ERRORS, summary="SEO")
async def get_category_seo(category_id: uuid.UUID, ctx: CategoriesRead) -> SeoOut:
    await categories.live_category(ctx.db, category_id)
    return await get_seo(ctx.db, ctx.resources.storage, SeoEntityType.CATEGORY, category_id)


@router.put("/categories/{category_id}/seo", tags=_CATEGORIES, responses=ERRORS, summary="Set SEO")
async def set_category_seo(category_id: uuid.UUID, body: SeoIn, ctx: SeoManage) -> SeoOut:
    await categories.live_category(ctx.db, category_id)
    target = SeoTarget(SeoEntityType.CATEGORY, category_id, (category_tag(category_id),))
    return await set_seo(ctx, target, body)


# Attributes ---------------------------------------------------------------------------------


@router.get("/attributes", tags=_ATTRIBUTES, responses=ERRORS, summary="All attributes")
async def list_attributes(ctx: AttributesRead) -> list[AttributeOut]:
    return await attributes.list_attributes(ctx.db)


@router.post(
    "/attributes",
    tags=_ATTRIBUTES,
    responses=ERRORS,
    status_code=status.HTTP_201_CREATED,
    summary="Create an attribute",
)
async def create_attribute(body: AttributeCreate, ctx: AttributesManage) -> AttributeOut:
    return await attributes.create_attribute(ctx, body)


@router.get(
    "/attributes/{attribute_id}", tags=_ATTRIBUTES, responses=ERRORS, summary="One attribute"
)
async def get_attribute(attribute_id: uuid.UUID, ctx: AttributesRead) -> AttributeOut:
    return await attributes.get_attribute(ctx.db, attribute_id)


@router.patch(
    "/attributes/{attribute_id}",
    tags=_ATTRIBUTES,
    responses=ERRORS,
    summary="Edit an attribute's name, unit or filterability",
)
async def update_attribute(
    attribute_id: uuid.UUID, body: AttributeUpdate, ctx: AttributesManage
) -> AttributeOut:
    return await attributes.update_attribute(ctx, attribute_id, body)


@router.delete(
    "/attributes/{attribute_id}",
    tags=_ATTRIBUTES,
    responses=ERRORS,
    status_code=NO_CONTENT,
    summary="Delete an attribute no product uses",
)
async def delete_attribute(attribute_id: uuid.UUID, ctx: AttributesManage) -> Response:
    await attributes.delete_attribute(ctx, attribute_id)
    return Response(status_code=NO_CONTENT)


@router.post(
    "/attributes/{attribute_id}/values",
    tags=_ATTRIBUTES,
    responses=ERRORS,
    status_code=status.HTTP_201_CREATED,
    summary="Add a value",
)
async def add_value(
    attribute_id: uuid.UUID, body: AttributeValueIn, ctx: AttributesManage
) -> AttributeOut:
    return await attributes.add_value(ctx, attribute_id, body)


@router.patch(
    "/attributes/{attribute_id}/values/{value_id}",
    tags=_ATTRIBUTES,
    responses=ERRORS,
    summary="Edit a value",
)
async def update_value(
    attribute_id: uuid.UUID,
    value_id: uuid.UUID,
    body: AttributeValueUpdate,
    ctx: AttributesManage,
) -> AttributeOut:
    return await attributes.update_value(ctx, attribute_id, value_id, body)


@router.delete(
    "/attributes/{attribute_id}/values/{value_id}",
    tags=_ATTRIBUTES,
    responses=ERRORS,
    summary="Delete a value nothing uses",
)
async def delete_value(
    attribute_id: uuid.UUID, value_id: uuid.UUID, ctx: AttributesManage
) -> AttributeOut:
    return await attributes.delete_value(ctx, attribute_id, value_id)


@router.put(
    "/attributes/{attribute_id}/values/order",
    tags=_ATTRIBUTES,
    responses=ERRORS,
    summary="Reorder values",
)
async def reorder_values(
    attribute_id: uuid.UUID, body: Reorder, ctx: AttributesManage
) -> AttributeOut:
    return await attributes.reorder_values(ctx, attribute_id, body.ids)


# Products -----------------------------------------------------------------------------------


@router.get("/products", tags=_PRODUCTS, responses=ERRORS, summary="Search and filter products")
async def list_products(
    ctx: ProductsRead, filters: Annotated[ProductFilters, Query()]
) -> ProductPage:
    return await products.list_products(ctx.db, ctx.resources.storage, filters)


@router.post(
    "/products",
    tags=_PRODUCTS,
    responses=ERRORS,
    status_code=status.HTTP_201_CREATED,
    summary="Create a draft product",
)
async def create_product(body: ProductCreate, ctx: ProductsCreate) -> ProductDetail:
    return await products.create_product(ctx, body)


@router.get("/products/{product_id}", tags=_PRODUCTS, responses=ERRORS, summary="One product")
async def get_product(product_id: uuid.UUID, ctx: ProductsRead) -> ProductDetail:
    return await products.get_product(ctx.db, ctx.resources.storage, product_id)


@router.patch(
    "/products/{product_id}",
    tags=_PRODUCTS,
    responses=ERRORS,
    summary="Edit a product; a URL change on a live product adds a 301 redirect",
)
async def update_product(
    product_id: uuid.UUID, body: ProductUpdate, ctx: ProductsUpdate
) -> ProductDetail:
    return await products.update_product(ctx, product_id, body)


@router.delete(
    "/products/{product_id}",
    tags=_PRODUCTS,
    responses=ERRORS,
    status_code=NO_CONTENT,
    summary="Delete a product; a live product's URL redirects to its category",
)
async def delete_product(product_id: uuid.UUID, ctx: ProductsDelete) -> Response:
    await products.delete_product(ctx, product_id)
    return Response(status_code=NO_CONTENT)


@router.get(
    "/products/{product_id}/readiness",
    tags=_PRODUCTS,
    responses=ERRORS,
    summary="What must be fixed before this product can be published (empty when ready)",
)
async def product_readiness(product_id: uuid.UUID, ctx: ProductsRead) -> list[PublishProblem]:
    return await products.product_readiness(ctx.db, product_id)


@router.put(
    "/products/{product_id}/status",
    tags=_PRODUCTS,
    responses=ERRORS,
    summary="Publish, schedule, unpublish (draft) or archive",
)
async def set_status(
    product_id: uuid.UUID, body: StatusChange, ctx: ProductsPublish
) -> ProductDetail:
    return await products.set_status(ctx, product_id, body)


@router.put(
    "/products/{product_id}/attributes",
    tags=_PRODUCTS,
    responses=ERRORS,
    summary="Replace the product's descriptive attributes",
)
async def set_product_attributes(
    product_id: uuid.UUID, body: ProductAttributesIn, ctx: ProductsUpdate
) -> list[ProductAttributeOut]:
    return await product_links.set_attributes(ctx, product_id, body)


@router.put(
    "/products/{product_id}/related",
    tags=_PRODUCTS,
    responses=ERRORS,
    summary="Replace the related products, in display order",
)
async def set_related(
    product_id: uuid.UUID, body: RelatedIn, ctx: ProductsUpdate
) -> list[ProductSummary]:
    return await product_links.set_related(ctx, product_id, body)


@router.get("/products/{product_id}/seo", tags=_PRODUCTS, responses=ERRORS, summary="SEO")
async def get_product_seo(product_id: uuid.UUID, ctx: ProductsRead) -> SeoOut:
    await products.live_product(ctx.db, product_id)
    return await get_seo(ctx.db, ctx.resources.storage, SeoEntityType.PRODUCT, product_id)


@router.put("/products/{product_id}/seo", tags=_PRODUCTS, responses=ERRORS, summary="Set SEO")
async def set_product_seo(product_id: uuid.UUID, body: SeoIn, ctx: SeoManage) -> SeoOut:
    product = await products.live_product(ctx.db, product_id)
    tags = products.visibility_tags(product, product.category_id)
    target = SeoTarget(SeoEntityType.PRODUCT, product.id, tags, product_id=product.id)
    return await set_seo(ctx, target, body)


# Variants -----------------------------------------------------------------------------------


@router.post(
    "/products/{product_id}/variants",
    tags=_PRODUCTS,
    responses=ERRORS,
    status_code=status.HTTP_201_CREATED,
    summary="Add a variant (one value per variant option of the category)",
)
async def create_variant(
    product_id: uuid.UUID, body: VariantCreate, ctx: ProductsUpdate
) -> list[VariantOut]:
    return await variants.create_variant(ctx, product_id, body)


@router.patch(
    "/products/{product_id}/variants/{variant_id}",
    tags=_PRODUCTS,
    responses=ERRORS,
    summary="Edit a variant's SKU, prices, weight or availability",
)
async def update_variant(
    product_id: uuid.UUID, variant_id: uuid.UUID, body: VariantUpdate, ctx: ProductsUpdate
) -> list[VariantOut]:
    return await variants.update_variant(ctx, product_id, variant_id, body)


@router.delete(
    "/products/{product_id}/variants/{variant_id}",
    tags=_PRODUCTS,
    responses=ERRORS,
    summary="Remove a variant (kept for order history)",
)
async def delete_variant(
    product_id: uuid.UUID, variant_id: uuid.UUID, ctx: ProductsUpdate
) -> list[VariantOut]:
    return await variants.delete_variant(ctx, product_id, variant_id)


@router.put(
    "/products/{product_id}/variants/order",
    tags=_PRODUCTS,
    responses=ERRORS,
    summary="Reorder variants",
)
async def reorder_variants(
    product_id: uuid.UUID, body: Reorder, ctx: ProductsUpdate
) -> list[VariantOut]:
    return await variants.reorder_variants(ctx, product_id, body.ids)


# Media --------------------------------------------------------------------------------------

_IMAGE_BODY: Final[dict[str, object]] = {
    "requestBody": {
        "required": True,
        "content": {
            content_type: {"schema": {"type": "string", "format": "binary"}}
            for content_type in sorted(CONTENT_TYPES.values())
        },
    }
}


async def _read_capped(request: Request) -> bytes:
    """Stream the body, stopping at the limit instead of buffering whatever is sent."""
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > MAX_UPLOAD_BYTES:
        raise IMAGE_TOO_LARGE.error()
    received = bytearray()
    async for chunk in request.stream():
        received.extend(chunk)
        if len(received) > MAX_UPLOAD_BYTES:
            raise IMAGE_TOO_LARGE.error()
    return bytes(received)


@router.post(
    "/products/{product_id}/media",
    tags=_MEDIA,
    responses=UPLOAD_ERRORS,
    status_code=status.HTTP_201_CREATED,
    openapi_extra=_IMAGE_BODY,
    summary="Upload an image: the raw JPEG, PNG or WebP bytes as the request body",
)
async def upload_media(
    product_id: uuid.UUID,
    request: Request,
    ctx: MediaUpload,
    alt_text: Annotated[AltText, Query()],
    variant_id: Annotated[uuid.UUID | None, Query()] = None,
) -> list[MediaOut]:
    data = await _read_capped(request)
    upload = gallery.Upload(data=data, alt_text=alt_text, variant_id=variant_id)
    return await gallery.upload(ctx, product_id, upload)


@router.patch(
    "/products/{product_id}/media/{media_id}",
    tags=_MEDIA,
    responses=ERRORS,
    summary="Edit an image's alt text or variant",
)
async def update_media(
    product_id: uuid.UUID, media_id: uuid.UUID, body: MediaUpdate, ctx: ProductsUpdate
) -> list[MediaOut]:
    return await gallery.update_media(ctx, product_id, media_id, body)


@router.put(
    "/products/{product_id}/media/order",
    tags=_MEDIA,
    responses=ERRORS,
    summary="Reorder images; the first is the cover",
)
async def reorder_media(
    product_id: uuid.UUID, body: Reorder, ctx: ProductsUpdate
) -> list[MediaOut]:
    return await gallery.reorder_media(ctx, product_id, body.ids)


@router.delete(
    "/products/{product_id}/media/{media_id}",
    tags=_MEDIA,
    responses=UPLOAD_ERRORS,
    summary="Delete an image",
)
async def delete_media(
    product_id: uuid.UUID, media_id: uuid.UUID, ctx: MediaDelete
) -> list[MediaOut]:
    return await gallery.delete_media(ctx, product_id, media_id)
