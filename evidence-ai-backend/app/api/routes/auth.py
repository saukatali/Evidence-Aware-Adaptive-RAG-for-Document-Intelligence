from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.database.connection import get_db
from app.api.deps import get_current_user
from app.models.user import User
from app.schemas.auth import (
    RegisterRequest,
    RegisterResponse,
    LoginRequest,
    AuthResponse,
    ChangePasswordRequest,
    VerifyOtpRequest,
    VerifyOtpResponse,
    ResendOtpRequest,
    ResendOtpResponse,
    VerificationStatusResponse,
    ForgotPasswordRequest,
    ForgotPasswordResponse,
    VerifyResetOtpRequest,
    VerifyResetOtpResponse,
    ResendResetOtpRequest,
    ResetPasswordRequest,
    ResetPasswordResponse,
)
from app.schemas.user import UserOut
from app.services.auth_service import auth_service
from app.services.otp_service import otp_service, rate_limiter, TooManyRequestsException
from app.services.email_service import mask_email
from app.core.exceptions import ValidationException
from app.core.logging import logger

router = APIRouter(prefix="/auth", tags=["Authentication"])


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


@router.post(
    "/register",
    response_model=RegisterResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new account and send email verification OTP"
)
def register(req: RegisterRequest, request: Request, db: Session = Depends(get_db)):
    ip = _client_ip(request)
    allowed, retry_after = rate_limiter.check(f"register:ip:{ip}", limit=10, window_seconds=300)
    if not allowed:
        raise TooManyRequestsException(
            f"Too many registration attempts. Please try again in {retry_after} seconds.",
            retry_after=retry_after,
        )

    user, otp_meta = auth_service.register_user(db, req, request_ip=ip)
    return RegisterResponse(
        success=True,
        verification_required=True,
        message="We've sent a 6-digit verification code to your email address.",
        email=user.email,
        masked_email=otp_meta["masked_email"],
        expires_in_seconds=otp_meta["expires_in_seconds"],
        resend_cooldown_seconds=otp_meta["resend_cooldown_seconds"],
        max_attempts=otp_meta["max_attempts"],
    )


@router.post(
    "/verify-otp",
    response_model=VerifyOtpResponse,
    status_code=status.HTTP_200_OK,
    summary="Verify 6-digit email OTP and activate account"
)
def verify_otp(req: VerifyOtpRequest, request: Request, db: Session = Depends(get_db)):
    ip = _client_ip(request)
    email_clean = req.email.strip().lower()
    allowed_ip, retry_ip = rate_limiter.check(f"verify:ip:{ip}", limit=25, window_seconds=300)
    if not allowed_ip:
        raise TooManyRequestsException(
            f"Too many verification attempts. Please try again in {retry_ip} seconds.",
            retry_after=retry_ip,
        )
    allowed_email, retry_email = rate_limiter.check(f"verify:email:{email_clean}", limit=15, window_seconds=300)
    if not allowed_email:
        raise TooManyRequestsException(
            f"Too many verification attempts for this email. Please wait {retry_email} seconds.",
            retry_after=retry_email,
        )

    user = otp_service.verify_registration_otp(db=db, email=email_clean, otp_code=req.otp)
    return VerifyOtpResponse(
        success=True,
        verified=True,
        message="Your email has been successfully verified. Welcome to Evidence AI!",
        email=user.email,
    )


@router.post(
    "/resend-otp",
    response_model=ResendOtpResponse,
    status_code=status.HTTP_200_OK,
    summary="Resend a new 6-digit verification OTP"
)
def resend_otp(req: ResendOtpRequest, request: Request, db: Session = Depends(get_db)):
    ip = _client_ip(request)
    email_clean = req.email.strip().lower()
    allowed_ip, retry_ip = rate_limiter.check(f"resend:ip:{ip}", limit=15, window_seconds=300)
    if not allowed_ip:
        raise TooManyRequestsException(
            f"Too many resend requests. Please wait {retry_ip} seconds.",
            retry_after=retry_ip,
        )

    user = db.scalars(select(User).where(User.email == email_clean)).first()
    if not user:
        raise ValidationException("No pending registration found for this email address.")
    if user.is_email_verified:
        raise ValidationException("This email address is already verified. Please sign in.")

    otp_meta = otp_service.issue_registration_otp(
        db=db,
        user=user,
        request_ip=ip,
        enforce_cooldown=True,
    )
    logger.info(f"Resent registration OTP for {mask_email(email_clean)}")
    return ResendOtpResponse(
        success=True,
        message="A new 6-digit verification code has been sent to your email address.",
        masked_email=otp_meta["masked_email"],
        expires_in_seconds=otp_meta["expires_in_seconds"],
        resend_cooldown_seconds=otp_meta["resend_cooldown_seconds"],
        max_attempts=otp_meta["max_attempts"],
    )


