"""Saved designs: create, list, read, update, delete and share.

Every read and write is scoped to the owner (object-level authorisation): another customer's
design id is indistinguishable from a missing one. A design is saved only if it is valid
against the product's template right now, priced by the server; the stored spec is what the
order snapshot copies at purchase (CP-7). Share links are random 256-bit tokens, revocable.
"""

import secrets
import uuid
from datetime import UTC, datetime
from typing import Final

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from commerce_api.catalog.common import product_path
from commerce_api.catalog.public import shown_product
from commerce_api.customization.context import check_design, owned_uploads, quote_for, upload_ids
from commerce_api.customization.owner import Owner
from commerce_api.customization.problems import DESIGN_INVALID, DESIGN_LIMIT, DESIGN_NOT_FOUND
from commerce_api.customization.schemas import (
    DesignCreate,
    DesignImage,
    DesignOut,
    DesignProduct,
    DesignSave,
    DesignSummary,
    QuoteOut,
    SharedDesignOut,
    ShareOut,
)
from commerce_api.db.models import Category, CustomerUpload, CustomizationTemplate, Design, Product
from commerce_api.domain.customization import DesignSpec
from commerce_api.domain.json import JsonObject
from commerce_api.errors import ApiError
from commerce_api.media.storage import PrivateStorage
from commerce_api.resources import Resources

MAX_DESIGNS_PER_OWNER: Final = 100


def _invalid(quote: QuoteOut) -> ApiError:
    first = quote.issues[0].message if quote.issues else "This design is not valid."
    return DESIGN_INVALID.error(reason=first)


def _spec_json(spec: DesignSpec) -> JsonObject:
    return spec.model_dump(mode="json")


def _product(product: Product, category: Category) -> DesignProduct:
    return DesignProduct(id=product.id, name=product.name, path=product_path(category, product))


def _images(
    storage: PrivateStorage, spec: DesignSpec, uploads: dict[uuid.UUID, CustomerUpload]
) -> list[DesignImage]:
    return [
        DesignImage(
            upload_id=upload.id,
            preview_url=storage.signed_url(upload.preview_key),
            width=upload.width,
            height=upload.height,
        )
        for upload_id in sorted(upload_ids(spec))
        if (upload := uploads.get(upload_id)) is not None
    ]


async def _owned(db: AsyncSession, owner: Owner, design_id: uuid.UUID) -> Design:
    design = await db.scalar(
        select(Design).where(
            Design.id == design_id,
            Design.deleted_at.is_(None),
            owner.matches(Design.user_id, Design.guest_token_hash),
        )
    )
    if design is None:
        raise DESIGN_NOT_FOUND.error()
    return design


async def _out(db: AsyncSession, resources: Resources, owner: Owner, design: Design) -> DesignOut:
    product, category = await shown_product(db, design.product_id)
    spec = DesignSpec.model_validate(design.spec)
    quote = await quote_for(db, owner, product, design.variant_id, spec)
    uploads = await owned_uploads(db, owner, upload_ids(spec))
    return DesignOut(
        id=design.id,
        product=_product(product, category),
        variant_id=design.variant_id,
        name=design.name,
        spec=spec,
        quote=quote,
        images=_images(resources.uploads, spec, uploads),
        share_token=design.share_token,
        created_at=design.created_at,
        updated_at=design.updated_at,
    )


async def create_design(
    db: AsyncSession, resources: Resources, owner: Owner, body: DesignCreate
) -> DesignOut:
    count = await db.scalar(
        select(func.count()).where(
            Design.deleted_at.is_(None), owner.matches(Design.user_id, Design.guest_token_hash)
        )
    )
    if (count or 0) >= MAX_DESIGNS_PER_OWNER:
        raise DESIGN_LIMIT.error()
    product, _ = await shown_product(db, body.product_id)
    quote, spec = await check_design(db, owner, product, body.variant_id, body.spec)
    if not quote.valid:
        raise _invalid(quote)
    template_id = await db.scalar(
        select(CustomizationTemplate.id).where(CustomizationTemplate.product_id == product.id)
    )
    if template_id is None:
        raise _invalid(quote)
    design = Design(
        user_id=owner.user_id,
        guest_token_hash=owner.guest_hash,
        product_id=product.id,
        template_id=template_id,
        variant_id=body.variant_id,
        name=body.name,
        spec=_spec_json(spec),
    )
    db.add(design)
    await db.commit()
    await db.refresh(design)
    return await _out(db, resources, owner, design)


