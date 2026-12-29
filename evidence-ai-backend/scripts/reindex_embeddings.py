import sys
import os
import time

# Ensure backend root is on sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from sqlalchemy import select
from app.database.connection import SessionLocal
from app.models.document_chunk import DocumentChunk
from app.services.embedding_service import embedding_service
from app.core.logging import logger


def reindex_all_embeddings(batch_size: int = 25, force_all: bool = True):
    """
    Re-indexes document chunks in PostgreSQL with genuine 768-dimensional
    embeddings using the active embedding service (Gemini or deterministic fallback).
    Ensures consistent vector space across the entire corpus.
    """
    db = SessionLocal()
    try:
        active_provider = embedding_service.get_active_provider()
        print(f"[*] Starting re-indexing with provider: {active_provider}")
        print(f"[*] Target dimensionality: {embedding_service.DIMENSION}")

        stmt = select(DocumentChunk).order_by(DocumentChunk.created_at)
        if not force_all:
            stmt = stmt.where(DocumentChunk.embedding.is_(None))

        chunks = list(db.scalars(stmt).all())
        total = len(chunks)
        print(f"[*] Total chunks to index: {total}")

        if total == 0:
            print("[+] No chunks require re-indexing.")
            return

        start_time = time.perf_counter()
        processed = 0

        for i in range(0, total, batch_size):
            batch = chunks[i:i + batch_size]
            texts = [c.content for c in batch]
            vectors = embedding_service.embed_documents(texts)

            for idx, chunk in enumerate(batch):
                chunk.embedding = vectors[idx]
                meta = dict(chunk.metadata_json or {})
                meta["embedding_provider"] = active_provider
                meta["embedding_dim"] = embedding_service.DIMENSION
                meta["reindexed_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
                chunk.metadata_json = meta

            db.commit()
            processed += len(batch)
            pct = round((processed / total) * 100, 1)
            print(f"    Processed {processed}/{total} ({pct}%)")

        elapsed = round(time.perf_counter() - start_time, 2)
        print(f"[+] Re-indexing complete: {total} chunks indexed in {elapsed}s.")
    except Exception as e:
        db.rollback()
        print(f"[!] Error during re-indexing: {e}")
        raise
    finally:
        db.close()


if __name__ == "__main__":
    reindex_all_embeddings(batch_size=20, force_all=True)

