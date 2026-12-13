import uuid
from datetime import datetime
from typing import Annotated, Final, Literal

from pydantic import BaseModel, ConfigDict, Field

from commerce_api.auth.account_tokens import LINK_FORMAT
from commerce_api.auth.passwords import MAX_LENGTH, MIN_LENGTH
from commerce_api.auth.sessions import SessionTokens
from commerce_api.auth.tokens import OPAQUE_ID_REGEX
from commerce_api.auth.turnstile import MAX_TOKEN_LENGTH
from commerce_api.domain.text import Trimmed

# One run of characters an address may hold: no @, whitespace, control or RFC 5322 special.
_ADDRESS_PART: Final = r'[^@\s\x00-\x1f\x7f-\x9f<>()\[\]\\,;:"]+'
Email = Annotated[
    str,
    Trimmed(
        to_lower=True,
        min_length=3,
        max_length=254,
        # C0 and C1 controls listed explicitly: Python's \s covers U+0085 but JSON Schema's
        # (ECMAScript) does not, and the documented pattern must mean the same in both. The
        # RFC 5322 specials are refused too: unquoted they make an address no mail header
        # can carry, and an accepted address must be one the outbox can send to.
        pattern=rf"^{_ADDRESS_PART}@{_ADDRESS_PART}\.{_ADDRESS_PART}$",
    ),
]
# Bounded input: the policy (12-128) is checked separately to return a helpful message, and
# the cap stops a megabyte "password" from reaching the hasher.
PasswordInput = Annotated[str, Field(min_length=1, max_length=256)]
# A password being chosen: the documented policy bounds (auth/passwords.py checks them again
# after NFKC normalisation, plus the not-your-email rule).
NewPassword = Annotated[str, Field(min_length=MIN_LENGTH, max_length=MAX_LENGTH)]
TurnstileToken = Annotated[str, Field(min_length=1, max_length=MAX_TOKEN_LENGTH)]
OpaqueToken = Annotated[str, Field(pattern=OPAQUE_ID_REGEX)]
TotpCode = Annotated[str, Field(pattern=r"^\d{6}$")]
FullName = Annotated[str, Trimmed(min_length=1, max_length=120)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class SignupRequest(_Strict):
    email: Email
    password: NewPassword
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
    new_password: NewPassword


class InvitationStart(_Strict):
    token: AccountToken


class InvitationAccept(_Strict):
    token: AccountToken
    password: NewPassword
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
    new_password: NewPassword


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