async def update_design(
    db: AsyncSession, resources: Resources, owner: Owner, design_id: uuid.UUID, body: DesignSave
) -> DesignOut:
    design = await _owned(db, owner, design_id)
    product, _ = await shown_product(db, design.product_id)
    quote, spec = await check_design(db, owner, product, body.variant_id, body.spec)
    if not quote.valid:
        raise _invalid(quote)
    design.variant_id = body.variant_id
    design.name = body.name
    design.spec = _spec_json(spec)
    await db.commit()
    await db.refresh(design)
    return await _out(db, resources, owner, design)


async def get_design(
    db: AsyncSession, resources: Resources, owner: Owner, design_id: uuid.UUID
) -> DesignOut:
    return await _out(db, resources, owner, await _owned(db, owner, design_id))


async def list_designs(db: AsyncSession, owner: Owner) -> list[DesignSummary]:
    rows = (
        await db.execute(
            select(Design, Product, Category)
            .join(Product, Product.id == Design.product_id)
            .join(Category, Category.id == Product.category_id)
            .where(
                Design.deleted_at.is_(None),
                owner.matches(Design.user_id, Design.guest_token_hash),
            )
            .order_by(Design.updated_at.desc())
        )
    ).all()
    return [
        DesignSummary(
            id=row[0].id,
            product=_product(row[1], row[2]),
            name=row[0].name,
            shared=row[0].share_token is not None,
            updated_at=row[0].updated_at,
        )
        for row in rows
    ]


async def delete_design(db: AsyncSession, owner: Owner, design_id: uuid.UUID) -> None:
    design = await _owned(db, owner, design_id)
    design.deleted_at = datetime.now(UTC)
    design.share_token = None
    await db.commit()


async def set_shared(
    db: AsyncSession, owner: Owner, design_id: uuid.UUID, *, shared: bool
) -> ShareOut:
    """Sharing issues a fresh token; unsharing revokes it (old links stop working)."""
    design = await _owned(db, owner, design_id)
    design.share_token = secrets.token_urlsafe(32) if shared else None
    await db.commit()
    return ShareOut(share_token=design.share_token)


async def shared_design(db: AsyncSession, resources: Resources, token: str) -> SharedDesignOut:
    design = await db.scalar(
        select(Design).where(Design.share_token == token, Design.deleted_at.is_(None))
    )
    if design is None:
        raise DESIGN_NOT_FOUND.error()
    product, category = await shown_product(db, design.product_id)
    owner = Owner(user_id=design.user_id, guest_hash=design.guest_token_hash)
    spec = DesignSpec.model_validate(design.spec)
    quote = await quote_for(db, owner, product, design.variant_id, spec)
    uploads = await owned_uploads(db, owner, upload_ids(spec))
    return SharedDesignOut(
        product=_product(product, category),
        variant_id=design.variant_id,
        name=design.name,
        spec=spec,
        images=_images(resources.uploads, spec, uploads),
        total_minor=quote.total_minor,
        currency=quote.currency,
    )


async def claim_guest_work(db: AsyncSession, user_id: uuid.UUID, guest: bytes) -> int:
    """After sign-in: the guest session's uploads and designs move to the account."""
    moved = 0
    for model in (CustomerUpload, Design):
        claimed = (
            update(model)
            .where(model.guest_token_hash == guest, model.user_id.is_(None))
            .values(user_id=user_id, guest_token_hash=None)
            .returning(model.id)
            .cte("claimed")
        )
        moved += await db.scalar(select(func.count()).select_from(claimed)) or 0
    await db.commit()
    return moved
