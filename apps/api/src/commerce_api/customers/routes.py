import uuid
from enum import Enum
from typing import Annotated, Final

from fastapi import APIRouter, Depends, Query, status

from commerce_api.auth.deps import admin_ip_allowed
from commerce_api.backoffice import (
    ERRORS,
    CustomersBlock,
    CustomersNotes,
    CustomersRead,
    CustomersUpdate,
)
from commerce_api.customers import service
from commerce_api.customers.schemas import (
    BlockChange,
    CustomerDetail,
    CustomerFilters,
    CustomerPage,
    CustomerUpdate,
    NoteIn,
    NoteOut,
)

router = APIRouter(prefix="/admin/customers", dependencies=[Depends(admin_ip_allowed)])
_TAGS: Final[list[str | Enum]] = ["admin-customers"]


@router.get("", tags=_TAGS, responses=ERRORS, summary="Search customers, newest first")
async def search(filters: Annotated[CustomerFilters, Query()], ctx: CustomersRead) -> CustomerPage:
    return await service.search(ctx, filters)


@router.get(
    "/{customer_id}",
    tags=_TAGS,
    responses=ERRORS,
    summary="Profile, addresses, orders, saved designs and notes",
)
async def detail(customer_id: uuid.UUID, ctx: CustomersRead) -> CustomerDetail:
    return await service.detail(ctx, customer_id)


@router.patch("/{customer_id}", tags=_TAGS, responses=ERRORS, summary="Edit name or phone")
async def update(
    customer_id: uuid.UUID, body: CustomerUpdate, ctx: CustomersUpdate
) -> CustomerDetail:
    return await service.update(ctx, customer_id, body)


@router.post(
    "/{customer_id}/notes",
    tags=_TAGS,
    status_code=status.HTTP_201_CREATED,
    responses=ERRORS,
    summary="Add an internal note (staff only, never shown to the customer)",
)
async def add_note(customer_id: uuid.UUID, body: NoteIn, ctx: CustomersNotes) -> NoteOut:
    return await service.add_note(ctx, customer_id, body)


@router.post(
    "/{customer_id}/block",
    tags=_TAGS,
    responses=ERRORS,
    summary="Block (ends sessions, refuses sign-in) or unblock, with a reason",
)
async def set_blocked(
    customer_id: uuid.UUID, body: BlockChange, ctx: CustomersBlock
) -> CustomerDetail:
    return await service.set_blocked(ctx, customer_id, body)
