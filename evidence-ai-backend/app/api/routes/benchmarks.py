from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field
from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.api.deps import get_current_user
from app.models.user import User
from app.services.benchmark_service import benchmark_service

router = APIRouter(prefix="/benchmarks", tags=["RAG Evaluation & Benchmarks"])


class BenchmarkCaseInput(BaseModel):
    id: Optional[str] = None
    category: str = "Custom Case"
    query: str = Field(..., min_length=3)
    relevant_chunk_ids: Optional[List[str]] = None
    relevant_slides: Optional[List[int]] = None
    expect_abstention: bool = False


class RunBenchmarkRequest(BaseModel):
    k: int = Field(default=5, ge=1, le=10)
    document_id: Optional[str] = None
    custom_cases: Optional[List[BenchmarkCaseInput]] = None
    use_llm: bool = False


@router.get(
    "/dataset",
    status_code=status.HTTP_200_OK,
    summary="Get the labelled SAGE-RAG evaluation dataset schema and ground-truth cases"
)
def get_benchmark_dataset(current_user: User = Depends(get_current_user)):
    return {"data": benchmark_service.get_default_dataset_summary()}


@router.post(
    "/run",
    status_code=status.HTTP_200_OK,
    summary="Execute live comparative RAG evaluation (Basic Dense vs Existing Hybrid vs Proposed SAGE-RAG)"
)
def run_rag_benchmark(
    req: RunBenchmarkRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    custom_list: Optional[List[Dict[str, Any]]] = None
    if req.custom_cases:
        custom_list = [c.model_dump() for c in req.custom_cases]
    result = benchmark_service.run_benchmark(
        db=db,
        user_id=current_user.id,
        k=req.k,
        document_id=req.document_id,
        custom_cases=custom_list,
        use_llm=req.use_llm,
    )
    return {"data": result}

