from datetime import datetime
from typing import Optional
from pydantic import BaseModel, ConfigDict, EmailStr, Field


class UserBase(BaseModel):
    email: EmailStr
    full_name: str = Field(..., min_length=2, max_length=100)
    institution: Optional[str] = "EvidenceAI Lab"
    role: Optional[str] = "Researcher"


class UserCreate(UserBase):
    password: str = Field(..., min_length=6, max_length=128)


class UserOut(BaseModel):
    id: str
    name: str
    full_name: str
    email: str
    role: str
    institution: str
    plan: str
    avatar: Optional[str] = None
    is_active: bool
    is_email_verified: bool = True
    email_verified_at: Optional[datetime] = None
    created_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)

    @classmethod
    def from_orm_user(cls, user):
        return cls(
            id=str(user.id),
            name=user.full_name,
            full_name=user.full_name,
            email=user.email,
            role=user.role,
            institution=user.institution,
            plan=user.plan,
            avatar=user.avatar,
            is_active=user.is_active,
            is_email_verified=bool(getattr(user, "is_email_verified", True)),
            email_verified_at=getattr(user, "email_verified_at", None),
            created_at=user.created_at
        )

