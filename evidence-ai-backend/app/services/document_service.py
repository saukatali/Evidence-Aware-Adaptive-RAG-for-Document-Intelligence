import hashlib
import os
import re
import shutil
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List, Optional, Tuple

from fastapi import UploadFile
from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.exceptions import (
    ForbiddenException,
    NotFoundException,
    PayloadTooLargeException,
    ValidationException,
)
from app.core.logging import logger
from app.database.connection import SessionLocal
from app.models.document import Document
from app.models.document_chunk import DocumentChunk
from app.models.extracted_table import ExtractedTable
from app.models.knowledge_graph import KGEntity, KGRelationship
from app.models.presentation import PresentationSlide
from app.models.user import User
from app.services.chunking_service import chunking_service
from app.services.embedding_service import embedding_service
from app.services.extraction_service import extraction_service
from app.services.ppt_service import ppt_service
from app.services.slide_graph_service import slide_graph_service


# Bounded worker pool so large 80 MB uploads & multi-page OCR never exhaust RAM/CPU or block FastAPI workers
_BACKGROUND_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="evai_ingest")


class DocumentService:
    ALLOWED_EXTENSIONS = {"pdf", "docx", "txt", "doc", "xlsx", "xls", "pptx", "ppt"}

    @staticmethod
    def _sanitize_filename(raw_name: Optional[str]) -> Tuple[str, str]:
        cleaned = (raw_name or "untitled_document.txt").replace("\\", "/")
        base_name = os.path.basename(cleaned).strip() or "untitled_document.txt"
        safe_filename = re.sub(r"[^a-zA-Z0-9._\- ]+", "_", base_name).strip(". ") or "untitled_document.txt"
        if "." not in safe_filename:
            raise ValidationException("Uploaded file must include a valid file extension.")
        filename = safe_filename[:180]
        ext = filename.rsplit(".", 1)[-1].lower()
        return filename, ext

    @staticmethod
    def _validate_file_signature(file_path: str, ext: str) -> None:
        """Validate actual file magic bytes against declared extension to block disguised executables/malicious files."""
        with open(file_path, "rb") as f:
            head = f.read(1024)
        if not head:
            raise ValidationException("Uploaded file is empty.")

        # Block obvious Windows/Linux executables regardless of extension
        if head.startswith((b"MZ", b"\x7fELF", b"\xfe\xed\xfa\xce", b"\xfe\xed\xfa\xcf", b"\xca\xfe\xba\xbe")):
            raise ValidationException("Executable files are not allowed.")

        if ext == "pdf":
            if b"%PDF-" not in head[:1024]:
                raise ValidationException(
                    "Invalid PDF file signature. The uploaded file does not appear to be a real PDF."
                )
        elif ext in ("docx", "xlsx", "pptx"):
            if not head.startswith((b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")):
                raise ValidationException(
                    f"Invalid .{ext.upper()} file signature. Expected a valid Office Open XML archive."
                )
        elif ext in ("doc", "xls", "ppt"):
            ole_magic = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
            is_valid_legacy = (
                head.startswith(ole_magic)
                or head.startswith(b"{\\rtf")
                or head.startswith(b"PK\x03\x04")
                or head.lstrip().startswith(b"<?xml")
            )
            if not is_valid_legacy:
                raise ValidationException(
                    f"Invalid legacy .{ext.upper()} file signature."
                )
        elif ext == "txt":
            # Allow UTF-8 / UTF-16 text; reject null-byte-dense binary payloads
            if head.startswith((b"\xff\xfe", b"\xfe\xff")):
                return
            null_ratio = head.count(b"\x00") / max(len(head), 1)
            if null_ratio > 0.10:
                raise ValidationException("Binary content detected inside a .txt file.")

    @classmethod
    def _save_upload_streaming(cls, file: UploadFile, user_id: str, filename: str) -> Tuple[str, int, str]:
        """
        Stream incoming file in 1 MB chunks straight to a `.part` temp file,
        compute incremental SHA-256, enforce MAX_UPLOAD_SIZE_MB mid-stream, and
        atomically commit via `os.replace()`. Zero full-file buffering in RAM!
        """
        upload_root = os.path.realpath(settings.UPLOAD_DIR)
        os.makedirs(upload_root, exist_ok=True)
        unique_filename = f"{user_id}_{uuid.uuid4().hex[:8]}_{filename}"
        final_path = os.path.realpath(os.path.join(upload_root, unique_filename))
        tmp_path = f"{final_path}.part"

        if os.path.commonpath([upload_root, final_path]) != upload_root:
            raise ValidationException("Invalid upload filename.")

        chunk_size = max(65536, int(getattr(settings, "UPLOAD_STREAM_CHUNK_BYTES", 1048576)))
        max_mb = int(getattr(settings, "MAX_UPLOAD_SIZE_MB", 80))
        max_bytes = max_mb * 1024 * 1024
        file_size = 0
        sha256 = hashlib.sha256()

        try:
            with open(tmp_path, "wb") as out_f:
                while True:
                    chunk_bytes = file.file.read(chunk_size)
                    if not chunk_bytes:
                        break
                    file_size += len(chunk_bytes)
                    if file_size > max_bytes:
                        raise PayloadTooLargeException(
                            f"File exceeds the maximum allowed upload size of {max_mb} MB."
                        )
                    sha256.update(chunk_bytes)
                    out_f.write(chunk_bytes)

            if file_size == 0:
                raise ValidationException("Uploaded file is empty.")

            os.replace(tmp_path, final_path)
            return final_path, file_size, sha256.hexdigest()
        except Exception:
            for p in (tmp_path, final_path):
                if os.path.exists(p):
                    try:
                        os.remove(p)
                    except OSError:
                        pass
            raise

    @staticmethod
    def _update_stage(
        db: Session,
        doc_id: str,
        stage: str,
        progress: int,
        status: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
        error_message: Optional[str] = None,
    ) -> None:
        doc = db.get(Document, doc_id)
        if not doc:
            return
        doc.processing_stage = stage
        doc.processing_progress = max(0, min(100, int(progress)))
        if status is not None:
            doc.status = status
        if details is not None:
            merged = dict(doc.processing_details_json or {})
            merged.update(details)
            doc.processing_details_json = merged
        if error_message is not None:
            doc.error_message = error_message[:1000]
        db.commit()

    @classmethod
    def _clear_derived_artifacts(cls, db: Session, doc_id: str, user_id: str) -> None:
        """Delete partial/stale derived rows so retries NEVER produce duplicate chunks, tables, or KG edges."""
        db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == doc_id, DocumentChunk.user_id == user_id))
        db.execute(delete(ExtractedTable).where(ExtractedTable.document_id == doc_id, ExtractedTable.user_id == user_id))
        db.execute(delete(KGRelationship).where(KGRelationship.document_id == doc_id, KGRelationship.user_id == user_id))
        ent_ids = list(db.scalars(select(KGEntity.id).where(KGEntity.document_id == doc_id, KGEntity.user_id == user_id)).all())
        if ent_ids:
            db.execute(
                delete(KGRelationship).where(
                    KGRelationship.user_id == user_id,
                    (KGRelationship.source_entity_id.in_(ent_ids)) | (KGRelationship.target_entity_id.in_(ent_ids)),
                )
            )
        db.execute(delete(KGEntity).where(KGEntity.document_id == doc_id, KGEntity.user_id == user_id))
        db.execute(delete(PresentationSlide).where(PresentationSlide.document_id == doc_id, PresentationSlide.user_id == user_id))
        db.commit()

    def process_document_pipeline(self, db: Session, doc_id: str, user_id: str) -> Document:
        """
        Execute full ingestion pipeline with stage tracking:
        extracting -> ocr_processing (when scanned PDF) -> chunking -> embedding (batched) ->
        indexing (chunks + PPT + tables + KG) -> completed (status="indexed").
        """
        t_start = time.perf_counter()
        stage_timings: Dict[str, int] = {}

        doc = db.get(Document, doc_id)
        if not doc or doc.user_id != user_id:
            raise NotFoundException(f"Document '{doc_id}' not found")

        saved_path = doc.file_path
        filename = doc.original_filename
        ext = (doc.file_type or "").lower()

        if not saved_path or not os.path.exists(saved_path):
            self._update_stage(
                db, doc_id, stage="failed", progress=0, status="failed",
                error_message="Original uploaded file is missing on disk. Please re-upload."
            )
            raise ValidationException("Original uploaded file is missing on disk. Please re-upload.")

        try:
            self._clear_derived_artifacts(db, doc_id, user_id)
            self._update_stage(db, doc_id, stage="extracting", progress=15, status="processing", details={"stage_timings_ms": stage_timings})

            # 1. Extraction (Hybrid PDF with automatic OCR when scanned)
            t_ext = time.perf_counter()
            last_progress_push = {"ts": 0.0, "pct": 15}

            def _on_extract_progress(info: Dict[str, Any]) -> None:
                now = time.monotonic()
                pct = int(info.get("progress", 25))
                if (now - last_progress_push["ts"]) >= 0.4 or pct >= 68 or info.get("current_page") == 1:
                    last_progress_push["ts"] = now
                    last_progress_push["pct"] = pct
                    try:
                        self._update_stage(
                            db,
                            doc_id,
                            stage=info.get("stage", "ocr_processing"),
                            progress=pct,
                            details={
                                "current_page": info.get("current_page"),
                                "total_pages": info.get("total_pages"),
                                "ocr_pages_count": info.get("ocr_pages_count", 0),
                            },
                        )
                    except Exception:
                        db.rollback()

            ppt_result = None
            extraction_meta: Dict[str, Any] = {"extraction_mode": "native", "ocr_used": False, "ocr_pages_count": 0}
            if ext in ("pptx", "ppt"):
                ppt_result = ppt_service.extract_presentation(
                    file_path=saved_path,
                    document_id=doc.id,
                    original_filename=filename,
                    enable_multimodal=True,
                )
                pages = ppt_result["rag_pages"]
                total_pages = ppt_result["total_slides"]
            else:
                pages, extraction_meta = extraction_service.extract_document_with_meta(
                    saved_path, ext, progress_cb=_on_extract_progress
                )
                total_pages = len(pages) if pages else 1
            stage_timings["extract_ocr_ms"] = int((time.perf_counter() - t_ext) * 1000)

            # Stamp OCR metadata immediately
            doc = db.get(Document, doc_id)
            doc.ocr_used = bool(extraction_meta.get("ocr_used", False))
            doc.ocr_engine = extraction_meta.get("ocr_engine")
            doc.ocr_pages_count = int(extraction_meta.get("ocr_pages_count", 0) or 0)
            doc.ocr_confidence = extraction_meta.get("ocr_confidence")
            doc.total_pages = total_pages
            db.commit()

            # 2. Chunking (reuses existing provenance-preserving chunker)
            self._update_stage(
                db, doc_id, stage="chunking", progress=74,
                details={**extraction_meta, "stage_timings_ms": stage_timings}
            )
            t_chk = time.perf_counter()
            chunks_data = chunking_service.create_chunks(
                pages=pages,
                document_id=doc_id,
                source_filename=filename,
            )
            if not chunks_data:
                chunks_data = [{
                    "chunk_index": 0,
                    "page_number": 1,
                    "content": filename,
                    "token_count": 5,
                    "metadata_json": {
                        "page_number": 1,
                        "document_id": doc_id,
                        "source_filename": filename,
                        "char_start": 0,
                        "char_end": len(filename),
                    },
                }]
            # Propagate OCR provenance into chunk metadata_json so RAG citations know OCR origin
            if extraction_meta.get("ocr_used"):
                page_ocr_map = {p["page_number"]: p for p in pages}
                for c in chunks_data:
                    pg_rec = page_ocr_map.get(c["page_number"])
                    if pg_rec and pg_rec.get("ocr_used"):
                        meta = dict(c.get("metadata_json") or {})
                        meta["ocr_used"] = True
                        meta["ocr_engine"] = extraction_meta.get("ocr_engine")
                        meta["ocr_confidence"] = pg_rec.get("ocr_confidence")
                        c["metadata_json"] = meta
            stage_timings["chunking_ms"] = int((time.perf_counter() - t_chk) * 1000)

            # 3. Batched Embedding Generation (PRESERVES Xenova/multilingual-e5-base@1.0.0, 768-d!)
            self._update_stage(db, doc_id, stage="embedding", progress=78)
            t_emb = time.perf_counter()
            batch_size = max(4, int(getattr(settings, "EMBEDDING_BATCH_SIZE", 16)))
            chunk_texts = [c["content"] for c in chunks_data]
            embeddings: List[Optional[List[float]]] = []
            for start in range(0, len(chunk_texts), batch_size):
                batch_texts = chunk_texts[start : start + batch_size]
                batch_vecs = embedding_service.embed_documents(batch_texts)
                embeddings.extend(batch_vecs)
                if len(chunk_texts) > batch_size:
                    emb_pct = 78 + int((min(start + batch_size, len(chunk_texts)) / len(chunk_texts)) * 12)
                    self._update_stage(db, doc_id, stage="embedding", progress=emb_pct)
            stage_timings["embedding_ms"] = int((time.perf_counter() - t_emb) * 1000)

            # 4. Indexing (chunks, PPT slides, tables, Knowledge Graph)
            self._update_stage(db, doc_id, stage="indexing", progress=92)
            t_idx = time.perf_counter()
            for idx, c_data in enumerate(chunks_data):
                db.add(
                    DocumentChunk(
                        document_id=doc_id,
                        user_id=user_id,
                        chunk_index=c_data["chunk_index"],
                        content=c_data["content"],
                        page_number=c_data["page_number"],
                        token_count=c_data["token_count"],
                        embedding=embeddings[idx] if idx < len(embeddings) else None,
                        embedding_model=embedding_service.model_name if idx < len(embeddings) else None,
                        embedding_version=embedding_service.model_version if idx < len(embeddings) else None,
                        embedding_dimension=embedding_service.dimension if idx < len(embeddings) else None,
                        metadata_json=c_data.get("metadata_json"),
                    )
                )

            if ppt_result and ppt_result.get("slides"):
                for s_data in ppt_result["slides"]:
                    slide_row = PresentationSlide(
                        document_id=doc_id,
                        user_id=user_id,
                        slide_number=s_data["slide_number"],
                        slide_key=s_data["slide_key"],
                        title=s_data["title"],
                        layout_name=s_data.get("layout_name"),
                        slide_width_pt=s_data.get("slide_width_pt", 720.0),
                        slide_height_pt=s_data.get("slide_height_pt", 405.0),
                        speaker_notes=s_data.get("speaker_notes"),
                        rendered_image_path=s_data.get("rendered_image_path"),
                        summary=s_data.get("summary"),
                        element_count=s_data.get("element_count", 0),
                        has_images=s_data.get("has_images", False),
                        has_charts=s_data.get("has_charts", False),
                        has_tables=s_data.get("has_tables", False),
                        has_diagrams=s_data.get("has_diagrams", False),
                        multimodal_status=s_data.get("multimodal_status", "structural_text_only"),
                        visual_caption=s_data.get("visual_caption"),
                        ocr_text=s_data.get("ocr_text"),
                        metadata_json={"capabilities": ppt_result.get("capabilities")},
                    )
                    db.add(slide_row)
                    db.flush()
                    from app.models.presentation import SlideElement
                    for el_data in s_data.get("elements", []):
                        coords = el_data.get("coords") or {}
                        db.add(
                            SlideElement(
                                slide_id=slide_row.id,
                                document_id=doc_id,
                                user_id=user_id,
                                element_index=el_data["element_index"],
                                element_key=el_data["element_key"],
                                element_type=el_data["element_type"],
                                shape_name=el_data.get("shape_name"),
                                text_content=el_data.get("text_content"),
                                structured_json=el_data.get("structured_json"),
                                x_pct=float(coords.get("x_pct", 0.0)),
                                y_pct=float(coords.get("y_pct", 0.0)),
                                w_pct=float(coords.get("w_pct", 100.0)),
                                h_pct=float(coords.get("h_pct", 10.0)),
                                z_order=int(el_data.get("z_order", 0)),
                                asset_path=el_data.get("asset_path"),
                            )
                        )
                slide_graph_service.build_and_persist_graph(
                    db=db,
                    user_id=user_id,
                    document_id=doc_id,
                    slides_data=ppt_result["slides"],
                )

            first_text = next((p.get("text", "") for p in pages if p.get("text")), "")
            summary_candidate = first_text[:280].strip().replace("\n", " ")
            summary = (
                summary_candidate
                if len(summary_candidate) > 20
                else f"Document {filename} indexed with {len(chunks_data)} chunks."
            )

            doc = db.get(Document, doc_id)
            doc.total_pages = total_pages
            doc.total_chunks = len(chunks_data)
            doc.summary = summary
            doc.status = "indexed"
            doc.error_message = None
            doc.processing_stage = "indexing"
            doc.processing_progress = 95
            db.commit()
            db.refresh(doc)

            # Phase 3 enrichments (skip slow PDF find_tables on huge pure-OCR decks > 60 pages for speed)
            if not (ext == "pdf" and extraction_meta.get("extraction_mode") == "ocr" and total_pages > 60):
                try:
                    from app.services.table_intelligence_service import table_intelligence_service
                    table_intelligence_service.persist_for_document(db, user_id, doc_id)
                except Exception as tbl_err:
                    db.rollback()
                    logger.warning(f"Structured table extraction skipped for {doc_id}: {tbl_err}")

            try:
                from app.services.knowledge_graph_service import knowledge_graph_service
                knowledge_graph_service.build_for_document(db, user_id, doc_id, link_cross_doc=True)
            except Exception as kg_err:
                db.rollback()
                logger.warning(f"Knowledge Graph indexing skipped for {doc_id}: {kg_err}")

            stage_timings["indexing_ms"] = int((time.perf_counter() - t_idx) * 1000)
            stage_timings["total_ms"] = int((time.perf_counter() - t_start) * 1000)

            self._update_stage(
                db,
                doc_id,
                stage="completed",
                progress=100,
                status="indexed",
                details={**extraction_meta, "stage_timings_ms": stage_timings, "total_chunks": len(chunks_data)},
            )
            doc = db.get(Document, doc_id)
            logger.info(
                f"Document {doc.id} indexed: pages={total_pages}, chunks={len(chunks_data)}, "
                f"ocr_used={doc.ocr_used}, ocr_pages={doc.ocr_pages_count}, total_ms={stage_timings['total_ms']}"
            )
            return doc

        except Exception as e:
            logger.exception(f"Failed processing document {doc_id}: {str(e)}")
            db.rollback()
            try:
                self._clear_derived_artifacts(db, doc_id, user_id)
            except Exception:
                db.rollback()
            failed_doc = db.get(Document, doc_id)
            if failed_doc:
                failed_doc.status = "failed"
                failed_doc.processing_stage = "failed"
                failed_doc.processing_progress = 0
                failed_doc.error_message = str(e)[:1000]
                db.commit()
            if isinstance(e, (ValidationException, PayloadTooLargeException)):
                raise
            raise ValidationException(f"Failed to process document: {str(e)}")

    def _run_background_job(self, doc_id: str, user_id: str) -> None:
        db = SessionLocal()
        try:
            self.process_document_pipeline(db, doc_id, user_id)
        except Exception as exc:
            logger.warning(f"Background ingestion ended with error for doc={doc_id}: {exc}")
        finally:
            db.close()

    def upload_and_process_document(
        self,
        db: Session,
        user: User,
        file: UploadFile,
        async_mode: bool = False,
    ) -> Document:
        filename, ext = self._sanitize_filename(file.filename)
        if ext not in self.ALLOWED_EXTENSIONS:
            raise ValidationException(
                f"Unsupported file extension '.{ext}'. Supported extensions: {', '.join(sorted(self.ALLOWED_EXTENSIONS))}"
            )

        saved_path, file_size, content_hash = self._save_upload_streaming(file, user.id, filename)

        try:
            self._validate_file_signature(saved_path, ext)
        except Exception:
            if os.path.exists(saved_path):
                try:
                    os.remove(saved_path)
                except OSError:
                    pass
            raise

        logger.info(f"File streamed to {saved_path} ({file_size} bytes) for user {user.id}")

        doc = Document(
            user_id=user.id,
            title=filename,
            original_filename=filename,
            file_type=ext,
            file_path=saved_path,
            file_size=file_size,
            content_hash=content_hash,
            status="uploaded" if async_mode else "processing",
            processing_stage="queued" if async_mode else "uploaded",
            processing_progress=10,
            ocr_used=False,
            ocr_pages_count=0,
            retry_count=0,
            author=user.full_name or "Uploaded Document",
        )
        db.add(doc)
        db.commit()
        db.refresh(doc)

        if async_mode:
            _BACKGROUND_EXECUTOR.submit(self._run_background_job, str(doc.id), str(user.id))
            return doc

        return self.process_document_pipeline(db, str(doc.id), str(user.id))

    def retry_document_processing(self, db: Session, user_id: str, doc_id: str, async_mode: bool = True) -> Document:
        doc = self.get_document_by_id(db, user_id, doc_id)
        if not doc.file_path or not os.path.exists(doc.file_path):
            raise ValidationException("Original file is no longer on disk. Please upload the document again.")

        doc.retry_count = int(doc.retry_count or 0) + 1
        doc.status = "uploaded" if async_mode else "processing"
        doc.processing_stage = "queued" if async_mode else "extracting"
        doc.processing_progress = 10
        doc.error_message = None
        db.commit()
        db.refresh(doc)

        if async_mode:
            _BACKGROUND_EXECUTOR.submit(self._run_background_job, str(doc.id), str(user_id))
            return doc
        return self.process_document_pipeline(db, str(doc.id), str(user_id))

    def get_processing_status(self, db: Session, user_id: str, doc_id: str) -> Dict[str, Any]:
        doc = self.get_document_by_id(db, user_id, doc_id)
        details = doc.processing_details_json if isinstance(doc.processing_details_json, dict) else {}
        return {
            "id": str(doc.id),
            "name": doc.title,
            "status": doc.status.capitalize() if doc.status else "Uploaded",
            "processingStage": doc.processing_stage or ("failed" if doc.status == "failed" else "completed"),
            "processingProgress": int(doc.processing_progress if doc.processing_progress is not None else 100),
            "pages": doc.total_pages,
            "chunks": doc.total_chunks,
            "ocrUsed": bool(doc.ocr_used),
            "ocrEngine": doc.ocr_engine,
            "ocrPagesCount": int(doc.ocr_pages_count or 0),
            "ocrConfidence": doc.ocr_confidence,
            "retryCount": int(doc.retry_count or 0),
            "errorMessage": doc.error_message,
            "currentPage": details.get("current_page"),
            "totalPagesDetected": details.get("total_pages") or doc.total_pages,
            "extractionMode": details.get("extraction_mode"),
            "ocrLanguage": details.get("ocr_language"),
            "stageTimingsMs": details.get("stage_timings_ms"),
        }

    def get_documents(
        self,
        db: Session,
        user_id: str,
        search: Optional[str] = None,
        file_type: Optional[str] = None,
        status: Optional[str] = None,
    ) -> Tuple[List[Document], int]:
        stmt = select(Document).where(Document.user_id == user_id)

        if search:
            search_pattern = f"%{search.strip()}%"
            stmt = stmt.where(
                or_(
                    Document.title.ilike(search_pattern),
                    Document.summary.ilike(search_pattern),
                )
            )

        if file_type and file_type.lower() != "all":
            stmt = stmt.where(Document.file_type == file_type.lower().strip())

        if status and status.lower() != "all":
            stmt = stmt.where(Document.status.ilike(f"%{status.strip()}%"))

        stmt = stmt.order_by(Document.created_at.desc())
        docs = list(db.scalars(stmt).all())
        return docs, len(docs)

    def get_document_by_id(self, db: Session, user_id: str, doc_id: str) -> Document:
        stmt = select(Document).where(Document.id == doc_id)
        doc = db.scalars(stmt).first()
        if not doc:
            raise NotFoundException(f"Document with id '{doc_id}' not found")
        if doc.user_id != user_id:
            raise ForbiddenException("You do not have permission to access this document")
        return doc

    def get_document_chunks(self, db: Session, user_id: str, doc_id: str) -> List[DocumentChunk]:
        self.get_document_by_id(db, user_id, doc_id)
        stmt = select(DocumentChunk).where(DocumentChunk.document_id == doc_id).order_by(DocumentChunk.chunk_index)
        return list(db.scalars(stmt).all())

    def delete_document(self, db: Session, user_id: str, doc_id: str) -> bool:
        doc = self.get_document_by_id(db, user_id, doc_id)
        if doc.file_path and os.path.exists(doc.file_path):
            try:
                os.remove(doc.file_path)
            except Exception as e:
                logger.warning(f"Failed to remove file from disk {doc.file_path}: {e}")

        asset_dir = os.path.join(ppt_service.ASSETS_ROOT, str(doc.id))
        if os.path.isdir(asset_dir):
            try:
                shutil.rmtree(asset_dir, ignore_errors=True)
            except Exception as e:
                logger.warning(f"Failed to remove PPT asset directory {asset_dir}: {e}")

        db.delete(doc)
        db.commit()
        logger.info(f"Document {doc_id} deleted successfully for user {user_id}")
        return True


document_service = DocumentService()
