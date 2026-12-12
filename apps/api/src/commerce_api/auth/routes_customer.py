from fastapi import APIRouter, Response, status

from commerce_api.auth.deps import CurrentCustomer
from commerce_api.auth.routes_common import ERROR, ERRORS_AUTHENTICATED, ERRORS_PUBLIC, Service
from commerce_api.auth.schemas import (
    AcceptedResponse,
    AuthenticatedResponse,
    EmailVerifyRequest,
    LoginRequest,
    LoginResponse,
    PasswordChangeRequest,
    PasswordConfirmRequest,
    PasswordResetRequest,
    PendingCodeRequest,
    RecoveryRequest,
    RefreshRequest,
    SignupRequest,
    TotpCodeRequest,
    TotpDisableRequest,
    TotpSetupResponse,
    UserProfile,
)
from commerce_api.auth.sessions import SessionTokens
from commerce_api.db.enums import AuthRealm

router = APIRouter(prefix="/auth", tags=["auth"])
_REALM = AuthRealm.CUSTOMER


@router.post(
    "/signup",
    status_code=status.HTTP_202_ACCEPTED,
    responses={**ERRORS_PUBLIC, status.HTTP_422_UNPROCESSABLE_CONTENT: ERROR},
    summary="Create a customer account (same answer for new and existing emails)",
)
async def signup(body: SignupRequest, service: Service) -> AcceptedResponse:
    await service.signup(body)
    return AcceptedResponse(status="accepted")


@router.post("/login", responses=ERRORS_PUBLIC, summary="Sign in with email and password")
async def login(body: LoginRequest, service: Service) -> LoginResponse:
    return await service.login(_REALM, body)


@router.post(
    "/login/totp", responses=ERRORS_PUBLIC, summary="Finish signing in with a 6-digit code"
)
async def login_totp(body: PendingCodeRequest, service: Service) -> AuthenticatedResponse:
    return await service.complete_totp_login(_REALM, body.pending_token, body.code)


@router.post("/refresh", responses=ERRORS_PUBLIC, summary="Rotate the refresh token")
async def refresh(body: RefreshRequest, service: Service) -> SessionTokens:
    return await service.refresh(_REALM, body.refresh_token)


@router.post(
    "/logout", status_code=status.HTTP_204_NO_CONTENT, summary="End this session (idempotent)"
)
async def logout(body: RefreshRequest, service: Service) -> Response:
    await service.logout(_REALM, body.refresh_token)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/me", responses=ERRORS_AUTHENTICATED, summary="The signed-in customer")
async def me(claims: CurrentCustomer, service: Service) -> UserProfile:
    user = await service.current_user(claims)
    return UserProfile(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        email_verified=user.email_verified_at is not None,
        totp_enabled=user.totp_enabled_at is not None,
    )


@router.post(
    "/password",
    responses=ERRORS_AUTHENTICATED,
    summary="Change password; ends every session and returns a new one",
)
async def change_password(
    body: PasswordChangeRequest, claims: CurrentCustomer, service: Service
) -> SessionTokens:
    return await service.change_password(claims, body.current_password, body.new_password)


@router.post("/totp/setup", responses=ERRORS_AUTHENTICATED, summary="Start two-factor enrolment")
async def totp_setup(
    body: PasswordConfirmRequest, claims: CurrentCustomer, service: Service
) -> TotpSetupResponse:
    return await service.begin_customer_totp_setup(claims, body.password)


@router.post(
    "/totp/enable",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=ERRORS_AUTHENTICATED,
    summary="Confirm enrolment with a code from the authenticator",
)
async def totp_enable(body: TotpCodeRequest, claims: CurrentCustomer, service: Service) -> Response:
    await service.enable_customer_totp(claims, body.code)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/totp/disable",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=ERRORS_AUTHENTICATED,
    summary="Turn two-factor off (password and a current code required)",
)
async def totp_disable(
    body: TotpDisableRequest, claims: CurrentCustomer, service: Service
) -> Response:
    await service.disable_customer_totp(claims, body.password, body.code)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/email/verification",
    status_code=status.HTTP_202_ACCEPTED,
    responses=ERRORS_AUTHENTICATED,
    summary="Send the verification email again",
)
async def resend_verification(claims: CurrentCustomer, service: Service) -> AcceptedResponse:
    await service.resend_verification(claims)
    return AcceptedResponse(status="accepted")


@router.post(
    "/email/verify",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=ERRORS_PUBLIC,
    summary="Confirm the email address with the link's token",
)
async def verify_email(body: EmailVerifyRequest, service: Service) -> Response:
    await service.verify_email(body.token)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/password/recovery",
    status_code=status.HTTP_202_ACCEPTED,
    responses=ERRORS_PUBLIC,
    summary="Email a password reset link (same answer whether or not the account exists)",
)
async def request_recovery(body: RecoveryRequest, service: Service) -> AcceptedResponse:
    await service.request_recovery(body)
    return AcceptedResponse(status="accepted")


@router.post(
    "/password/reset",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={**ERRORS_PUBLIC, status.HTTP_422_UNPROCESSABLE_CONTENT: ERROR},
    summary="Set a new password from a reset link; every session ends",
)
async def reset_password(body: PasswordResetRequest, service: Service) -> Response:
    await service.reset_password(body)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
