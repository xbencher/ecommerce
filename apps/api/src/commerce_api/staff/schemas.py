import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from commerce_api.auth.schemas import Email, FullName

RoleKey = Annotated[str, Field(pattern=r"^[a-z][a-z_]{1,62}[a-z]$")]
PermissionKey = Annotated[str, Field(pattern=r"^[a-z_]+(:[a-z_]+)+$", max_length=100)]
RoleName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=80)]
RoleIds = Annotated[list[uuid.UUID], Field(min_length=1, max_length=20)]
StaffStatus = Literal["invited", "active", "deactivated"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class RoleRef(_Strict):
    id: uuid.UUID
    key: str
    name: str


class StaffOut(_Strict):
    id: uuid.UUID
    email: str
    full_name: str
    status: StaffStatus
    totp_enabled: bool
    roles: list[RoleRef]
    last_login_at: datetime | None
    created_at: datetime


class StaffSession(_Strict):
    id: uuid.UUID
    created_at: datetime
    last_used_at: datetime | None
    expires_at: datetime
    ip_address: str | None
    user_agent: str | None


class StaffDetail(StaffOut):
    sessions: list[StaffSession]


class StaffInvite(_Strict):
    email: Email
    full_name: FullName
    role_ids: RoleIds


class StaffUpdate(_Strict):
    full_name: FullName | None = None
    role_ids: RoleIds | None = None


class ActiveChange(_Strict):
    active: bool


class RoleOut(_Strict):
    id: uuid.UUID
    key: str
    name: str
    description: str
    is_system: bool
    permissions: list[str]
    member_count: int


class RoleCreate(_Strict):
    key: RoleKey
    name: RoleName
    description: Annotated[str, Field(max_length=500)] = ""
    permissions: Annotated[list[PermissionKey], Field(max_length=200)]


class RoleUpdate(_Strict):
    name: RoleName | None = None
    description: Annotated[str, Field(max_length=500)] | None = None
    permissions: Annotated[list[PermissionKey], Field(max_length=200)] | None = None
