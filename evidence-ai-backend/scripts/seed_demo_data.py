import os
import uuid
from app.database.connection import SessionLocal
from app.models.user import User
from app.models.document import Document
from app.models.document_chunk import DocumentChunk
from app.models.conversation import Conversation
from app.models.message import Message
from app.models.citation import Citation
from app.models.retrieval_log import RetrievalLog
from app.core.security import get_password_hash
from app.services.embedding_service import embedding_service
from app.core.logging import logger


def seed():
    db = SessionLocal()
    try:
        logger.info("Checking for existing demo user...")
        existing_user = db.query(User).filter(User.email == "john.doe@example.com").first()
        if existing_user:
            logger.info("Demo user 'john.doe@example.com' already exists. Cleaning previous seed data...")
            db.delete(existing_user)
            db.commit()

        # 1. Create Demo Researcher User
        demo_user = User(
            id="usr-demo-01",
            full_name="John Doe",
            email="john.doe@example.com",
            hashed_password=get_password_hash("password123"),
            role="Lead Researcher",
            institution="MCA Final Project",
            plan="Free Tier",
            avatar="https://images.unsplash.com/photo-1534528741775-53994a69daeb?w=128&h=128&fit=crop&crop=face",
            is_active=True
        )
        db.add(demo_user)
        db.commit()
        db.refresh(demo_user)
        logger.info(f"Created demo user: {demo_user.email} (password: password123)")

        # 2. Create Sample Documents matching dashboard screenshot
        doc1 = Document(
            id="doc-1",
            user_id=demo_user.id,
            title="Research_Paper.pdf",
            original_filename="Research_Paper.pdf",
            file_type="pdf",
            file_path="storage/uploads/demo_research_paper.pdf",
            file_size=2516582,
            total_pages=14,
            total_chunks=48,
            evidence_count=18,
            author="EvidenceAI Research Team",
            status="indexed",
            summary="Investigation into Evidence-Aware Adaptive RAG with claim-level verification and dense-sparse hybrid retrieval."
        )
        doc2 = Document(
            id="doc-2",
            user_id=demo_user.id,
            title="Project_Report.docx",
            original_filename="Project_Report.docx",
            file_type="docx",
            file_path="storage/uploads/demo_project_report.docx",
            file_size=1887437,
            total_pages=28,
            total_chunks=92,
            evidence_count=34,
            author="Document Intelligence Lab",
            status="indexed",
            summary="System design, architectural specifications, pgvector schema, and benchmark results for adaptive document retrieval."
        )
        doc3 = Document(
            id="doc-3",
            user_id=demo_user.id,
            title="Notes.txt",
            original_filename="Notes.txt",
            file_type="txt",
            file_path="storage/uploads/demo_notes.txt",
            file_size=250880,
            total_pages=4,
            total_chunks=12,
            evidence_count=6,
            author="Researcher Scratchpad",
            status="processed",
            summary="Empirical notes on hallucination detection, citation accuracy metrics, and failure case taxonomies."
        )
        db.add_all([doc1, doc2, doc3])
        db.commit()

        # 3. Create Chunks for Document 1
        p1 = "Section 1.2 — The primary objective of this architecture is to enhance retrieval precision by synergizing dense transformer embeddings with sparse lexical tokens, thereby adapting retrieval depth dynamically to document density."
        p2 = "Section 2.4 — Evidence verification requires bidirectional claim-to-passage alignment: every generative sentence must be substantiated by a verified excerpt extracted directly from the ingested corpus."
        p3 = "Section 4.1 — Grounded answering mitigates hallucination rates under controlled test benchmarks, though ambiguous entity definitions may still yield indeterminate verification labels."

        chunk1 = DocumentChunk(
            id="chk-1",
            document_id=doc1.id,
            user_id=demo_user.id,
            chunk_index=0,
            content=p1,
            page_number=3,
            token_count=42,
            embedding=embedding_service.embed_text(p1)
        )
        chunk2 = DocumentChunk(
            id="chk-2",
            document_id=doc1.id,
            user_id=demo_user.id,
            chunk_index=1,
            content=p2,
            page_number=5,
            token_count=38,
            embedding=embedding_service.embed_text(p2)
        )
        chunk3 = DocumentChunk(
            id="chk-3",
            document_id=doc2.id,
            user_id=demo_user.id,
            chunk_index=0,
            content=p3,
            page_number=12,
            token_count=35,
            embedding=embedding_service.embed_text(p3)
        )
        db.add_all([chunk1, chunk2, chunk3])
        db.commit()

        # 4. Create Conversation & Verified Messages
        conv = Conversation(
            id="chat-1",
            user_id=demo_user.id,
            document_id=doc1.id,
            title="What is RAG and why is Evidence Verification critical?"
        )
        db.add(conv)
        db.commit()

        u_msg = Message(
            id="msg-1",
            conversation_id=conv.id,
            role="user",
            content="What are the main objectives mentioned in the uploaded document?",
            answer_status="asked"
        )
        ai_msg = Message(
            id="msg-2",
            conversation_id=conv.id,
            role="ai",
            content=(
                "The document identifies three primary objectives for Evidence-Aware Adaptive RAG:\n\n"
                "1. **Improve retrieval accuracy** through adaptive hybrid retrieval combining dense vector similarity with sparse BM25 lexical matching. [1]\n"
                "2. **Verify generated answers using original evidence**, ensuring every factual claim is strictly traceable to authentic source passages. [2]\n"
                "3. **Reduce unsupported AI responses (hallucinations)** by rejecting low-confidence extrapolations and highlighting evidence gaps. [3]"
            ),
            answer_status="answered",
            retrieval_strategy="hybrid_rrf",
            response_time_ms=1800
        )
        db.add_all([u_msg, ai_msg])
        db.commit()

        # 5. Create Citations
        cit1 = Citation(
            id="ev-1",
            message_id=ai_msg.id,
            document_id=doc1.id,
            chunk_id=chunk1.id,
            citation_index=1,
            citation_ref="[1]",
            claim_text="Improve retrieval accuracy through adaptive hybrid retrieval combining dense vector similarity with sparse BM25 lexical matching.",
            source_text=p1,
            page_number=3,
            similarity_score=0.94,
            reranking_score=0.94,
            verification_status="Supported"
        )
        cit2 = Citation(
            id="ev-2",
            message_id=ai_msg.id,
            document_id=doc1.id,
            chunk_id=chunk2.id,
            citation_index=2,
            citation_ref="[2]",
            claim_text="Verify generated answers using original evidence, ensuring every factual claim is strictly traceable to authentic source passages.",
            source_text=p2,
            page_number=5,
            similarity_score=0.91,
            reranking_score=0.91,
            verification_status="Supported"
        )
        cit3 = Citation(
            id="ev-3",
            message_id=ai_msg.id,
            document_id=doc2.id,
            chunk_id=chunk3.id,
            citation_index=3,
            citation_ref="[3]",
            claim_text="Reduce unsupported AI responses (hallucinations) by rejecting low-confidence extrapolations and highlighting evidence gaps.",
            source_text=p3,
            page_number=12,
            similarity_score=0.78,
            reranking_score=0.78,
            verification_status="Partially Supported"
        )
        db.add_all([cit1, cit2, cit3])

        # 6. Create Retrieval Log
        r_log = RetrievalLog(
            user_id=demo_user.id,
            message_id=u_msg.id,
            query="What are the main objectives mentioned in the uploaded document?",
            retrieval_strategy="hybrid_rrf",
            dense_results_count=10,
            sparse_results_count=10,
            fused_results_count=10,
            reranked_results_count=3,
            evidence_sufficient=True,
            top_score=0.94,
            latency_ms=1800
        )
        db.add(r_log)
        db.commit()

        logger.info("Demo data seeded successfully into PostgreSQL!")
    finally:
        db.close()


if __name__ == "__main__":
    seed()

