import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional, Any
from jose import jwt, JWTError
from passlib.context import CryptContext
from app.core.config import settings
from app.core.exceptions import UnauthorizedException

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        return pwd_context.verify(plain_password, hashed_password)
    except Exception:
        return False


def get_password_hash(password: str) -> str:
    return pwd_context.hash(password)


def create_access_token(
    subject: str | Any,
    expires_delta: Optional[timedelta] = None,
    token_version: int = 0,
) -> str:
    if expires_delta:
        expire = datetime.now(timezone.utc) + expires_delta
    else:
        expire = datetime.now(timezone.utc) + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    
    to_encode = {
        "sub": str(subject),
        "jti": uuid.uuid4().hex,
        "exp": expire,
        "iat": datetime.now(timezone.utc),
        "type": "access_token",
        "tv": int(token_version),
    }
    encoded_jwt = jwt.encode(to_encode, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)
    return encoded_jwt


def decode_access_token_payload(token: str) -> dict:
    try:
        payload = jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
        if payload.get("type") not in (None, "access_token"):
            raise UnauthorizedException("Invalid token type")
        if payload.get("sub") is None:
            raise UnauthorizedException("Invalid token payload")
        return payload
    except JWTError:
        raise UnauthorizedException("Could not validate credentials or token expired")


def decode_access_token(token: str) -> str:
    payload = decode_access_token_payload(token)
    return str(payload.get("sub"))


def create_password_reset_token(user_id: str, otp_id: str, expire_minutes: int = 10) -> str:
    """Create a short-lived, single-use authorization token tied to a verified reset OTP record."""
    now = datetime.now(timezone.utc)
    to_encode = {
        "sub": str(user_id),
        "jti": str(otp_id),
        "type": "password_reset",
        "iat": now,
        "exp": now + timedelta(minutes=expire_minutes),
    }
    return jwt.encode(to_encode, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def decode_password_reset_token(token: str) -> dict:
    """Validate and decode a password reset authorization token."""
    try:
        payload = jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
        if payload.get("type") != "password_reset" or not payload.get("sub") or not payload.get("jti"):
            raise UnauthorizedException("Invalid or expired password reset authorization.")
        return payload
    except JWTError:
        raise UnauthorizedException("Password reset session expired. Please request a new code.")

