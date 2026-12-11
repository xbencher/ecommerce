"""Every catalog error the API can return, by stable machine code.

One table instead of literals scattered across raise sites: the admin UI keys messages off
`code`, and the tests assert the same constants the services raise.
"""

from dataclasses import dataclass
from typing import Final

from fastapi import status

from commerce_api.errors import ApiError

_404: Final = status.HTTP_404_NOT_FOUND
_409: Final = status.HTTP_409_CONFLICT
_413: Final = status.HTTP_413_CONTENT_TOO_LARGE
_415: Final = status.HTTP_415_UNSUPPORTED_MEDIA_TYPE
_422: Final = status.HTTP_422_UNPROCESSABLE_CONTENT
_502: Final = status.HTTP_502_BAD_GATEWAY


@dataclass(frozen=True, slots=True)
class Problem:
    status: int
    code: str
    detail: str

    def error(self, **context: str | int) -> ApiError:
        """`detail` may hold `{name}` placeholders filled from `context`."""
        return ApiError(self.status, self.code, self.detail.format(**context))


_403: Final = status.HTTP_403_FORBIDDEN

# Lookups
CATEGORY_NOT_FOUND: Final = Problem(_404, "not_found", "Category not found.")
ATTRIBUTE_NOT_FOUND: Final = Problem(_404, "not_found", "Attribute not found.")
VALUE_NOT_FOUND: Final = Problem(_404, "not_found", "Attribute value not found.")
PRODUCT_NOT_FOUND: Final = Problem(_404, "not_found", "Product not found.")
VARIANT_NOT_FOUND: Final = Problem(_404, "not_found", "Variant not found.")
REDIRECT_NOT_FOUND: Final = Problem(_404, "not_found", "No redirect for this path.")
MEDIA_NOT_FOUND: Final = Problem(_404, "not_found", "Image not found.")

PRICING_FORBIDDEN: Final = Problem(
    _403, "forbidden", "You do not have permission to change prices."
)

# Concurrency and PATCH semantics
STALE: Final = Problem(_409, "stale", "Someone else changed this. Reload to see their changes.")
REQUIRED: Final = Problem(_422, "required", "{field} cannot be empty.")
ORDER_MISMATCH: Final = Problem(
    _422, "order_mismatch", "The new order must list every item exactly once."
)

# Categories
CATEGORY_SLUG_TAKEN: Final = Problem(
    _409, "slug_taken", "Another category already uses this URL slug."
)
CATEGORY_SLUG_RESERVED: Final = Problem(
    _422, "slug_reserved", "This URL slug is used by a storefront page; choose another."
)
CATEGORY_CYCLE: Final = Problem(_422, "category_cycle", "A category cannot be moved inside itself.")
CATEGORY_TOO_DEEP: Final = Problem(
    _422, "category_too_deep", "Categories nest at most {levels} levels."
)
CATEGORY_NOT_EMPTY: Final = Problem(
    _409, "category_not_empty", "Move or delete this category's subcategories and products first."
)
DUPLICATE_ATTRIBUTE: Final = Problem(
    _422, "duplicate_attribute", "Each attribute can be linked once."
)

# Attributes
ATTRIBUTE_CODE_TAKEN: Final = Problem(
    _409, "code_taken", "Another attribute already uses this code."
)
VALUE_CODE_TAKEN: Final = Problem(
    _409, "code_taken", "This attribute already has a value with that code."
)
ATTRIBUTE_IN_USE: Final = Problem(
    _409, "attribute_in_use", "Products use this attribute. Remove it from them first."
)
VALUE_IN_USE: Final = Problem(
    _409, "value_in_use", "Products or variants use this value. Remove it from them first."
)
VALUES_NOT_ALLOWED: Final = Problem(
    _422,
    "values_not_allowed",
    "Only select, multi-select and colour attributes have values.",
)
HEX_REQUIRED: Final = Problem(_422, "hex_required", "Colour values need a hex colour.")
HEX_NOT_ALLOWED: Final = Problem(
    _422, "hex_not_allowed", "Only colour attributes have hex colours."
)

# Products
PRODUCT_SLUG_TAKEN: Final = Problem(
    _409, "slug_taken", "Another product already uses this URL slug."
)
SKU_TAKEN: Final = Problem(_409, "sku_taken", "Another variant already uses this SKU.")
PRICE_ORDER: Final = Problem(
    _422, "compare_at_not_higher", "The compare-at price must be higher than the price."
)
NOT_PUBLISHABLE: Final = Problem(_422, "not_publishable", "Not ready to publish: {problems}")
RELATED_INVALID: Final = Problem(
    _422, "related_invalid", "Related products must be other, existing products."
)
ATTRIBUTE_NOT_IN_CATEGORY: Final = Problem(
    _422, "attribute_not_in_category", "This attribute is not linked to the product's category."
)
ATTRIBUTE_VALUE_MISMATCH: Final = Problem(
    _422, "attribute_value_mismatch", "The value does not fit this attribute's kind."
)

NOT_SELLABLE: Final = Problem(
    _422, "not_sellable", "A product must be sold ready-made, customised, or both."
)
PUBLISH_AT_PAST: Final = Problem(
    _422, "publish_at_past", "Pick a publish time in the future, or publish now."
)
CATEGORY_AXES_DIFFER: Final = Problem(
    _409,
    "category_axes_differ",
    "The new category uses different variant options. Remove the variants first.",
)

# Variants
VARIANT_AXES: Final = Problem(
    _422,
    "variant_axes",
    "Pick exactly one value for each of the category's variant options.",
)
VARIANT_DUPLICATE: Final = Problem(
    _409, "variant_duplicate", "A variant with these options already exists."
)

# Media and SEO
OG_IMAGE_FOREIGN: Final = Problem(
    _422, "og_image_invalid", "The sharing image must be one of this product's images."
)
IMAGE_TOO_LARGE: Final = Problem(_413, "image_too_large", "Images can be at most 15 MB.")
IMAGE_UNSUPPORTED: Final = Problem(_415, "image_unsupported", "Upload a JPEG, PNG or WebP image.")
IMAGE_REJECTED: Final = Problem(_422, "image_rejected", "{reason}")
MEDIA_LIMIT: Final = Problem(_409, "media_limit", "A product can have at most 30 images.")
LAST_IMAGE: Final = Problem(
    _409, "last_image", "A visible product needs at least one image. Unpublish it first."
)
STORAGE_FAILED: Final = Problem(
    _502, "storage_unavailable", "Image storage is unavailable. Try again shortly."
)
