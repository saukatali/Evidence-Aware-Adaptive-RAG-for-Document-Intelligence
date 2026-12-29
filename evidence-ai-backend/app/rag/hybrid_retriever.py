from typing import List, Dict, Any, Optional
from sqlalchemy.orm import Session
from app.models.document_chunk import DocumentChunk
from app.rag.semantic_retriever import semantic_retriever
from app.rag.keyword_retriever import keyword_retriever
from app.core.config import settings
from app.core.logging import logger


class HybridRetriever:
    """
    Executes hybrid retrieval by combining dense semantic search and sparse BM25
    via Reciprocal Rank Fusion (RRF): RRF_Score(d) = sum(1 / (k + rank_i(d))).
    Supports single or multi-document scoping and metadata file-type filtering.
    """

    def __init__(self, rrf_k: int = None):
        self.rrf_k = rrf_k or settings.RRF_K

    def retrieve(
        self,
        query: str,
        chunks: List[DocumentChunk],
        top_k: int = 10,
        strategy: str = "hybrid",
        db: Optional[Session] = None,
        user_id: Optional[str] = None,
        document_id: Optional[str] = None,
        document_ids: Optional[List[str]] = None,
        file_types: Optional[List[str]] = None
    ) -> List[Dict[str, Any]]:
        if not chunks and not (db and user_id):
            return []

        scoped_chunks = chunks
        if document_ids and scoped_chunks:
            allowed_ids = set(document_ids)
            scoped_chunks = [c for c in scoped_chunks if c.document_id in allowed_ids]

        if strategy == "dense":
            if db and user_id:
                return semantic_retriever.retrieve_pgvector(
                    db=db,
                    user_id=user_id,
                    query=query,
                    top_k=top_k,
                    document_id=document_id,
                    document_ids=document_ids,
                    file_types=file_types,
                )
            return semantic_retriever.retrieve(query, scoped_chunks, top_k=top_k)

        if strategy == "sparse":
            return keyword_retriever.retrieve(query, scoped_chunks, top_k=top_k)

        candidate_pool_size = max(top_k * 2, 20)

        if db and user_id:
            dense_results = semantic_retriever.retrieve_pgvector(
                db=db,
                user_id=user_id,
                query=query,
                top_k=candidate_pool_size,
                document_id=document_id,
                document_ids=document_ids,
                file_types=file_types,
            )
        else:
            dense_results = semantic_retriever.retrieve(query, scoped_chunks, top_k=candidate_pool_size)

        sparse_results = keyword_retriever.retrieve(query, scoped_chunks, top_k=candidate_pool_size)

        fused_scores: Dict[str, Dict[str, Any]] = {}

        for item in dense_results:
            c_id = item["chunk"].id
            dense_rank = item["rank"]
            dense_score = item["score"]
            rrf_val = 1.0 / (self.rrf_k + dense_rank)

            fused_scores[c_id] = {
                "chunk": item["chunk"],
                "rrf_score": rrf_val,
                "dense_rank": dense_rank,
                "dense_score": dense_score,
                "sparse_rank": None,
                "sparse_score": 0.0
            }

        for item in sparse_results:
            c_id = item["chunk"].id
            sparse_rank = item["rank"]
            sparse_score = item["score"]
            rrf_val = 1.0 / (self.rrf_k + sparse_rank)

            if c_id in fused_scores:
                fused_scores[c_id]["rrf_score"] += rrf_val
                fused_scores[c_id]["sparse_rank"] = sparse_rank
                fused_scores[c_id]["sparse_score"] = sparse_score
            else:
                fused_scores[c_id] = {
                    "chunk": item["chunk"],
                    "rrf_score": rrf_val,
                    "dense_rank": None,
                    "dense_score": 0.0,
                    "sparse_rank": sparse_rank,
                    "sparse_score": sparse_score
                }

        sorted_candidates = sorted(
            fused_scores.values(),
            key=lambda x: x["rrf_score"],
            reverse=True
        )

        top_fused = sorted_candidates[:top_k]
        for rank, item in enumerate(top_fused, start=1):
            item["rank"] = rank
            item["score"] = float(item["rrf_score"])
            item["strategy"] = "hybrid_rrf"

        logger.debug(
            f"Hybrid RRF fused {len(top_fused)} candidates from dense ({len(dense_results)}) "
            f"and sparse ({len(sparse_results)})"
        )
        return top_fused


hybrid_retriever = HybridRetriever()
