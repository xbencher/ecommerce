"""Authentication flows shared by the customer (/auth) and admin (/admin/auth) routers.

Every client-visible failure on a credential check is the same `invalid_credentials` answer
(unknown email, wrong password, locked, disabled), and unknown emails still cost one Argon2
verification, so neither the message nor the timing tells an attacker which accounts exist.
"""

import uuid
from datetime import datetime
from typing import Final

import structlog
from fastapi import status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from commerce_api import audit
from commerce_api.audit import RequestMeta
from commerce_api.auth import account_tokens, ratelimit, totp
from commerce_api.auth.accounts import (
    account_usable,
    find_live_user,
    is_locked,
    may_hold_session,
    register_failure,
    register_success,
)
from commerce_api.auth.breach import is_breached
from commerce_api.auth.passwords import (
    hash_password,
    needs_rehash,
    policy_violation,
    verify_password,
)
from commerce_api.auth.pending import (
    PendingLogin,
    PendingPurpose,
    consume_pending,
    create_pending,
    load_pending,
    record_failed_attempt,
)
from commerce_api.auth.ratelimit import RateLimiter
from commerce_api.auth.schemas import (
    AuthenticatedResponse,
    InvitationAccept,
    InvitationSetup,
    LoginRequest,
    PasswordResetRequest,
    RecoveryRequest,
    SignupRequest,
    TotpRequiredResponse,
    TotpSetupRequiredResponse,
    TotpSetupResponse,
)
from commerce_api.auth.sessions import (
    AccessClaims,
    RevokeReason,
    SessionInvalidError,
    SessionReuseError,
    SessionStore,
    SessionTokens,
    utcnow,
)
from commerce_api.auth.turnstile import verify_turnstile
from commerce_api.db.enums import AuthRealm, UserKind, UserTokenPurpose
from commerce_api.db.ids import uuid7
from commerce_api.db.models import User
from commerce_api.domain.json import JsonObject
from commerce_api.errors import ApiError
from commerce_api.notifications import outbox
from commerce_api.notifications.messages import AccountMessage, Template
from commerce_api.resources import Resources

log = structlog.get_logger(__name__)

_USER: Final = "user"
_SESSION: Final = "session"

LoginOutcome = AuthenticatedResponse | TotpRequiredResponse | TotpSetupRequiredResponse


def invalid_credentials() -> ApiError:
    return ApiError(
        status.HTTP_401_UNAUTHORIZED, "invalid_credentials", "Email or password is incorrect."
    )


def _invalid_code() -> ApiError:
    return ApiError(
        status.HTTP_401_UNAUTHORIZED, "invalid_code", "That code is incorrect or has expired."
    )


def _pending_invalid() -> ApiError:
    return ApiError(
        status.HTTP_401_UNAUTHORIZED,
        "pending_login_invalid",
        "Your sign-in has expired. Please start again.",
    )


def _link_invalid() -> ApiError:
    # 404: a well-formed token that names nothing (unknown, used or expired) is not found.
    return ApiError(
        status.HTTP_404_NOT_FOUND,
        "link_invalid",
        "This link has expired or was already used. Ask for a new one.",
    )


def _session_invalid() -> ApiError:
    return ApiError(
        status.HTTP_401_UNAUTHORIZED, "session_invalid", "Your session has ended. Sign in again."
    )


