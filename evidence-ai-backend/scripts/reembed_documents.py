"""
Safe document chunk re-embedding and HNSW index rebuild script.

Preserves ALL document IDs, chunk IDs, metadata, citations, messages, and ownership.
Only updates `embedding`, `embedding_model`, `embedding_version`, and `embedding_dimension`
in-place inside batches, then rebuilds `idx_document_chunks_embedding_hnsw`.

Usage:
    cd evidence-ai-backend
    .venv\\Scripts\\python.exe scripts/reembed_documents.py
"""
import os
import sys
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from sqlalchemy import select, text

from app.database.connection import SessionLocal, engine
from app.models.document_chunk import DocumentChunk
from app.rag.semantic_retriever import semantic_retriever
from app.services.embedding_service import embedding_service


def main(batch_size: int = 16):
    db = SessionLocal()
    try:
        before = semantic_retriever.check_model_consistency(db)
        print("BEFORE:", before)

        chunks = list(db.scalars(select(DocumentChunk).order_by(DocumentChunk.document_id, DocumentChunk.chunk_index)).all())
        total = len(chunks)
        print(f"Re-embedding {total} chunk(s) with {embedding_service.get_active_provider()}...")

        t0 = time.perf_counter()
        updated = 0
        for start in range(0, total, batch_size):
            batch = chunks[start:start + batch_size]
            texts = [c.content or "" for c in batch]
            vectors = embedding_service.embed_documents(texts, input_type="passage")
            for c, vec in zip(batch, vectors):
                c.embedding = vec
                c.embedding_model = embedding_service.model_name
                c.embedding_version = embedding_service.model_version
                c.embedding_dimension = embedding_service.dimension
                updated += 1
            db.commit()
        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        print(f"Updated {updated}/{total} chunks in {elapsed_ms} ms.")

        if engine.dialect.name == "postgresql":
            with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
                conn.execute(text("REINDEX INDEX idx_document_chunks_embedding_hnsw;"))
            print("Rebuilt HNSW index: idx_document_chunks_embedding_hnsw")

        after = semantic_retriever.check_model_consistency(db)
        print("AFTER:", after)
        assert after["consistent"], f"Inconsistent chunks remain: {after}"
        print("RE-EMBEDDING COMPLETE AND VERIFIED 100% CONSISTENT.")
    finally:
        db.close()


if __name__ == "__main__":
    main()

