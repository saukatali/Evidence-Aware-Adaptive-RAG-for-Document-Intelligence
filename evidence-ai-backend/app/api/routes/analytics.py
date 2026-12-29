from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.api.deps import get_current_user
from app.models.user import User
from app.services.analytics_service import analytics_service

router = APIRouter(prefix="/analytics", tags=["Analytics"])


@router.get(
    "",
    status_code=status.HTTP_200_OK,
    summary="Get user-specific real-time intelligence analytics"
)
def get_analytics(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    analytics_data = analytics_service.get_user_analytics(db, current_user.id)
    return {"data": analytics_data}

