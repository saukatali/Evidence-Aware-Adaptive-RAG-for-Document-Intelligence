from typing import Optional
from pydantic import BaseModel, EmailStr, Field
from app.schemas.user import UserOut


class RegisterRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=100)
    email: EmailStr
    password: str = Field(..., min_length=6, max_length=128)
    institution: Optional[str] = "EvidenceAI Lab"


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=1)


class AuthResponse(BaseModel):
    user: UserOut
    token: str
    access_token: str
    token_type: str = "bearer"


class ChangePasswordRequest(BaseModel):
    old_password: str = Field(..., min_length=1)
    new_password: str = Field(..., min_length=6, max_length=128)


class RegisterResponse(BaseModel):
    success: bool = True
    verification_required: bool = True
    message: str
    email: str
    masked_email: str
    expires_in_seconds: int
    resend_cooldown_seconds: int
    max_attempts: int = 5


class VerifyOtpRequest(BaseModel):
    email: EmailStr
    otp: str = Field(..., min_length=6, max_length=6, pattern=r"^\d{6}$")


class VerifyOtpResponse(BaseModel):
    success: bool = True
    verified: bool = True
    message: str
    email: str


class ResendOtpRequest(BaseModel):
    email: EmailStr


class ResendOtpResponse(BaseModel):
    success: bool = True
    message: str
    masked_email: str
    expires_in_seconds: int
    resend_cooldown_seconds: int
    max_attempts: int = 5


class VerificationStatusResponse(BaseModel):
    exists: bool
    is_verified: bool
    masked_email: str
    has_active_otp: bool
    expires_in_seconds: int
    resend_cooldown_seconds: int
    remaining_attempts: int


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ForgotPasswordResponse(BaseModel):
    success: bool = True
    message: str
    masked_email: str
    expires_in_seconds: int = 300
    resend_cooldown_seconds: int = 60
    max_attempts: int = 5


class VerifyResetOtpRequest(BaseModel):
    email: EmailStr
    otp: str = Field(..., min_length=6, max_length=6, pattern=r"^\d{6}$")


class VerifyResetOtpResponse(BaseModel):
    success: bool = True
    verified: bool = True
    message: str
    reset_token: str
    expires_in_seconds: int = 600


class ResendResetOtpRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    reset_token: str = Field(..., min_length=10)
    new_password: str = Field(..., min_length=6, max_length=128)
    confirm_password: str = Field(..., min_length=6, max_length=128)


class ResetPasswordResponse(BaseModel):
    success: bool = True
    message: str


class TokenPayload(BaseModel):
    sub: Optional[str] = None
    exp: Optional[int] = None

