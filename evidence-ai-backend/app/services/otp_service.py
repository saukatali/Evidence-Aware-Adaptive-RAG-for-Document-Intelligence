import hashlib
import hmac
import secrets
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from typing import Deque, Dict, Optional, Tuple

from fastapi import status
from sqlalchemy import desc, func, select, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.exceptions import EvidenceAIException, UnauthorizedException, ValidationException
from app.core.logging import logger
from app.core.security import create_password_reset_token, decode_password_reset_token, get_password_hash
from app.models.email_otp import EmailVerificationOTP
from app.models.user import User
from app.services.email_service import email_service, mask_email


class SlidingWindowRateLimiter:
    """Multi-worker Redis-backed sliding-window rate limiter with explicit local fallback."""

    @property
    def _events(self):
        from app.core.redis_client import redis_service
        return redis_service._local_rl

    def check(self, key: str, limit: int, window_seconds: int) -> Tuple[bool, int]:
        from app.core.redis_client import redis_service
        return redis_service.check_rate_limit(key, limit, window_seconds)


rate_limiter = SlidingWindowRateLimiter()


class TooManyRequestsException(EvidenceAIException):
    def __init__(self, message: str, retry_after: int = 60):
        super().__init__(
            message=message,
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            error_code="RATE_LIMITED",
            data={"retry_after_seconds": retry_after},
        )


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _ensure_aware(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _generate_otp_code() -> str:
    """Generate a cryptographically secure 6-digit OTP code."""
    return f"{secrets.randbelow(1_000_000):06d}"


def _hash_otp(otp_code: str, salt: str) -> str:
    """Hash an OTP with a per-code random salt using HMAC-SHA256 keyed by JWT_SECRET_KEY."""
    key = (settings.JWT_SECRET_KEY or "evidenceai-otp-key").encode("utf-8")
    payload = f"{salt}:{otp_code}".encode("utf-8")
    return hmac.new(key, payload, hashlib.sha256).hexdigest()


class OTPService:
    """Secure database-backed OTP lifecycle manager."""

    PURPOSE_REGISTRATION = "registration"
    PURPOSE_PASSWORD_RESET = "password_reset"

    def issue_registration_otp(
        self,
        db: Session,
        user: User,
        request_ip: Optional[str] = None,
        enforce_cooldown: bool = True,
    ) -> dict:
        email_clean = user.email.strip().lower()
        now = _utc_now()
        expire_minutes = int(settings.OTP_EXPIRE_MINUTES or 5)
        cooldown_seconds = int(settings.OTP_RESEND_COOLDOWN_SECONDS or 60)
        max_per_hour = int(settings.OTP_MAX_REQUESTS_PER_HOUR or 5)
        max_attempts = int(settings.OTP_MAX_ATTEMPTS or 5)

        # 1. Check hourly request limit per email (DB-backed)
        one_hour_ago = now - timedelta(hours=1)
        hourly_count = db.scalar(
            select(func.count(EmailVerificationOTP.id)).where(
                EmailVerificationOTP.email == email_clean,
                EmailVerificationOTP.purpose == self.PURPOSE_REGISTRATION,
                EmailVerificationOTP.created_at >= one_hour_ago,
            )
        ) or 0
        if hourly_count >= max_per_hour:
            logger.warning(f"OTP hourly limit reached for {mask_email(email_clean)}")
            raise TooManyRequestsException(
                f"Maximum {max_per_hour} verification codes per hour reached. Please try again later.",
                retry_after=3600,
            )

        # 2. Check resend cooldown (DB-backed)
        if enforce_cooldown:
            latest = db.scalars(
                select(EmailVerificationOTP)
                .where(
                    EmailVerificationOTP.email == email_clean,
                    EmailVerificationOTP.purpose == self.PURPOSE_REGISTRATION,
                )
                .order_by(desc(EmailVerificationOTP.created_at))
                .limit(1)
            ).first()
            if latest:
                elapsed = (now - _ensure_aware(latest.created_at)).total_seconds()
                if elapsed < cooldown_seconds:
                    remaining = max(1, int(cooldown_seconds - elapsed))
                    raise TooManyRequestsException(
                        f"Please wait {remaining} seconds before requesting a new verification code.",
                        retry_after=remaining,
                    )

        # 3. Invalidate all previous active OTPs for this email & purpose
        db.execute(
            update(EmailVerificationOTP)
            .where(
                EmailVerificationOTP.email == email_clean,
                EmailVerificationOTP.purpose == self.PURPOSE_REGISTRATION,
                EmailVerificationOTP.consumed_at.is_(None),
                EmailVerificationOTP.invalidated_at.is_(None),
            )
            .values(invalidated_at=now)
        )

        # 4. Generate and store hashed OTP (never plaintext)
        otp_code = _generate_otp_code()
        salt = secrets.token_hex(16)
        otp_hash = _hash_otp(otp_code, salt)
        expires_at = now + timedelta(minutes=expire_minutes)

        record = EmailVerificationOTP(
            user_id=user.id,
            email=email_clean,
            purpose=self.PURPOSE_REGISTRATION,
            otp_hash=otp_hash,
            otp_salt=salt,
            attempts=0,
            max_attempts=max_attempts,
            expires_at=expires_at,
            request_ip=(request_ip or "")[:64] or None,
        )
        db.add(record)
        db.commit()
        db.refresh(record)

        # 5. Send verification email via SMTP (never log or return otp_code)
        send_result = email_service.send_otp_email(
            to_email=email_clean,
            user_name=user.full_name,
            otp_code=otp_code,
        )
        if not send_result.get("sent"):
            # Invalidate the code if email delivery failed so user isn't stuck on an undelivered OTP
            record.invalidated_at = _utc_now()
            db.commit()
            raise EvidenceAIException(
                message=send_result.get("error") or "Failed to send verification email. Please try again.",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                error_code="EMAIL_DELIVERY_FAILED",
            )

        logger.info(f"Issued registration OTP for {mask_email(email_clean)} (expires in {expire_minutes}m)")
        return {
            "masked_email": mask_email(email_clean),
            "expires_in_seconds": expire_minutes * 60,
            "resend_cooldown_seconds": cooldown_seconds,
            "max_attempts": max_attempts,
        }

    def verify_registration_otp(self, db: Session, email: str, otp_code: str) -> User:
        email_clean = (email or "").strip().lower()
        code_clean = (otp_code or "").strip()

        if len(code_clean) != 6 or not code_clean.isdigit():
            raise ValidationException("Enter a valid 6-digit verification code.")

        user = db.scalars(select(User).where(User.email == email_clean)).first()
        if not user:
            raise ValidationException("No pending registration found for this email address.")

        if user.is_email_verified:
            return user

        now = _utc_now()
        # Fetch the most recent active OTP record for this email
        record = db.scalars(
            select(EmailVerificationOTP)
            .where(
                EmailVerificationOTP.email == email_clean,
                EmailVerificationOTP.purpose == self.PURPOSE_REGISTRATION,
                EmailVerificationOTP.user_id == user.id,
                EmailVerificationOTP.consumed_at.is_(None),
                EmailVerificationOTP.invalidated_at.is_(None),
            )
            .order_by(desc(EmailVerificationOTP.created_at))
            .limit(1)
            .with_for_update()
        ).first()

        if not record:
            raise ValidationException(
                "No active verification code found. Please request a new code.",
                data={"code": "OTP_NOT_FOUND"},
            )

        if _ensure_aware(record.expires_at) <= now:
            record.invalidated_at = now
            db.commit()
            raise ValidationException(
                "This verification code has expired. Please request a new code.",
                data={"code": "OTP_EXPIRED"},
            )

        if record.attempts >= record.max_attempts:
            record.invalidated_at = now
            db.commit()
            raise ValidationException(
                "Too many incorrect attempts. This code is no longer valid — please request a new code.",
                data={"code": "OTP_MAX_ATTEMPTS", "remaining_attempts": 0},
            )

        candidate_hash = _hash_otp(code_clean, record.otp_salt)
        if not hmac.compare_digest(candidate_hash, record.otp_hash):
            record.attempts += 1
            remaining = max(0, record.max_attempts - record.attempts)
            if remaining == 0:
                record.invalidated_at = now
            db.commit()
            if remaining == 0:
                raise ValidationException(
                    "Too many incorrect attempts. This code has been invalidated — please request a new code.",
                    data={"code": "OTP_MAX_ATTEMPTS", "remaining_attempts": 0},
                )
            raise ValidationException(
                f"Incorrect verification code. {remaining} attempt{'s' if remaining != 1 else ''} remaining.",
                data={"code": "OTP_INVALID", "remaining_attempts": remaining},
            )

        # Success: mark OTP consumed, invalidate any others, verify & activate user atomically
        record.consumed_at = now
        db.execute(
            update(EmailVerificationOTP)
            .where(
                EmailVerificationOTP.email == email_clean,
                EmailVerificationOTP.purpose == self.PURPOSE_REGISTRATION,
                EmailVerificationOTP.id != record.id,
                EmailVerificationOTP.consumed_at.is_(None),
                EmailVerificationOTP.invalidated_at.is_(None),
            )
            .values(invalidated_at=now)
        )
        user.is_email_verified = True
        user.email_verified_at = now
        user.is_active = True
        db.commit()
        db.refresh(user)

        logger.info(f"Email verified successfully for {mask_email(email_clean)}")
        return user

    def get_verification_status(self, db: Session, email: str) -> dict:
        email_clean = (email or "").strip().lower()
        user = db.scalars(select(User).where(User.email == email_clean)).first()
        if not user:
            return {
                "exists": False,
                "is_verified": False,
                "masked_email": mask_email(email_clean),
                "has_active_otp": False,
                "expires_in_seconds": 0,
                "resend_cooldown_seconds": 0,
                "remaining_attempts": 0,
            }

        if user.is_email_verified:
            return {
                "exists": True,
                "is_verified": True,
                "masked_email": mask_email(email_clean),
                "has_active_otp": False,
                "expires_in_seconds": 0,
                "resend_cooldown_seconds": 0,
                "remaining_attempts": 0,
            }

        now = _utc_now()
        cooldown_seconds = int(settings.OTP_RESEND_COOLDOWN_SECONDS or 60)

        latest = db.scalars(
            select(EmailVerificationOTP)
            .where(
                EmailVerificationOTP.email == email_clean,
                EmailVerificationOTP.purpose == self.PURPOSE_REGISTRATION,
            )
            .order_by(desc(EmailVerificationOTP.created_at))
            .limit(1)
        ).first()

        resend_remaining = 0
        expires_remaining = 0
        has_active = False
        remaining_attempts = 0

        if latest:
            elapsed = (now - _ensure_aware(latest.created_at)).total_seconds()
            resend_remaining = max(0, int(cooldown_seconds - elapsed))
            if (
                latest.consumed_at is None
                and latest.invalidated_at is None
                and _ensure_aware(latest.expires_at) > now
                and latest.attempts < latest.max_attempts
            ):
                has_active = True
                expires_remaining = max(0, int((_ensure_aware(latest.expires_at) - now).total_seconds()))
                remaining_attempts = max(0, latest.max_attempts - latest.attempts)

        return {
            "exists": True,
            "is_verified": False,
            "masked_email": mask_email(email_clean),
            "has_active_otp": has_active,
            "expires_in_seconds": expires_remaining,
            "resend_cooldown_seconds": resend_remaining,
            "remaining_attempts": remaining_attempts,
        }

    # ---------- Password Reset OTP (purpose='password_reset') ----------

    def issue_password_reset_otp(
        self,
        db: Session,
        user: User,
        request_ip: Optional[str] = None,
        enforce_cooldown: bool = True,
    ) -> dict:
        email_clean = user.email.strip().lower()
        now = _utc_now()
        expire_minutes = int(settings.OTP_EXPIRE_MINUTES or 5)
        cooldown_seconds = int(settings.OTP_RESEND_COOLDOWN_SECONDS or 60)
        max_per_hour = int(settings.OTP_MAX_REQUESTS_PER_HOUR or 5)
        max_attempts = int(settings.OTP_MAX_ATTEMPTS or 5)

        one_hour_ago = now - timedelta(hours=1)
        hourly_count = db.scalar(
            select(func.count(EmailVerificationOTP.id)).where(
                EmailVerificationOTP.email == email_clean,
                EmailVerificationOTP.purpose == self.PURPOSE_PASSWORD_RESET,
                EmailVerificationOTP.created_at >= one_hour_ago,
            )
        ) or 0
        if hourly_count >= max_per_hour:
            logger.warning(f"Password reset OTP hourly limit reached for {mask_email(email_clean)}")
            return {"sent": False, "throttled": True, "retry_after_seconds": 3600}

        if enforce_cooldown:
            latest = db.scalars(
                select(EmailVerificationOTP)
                .where(
                    EmailVerificationOTP.email == email_clean,
                    EmailVerificationOTP.purpose == self.PURPOSE_PASSWORD_RESET,
                )
                .order_by(desc(EmailVerificationOTP.created_at))
                .limit(1)
            ).first()
            if latest:
                elapsed = (now - _ensure_aware(latest.created_at)).total_seconds()
                if elapsed < cooldown_seconds:
                    remaining = max(1, int(cooldown_seconds - elapsed))
                    return {"sent": False, "throttled": True, "retry_after_seconds": remaining}

        # Invalidate previous active password reset OTPs (leaves registration OTPs untouched)
        db.execute(
            update(EmailVerificationOTP)
            .where(
                EmailVerificationOTP.email == email_clean,
                EmailVerificationOTP.purpose == self.PURPOSE_PASSWORD_RESET,
                EmailVerificationOTP.invalidated_at.is_(None),
            )
            .values(invalidated_at=now)
        )

        otp_code = _generate_otp_code()
        salt = secrets.token_hex(16)
        otp_hash = _hash_otp(otp_code, salt)
        expires_at = now + timedelta(minutes=expire_minutes)

        record = EmailVerificationOTP(
            user_id=user.id,
            email=email_clean,
            purpose=self.PURPOSE_PASSWORD_RESET,
            otp_hash=otp_hash,
            otp_salt=salt,
            attempts=0,
            max_attempts=max_attempts,
            expires_at=expires_at,
            request_ip=(request_ip or "")[:64] or None,
        )
        db.add(record)
        db.commit()
        db.refresh(record)

        send_result = email_service.send_password_reset_otp_email(
            to_email=email_clean,
            user_name=user.full_name,
            otp_code=otp_code,
        )
        if not send_result.get("sent"):
            record.invalidated_at = _utc_now()
            db.commit()
            logger.error(f"Password reset email delivery failed for {mask_email(email_clean)}")
            return {"sent": False, "throttled": False, "error": send_result.get("error")}

        logger.info(f"Issued password reset OTP for {mask_email(email_clean)} (expires in {expire_minutes}m)")
        return {
            "sent": True,
            "throttled": False,
            "masked_email": mask_email(email_clean),
            "expires_in_seconds": expire_minutes * 60,
            "resend_cooldown_seconds": cooldown_seconds,
            "max_attempts": max_attempts,
        }

    def verify_password_reset_otp(self, db: Session, email: str, otp_code: str) -> dict:
        email_clean = (email or "").strip().lower()
        code_clean = (otp_code or "").strip()

        if len(code_clean) != 6 or not code_clean.isdigit():
            raise ValidationException("Enter a valid 6-digit verification code.")

        user = db.scalars(select(User).where(User.email == email_clean)).first()
        if not user:
            raise ValidationException(
                "Invalid or expired verification code.",
                data={"code": "OTP_INVALID"},
            )

        now = _utc_now()
        record = db.scalars(
            select(EmailVerificationOTP)
            .where(
                EmailVerificationOTP.email == email_clean,
                EmailVerificationOTP.purpose == self.PURPOSE_PASSWORD_RESET,
                EmailVerificationOTP.user_id == user.id,
                EmailVerificationOTP.consumed_at.is_(None),
                EmailVerificationOTP.invalidated_at.is_(None),
            )
            .order_by(desc(EmailVerificationOTP.created_at))
            .limit(1)
            .with_for_update()
        ).first()

        if not record:
            raise ValidationException(
                "No active verification code found. Please request a new code.",
                data={"code": "OTP_NOT_FOUND"},
            )

        if _ensure_aware(record.expires_at) <= now:
            record.invalidated_at = now
            db.commit()
            raise ValidationException(
                "This verification code has expired. Please request a new code.",
                data={"code": "OTP_EXPIRED"},
            )

        if record.attempts >= record.max_attempts:
            record.invalidated_at = now
            db.commit()
            raise ValidationException(
                "Too many incorrect attempts. This code has been invalidated — please request a new code.",
                data={"code": "OTP_MAX_ATTEMPTS", "remaining_attempts": 0},
            )

        candidate_hash = _hash_otp(code_clean, record.otp_salt)
        if not hmac.compare_digest(candidate_hash, record.otp_hash):
            record.attempts += 1
            remaining = max(0, record.max_attempts - record.attempts)
            if remaining == 0:
                record.invalidated_at = now
            db.commit()
            if remaining == 0:
                raise ValidationException(
                    "Too many incorrect attempts. This code has been invalidated — please request a new code.",
                    data={"code": "OTP_MAX_ATTEMPTS", "remaining_attempts": 0},
                )
            raise ValidationException(
                f"Incorrect verification code. {remaining} attempt{'s' if remaining != 1 else ''} remaining.",
                data={"code": "OTP_INVALID", "remaining_attempts": remaining},
            )

        # Mark OTP consumed so it can never be verified again; keep invalidated_at NULL until password reset consumes the reset token
        record.consumed_at = now
        db.commit()
        db.refresh(record)

        reset_token = create_password_reset_token(user_id=user.id, otp_id=record.id, expire_minutes=10)
        logger.info(f"Password reset OTP verified for {mask_email(email_clean)}")
        return {
            "reset_token": reset_token,
            "expires_in_seconds": 600,
        }

    def reset_password_with_token(self, db: Session, reset_token: str, new_password: str) -> User:
        payload = decode_password_reset_token(reset_token)
        user_id = str(payload["sub"])
        otp_id = str(payload["jti"])
        now = _utc_now()

        record = db.scalars(
            select(EmailVerificationOTP)
            .where(
                EmailVerificationOTP.id == otp_id,
                EmailVerificationOTP.user_id == user_id,
                EmailVerificationOTP.purpose == self.PURPOSE_PASSWORD_RESET,
            )
            .with_for_update()
        ).first()

        if not record or record.consumed_at is None or record.invalidated_at is not None:
            raise UnauthorizedException("This password reset session is no longer valid. Please request a new code.")

        user = db.scalars(
            select(User).where(User.id == user_id).with_for_update()
        ).first()
        if not user:
            raise UnauthorizedException("Account not found.")

        # Update password, revoke all existing sessions via token_version bump, and invalidate reset authorization
        user.hashed_password = get_password_hash(new_password)
        user.token_version = int(getattr(user, "token_version", 0)) + 1
        record.invalidated_at = now
        db.commit()
        db.refresh(user)

        logger.info(f"Password reset completed and sessions revoked for {mask_email(user.email)}")
        return user


otp_service = OTPService()

