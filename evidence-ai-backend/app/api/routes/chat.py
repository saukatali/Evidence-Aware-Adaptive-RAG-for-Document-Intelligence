from typing import Optional, List
from pydantic import BaseModel, Field
from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.api.deps import get_current_user
from app.models.user import User
from app.services.chat_service import chat_service
from app.services.otp_service import rate_limiter, TooManyRequestsException

router = APIRouter(prefix="/chat", tags=["Chat & Verification Assistant"])


class AskQuestionRequest(BaseModel):
    chat_id: Optional[str] = None
    conversation_id: Optional[str] = None
    question: str = Field(..., min_length=1)
    document_id: Optional[str] = None
    document_ids: Optional[List[str]] = None
    mode: Optional[str] = "qa"
    include_history: bool = True
    clear_context: bool = False
    file_types: Optional[List[str]] = None


class CreateSessionRequest(BaseModel):
    title: Optional[str] = "New Verification Session"
    document_id: Optional[str] = None


class RenameSessionRequest(BaseModel):
    title: str = Field(..., min_length=1)


@router.post(
    "/ask",
    status_code=status.HTTP_200_OK,
    summary="Ask question with adaptive hybrid retrieval, memory, and claim verification"
)
def ask_question(
    req: AskQuestionRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    allowed, retry_after = rate_limiter.check(f"chat:ask:{current_user.id}", limit=40, window_seconds=60)
    if not allowed:
        raise TooManyRequestsException(
            f"Rate limit exceeded for chat requests. Please wait {retry_after} seconds.",
            retry_after=retry_after,
        )
    effective_chat_id = req.chat_id or req.conversation_id
    result = chat_service.ask_question(
        db=db,
        user=current_user,
        question=req.question,
        chat_id=effective_chat_id,
        document_id=req.document_id,
        document_ids=req.document_ids,
        mode=req.mode or "qa",
        include_history=req.include_history,
        clear_context=req.clear_context,
        file_types=req.file_types,
    )
    return {"data": result, "message": result}


@router.get(
    "/sessions",
    status_code=status.HTTP_200_OK,
    summary="Get user chat sessions"
)
@router.get(
    "/history",
    status_code=status.HTTP_200_OK,
    summary="Get user chat sessions history (alias)"
)
def get_chat_sessions(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    sessions = chat_service.get_chat_sessions(db, current_user.id)
    return {"data": sessions, "sessions": sessions}


@router.post(
    "/sessions",
    status_code=status.HTTP_201_CREATED,
    summary="Create new verification session"
)
def create_session(
    req: CreateSessionRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    session = chat_service.create_session(
        db=db,
        user_id=current_user.id,
        title=req.title,
        document_id=req.document_id
    )
    return {"data": session, "session": session}


@router.get(
    "/sessions/{chat_id}",
    status_code=status.HTTP_200_OK,
    summary="Get full chat session by ID"
)
def get_session(
    chat_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    session = chat_service.get_chat_by_id(db, current_user.id, chat_id)
    return {"data": session, "session": session}


@router.patch(
    "/sessions/{chat_id}",
    status_code=status.HTTP_200_OK,
    summary="Rename chat session"
)
def rename_session(
    chat_id: str,
    req: RenameSessionRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    chat_service.rename_session(db, current_user.id, chat_id, req.title)
    return {"success": True, "message": "Session renamed successfully"}


@router.delete(
    "/sessions/{chat_id}",
    status_code=status.HTTP_200_OK,
    summary="Delete chat session"
)
def delete_session(
    chat_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    chat_service.delete_session(db, current_user.id, chat_id)
    return {"success": True, "message": "Session deleted successfully"}


@router.post(
    "/sessions/{chat_id}/clear",
    status_code=status.HTTP_200_OK,
    summary="Clear conversation history & reset session context"
)
def clear_session_context(
    chat_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    chat_service.clear_session_messages(db, current_user.id, chat_id)
    return {"success": True, "message": "Session context cleared"}
