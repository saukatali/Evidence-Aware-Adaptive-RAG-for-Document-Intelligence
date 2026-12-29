"""Safely backfill Phase 3 Knowledge Graph, Structured Tables, and content_hash for existing indexed documents."""
import hashlib
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from sqlalchemy import select
from app.database.connection import SessionLocal
from app.models.document import Document
from app.services.knowledge_graph_service import knowledge_graph_service
from app.services.table_intelligence_service import table_intelligence_service


def main() -> None:
    db = SessionLocal()
    try:
        docs = list(
            db.scalars(
                select(Document).where(Document.status == "indexed").order_by(Document.created_at)
            ).all()
        )
        print(f"Found {len(docs)} indexed document(s) to backfill.")
        user_ids = set()
        tables_total = 0
        entities_total = 0
        rels_total = 0

        for d in docs:
            user_ids.add(str(d.user_id))
            if not d.content_hash and d.file_path and os.path.exists(d.file_path):
                try:
                    h = hashlib.sha256()
                    with open(d.file_path, "rb") as f:
                        for chunk in iter(lambda: f.read(65536), b""):
                            h.update(chunk)
                    d.content_hash = h.hexdigest()
                    db.commit()
                except Exception:
                    db.rollback()

            try:
                t_cnt = table_intelligence_service.persist_for_document(db, str(d.user_id), str(d.id))
                tables_total += t_cnt
            except Exception as exc:
                db.rollback()
                print(f"  [WARN] table backfill failed for {d.id} ({d.title}): {exc}")

            try:
                kg_res = knowledge_graph_service.build_for_document(
                    db, str(d.user_id), str(d.id), link_cross_doc=False
                )
                entities_total += kg_res["entitiesCreated"]
                rels_total += kg_res["relationshipsCreated"]
            except Exception as exc:
                db.rollback()
                print(f"  [WARN] KG backfill failed for {d.id} ({d.title}): {exc}")

        cross_total = 0
        for uid in sorted(user_ids):
            try:
                cross_total += knowledge_graph_service.link_cross_document_entities(db, uid)
            except Exception as exc:
                db.rollback()
                print(f"  [WARN] cross-doc link failed for user {uid}: {exc}")

        print(
            f"BACKFILL_COMPLETE docs={len(docs)} tables={tables_total} "
            f"entities={entities_total} intra_rels={rels_total} cross_doc_links={cross_total}"
        )
    finally:
        db.close()


if __name__ == "__main__":
    main()