@router.get(
    "/verification-status",
    response_model=VerificationStatusResponse,
    status_code=status.HTTP_200_OK,
    summary="Check email verification status and OTP timers"
)
def verification_status(
    email: str = Query(..., min_length=3, max_length=255),
    request: Request = None,
    db: Session = Depends(get_db),
):
    if request is not None:
        ip = _client_ip(request)
        allowed, retry_after = rate_limiter.check(f"vstatus:ip:{ip}", limit=60, window_seconds=60)
        if not allowed:
            raise TooManyRequestsException(
                "Too many status requests. Please slow down.",
                retry_after=retry_after,
            )
    return VerificationStatusResponse(**otp_service.get_verification_status(db, email))


@router.post(
    "/login",
    response_model=AuthResponse,
    status_code=status.HTTP_200_OK,
    summary="Authenticate user and issue JWT"
)
def login(req: LoginRequest, request: Request, db: Session = Depends(get_db)):
    ip = _client_ip(request)
    allowed, retry_after = rate_limiter.check(f"login:ip:{ip}", limit=30, window_seconds=300)
    if not allowed:
        raise TooManyRequestsException(
            f"Too many login attempts. Please try again in {retry_after} seconds.",
            retry_after=retry_after,
        )
    user, token = auth_service.authenticate_user(db, req)
    user_out = UserOut.from_orm_user(user)
    return AuthResponse(
        user=user_out,
        token=token,
        access_token=token,
        token_type="bearer"
    )


@router.get(
    "/me",
    response_model=UserOut,
    status_code=status.HTTP_200_OK,
    summary="Get current authenticated user profile"
)
def get_current_user_profile(current_user: User = Depends(get_current_user)):
    return UserOut.from_orm_user(current_user)


@router.post(
    "/logout",
    status_code=status.HTTP_200_OK,
    summary="Logout user session and revoke bearer token"
)
def logout(
    request: Request,
    current_user: User = Depends(get_current_user),
):
    from datetime import datetime, timezone
    from app.core.redis_client import redis_service
    from app.core.security import decode_access_token_payload

    raw_auth = request.headers.get("authorization") or ""
    token = raw_auth.split(" ", 1)[1].strip() if raw_auth.lower().startswith("bearer ") else ""
    ttl = 86400
    if token:
        try:
            payload = decode_access_token_payload(token)
            exp = payload.get("exp")
            if exp is not None:
                ttl = max(1, int(float(exp) - datetime.now(timezone.utc).timestamp()))
        except Exception:
            ttl = 86400
        redis_service.revoke_token(token, ttl_seconds=ttl)
    logger.info(f"User logged out and token revoked: user_id={current_user.id}")
    return {"success": True, "message": "Logged out successfully"}


