from typing import Optional
from fastapi import Depends, Header
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session
from sqlalchemy import select
from app.database.connection import get_db
from app.models.user import User
from app.core.security import decode_access_token_payload
from app.core.redis_client import redis_service
from app.core.exceptions import UnauthorizedException
from app.core.logging import logger

security_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    auth: Optional[HTTPAuthorizationCredentials] = Depends(security_scheme),
    raw_auth: Optional[str] = Header(None, alias="Authorization"),
    db: Session = Depends(get_db)
) -> User:
    token = None
    if auth and auth.credentials:
        token = auth.credentials
    elif raw_auth and raw_auth.strip().lower().startswith("bearer "):
        token = raw_auth.strip().split(" ", 1)[1].strip()

    if not token:
        logger.debug("Request missing Bearer authorization token")
        raise UnauthorizedException("Authentication token is required")

    payload = decode_access_token_payload(token)
    if redis_service.is_token_revoked(token):
        logger.info("Rejected revoked JWT token.")
        raise UnauthorizedException("Your session has been signed out. Please sign in again.")
    user_id = str(payload.get("sub"))
    token_tv = int(payload.get("tv", 0))

    stmt = select(User).where(User.id == user_id)
    user = db.scalars(stmt).first()

    if not user:
        logger.warning(f"Token decoded but user not found in database: {user_id}")
        raise UnauthorizedException("User not found or session expired")

    if int(getattr(user, "token_version", 0)) != token_tv:
        logger.info(f"Session revoked by password reset for user: {user.id}")
        raise UnauthorizedException("Your session has expired. Please sign in again.")

    if not user.is_email_verified:
        logger.warning(f"Unverified user attempted protected request: {user.id}")
        raise UnauthorizedException("Email address is not verified")

    if not user.is_active:
        logger.warning(f"Inactive user attempted request: {user.id}")
        raise UnauthorizedException("User account is inactive")

    return user


def get_optional_current_user(
    auth: Optional[HTTPAuthorizationCredentials] = Depends(security_scheme),
    raw_auth: Optional[str] = Header(None, alias="Authorization"),
    db: Session = Depends(get_db)
) -> Optional[User]:
    token = None
    if auth and auth.credentials:
        token = auth.credentials
    elif raw_auth and raw_auth.strip().lower().startswith("bearer "):
        token = raw_auth.strip().split(" ", 1)[1].strip()

    if not token:
        return None

    try:
        payload = decode_access_token_payload(token)
        if redis_service.is_token_revoked(token):
            return None
        user_id = str(payload.get("sub"))
        token_tv = int(payload.get("tv", 0))
        stmt = select(User).where(User.id == user_id)
        user = db.scalars(stmt).first()
        if not user or not user.is_active or not user.is_email_verified:
            return None
        if int(getattr(user, "token_version", 0)) != token_tv:
            return None
        return user
    except Exception:
        return None
