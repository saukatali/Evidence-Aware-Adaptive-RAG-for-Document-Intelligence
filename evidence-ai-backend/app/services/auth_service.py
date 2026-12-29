from typing import Dict, Optional, Tuple
from fastapi import status
from sqlalchemy.orm import Session
from sqlalchemy import select
from app.models.user import User
from app.schemas.auth import RegisterRequest, LoginRequest, ChangePasswordRequest
from app.core.security import verify_password, get_password_hash, create_access_token
from app.core.exceptions import EvidenceAIException, UnauthorizedException, ValidationException
from app.core.logging import logger
from app.services.email_service import mask_email
from app.services.otp_service import otp_service


class AuthService:
    @staticmethod
    def register_user(
        db: Session,
        req: RegisterRequest,
        request_ip: Optional[str] = None,
    ) -> Tuple[User, Dict]:
        email_clean = req.email.strip().lower()
        stmt = select(User).where(User.email == email_clean)
        existing_user = db.scalars(stmt).first()

        if existing_user:
            if existing_user.is_email_verified:
                logger.warning(f"Registration failed: Email already registered -> {mask_email(email_clean)}")
                raise ValidationException("An account with this email address already exists")

            # Pending unverified registration: update pending details without creating a duplicate account
            existing_user.full_name = req.name.strip()
            existing_user.hashed_password = get_password_hash(req.password)
            existing_user.institution = req.institution.strip() if req.institution else existing_user.institution
            existing_user.is_active = False
            db.commit()
            db.refresh(existing_user)
            otp_meta = otp_service.issue_registration_otp(
                db=db,
                user=existing_user,
                request_ip=request_ip,
                enforce_cooldown=True,
            )
            logger.info(f"Re-issued verification OTP for pending registration: {mask_email(email_clean)}")
            return existing_user, otp_meta

        hashed_password = get_password_hash(req.password)
        new_user = User(
            full_name=req.name.strip(),
            email=email_clean,
            hashed_password=hashed_password,
            institution=req.institution.strip() if req.institution else "EvidenceAI Lab",
            role="Researcher",
            plan="Free Tier",
            is_active=False,
            is_email_verified=False,
            email_verified_at=None,
        )
        db.add(new_user)
        db.commit()
        db.refresh(new_user)

        otp_meta = otp_service.issue_registration_otp(
            db=db,
            user=new_user,
            request_ip=request_ip,
            enforce_cooldown=False,
        )
        logger.info(f"Pending user created awaiting email OTP verification: id={new_user.id}, email={mask_email(new_user.email)}")
        return new_user, otp_meta

    @staticmethod
    def authenticate_user(db: Session, req: LoginRequest) -> Tuple[User, str]:
        email_clean = req.email.strip().lower()
        stmt = select(User).where(User.email == email_clean)
        user = db.scalars(stmt).first()

        if not user or not verify_password(req.password, user.hashed_password):
            logger.warning(f"Failed authentication attempt for email: {mask_email(email_clean)}")
            raise UnauthorizedException("Invalid email or password")

        if not user.is_email_verified:
            logger.warning(f"Authentication rejected for unverified user: {mask_email(email_clean)}")
            raise EvidenceAIException(
                message="Please verify your email address before signing in.",
                status_code=status.HTTP_403_FORBIDDEN,
                error_code="EMAIL_NOT_VERIFIED",
                data={"email": user.email, "masked_email": mask_email(user.email)},
            )

        if not user.is_active:
            logger.warning(f"Authentication rejected for inactive user: {mask_email(email_clean)}")
            raise UnauthorizedException("User account is inactive. Please contact support.")

        token = create_access_token(user.id, token_version=int(getattr(user, "token_version", 0)))
        logger.info(f"User authenticated successfully: id={user.id}, email={mask_email(user.email)}")
        return user, token

    @staticmethod
    def change_password(db: Session, user: User, req: ChangePasswordRequest) -> bool:
        if not verify_password(req.old_password, user.hashed_password):
            logger.warning(f"Password change rejected: invalid old password for user {user.id}")
            raise ValidationException("Current password is incorrect")

        if req.new_password == req.old_password:
            raise ValidationException("New password must be different from your current password")

        user.hashed_password = get_password_hash(req.new_password)
        db.commit()
        logger.info(f"Password updated successfully for user {user.id}")
        return True


auth_service = AuthService()