class AuthService:
    def __init__(self, db: AsyncSession, resources: Resources, meta: RequestMeta) -> None:
        self._db = db
        self._res = resources
        self._meta = meta
        self._limiter = RateLimiter(resources.redis)
        self._sessions = SessionStore(db, resources.redis)

    @property
    def sessions(self) -> SessionStore:
        return self._sessions

    # ------------------------------------------------------------------ password login

    async def login(self, realm: AuthRealm, request: LoginRequest) -> LoginOutcome:
        await self._limiter.hit(ratelimit.LOGIN_PER_IP, self._meta.ip or "unknown")
        await self._limiter.hit(ratelimit.LOGIN_PER_EMAIL, request.email)
        await self._require_turnstile(request.turnstile_token, action=f"{realm.value}-login")

        user = await self._check_password(realm, request.email, request.password)
        now = utcnow()
        register_success(user, now)
        if user.password_hash is not None and needs_rehash(user.password_hash):
            user.password_hash = await hash_password(request.password)

        if realm is AuthRealm.ADMIN or user.totp_enabled_at is not None:
            purpose = (
                PendingPurpose.TOTP_VERIFY
                if user.totp_enabled_at is not None
                else PendingPurpose.TOTP_SETUP
            )
            await self._db.commit()
            token, expires_at = await create_pending(
                self._res.redis, PendingLogin(user_id=user.id, realm=realm, purpose=purpose), now
            )
            if purpose is PendingPurpose.TOTP_VERIFY:
                return TotpRequiredResponse(
                    status="totp_required", pending_token=token, expires_at=expires_at
                )
            return TotpSetupRequiredResponse(
                status="totp_setup_required", pending_token=token, expires_at=expires_at
            )

        await self._audit("auth.login.succeeded", user.id, after={"realm": realm.value})
        tokens = await self._sessions.issue(user.id, realm, self._meta)
        return AuthenticatedResponse(status="authenticated", tokens=tokens)

    async def _check_password(self, realm: AuthRealm, email: str, password: str) -> User:
        user = await find_live_user(self._db, email, realm)
        now = utcnow()
        if user is None:
            await verify_password(None, password)
            await self._audit("auth.login.failed", None, after={"reason": "unknown_account"})
            await self._db.commit()
            raise invalid_credentials()
        if is_locked(user, now):
            await verify_password(None, password)
            await self._audit("auth.login.locked", user.id, after={"realm": realm.value})
            await self._db.commit()
            raise invalid_credentials()
        if not await verify_password(user.password_hash, password):
            await self._audit("auth.login.failed", user.id, after={"reason": "bad_password"})
            await register_failure(self._db, user.id, now)
            raise invalid_credentials()
        if not account_usable(user, realm):
            await self._audit("auth.login.failed", user.id, after={"reason": "account_disabled"})
            await self._db.commit()
            raise invalid_credentials()
        return user

    async def _require_turnstile(self, token: str, *, action: str) -> None:
        passed = await verify_turnstile(
            self._res.http,
            secret=self._res.settings.TURNSTILE_SECRET_KEY.get_secret_value(),
            token=token,
            remote_ip=self._meta.ip,
            action=action,
        )
        if not passed:
            raise ApiError(
                status.HTTP_400_BAD_REQUEST,
                "challenge_failed",
                "We could not verify you are human. Please try again.",
            )

    # ------------------------------------------------------------------ second factor

    async def _pending_user(
        self, realm: AuthRealm, token: str, purpose: PendingPurpose
    ) -> tuple[PendingLogin, User]:
        pending = await load_pending(self._res.redis, token, realm, purpose)
        if pending is None:
            raise _pending_invalid()
        await self._limiter.hit(ratelimit.TOTP_PER_USER, str(pending.user_id))
        user = await self._db.get(User, pending.user_id)
        if user is None or not account_usable(user, realm):
            raise _pending_invalid()
        return pending, user

    async def _check_code(self, user: User, code: str) -> bool:
        if user.totp_secret_encrypted is None:
            return False
        keys = self._res.settings.totp_keys
        try:
            opened = totp.decrypt_secret(keys, user.id, user.totp_secret_encrypted)
        except totp.TotpSecretError:
            log.exception("security.totp_secret_undecryptable", user_id=str(user.id))
            return False
        if not await totp.verify_code(self._res.redis, user.id, opened.secret, code):
            return False
        if opened.stale:
            # Mid-rotation: move this secret onto the current key; the caller commits.
            user.totp_secret_encrypted = totp.encrypt_secret(keys.current, user.id, opened.secret)
        return True

    async def complete_totp_login(
        self, realm: AuthRealm, pending_token: str, code: str
    ) -> AuthenticatedResponse:
        _, user = await self._pending_user(realm, pending_token, PendingPurpose.TOTP_VERIFY)
        if not await self._check_code(user, code):
            await record_failed_attempt(self._res.redis, pending_token)
            await self._audit("auth.totp.failed", user.id, after={"realm": realm.value})
            await self._db.commit()
            raise _invalid_code()
        if not await consume_pending(self._res.redis, pending_token):
            raise _pending_invalid()
        await self._audit("auth.login.succeeded", user.id, after={"realm": realm.value})
        tokens = await self._sessions.issue(user.id, realm, self._meta)
        return AuthenticatedResponse(status="authenticated", tokens=tokens)

    async def begin_admin_totp_setup(self, pending_token: str) -> TotpSetupResponse:
        _, user = await self._pending_user(
            AuthRealm.ADMIN, pending_token, PendingPurpose.TOTP_SETUP
        )
        if user.totp_enabled_at is not None:
            raise _pending_invalid()
        return await self._new_totp_secret(user, issuer_suffix=" Admin")

    async def complete_admin_totp_setup(
        self, pending_token: str, code: str
    ) -> AuthenticatedResponse:
        _, user = await self._pending_user(
            AuthRealm.ADMIN, pending_token, PendingPurpose.TOTP_SETUP
        )
        if user.totp_enabled_at is not None or not await self._check_code(user, code):
            await record_failed_attempt(self._res.redis, pending_token)
            raise _invalid_code()
        if not await consume_pending(self._res.redis, pending_token):
            raise _pending_invalid()
        user.totp_enabled_at = utcnow()
        await self._audit("auth.totp.enabled", user.id, after={"realm": "admin"})
        await self._audit("auth.login.succeeded", user.id, after={"realm": "admin"})
        tokens = await self._sessions.issue(user.id, AuthRealm.ADMIN, self._meta)
        return AuthenticatedResponse(status="authenticated", tokens=tokens)

    async def _new_totp_secret(self, user: User, *, issuer_suffix: str = "") -> TotpSetupResponse:
        """Stores a fresh encrypted secret, not yet enabled: it only counts once a code from
        it has been verified, so an abandoned setup changes nothing."""
        secret = totp.new_secret()
        user.totp_secret_encrypted = totp.encrypt_secret(
            self._res.settings.totp_keys.current, user.id, secret
        )
        await self._db.commit()
        issuer = self._res.settings.BRAND_NAME + issuer_suffix
        return TotpSetupResponse(
            secret=secret,
            otpauth_uri=totp.provisioning_uri(secret, account=user.email, issuer=issuer),
        )

    # ------------------------------------------------------------------ customer TOTP

    async def _reauthenticate(self, claims: AccessClaims, password: str) -> User:
        """Step-up check before a security-sensitive change, with the same lockout."""
        await self._limiter.hit(ratelimit.PASSWORD_CHANGE_PER_USER, str(claims.user_id))
        user = await self._db.get(User, claims.user_id)
        if user is None or not account_usable(user, claims.realm):
            raise _session_invalid()
        if is_locked(user, utcnow()) or not await verify_password(user.password_hash, password):
            await self._audit("auth.reauth.failed", user.id)
            await register_failure(self._db, user.id, utcnow())
            raise invalid_credentials()
        return user

    async def begin_customer_totp_setup(
        self, claims: AccessClaims, password: str
    ) -> TotpSetupResponse:
        user = await self._reauthenticate(claims, password)
        if user.totp_enabled_at is not None:
            raise ApiError(status.HTTP_409_CONFLICT, "totp_already_enabled", "Already enabled.")
        return await self._new_totp_secret(user)

    async def enable_customer_totp(self, claims: AccessClaims, code: str) -> None:
        await self._limiter.hit(ratelimit.TOTP_PER_USER, str(claims.user_id))
        user = await self._db.get(User, claims.user_id)
        if user is None or not account_usable(user, claims.realm):
            raise _session_invalid()
        if user.totp_enabled_at is not None:
            raise ApiError(status.HTTP_409_CONFLICT, "totp_already_enabled", "Already enabled.")
        if not await self._check_code(user, code):
            raise _invalid_code()
        user.totp_enabled_at = utcnow()
        await self._audit("auth.totp.enabled", user.id, after={"realm": claims.realm.value})
        await self._db.commit()

    async def disable_customer_totp(self, claims: AccessClaims, password: str, code: str) -> None:
        user = await self._reauthenticate(claims, password)
        if user.totp_enabled_at is None:
            raise ApiError(status.HTTP_409_CONFLICT, "totp_not_enabled", "Not enabled.")
        if not await self._check_code(user, code):
            raise _invalid_code()
        user.totp_enabled_at = None
        user.totp_secret_encrypted = None
        await self._audit("auth.totp.disabled", user.id, after={"realm": claims.realm.value})
        await self._db.commit()

    # ------------------------------------------------------------------ password change

    async def _vet_new_password(self, password: str, email: str) -> str:
        problem = policy_violation(password, email=email)
        if problem is not None:
            raise ApiError(status.HTTP_422_UNPROCESSABLE_CONTENT, "weak_password", problem)
        if self._res.settings.PASSWORD_BREACH_CHECK and await is_breached(self._res.http, password):
            raise ApiError(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "breached_password",
                "This password has appeared in a data breach. Please choose another.",
            )
        return await hash_password(password)

    async def change_password(self, claims: AccessClaims, current: str, new: str) -> SessionTokens:
        """Every session of the account ends, including this one; a new one replaces it."""
        user = await self._reauthenticate(claims, current)
        user.password_hash = await self._vet_new_password(new, user.email)
        user.password_changed_at = utcnow()
        await self._audit("auth.password.changed", user.id, after={"realm": claims.realm.value})
        notice = (
            Template.STAFF_CREDENTIALS_CHANGED
            if claims.realm is AuthRealm.ADMIN
            else Template.CREDENTIALS_CHANGED
        )
        await self._tell(notice, user, f"password-changed:{uuid7()}")
        await self._sessions.revoke_user(user.id, RevokeReason.CREDENTIALS_CHANGED)
        return await self._sessions.issue(user.id, claims.realm, self._meta)

    # ------------------------------------------------------------------ signup

    async def signup(self, request: SignupRequest) -> None:
        """Answers `accepted` whether or not the email is new, so signup is not an oracle for
        registered addresses; an existing account is left untouched."""
        await self._limiter.hit(ratelimit.SIGNUP_PER_IP, self._meta.ip or "unknown")
        await self._require_turnstile(request.turnstile_token, action="customer-signup")
        password_hash = await self._vet_new_password(request.password, request.email)
        existing = await self._db.scalar(
            select(User.id).where(User.email == request.email, User.deleted_at.is_(None))
        )
        if existing is not None:
            log.info("auth.signup_existing_email")
            # The owner hears that someone tried, with a way back in; at most once an hour.
            owner = await self._db.get(User, existing)
            if owner is not None and account_usable(owner, AuthRealm.CUSTOMER):
                hour = utcnow().strftime("%Y%m%d%H")
                await self._tell(
                    Template.ACCOUNT_EXISTS, owner, f"account-exists:{owner.id}:{hour}"
                )
                await self._db.commit()
            return
        user = User(
            email=request.email,
            full_name=request.full_name,
            password_hash=password_hash,
            kind=UserKind.CUSTOMER,
            password_changed_at=utcnow(),
        )
        self._db.add(user)
        try:
            await self._db.flush()
        except IntegrityError:
            # A concurrent signup for the same address won the race: same answer.
            await self._db.rollback()
            return
        await self._audit("auth.signup", user.id)
        await self._tell(Template.VERIFY_EMAIL, user, f"verify-email:{user.id}:signup")
        await self._db.commit()

    # ------------------------------------------------------------------ account email

    async def _tell(self, template: Template, user: User, dedupe_key: str) -> None:
        """Queues an account email; any link in it is minted by the worker when it sends."""
        context = AccountMessage(user_id=user.id, customer_name=user.full_name)
        await outbox.enqueue(self._db, template, user.email, context, dedupe_key=dedupe_key)

    async def resend_verification(self, claims: AccessClaims) -> None:
        await self._limiter.hit(ratelimit.VERIFY_RESEND_PER_USER, str(claims.user_id))
        user = await self.current_user(claims)
        if user.email_verified_at is not None:
            return
        await self._tell(Template.VERIFY_EMAIL, user, f"verify-email:{user.id}:{uuid7()}")
        await self._db.commit()

    async def verify_email(self, token: str) -> None:
        await self._limiter.hit(ratelimit.VERIFY_PER_IP, self._meta.ip or "unknown")
        now = utcnow()
        row = await account_tokens.find(self._db, token, UserTokenPurpose.VERIFY_EMAIL, now)
        user = None if row is None else await self._db.get(User, row.user_id)
        if row is None or user is None or not account_usable(user, AuthRealm.CUSTOMER):
            raise _link_invalid()
        await account_tokens.spend_all(self._db, user.id, UserTokenPurpose.VERIFY_EMAIL, now)
        if user.email_verified_at is None:
            user.email_verified_at = now
            await self._audit("auth.email.verified", user.id)
        await self._db.commit()

    async def request_recovery(self, request: RecoveryRequest) -> None:
        """Same answer whether or not the address has an account (no account oracle)."""
        await self._limiter.hit(ratelimit.RECOVERY_PER_IP, self._meta.ip or "unknown")
        await self._require_turnstile(request.turnstile_token, action="customer-recovery")
        await self._limiter.hit(ratelimit.RECOVERY_PER_EMAIL, request.email)
        user = await find_live_user(self._db, request.email, AuthRealm.CUSTOMER)
        if user is None or not account_usable(user, AuthRealm.CUSTOMER):
            log.info("auth.recovery_unknown_email")
            return
        await self._tell(Template.ACCOUNT_RECOVERY, user, f"recovery:{user.id}:{uuid7()}")
        await self._audit("auth.recovery.requested", user.id)
        await self._db.commit()

    async def reset_password(self, request: PasswordResetRequest) -> None:
        """Sets a new password from a recovery link. Every session ends; the customer signs in
        again. Opening the link also proves the mailbox, so the address counts as verified."""
        await self._limiter.hit(ratelimit.RESET_PER_IP, self._meta.ip or "unknown")
        now = utcnow()
        purpose = UserTokenPurpose.ACCOUNT_RECOVERY
        row = await account_tokens.find(self._db, request.token, purpose, now)
        user = None if row is None else await self._db.get(User, row.user_id, with_for_update=True)
        if row is None or user is None or not account_usable(user, AuthRealm.CUSTOMER):
            raise _link_invalid()
        # Checked before the link is spent, so a rejected password does not burn the link.
        user.password_hash = await self._vet_new_password(request.new_password, user.email)
        user.password_changed_at = now
        user.failed_login_count = 0
        user.locked_until = None
        if user.email_verified_at is None:
            user.email_verified_at = now
        await account_tokens.spend_all(self._db, user.id, purpose, now)
        await self._audit("auth.password.reset", user.id)
        await self._tell(Template.CREDENTIALS_CHANGED, user, f"password-changed:{uuid7()}")
        await self._sessions.revoke_user(user.id, RevokeReason.CREDENTIALS_CHANGED)
        await self._db.commit()

    # ------------------------------------------------------------------ admin invitations

    async def _invitee(self, token: str, now: datetime) -> User:
        """The staff account an invitation link is for, locked; the link stays unspent."""
        await self._limiter.hit(ratelimit.INVITE_PER_IP, self._meta.ip or "unknown")
        row = await account_tokens.find(self._db, token, UserTokenPurpose.ADMIN_INVITE, now)
        user = None if row is None else await self._db.get(User, row.user_id, with_for_update=True)
        # An invitation sets up an account that has neither a password nor a second factor.
        if (
            row is None
            or user is None
            or not account_usable(user, AuthRealm.ADMIN)
            or user.password_hash is not None
        ):
            raise _link_invalid()
        return user

    async def begin_invitation(self, token: str) -> InvitationSetup:
        """Shows who the link is for and a fresh authenticator secret (not yet enabled)."""
        user = await self._invitee(token, utcnow())
        setup = await self._new_totp_secret(user, issuer_suffix=" Admin")
        return InvitationSetup(email=user.email, full_name=user.full_name, totp=setup)

    async def accept_invitation(self, request: InvitationAccept) -> None:
        """Password and authenticator together: the account is never usable with one alone.
        The admin then signs in normally."""
        now = utcnow()
        user = await self._invitee(request.token, now)
        if not await self._check_code(user, request.code):
            raise _invalid_code()
        user.password_hash = await self._vet_new_password(request.password, user.email)
        user.password_changed_at = now
        user.totp_enabled_at = now
        # The link reached this mailbox.
        user.email_verified_at = user.email_verified_at or now
        user.failed_login_count = 0
        user.locked_until = None
        await account_tokens.spend_all(self._db, user.id, UserTokenPurpose.ADMIN_INVITE, now)
        await self._audit("auth.invitation.accepted", user.id, after={"realm": "admin"})
        await self._db.commit()

    # ------------------------------------------------------------------ refresh / logout

    async def refresh(self, realm: AuthRealm, refresh_token: str) -> SessionTokens:
        await self._limiter.hit(ratelimit.REFRESH_PER_IP, self._meta.ip or "unknown")
        try:
            _, tokens = await self._sessions.rotate(refresh_token, realm, self._meta)
        except SessionReuseError as exc:
            log.warning(
                "security.refresh_token_reuse",
                user_id=str(exc.user_id),
                family_id=str(exc.family_id),
            )
            await self._audit(
                "auth.session.reuse_detected",
                exc.user_id,
                entity_type=_SESSION,
                entity_id=exc.family_id,
            )
            await self._db.commit()
            raise _session_invalid() from exc
        except SessionInvalidError as exc:
            raise _session_invalid() from exc
        return tokens

    async def logout(self, realm: AuthRealm, refresh_token: str) -> None:
        """Idempotent: an unknown or already-revoked token is not an error."""
        session = await self._sessions.session_for_refresh(refresh_token)
        if session is None or session.realm is not realm:
            return
        await self._audit(
            "auth.logout", session.user_id, entity_type=_SESSION, entity_id=session.family_id
        )
        await self._sessions.revoke_family(session.family_id, RevokeReason.LOGOUT)

    async def revoke_own_session(self, claims: AccessClaims, session_id: uuid.UUID) -> bool:
        sessions = await self._sessions.list_active(claims.user_id, claims.realm)
        target = next((s for s in sessions if s.id == session_id), None)
        if target is None:
            return False
        await self._audit(
            "auth.session.revoked",
            claims.user_id,
            entity_type=_SESSION,
            entity_id=target.family_id,
        )
        await self._sessions.revoke_family(target.family_id, RevokeReason.REVOKED_BY_USER)
        return True

    async def current_user(self, claims: AccessClaims) -> User:
        user = await self._db.get(User, claims.user_id)
        if user is None or not may_hold_session(user, claims.realm):
            raise _session_invalid()
        return user

    async def _audit(
        self,
        action: str,
        actor: uuid.UUID | None,
        *,
        entity_type: str = _USER,
        entity_id: uuid.UUID | None = None,
        after: JsonObject | None = None,
    ) -> None:
        audit.record(
            self._db,
            self._meta,
            audit.AuditEvent(
                action=action,
                entity_type=entity_type,
                entity_id=entity_id if entity_id is not None else actor,
                actor_user_id=actor,
                after=after,
            ),
        )
