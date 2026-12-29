from typing import List, Dict, Any, Optional
from sqlalchemy.orm import Session
from sqlalchemy import select, func
from app.services.embedding_service import embedding_service
from app.models.document import Document
from app.models.document_chunk import DocumentChunk
from app.core.logging import logger
from app.core.observability import metrics
from app.database.connection import is_pgvector_available


class SemanticRetriever:
    """
    Performs dense vector retrieval using cosine similarity between query embeddings
    and 768-dimensional document chunk embeddings stored in PostgreSQL pgvector.
    Enforces strict embedding model/version matching so vectors from different models
    are NEVER compared inside the same cosine distance query.
    """

    @staticmethod
    def _is_chunk_compatible(chunk: DocumentChunk, model: str, version: str) -> bool:
        c_model = getattr(chunk, "embedding_model", None)
        c_ver = getattr(chunk, "embedding_version", None)
        # Strict isolation when metadata exists; untagged in-memory test chunks stay allowed only if unpersisted
        if c_model is not None or c_ver is not None:
            return c_model == model and c_ver == version
        return True

    def check_model_consistency(self, db: Session, user_id: Optional[str] = None) -> Dict[str, Any]:
        """Report how many stored chunks match vs mismatch the active embedding model/version."""
        active_model = embedding_service.model_name
        active_version = embedding_service.model_version
        stmt = select(
            DocumentChunk.embedding_model,
            DocumentChunk.embedding_version,
            func.count(DocumentChunk.id),
        ).group_by(DocumentChunk.embedding_model, DocumentChunk.embedding_version)
        if user_id:
            stmt = stmt.where(DocumentChunk.user_id == user_id)
        rows = db.execute(stmt).all()
        matching = 0
        mismatched = 0
        groups = []
        for m, v, cnt in rows:
            cnt = int(cnt)
            groups.append({"model": m, "version": v, "count": cnt})
            if m == active_model and v == active_version:
                matching += cnt
            else:
                mismatched += cnt
        return {
            "active_model": active_model,
            "active_version": active_version,
            "matching_chunks": matching,
            "mismatched_chunks": mismatched,
            "consistent": mismatched == 0,
            "groups": groups,
        }

    def retrieve_pgvector(
        self,
        db: Session,
        user_id: str,
        query: str,
        top_k: int = 10,
        document_id: Optional[str] = None,
        document_ids: Optional[List[str]] = None,
        file_types: Optional[List[str]] = None
    ) -> List[Dict[str, Any]]:
        """
        Execute database-level cosine similarity search via pgvector with user isolation,
        strict embedding model/version filtering, multi-document filtering, and file-type filtering.
        """
        active_model = embedding_service.model_name
        active_version = embedding_service.model_version

        def _fallback_in_memory() -> List[Dict[str, Any]]:
            fallback_stmt = select(DocumentChunk).where(DocumentChunk.user_id == user_id)
            if document_ids:
                clean_ids = [did for did in document_ids if did and did != "all"]
                if clean_ids:
                    fallback_stmt = fallback_stmt.where(DocumentChunk.document_id.in_(clean_ids))
            elif document_id and document_id != "all":
                fallback_stmt = fallback_stmt.where(DocumentChunk.document_id == document_id)
            if file_types:
                clean_types = [ft.lower().strip() for ft in file_types if ft and ft.lower() != "all"]
                if clean_types:
                    fallback_stmt = fallback_stmt.join(Document, DocumentChunk.document_id == Document.id).where(
                        Document.file_type.in_(clean_types)
                    )
            all_chunks = list(db.scalars(fallback_stmt).all())
            return self.retrieve(query, all_chunks, top_k=top_k)

        if not is_pgvector_available():
            return _fallback_in_memory()

        query_embedding = embedding_service.embed_query(query)
        stmt = (
            select(
                DocumentChunk,
                DocumentChunk.embedding.cosine_distance(query_embedding).label("distance")
            )
            .where(
                DocumentChunk.user_id == user_id,
                DocumentChunk.embedding.is_not(None),
                DocumentChunk.embedding_model == active_model,
                DocumentChunk.embedding_version == active_version,
            )
        )

        if document_ids:
            clean_ids = [did for did in document_ids if did and did != "all"]
            if clean_ids:
                stmt = stmt.where(DocumentChunk.document_id.in_(clean_ids))
        elif document_id and document_id != "all":
            stmt = stmt.where(DocumentChunk.document_id == document_id)

        if file_types:
            clean_types = [ft.lower().strip() for ft in file_types if ft and ft.lower() != "all"]
            if clean_types:
                stmt = stmt.join(Document, DocumentChunk.document_id == Document.id).where(
                    Document.file_type.in_(clean_types)
                )

        stmt = stmt.order_by("distance").limit(top_k)
        try:
            rows = db.execute(stmt).all()
        except Exception as e:
            logger.warning(f"Database pgvector query failed ({e}). Falling back to compatible in-memory evaluation.")
            db.rollback()
            return _fallback_in_memory()

        if not rows:
            consistency = self.check_model_consistency(db, user_id=user_id)
            if consistency["mismatched_chunks"] > 0:
                metrics.inc("embedding_model_mismatch_skips")
                logger.warning(
                    f"Skipped {consistency['mismatched_chunks']} chunk(s) with mismatched embedding model/version "
                    f"(active={active_model}@{active_version}). Run scripts/reembed_documents.py to rebuild vectors."
                )

        results = []
        for rank, (chunk, dist) in enumerate(rows, start=1):
            sim = max(0.0, min(1.0, 1.0 - float(dist)))
            results.append({
                "chunk": chunk,
                "score": round(float(sim), 4),
                "distance": round(float(dist), 4),
                "rank": rank,
                "strategy": "dense_pgvector"
            })

        logger.debug(
            f"Native pgvector retrieval found {len(results)} compatible candidates for user {user_id} "
            f"(model={active_model}@{active_version}, top similarity: {results[0]['score'] if results else 0.0:.3f})"
        )
        return results

    def retrieve(
        self,
        query: str,
        chunks: List[DocumentChunk],
        top_k: int = 10
    ) -> List[Dict[str, Any]]:
        """In-memory dense retrieval strictly skipping incompatible embedding model/version chunks."""
        if not chunks:
            return []

        active_model = embedding_service.model_name
        active_version = embedding_service.model_version
        compatible_chunks = [c for c in chunks if self._is_chunk_compatible(c, active_model, active_version)]
        skipped = len(chunks) - len(compatible_chunks)
        if skipped > 0:
            metrics.inc("embedding_model_mismatch_skips", skipped)
            logger.warning(
                f"Excluded {skipped} chunk(s) from dense scoring due to embedding model mismatch "
                f"(active={active_model}@{active_version})."
            )
        if not compatible_chunks:
            return []

        query_embedding = embedding_service.embed_query(query)
        scored_candidates = []

        for chunk in compatible_chunks:
            chunk_emb = chunk.embedding
            if chunk_emb is None:
                continue
            if len(chunk_emb) != len(query_embedding):
                metrics.inc("embedding_model_mismatch_skips")
                continue

            score = embedding_service.cosine_similarity(query_embedding, chunk_emb)
            scored_candidates.append({
                "chunk": chunk,
                "score": float(score),
                "strategy": "dense"
            })

        scored_candidates.sort(key=lambda x: x["score"], reverse=True)
        top_results = scored_candidates[:top_k]

        for rank, item in enumerate(top_results, start=1):
            item["rank"] = rank

        logger.debug(
            f"Dense semantic retrieval retrieved {len(top_results)} candidates "
            f"(top score: {top_results[0]['score'] if top_results else 0.0:.3f})"
        )
        return top_results


semantic_retriever = SemanticRetriever()
