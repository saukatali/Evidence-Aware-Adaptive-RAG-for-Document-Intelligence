import os
import shutil
from app.database.connection import SessionLocal
from app.models.user import User
from app.models.document import Document
from app.services.document_service import document_service
from app.core.logging import logger

def sync_corpus():
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.email == "masi@gmail.com").first()
        if not user:
            print("User masi@gmail.com not found. Looking for any active user...")
            user = db.query(User).first()
        
        print(f"Syncing documents for user: {user.email} ({user.id})")

        # Find Sura Yaseen pdf in uploads
        uploads_dir = "storage/uploads"
        target_file = None
        for f in os.listdir(uploads_dir):
            if "સૂરા" in f and f.endswith(".pdf"):
                target_file = os.path.join(uploads_dir, f)
                break
        
        if target_file and os.path.exists(target_file):
            print(f"Found source file: {target_file}")
            # Check if already in DB for this user
            existing = db.query(Document).filter(
                Document.user_id == user.id,
                Document.title.like("%સૂરા%")
            ).first()
            if not existing:
                class MockUploadFile:
                    def __init__(self, filepath, name):
                        self.filename = name
                        self.file = open(filepath, "rb")
                
                mock_f = MockUploadFile(target_file, "સૂરા યાસીન.pdf")
                doc = document_service.upload_and_process_document(db, user, mock_f)
                print(f"Successfully processed and indexed '{doc.title}' with {doc.total_chunks} chunks for {user.email}!")
            else:
                print(f"Document '{existing.title}' is already indexed for {user.email}.")
        else:
            print("Target Sura Yaseen file not found in uploads directory.")

        # Also verify demo documents for user
        demo_docs = db.query(Document).filter(Document.user_id == "usr-demo-01").all()
        for dd in demo_docs:
            exists = db.query(Document).filter(
                Document.user_id == user.id,
                Document.title == dd.title
            ).first()
            if not exists and user.id != "usr-demo-01":
                # Create copy of document reference for user
                new_doc = Document(
                    user_id=user.id,
                    title=dd.title,
                    original_filename=dd.original_filename,
                    file_type=dd.file_type,
                    file_path=dd.file_path,
                    file_size=dd.file_size,
                    total_pages=dd.total_pages,
                    total_chunks=dd.total_chunks,
                    status=dd.status,
                    summary=dd.summary,
                    author=dd.author
                )
                db.add(new_doc)
                db.commit()
                db.refresh(new_doc)

                # Copy chunks
                from app.models.document_chunk import DocumentChunk
                chunks = db.query(DocumentChunk).filter(DocumentChunk.document_id == dd.id).all()
                for c in chunks:
                    new_chunk = DocumentChunk(
                        document_id=new_doc.id,
                        user_id=user.id,
                        chunk_index=c.chunk_index,
                        content=c.content,
                        page_number=c.page_number,
                        token_count=c.token_count,
                        embedding=c.embedding,
                        metadata_json=c.metadata_json
                    )
                    db.add(new_chunk)
                db.commit()
                print(f"Associated '{dd.title}' ({len(chunks)} chunks) with user {user.email}.")

    finally:
        db.close()

if __name__ == "__main__":
    sync_corpus()
