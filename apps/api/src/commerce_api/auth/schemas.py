import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from commerce_api.auth.account_tokens import LINK_FORMAT
from commerce_api.auth.sessions import SessionTokens
from commerce_api.auth.tokens import OPAQUE_ID_REGEX
from commerce_api.auth.turnstile import MAX_TOKEN_LENGTH

Email = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        to_lower=True,
        min_length=3,
        max_length=254,
        pattern=r"^[^@\s\x00-\x1f\x7f]+@[^@\s\x00-\x1f\x7f]+\.[^@\s\x00-\x1f\x7f]+$",
    ),
]
# Bounded input: the policy (12-128) is checked separately to return a helpful message, and
# the cap stops a megabyte "password" from reaching the hasher.
PasswordInput = Annotated[str, Field(min_length=1, max_length=256)]
TurnstileToken = Annotated[str, Field(min_length=1, max_length=MAX_TOKEN_LENGTH)]
OpaqueToken = Annotated[str, Field(pattern=OPAQUE_ID_REGEX)]
TotpCode = Annotated[str, Field(pattern=r"^\d{6}$")]
FullName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class SignupRequest(_Strict):
    email: Email
    password: PasswordInput
    full_name: FullName
    turnstile_token: TurnstileToken


AccountToken = Annotated[str, Field(pattern=LINK_FORMAT)]


class EmailVerifyRequest(_Strict):
    token: AccountToken


class RecoveryRequest(_Strict):
    email: Email
    turnstile_token: TurnstileToken


class PasswordResetRequest(_Strict):
    token: AccountToken
    new_password: PasswordInput


class InvitationStart(_Strict):
    token: AccountToken


class InvitationAccept(_Strict):
    token: AccountToken
    password: PasswordInput
    code: TotpCode


class LoginRequest(_Strict):
    email: Email
    password: PasswordInput
    turnstile_token: TurnstileToken


class RefreshRequest(_Strict):
    refresh_token: OpaqueToken


class PendingRequest(_Strict):
    pending_token: OpaqueToken


class PendingCodeRequest(_Strict):
    pending_token: OpaqueToken
    code: TotpCode


class PasswordConfirmRequest(_Strict):
    password: PasswordInput


class TotpCodeRequest(_Strict):
    code: TotpCode


class TotpDisableRequest(_Strict):
    password: PasswordInput
    code: TotpCode


class PasswordChangeRequest(_Strict):
    current_password: PasswordInput
    new_password: PasswordInput


class AuthenticatedResponse(_Strict):
    status: Literal["authenticated"]
    tokens: SessionTokens


class TotpRequiredResponse(_Strict):
    status: Literal["totp_required"]
    pending_token: str
    expires_at: datetime


class TotpSetupRequiredResponse(_Strict):
    status: Literal["totp_setup_required"]
    pending_token: str
    expires_at: datetime


LoginResponse = Annotated[
    AuthenticatedResponse | TotpRequiredResponse | TotpSetupRequiredResponse,
    Field(discriminator="status"),
]


class AcceptedResponse(_Strict):
    status: Literal["accepted"]


class TotpSetupResponse(_Strict):
    """Shown once, to render a QR code; the server keeps only the encrypted secret."""

    secret: str
    otpauth_uri: str


class UserProfile(_Strict):
    id: uuid.UUID
    email: str
    full_name: str
    email_verified: bool
    totp_enabled: bool


class AdminProfile(UserProfile):
    permissions: list[str]


class SessionInfo(_Strict):
    id: uuid.UUID
    created_at: datetime
    last_used_at: datetime | None
    expires_at: datetime
    user_agent: str | None
    ip_address: str | None
    current: bool


class PermissionInfo(_Strict):
    key: str
    description: str


class RoleInfo(_Strict):
    key: str
    name: str
    permissions: list[str]


class PermissionCatalog(_Strict):
    permissions: list[PermissionInfo]
    roles: list[RoleInfo]


class InvitationSetup(_Strict):
    """Who the invitation is for, and the authenticator secret to scan (shown once)."""

    email: str
    full_name: str
    totp: TotpSetupResponse
