import re
from collections import Counter
from typing import List, Dict, Any, Tuple
import numpy as np
from sqlalchemy.orm import Session
from sqlalchemy import select

from app.models.document import Document
from app.models.document_chunk import DocumentChunk
from app.models.citation import Citation
from app.core.exceptions import NotFoundException, ForbiddenException


class DocumentIntelligenceService:
    """
    Extracts structured document insights, topics, entities, classification,
    grounded suggested questions, duplicate candidates, and semantic relationship links
    strictly from user-owned PostgreSQL documents and 768-d chunk embeddings.
    """

    STOPWORDS = {
        "the", "and", "for", "that", "this", "with", "from", "are", "was", "were",
        "been", "have", "has", "had", "not", "but", "what", "which", "when", "where",
        "who", "will", "can", "could", "should", "would", "into", "about", "their",
        "there", "these", "those", "also", "such", "more", "most", "other", "some",
        "than", "then", "them", "they", "its", "over", "under", "between", "using",
        "used", "use", "page", "sheet", "document", "section", "table", "data",
    }

    CLASSIFICATION_RULES: List[Tuple[str, set]] = [
        ("Financial & Tabular Dataset", {"revenue", "budget", "expense", "margin", "quarterly", "balance", "invoice", "total", "sales", "fiscal"}),
        ("Research & Academic Paper", {"abstract", "methodology", "hypothesis", "experiment", "dataset", "baseline", "evaluation", "conclusion", "citation", "literature"}),
        ("Technical Architecture & Spec", {"api", "endpoint", "database", "schema", "latency", "architecture", "microservice", "pgvector", "docker", "protocol"}),
        ("Policy, Legal & Compliance", {"compliance", "clause", "policy", "agreement", "confidential", "liability", "terms", "regulation", "audit", "governance"}),
        ("Curriculum Vitae / Profile", {"experience", "education", "university", "bachelor", "master", "skills", "internship", "developer", "projects", "resume"}),
    ]

    @classmethod
    def _classify_document(cls, doc: Document, full_text: str) -> str:
        lower = full_text.lower()
        if doc.file_type in ("xlsx", "xls"):
            return "Structured Spreadsheet / Dataset"

        best_label = (
            "Presentation Deck / Lecture Slides"
            if doc.file_type in ("pptx", "ppt")
            else "General Knowledge Document"
        )
        best_hits = 0
        for label, keywords in cls.CLASSIFICATION_RULES:
            hits = sum(1 for kw in keywords if re.search(rf'\b{re.escape(kw)}\b', lower))
            if hits > best_hits:
                best_hits = hits
                best_label = label
        return best_label if best_hits >= 2 else (
            "Presentation Deck / Lecture Slides"
            if doc.file_type in ("pptx", "ppt")
            else best_label
        )

    @classmethod
    def _extract_keywords_and_topics(cls, full_text: str) -> Tuple[List[str], List[str]]:
        words = re.findall(r'\b[a-zA-Z][a-zA-Z0-9\-]{2,}\b', full_text)
        lower_counts = Counter(
            w.lower() for w in words
            if w.lower() not in cls.STOPWORDS and len(w) >= 3
        )
        keywords = [w for w, _ in lower_counts.most_common(12)]

        # Capitalized multi-word phrases as topic candidates
        phrases = re.findall(r'\b([A-Z][a-zA-Z0-9]+(?:\s+[A-Z][a-zA-Z0-9]+){1,2})\b', full_text)
        phrase_counts = Counter(
            p.strip() for p in phrases
            if not any(part.lower() in cls.STOPWORDS for part in p.split()[:1])
        )
        topics = [p for p, _ in phrase_counts.most_common(6)]
        if not topics:
            topics = [kw.title() for kw in keywords[:5]]

        return keywords[:10], topics[:6]

    @staticmethod
    def _extract_entities(full_text: str) -> Dict[str, List[str]]:
        acronyms = list(dict.fromkeys(re.findall(r'\b[A-Z]{2,}[A-Z0-9\-]*\b', full_text)))
        acronyms = [a for a in acronyms if a not in {"PDF", "DOCX", "XLSX", "TXT", "PAGE", "SHEET", "AND", "THE", "FOR"}][:10]

        metrics = list(dict.fromkeys(re.findall(r'\b\d+(?:\.\d+)?%|\$\d[\d,]*(?:\.\d+)?\b', full_text)))[:10]
        years = list(dict.fromkeys(re.findall(r'\b(?:19|20)\d{2}\b', full_text)))[:8]

        orgs_and_names = list(
            dict.fromkeys(
                re.findall(
                    r'\b[A-Z][a-zA-Z]+(?:\s+(?:University|Institute|Lab|Labs|Corp|Inc|Ltd|System|Systems|Platform|Framework|Engine))\b',
                    full_text,
                )
            )
        )[:8]

        return {
            "acronyms": acronyms,
            "metrics": metrics,
            "years": years,
            "organizations": orgs_and_names,
        }

    @staticmethod
    def _build_extractive_summary(chunks: List[DocumentChunk], fallback_summary: str) -> str:
        if not chunks:
            return fallback_summary or "No extracted chunks available yet."
        combined = "\n".join(c.content for c in chunks[:5] if c.content)
        sentences = [
            " ".join(s.split())
            for s in re.split(r'(?<=[.!?])\s+|\n+', combined)
            if len(s.strip()) >= 35
        ]
        if not sentences:
            return (fallback_summary or combined[:300]).strip()
        return " ".join(sentences[:3])[:520]

    @staticmethod
    def _build_suggested_questions(
        doc: Document,
        topics: List[str],
        keywords: List[str],
        entities: Dict[str, List[str]],
        chunks: List[DocumentChunk],
    ) -> List[str]:
        questions: List[str] = []
        if topics:
            questions.append(f"Summarize the key findings on {topics[0]} in {doc.title}.")
        elif keywords:
            questions.append(f"What does {doc.title} state regarding {keywords[0]}?")

        if entities.get("acronyms"):
            questions.append(f"How is {entities['acronyms'][0]} defined or applied in {doc.title}?")
        elif entities.get("metrics"):
            questions.append(f"Explain the quantitative figures reported in {doc.title}.")

        sheets = list(
            dict.fromkeys(
                c.metadata_json.get("sheet_name")
                for c in chunks
                if isinstance(c.metadata_json, dict) and c.metadata_json.get("sheet_name")
            )
        )
        if sheets:
            questions.append(f"Compare key records across worksheet '{sheets[0]}' in {doc.title}.")
        elif len(keywords) >= 2:
            questions.append(f"How are {keywords[0]} and {keywords[1]} connected in this document?")

        if not questions:
            questions.append(f"What are the main objectives and takeaways of {doc.title}?")
        return questions[:4]

    @staticmethod
    def _diagnose_failure(doc: Document) -> str | None:
        if doc.status.lower() != "failed":
            return None
        raw = doc.error_message or "Unknown extraction failure."
        lower = raw.lower()
        if "password" in lower or "encrypted" in lower:
            return f"Document appears encrypted or password-protected ({raw}). Upload an unlocked copy."
        if "empty" in lower or "0" in lower:
            return f"No extractable text layer was detected ({raw}). Scanned image PDFs require OCR preprocessing."
        return f"Ingestion error during parsing or embedding: {raw}"

    def get_document_insights(self, db: Session, user_id: str, doc_id: str) -> Dict[str, Any]:
        doc = db.get(Document, doc_id)
        if not doc:
            raise NotFoundException(f"Document '{doc_id}' not found")
        if doc.user_id != user_id:
            raise ForbiddenException("Access denied to document insights")

        chunks = list(
            db.scalars(
                select(DocumentChunk)
                .where(DocumentChunk.document_id == doc.id, DocumentChunk.user_id == user_id)
                .order_by(DocumentChunk.chunk_index)
            ).all()
        )
        full_text = "\n".join(c.content for c in chunks if c.content)

        classification = self._classify_document(doc, full_text)
        keywords, topics = self._extract_keywords_and_topics(full_text)
        entities = self._extract_entities(full_text)
        extractive_summary = self._build_extractive_summary(chunks, doc.summary or "")
        suggested_questions = self._build_suggested_questions(doc, topics, keywords, entities, chunks)
        failure_explanation = self._diagnose_failure(doc)

        sheets = list(
            dict.fromkeys(
                c.metadata_json.get("sheet_name")
                for c in chunks
                if isinstance(c.metadata_json, dict) and c.metadata_json.get("sheet_name")
            )
        )

        corpus_analysis = self.get_corpus_intelligence(db, user_id)
        related_docs = [
            {
                "documentId": rel["targetId"] if rel["sourceId"] == doc.id else rel["sourceId"],
                "documentName": rel["targetTitle"] if rel["sourceId"] == doc.id else rel["sourceTitle"],
                "similarity": rel["similarity"],
                "sharedKeywords": rel["sharedKeywords"],
            }
            for rel in corpus_analysis.get("relationships", [])
            if rel["sourceId"] == doc.id or rel["targetId"] == doc.id
        ][:5]

        return {
            "documentId": str(doc.id),
            "documentName": doc.title,
            "classification": classification,
            "summary": extractive_summary,
            "keywords": keywords,
            "topics": topics,
            "entities": entities,
            "sheets": sheets,
            "suggestedQuestions": suggested_questions,
            "failureExplanation": failure_explanation,
            "relatedDocuments": related_docs,
            "stats": {
                "pages": doc.total_pages,
                "chunks": len(chunks),
                "citations": doc.evidence_count,
                "status": doc.status.capitalize() if doc.status else "Indexed",
            },
        }

    def get_corpus_intelligence(self, db: Session, user_id: str) -> Dict[str, Any]:
        """Compute cross-document semantic similarity relationships and duplicate alerts for current user."""
        docs = list(
            db.scalars(
                select(Document)
                .where(Document.user_id == user_id)
                .order_by(Document.created_at.desc())
            ).all()
        )
        chunks = list(
            db.scalars(
                select(DocumentChunk).where(DocumentChunk.user_id == user_id)
            ).all()
        )

        chunks_by_doc: Dict[str, List[DocumentChunk]] = {}
        for ch in chunks:
            chunks_by_doc.setdefault(str(ch.document_id), []).append(ch)

        doc_profiles: Dict[str, Dict[str, Any]] = {}
        for d in docs:
            d_chunks = chunks_by_doc.get(str(d.id), [])
            text = " ".join(c.content for c in d_chunks[:6] if c.content)
            kw, topics = self._extract_keywords_and_topics(text)
            vecs = [np.array(c.embedding, dtype=np.float32) for c in d_chunks if c.embedding is not None]
            centroid = None
            if vecs:
                stacked = np.mean(np.stack(vecs, axis=0), axis=0)
                norm = np.linalg.norm(stacked)
                if norm > 0:
                    centroid = stacked / norm

            doc_profiles[str(d.id)] = {
                "doc": d,
                "classification": self._classify_document(d, text),
                "keywords": set(kw),
                "topics": topics,
                "centroid": centroid,
                "first_text": " ".join(text.lower().split())[:240],
            }

        relationships: List[Dict[str, Any]] = []
        duplicates: List[Dict[str, Any]] = []

        doc_ids = [str(d.id) for d in docs]
        for i in range(len(doc_ids)):
            for j in range(i + 1, len(doc_ids)):
                id_a, id_b = doc_ids[i], doc_ids[j]
                prof_a, prof_b = doc_profiles[id_a], doc_profiles[id_b]
                shared_kw = sorted(prof_a["keywords"].intersection(prof_b["keywords"]))[:5]

                sim = 0.0
                if prof_a["centroid"] is not None and prof_b["centroid"] is not None:
                    sim = float(np.dot(prof_a["centroid"], prof_b["centroid"]))
                elif shared_kw:
                    union_len = len(prof_a["keywords"].union(prof_b["keywords"]))
                    sim = len(shared_kw) / union_len if union_len else 0.0

                sim_rounded = round(max(0.0, min(1.0, sim)), 3)

                same_size_and_prefix = (
                    prof_a["doc"].file_size == prof_b["doc"].file_size
                    and prof_a["first_text"]
                    and prof_a["first_text"] == prof_b["first_text"]
                )
                if same_size_and_prefix or sim_rounded >= 0.96:
                    duplicates.append({
                        "docA": {"id": id_a, "name": prof_a["doc"].title},
                        "docB": {"id": id_b, "name": prof_b["doc"].title},
                        "similarity": sim_rounded,
                        "reason": "Identical extracted prefix & file size" if same_size_and_prefix else "Near-identical vector centroid",
                    })

                if sim_rounded >= 0.35 or len(shared_kw) >= 2:
                    relationships.append({
                        "sourceId": id_a,
                        "sourceTitle": prof_a["doc"].title,
                        "targetId": id_b,
                        "targetTitle": prof_b["doc"].title,
                        "similarity": sim_rounded,
                        "sharedKeywords": shared_kw,
                    })

        relationships.sort(key=lambda r: r["similarity"], reverse=True)

        citations_count = db.scalars(
            select(Citation.id)
            .join(Document, Citation.document_id == Document.id)
            .where(Document.user_id == user_id)
        ).all()

        return {
            "totalDocuments": len(docs),
            "totalIndexed": sum(1 for d in docs if d.status == "indexed"),
            "totalFailed": sum(1 for d in docs if d.status == "failed"),
            "totalVerifiedCitations": len(citations_count),
            "classifications": [
                {
                    "documentId": str(d.id),
                    "documentName": d.title,
                    "classification": doc_profiles[str(d.id)]["classification"],
                    "topics": doc_profiles[str(d.id)]["topics"],
                    "status": d.status,
                }
                for d in docs
            ],
            "relationships": relationships[:25],
            "duplicates": duplicates[:10],
        }


document_intelligence_service = DocumentIntelligenceService()