@router.post(
    "/change-password",
    status_code=status.HTTP_200_OK,
    summary="Change user password"
)
def change_password(
    req: ChangePasswordRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    auth_service.change_password(db, current_user, req)
    return {"success": True, "message": "Password changed successfully"}


# ---------- Forgot Password & Email OTP Reset Endpoints ----------

GENERIC_RESET_MESSAGE = (
    "If an account exists with this email address, we've sent a 6-digit password reset code."
)


@router.post(
    "/forgot-password",
    response_model=ForgotPasswordResponse,
    status_code=status.HTTP_200_OK,
    summary="Request a 6-digit password reset OTP (generic response prevents enumeration)"
)
def forgot_password(req: ForgotPasswordRequest, request: Request, db: Session = Depends(get_db)):
    ip = _client_ip(request)
    email_clean = req.email.strip().lower()
    allowed_ip, retry_ip = rate_limiter.check(f"forgot:ip:{ip}", limit=10, window_seconds=300)
    if not allowed_ip:
        raise TooManyRequestsException(
            f"Too many password reset requests. Please try again in {retry_ip} seconds.",
            retry_after=retry_ip,
        )

    user = db.scalars(select(User).where(User.email == email_clean)).first()
    if user:
        result = otp_service.issue_password_reset_otp(
            db=db,
            user=user,
            request_ip=ip,
            enforce_cooldown=True,
        )
        if result.get("throttled"):
            logger.info(f"Forgot password request throttled for {mask_email(email_clean)}")

    return ForgotPasswordResponse(
        success=True,
        message=GENERIC_RESET_MESSAGE,
        masked_email=mask_email(email_clean),
        expires_in_seconds=300,
        resend_cooldown_seconds=60,
        max_attempts=5,
    )


@router.post(
    "/resend-reset-otp",
    response_model=ForgotPasswordResponse,
    status_code=status.HTTP_200_OK,
    summary="Resend a new 6-digit password reset OTP"
)
def resend_reset_otp(req: ResendResetOtpRequest, request: Request, db: Session = Depends(get_db)):
    ip = _client_ip(request)
    email_clean = req.email.strip().lower()
    allowed_ip, retry_ip = rate_limiter.check(f"resend_reset:ip:{ip}", limit=10, window_seconds=300)
    if not allowed_ip:
        raise TooManyRequestsException(
            f"Too many resend requests. Please wait {retry_ip} seconds.",
            retry_after=retry_ip,
        )

    user = db.scalars(select(User).where(User.email == email_clean)).first()
    if user:
        result = otp_service.issue_password_reset_otp(
            db=db,
            user=user,
            request_ip=ip,
            enforce_cooldown=True,
        )
        if result.get("throttled"):
            retry_after = int(result.get("retry_after_seconds", 60))
            if retry_after >= 3000:
                raise TooManyRequestsException(
                    "Maximum password reset requests per hour reached. Please try again later.",
                    retry_after=retry_after,
                )
            raise TooManyRequestsException(
                f"Please wait {retry_after} seconds before requesting a new code.",
                retry_after=retry_after,
            )

    return ForgotPasswordResponse(
        success=True,
        message=GENERIC_RESET_MESSAGE,
        masked_email=mask_email(email_clean),
        expires_in_seconds=300,
        resend_cooldown_seconds=60,
        max_attempts=5,
    )


@router.post(
    "/verify-reset-otp",
    response_model=VerifyResetOtpResponse,
    status_code=status.HTTP_200_OK,
    summary="Verify password reset OTP and issue short-lived single-use reset token"
)
def verify_reset_otp(req: VerifyResetOtpRequest, request: Request, db: Session = Depends(get_db)):
    ip = _client_ip(request)
    email_clean = req.email.strip().lower()
    allowed_ip, retry_ip = rate_limiter.check(f"verify_reset:ip:{ip}", limit=25, window_seconds=300)
    if not allowed_ip:
        raise TooManyRequestsException(
            f"Too many verification attempts. Please try again in {retry_ip} seconds.",
            retry_after=retry_ip,
        )
    allowed_email, retry_email = rate_limiter.check(f"verify_reset:email:{email_clean}", limit=15, window_seconds=300)
    if not allowed_email:
        raise TooManyRequestsException(
            f"Too many verification attempts for this email. Please wait {retry_email} seconds.",
            retry_after=retry_email,
        )

    result = otp_service.verify_password_reset_otp(db=db, email=email_clean, otp_code=req.otp)
    return VerifyResetOtpResponse(
        success=True,
        verified=True,
        message="Verification successful. Please choose a new password.",
        reset_token=result["reset_token"],
        expires_in_seconds=result["expires_in_seconds"],
    )


@router.post(
    "/reset-password",
    response_model=ResetPasswordResponse,
    status_code=status.HTTP_200_OK,
    summary="Reset password using a verified single-use reset token"
)
def reset_password(req: ResetPasswordRequest, request: Request, db: Session = Depends(get_db)):
    ip = _client_ip(request)
    allowed, retry_after = rate_limiter.check(f"reset_pw:ip:{ip}", limit=15, window_seconds=300)
    if not allowed:
        raise TooManyRequestsException(
            f"Too many password reset attempts. Please try again in {retry_after} seconds.",
            retry_after=retry_after,
        )

    if req.new_password != req.confirm_password:
        raise ValidationException("The passwords do not match.")

    if len(req.new_password.strip()) < 6:
        raise ValidationException("Password must be at least 6 characters long.")

    otp_service.reset_password_with_token(
        db=db,
        reset_token=req.reset_token,
        new_password=req.new_password,
    )
    return ResetPasswordResponse(
        success=True,
        message="Your password has been successfully reset!",
    )

