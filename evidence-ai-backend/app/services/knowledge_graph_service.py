import re
from collections import defaultdict
from typing import Any, Dict, List, Optional, Set, Tuple

import networkx as nx
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.exceptions import ForbiddenException, NotFoundException
from app.core.logging import logger
from app.models.document import Document
from app.models.document_chunk import DocumentChunk
from app.models.knowledge_graph import KGEntity, KGRelationship


class KnowledgeGraphService:
    """
    Document-Aware Knowledge Graph RAG engine across all supported document formats.

    Core integrity guarantees:
    - Strictly scoped to `user_id` (and `document_ids` during single/multi-doc queries).
    - Prevents unsupported relationships: directional edges are emitted ONLY when both
      entities and an explicit relation cue occur within the exact same sentence/row.
    - Preserves exact source `document_id`, `page_number`, `chunk_id`, and verbatim
      `evidence_snippet` on every entity and relationship.
    - Connects identical normalized entities across user-owned documents via explicit
      `same_entity_across_docs` edges.
    """

    STOPWORDS: Set[str] = {
        "the", "and", "for", "that", "this", "with", "from", "are", "was", "were",
        "been", "have", "has", "had", "not", "but", "what", "which", "when", "where",
        "who", "will", "can", "could", "should", "would", "into", "about", "their",
        "there", "these", "those", "also", "such", "more", "most", "other", "some",
        "than", "then", "them", "they", "its", "over", "under", "between", "using",
        "used", "use", "page", "slide", "sheet", "table", "chart", "figure", "row",
        "rows", "headers", "records", "workbook", "document", "section", "overview",
        "summary", "introduction", "conclusion", "notes", "pdf", "docx", "doc",
        "xlsx", "xls", "pptx", "ppt", "txt", "csv", "http", "https", "www", "com",
        "org", "net", "example", "here", "based", "data", "system", "information",
        "value", "values", "total", "average", "number", "column", "item", "items",
        "yes", "no", "true", "false", "all", "any", "new", "one", "two", "three",
    }

    KNOWN_TECH_TERMS: Set[str] = {
        "rdbms", "hadoop", "hdfs", "mapreduce", "spark", "hive", "postgresql",
        "postgres", "pgvector", "mysql", "oracle", "mongodb", "redis", "docker",
        "kubernetes", "fastapi", "react", "vite", "python", "javascript", "sql",
        "nosql", "oltp", "olap", "acid", "mvcc", "hnsw", "bm25", "rrf", "rag",
        "llm", "onnx", "nli", "embeddings", "embedding", "cross-encoder", "jwt",
        "otp", "api", "rest", "json", "alembic", "nginx", "pandas", "numpy",
        "elasticsearch", "kafka", "airflow", "pytorch", "tensorflow", "gemini",
        "transformers", "deberta", "minilm", "e5", "cosine", "vector", "vectors",
    }

    # Explicit sentence-level relation patterns (never invent unsupported cross-chunk edges)
    RELATION_PATTERNS: List[Tuple[str, re.Pattern]] = [
        ("contradicts", re.compile(r"\b(?:contradicts?|conflicts?\s+with|opposes?|disagrees?\s+with|incompatible\s+with)\b", re.IGNORECASE)),
        ("replaces", re.compile(r"\b(?:replaces?|supersedes?|migrates?\s+to|transitions?\s+to|replaces?\s+with)\b", re.IGNORECASE)),
        ("compares_to", re.compile(r"\b(?:versus|vs\.?|compared\s+(?:to|with)|differs?\s+from|unlike|whereas|in\s+contrast\s+to)\b", re.IGNORECASE)),
        ("integrates_with", re.compile(r"\b(?:integrates?\s+with|combines?\s+with|connects?\s+to|paired\s+with|merged?\s+with|works?\s+with|fused?\s+with)\b", re.IGNORECASE)),
        ("requires", re.compile(r"\b(?:requires?|depends?\s+on|needs?|demands?|mandates?|relies?\s+on)\b", re.IGNORECASE)),
        ("part_of", re.compile(r"\b(?:is\s+part\s+of|component\s+of|module\s+of|belongs?\s+to|includes?|contains?|consists?\s+of)\b", re.IGNORECASE)),
        ("uses", re.compile(r"\b(?:uses?|utilizes?|leverages?|employs?|built\s+(?:with|on)|powered\s+by|runs?\s+on|stores?\s+.*?\s+in)\b", re.IGNORECASE)),
        ("produces", re.compile(r"\b(?:produces?|generates?|returns?|outputs?|creates?|delivers?|provides?|maintains?|guarantees?|enforces?)\b", re.IGNORECASE)),
        ("supports", re.compile(r"\b(?:supports?|enables?|improves?|enhances?|validates?|verifies?|ensures?|accelerates?)\b", re.IGNORECASE)),
        ("defines", re.compile(r"\b(?:is\s+(?:a|an|the)|refers?\s+to|stands?\s+for|means?|is\s+defined\s+as)\b", re.IGNORECASE)),
    ]

    ORG_SUFFIXES = ("university", "institute", "corp", "inc", "ltd", "llc", "lab", "labs", "bank", "foundation", "company", "technologies")
    SYS_SUFFIXES = ("database", "system", "engine", "platform", "framework", "architecture", "server", "service", "index", "pipeline", "model", "protocol", "network")

    @classmethod
    def normalize_label(cls, text: str) -> str:
        if not text:
            return ""
        # Preserve Devanagari characters alongside ASCII letters/digits/hyphens
        cleaned = re.sub(r"[^\w\u0900-\u097F\- ]+", " ", text, flags=re.UNICODE)
        cleaned = re.sub(r"\s+", " ", cleaned).strip().lower()
        return cleaned[:120]

    @classmethod
    def _classify_entity(cls, label: str, raw_kind: str) -> str:
        if raw_kind in ("METRIC", "PERSON", "ORG"):
            return raw_kind
        norm = cls.normalize_label(label)
        words = norm.split()
        if norm in cls.KNOWN_TECH_TERMS:
            return "SYSTEM"
        if words and words[-1] in cls.ORG_SUFFIXES:
            return "ORG"
        if words and words[-1] in cls.SYS_SUFFIXES:
            return "SYSTEM"
        if re.fullmatch(r"[A-Z]{2,}[A-Z0-9\-]{0,8}", label.strip()):
            return "SYSTEM"
        return "CONCEPT"

    @classmethod
    def _is_valid_entity(cls, label: str) -> bool:
        norm = cls.normalize_label(label)
        if not norm or len(norm) < 2:
            return False
        if norm in cls.STOPWORDS:
            return False
        tokens = norm.split()
        if len(tokens) > 5:
            return False
        if all(t in cls.STOPWORDS or len(t) <= 1 for t in tokens):
            return False
        if re.fullmatch(r"\d+", norm):
            return False
        # Skip boilerplate markdown table labels
        if norm.startswith(("row ", "column ", "table ", "page ", "slide ", "sheet ", "headers")):
            return False
        return True

    @classmethod
    def _extract_entities_from_text(cls, text: str) -> List[Tuple[str, str]]:
        """Extract deduplicated (label, entity_type) candidates from a sentence or chunk."""
        candidates: List[Tuple[str, str]] = []
        seen_norms: Set[str] = set()

        def _add(lbl: str, kind: str = "CONCEPT") -> None:
            clean = lbl.strip(" .,:;()[]{}\"'`•-*")
            if not cls._is_valid_entity(clean):
                return
            norm = cls.normalize_label(clean)
            if norm in seen_norms:
                return
            seen_norms.add(norm)
            candidates.append((clean[:120], cls._classify_entity(clean, kind)))

        # 1. Explicit person honorifics (conservative)
        for m in re.finditer(r"\b(?:Dr|Prof|Mr|Ms|Mrs)\.\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2})", text):
            _add(m.group(1), "PERSON")

        # 2. Quantitative metrics (%, currency, latencies, dimensions)
        for m in re.finditer(r"(?:\$|₹|€)\s?\d[\d,]*(?:\.\d+)?|\b\d+(?:\.\d+)?%|\b\d+(?:\.\d+)?\s*(?:ms|sec|seconds|GB|MB|TB|KB|dim|d)\b", text):
            _add(m.group(0), "METRIC")

        # 3. Technical acronyms (RDBMS, ACID, BM25, RRF, HNSW, OLTP, API, ...)
        for m in re.finditer(r"\b[A-Z]{2,}[A-Z0-9\-]{0,10}\b", text):
            tok = m.group(0)
            if tok.lower() not in cls.STOPWORDS:
                _add(tok, "SYSTEM")

        # 4. Known domain/tech terms (case-insensitive)
        for m in re.finditer(r"\b([A-Za-z][A-Za-z0-9\-]{1,24})\b", text):
            tok = m.group(1)
            if tok.lower() in cls.KNOWN_TECH_TERMS:
                _add(tok, "SYSTEM")

        # 5. Multi-word TitleCase domain phrases (max 3 words)
        for m in re.finditer(r"\b([A-Z][a-zA-Z0-9\-]+(?:\s+[A-Z][a-zA-Z0-9\-]+){1,2})\b", text):
            phrase = m.group(1).strip()
            first = phrase.split()[0].lower()
            if first not in cls.STOPWORDS:
                _add(phrase, "CONCEPT")

        # 6. Definition head terms ("Term: definition" or "### Heading")
        for line in text.splitlines():
            h_match = re.match(r"^#{1,4}\s+(.{3,55})$", line.strip())
            if h_match:
                _add(h_match.group(1), "CONCEPT")
            def_match = re.match(r"^(?:[\-\*•]\s*)?\*\*([A-Za-z0-9\-\s]{2,40})\*\*[:\s]", line.strip())
            if def_match:
                _add(def_match.group(1), "CONCEPT")

        return candidates

    @classmethod
    def _split_sentences(cls, text: str) -> List[str]:
        parts = re.split(r"(?<=[.!?।])\s+|\n+", text or "")
        out = []
        for p in parts:
            clean = " ".join(p.split()).strip()
            if len(clean) >= 12:
                out.append(clean)
        return out

    @classmethod
    def _extract_relations_from_sentence(
        cls,
        sentence: str,
        sentence_entities: List[Tuple[str, str, str]],
    ) -> List[Tuple[str, str, str, float, str]]:
        """
        Extract ONLY evidence-grounded directional edges inside one sentence.
        Each item: (source_norm, target_norm, rel_type, confidence, verbatim_snippet).
        """
        if len(sentence_entities) < 2:
            return []

        s_low = sentence.lower()
        # Sort entities by their first character offset in the sentence
        positioned = []
        for label, norm, _ in sentence_entities:
            idx = s_low.find(norm)
            if idx < 0:
                idx = s_low.find(label.lower())
            if idx >= 0:
                positioned.append((idx, idx + len(norm), norm, label))
        positioned.sort(key=lambda x: x[0])

        if len(positioned) < 2:
            return []

        edges: List[Tuple[str, str, str, float, str]] = []
        seen_pairs: Set[Tuple[str, str, str]] = set()
        snippet = sentence[:360]

        for i in range(len(positioned)):
            _, s_end, src_norm, _ = positioned[i]
            for j in range(i + 1, min(len(positioned), i + 5)):
                t_start, _, tgt_norm, _ = positioned[j]
                if src_norm == tgt_norm or t_start < s_end:
                    continue
                between = sentence[s_end:t_start]
                if not between or len(between) > 120:
                    continue

                matched_rel = None
                conf = 0.78
                for rel_type, pat in cls.RELATION_PATTERNS:
                    if pat.search(between):
                        matched_rel = rel_type
                        conf = 0.90 if rel_type in ("contradicts", "defines", "replaces", "compares_to") else 0.82
                        break

                if matched_rel:
                    key = (src_norm, tgt_norm, matched_rel)
                    if key not in seen_pairs:
                        seen_pairs.add(key)
                        edges.append((src_norm, tgt_norm, matched_rel, conf, snippet))

        return edges

    @classmethod
    def build_for_document(
        cls,
        db: Session,
        user_id: str,
        document_id: str,
        link_cross_doc: bool = True,
        max_entities: int = 80,
    ) -> Dict[str, Any]:
        """Extract and persist document-scoped entities & evidence-backed relationships."""
        doc = db.get(Document, document_id)
        if not doc or doc.user_id != user_id:
            raise NotFoundException(f"Document '{document_id}' not found for user")

        chunks = list(
            db.scalars(
                select(DocumentChunk)
                .where(DocumentChunk.document_id == document_id, DocumentChunk.user_id == user_id)
                .order_by(DocumentChunk.chunk_index)
            ).all()
        )

        # Idempotent clean rebuild for this document only (cascades remove its intra-doc edges & cross-doc links)
        db.execute(
            delete(KGRelationship).where(
                KGRelationship.user_id == user_id,
                KGRelationship.document_id == document_id,
            )
        )
        old_entity_ids = list(
            db.scalars(
                select(KGEntity.id).where(
                    KGEntity.user_id == user_id,
                    KGEntity.document_id == document_id,
                )
            ).all()
        )
        if old_entity_ids:
            db.execute(
                delete(KGRelationship).where(
                    KGRelationship.user_id == user_id,
                    (KGRelationship.source_entity_id.in_(old_entity_ids))
                    | (KGRelationship.target_entity_id.in_(old_entity_ids)),
                )
            )
        db.execute(
            delete(KGEntity).where(
                KGEntity.user_id == user_id,
                KGEntity.document_id == document_id,
            )
        )
        db.flush()

        type_priority = {"SYSTEM": 5, "ORG": 4, "PERSON": 4, "METRIC": 3, "CONCEPT": 2}
        aggregated: Dict[str, Dict[str, Any]] = {}
        raw_edges: List[Tuple[str, str, str, float, str, Optional[int], Optional[str]]] = []

        for chunk in chunks:
            content = chunk.content or ""
            page_num = chunk.page_number
            chunk_id = str(chunk.id)
            meta = chunk.metadata_json if isinstance(chunk.metadata_json, dict) else {}

            # Add table headers/sheet names as structured concepts
            if meta.get("is_table") and meta.get("sheet_name"):
                sh = str(meta["sheet_name"]).strip()
                if cls._is_valid_entity(sh):
                    norm = cls.normalize_label(sh)
                    aggregated.setdefault(norm, {
                        "label": sh[:120],
                        "normalized_label": norm,
                        "entity_type": "CONCEPT",
                        "page_number": page_num,
                        "chunk_id": chunk_id,
                        "evidence_snippet": f"Worksheet: {sh}"[:300],
                        "frequency": 0,
                        "mentions": [],
                    })
                    aggregated[norm]["frequency"] += 1

            for sentence in cls._split_sentences(content):
                ents = cls._extract_entities_from_text(sentence)
                sent_triplets: List[Tuple[str, str, str]] = []
                for lbl, etype in ents:
                    norm = cls.normalize_label(lbl)
                    if not norm:
                        continue
                    sent_triplets.append((lbl, norm, etype))
                    if norm not in aggregated:
                        aggregated[norm] = {
                            "label": lbl,
                            "normalized_label": norm,
                            "entity_type": etype,
                            "page_number": page_num,
                            "chunk_id": chunk_id,
                            "evidence_snippet": sentence[:320],
                            "frequency": 1,
                            "mentions": [{
                                "documentId": str(doc.id),
                                "documentName": doc.title,
                                "pageNumber": page_num,
                                "chunkId": chunk_id,
                                "snippet": sentence[:220],
                            }],
                        }
                    else:
                        entry = aggregated[norm]
                        entry["frequency"] += 1
                        if type_priority.get(etype, 0) > type_priority.get(entry["entity_type"], 0):
                            entry["entity_type"] = etype
                            entry["label"] = lbl
                        if len(entry["mentions"]) < 8 and not any(
                            m["chunkId"] == chunk_id for m in entry["mentions"]
                        ):
                            entry["mentions"].append({
                                "documentId": str(doc.id),
                                "documentName": doc.title,
                                "pageNumber": page_num,
                                "chunkId": chunk_id,
                                "snippet": sentence[:220],
                            })

                sent_edges = cls._extract_relations_from_sentence(sentence, sent_triplets)
                for sn, tn, rtype, conf, snip in sent_edges:
                    raw_edges.append((sn, tn, rtype, conf, snip, page_num, chunk_id))

        ranked = sorted(
            aggregated.values(),
            key=lambda x: (type_priority.get(x["entity_type"], 0), x["frequency"], len(x["mentions"])),
            reverse=True,
        )[:max_entities]
        kept_norms = {e["normalized_label"] for e in ranked}

        entity_objs: Dict[str, KGEntity] = {}
        for entry in ranked:
            obj = KGEntity(
                user_id=user_id,
                document_id=str(doc.id),
                chunk_id=entry["chunk_id"],
                label=entry["label"][:255],
                normalized_label=entry["normalized_label"][:255],
                entity_type=entry["entity_type"],
                page_number=entry["page_number"],
                evidence_snippet=entry["evidence_snippet"],
                frequency=entry["frequency"],
                source_mentions_json=entry["mentions"],
            )
            db.add(obj)
            entity_objs[entry["normalized_label"]] = obj

        db.flush()

        edge_seen: Set[Tuple[str, str, str]] = set()
        persisted_rels = 0
        for sn, tn, rtype, conf, snip, page_num, chunk_id in raw_edges:
            if sn not in kept_norms or tn not in kept_norms or sn == tn:
                continue
            key = (sn, tn, rtype)
            if key in edge_seen:
                continue
            edge_seen.add(key)
            db.add(
                KGRelationship(
                    user_id=user_id,
                    document_id=str(doc.id),
                    source_entity_id=entity_objs[sn].id,
                    target_entity_id=entity_objs[tn].id,
                    chunk_id=chunk_id,
                    relationship_type=rtype,
                    page_number=page_num,
                    evidence_snippet=snip,
                    confidence=conf,
                    verified_by_evidence=True,
                    is_cross_document=False,
                )
            )
            persisted_rels += 1

        db.commit()
        cross_links = 0
        if link_cross_doc:
            cross_links = cls.link_cross_document_entities(db, user_id)

        logger.info(
            f"KG built for doc={doc.id}: {len(entity_objs)} entities, "
            f"{persisted_rels} intra-doc edges, {cross_links} cross-doc links"
        )
        return {
            "documentId": str(doc.id),
            "entitiesCreated": len(entity_objs),
            "relationshipsCreated": persisted_rels,
            "crossDocumentLinks": cross_links,
        }

    @classmethod
    def link_cross_document_entities(cls, db: Session, user_id: str) -> int:
        """Connect identical normalized entities across distinct documents owned by the same user."""
        db.execute(
            delete(KGRelationship).where(
                KGRelationship.user_id == user_id,
                KGRelationship.is_cross_document.is_(True),
            )
        )
        db.flush()

        entities = list(
            db.scalars(
                select(KGEntity).where(KGEntity.user_id == user_id)
            ).all()
        )
        docs = {
            str(d.id): d.title
            for d in db.scalars(select(Document).where(Document.user_id == user_id)).all()
        }

        by_norm: Dict[str, List[KGEntity]] = defaultdict(list)
        for ent in entities:
            norm = (ent.normalized_label or "").strip().lower()
            if len(norm) >= 3 and norm not in cls.STOPWORDS:
                by_norm[norm].append(ent)

        created = 0
        for norm, group in by_norm.items():
            # Keep only distinct documents
            unique_by_doc: Dict[str, KGEntity] = {}
            for ent in group:
                if ent.document_id not in unique_by_doc:
                    unique_by_doc[ent.document_id] = ent
            doc_ents = list(unique_by_doc.values())
            if len(doc_ents) < 2:
                continue

            # Link up to 6 documents pairwise cleanly (star-chain prevents O(N^2) explosion)
            anchor = doc_ents[0]
            anchor_title = docs.get(anchor.document_id, "Document")
            for other in doc_ents[1:8]:
                other_title = docs.get(other.document_id, "Document")
                snippet = (
                    f"Shared entity '{anchor.label}' appears in '{anchor_title}' "
                    f"(p.{anchor.page_number or 1}) and '{other_title}' (p.{other.page_number or 1})."
                )
                db.add(
                    KGRelationship(
                        user_id=user_id,
                        document_id=None,
                        source_entity_id=anchor.id,
                        target_entity_id=other.id,
                        chunk_id=anchor.chunk_id,
                        relationship_type="same_entity_across_docs",
                        page_number=anchor.page_number,
                        evidence_snippet=snippet[:360],
                        confidence=0.95,
                        verified_by_evidence=True,
                        is_cross_document=True,
                    )
                )
                created += 1

        db.commit()
        return created

    @classmethod
    def rebuild_for_user(cls, db: Session, user_id: str, document_id: Optional[str] = None) -> Dict[str, Any]:
        if document_id:
            doc = db.get(Document, document_id)
            if not doc:
                raise NotFoundException(f"Document '{document_id}' not found")
            if doc.user_id != user_id:
                raise ForbiddenException("Access denied to this document")
            return cls.build_for_document(db, user_id, document_id, link_cross_doc=True)

        docs = list(
            db.scalars(
                select(Document).where(
                    Document.user_id == user_id,
                    Document.status == "indexed",
                )
            ).all()
        )
        total_entities = 0
        total_rels = 0
        for d in docs:
            res = cls.build_for_document(db, user_id, str(d.id), link_cross_doc=False)
            total_entities += res["entitiesCreated"]
            total_rels += res["relationshipsCreated"]
        cross_links = cls.link_cross_document_entities(db, user_id)
        return {
            "documentsProcessed": len(docs),
            "entitiesCreated": total_entities,
            "relationshipsCreated": total_rels,
            "crossDocumentLinks": cross_links,
        }

    @classmethod
    def get_graph(
        cls,
        db: Session,
        user_id: str,
        document_ids: Optional[List[str]] = None,
        entity_type: Optional[str] = None,
        search: Optional[str] = None,
        limit_nodes: int = 120,
    ) -> Dict[str, Any]:
        """Serialize authorized knowledge graph nodes, edges, cross-doc links, and stats."""
        doc_stmt = select(Document).where(Document.user_id == user_id)
        user_docs = list(db.scalars(doc_stmt).all())
        doc_titles = {str(d.id): d.title for d in user_docs}

        ent_stmt = select(KGEntity).where(KGEntity.user_id == user_id)
        if document_ids:
            clean_ids = [d for d in document_ids if d and d != "all"]
            if clean_ids:
                for cid in clean_ids:
                    if cid not in doc_titles:
                        raise ForbiddenException("Access denied to one or more requested documents")
                ent_stmt = ent_stmt.where(KGEntity.document_id.in_(clean_ids))
        entities = list(db.scalars(ent_stmt).all())

        q_low = (search or "").strip().lower()
        t_up = (entity_type or "").strip().upper()
        filtered_entities = []
        for e in entities:
            if t_up and t_up != "ALL" and e.entity_type.upper() != t_up:
                continue
            if q_low and q_low not in e.label.lower() and q_low not in (e.evidence_snippet or "").lower():
                continue
            filtered_entities.append(e)

        filtered_entities.sort(key=lambda x: (x.frequency, len(x.source_mentions_json or [])), reverse=True)
        filtered_entities = filtered_entities[:limit_nodes]
        kept_ids = {str(e.id) for e in filtered_entities}

        rel_stmt = select(KGRelationship).where(KGRelationship.user_id == user_id)
        rels = [
            r for r in db.scalars(rel_stmt).all()
            if str(r.source_entity_id) in kept_ids and str(r.target_entity_id) in kept_ids
        ]

        nodes_out = [
            {
                "id": str(e.id),
                "label": e.label,
                "normalizedLabel": e.normalized_label,
                "entityType": e.entity_type,
                "documentId": str(e.document_id),
                "documentName": doc_titles.get(str(e.document_id), "Document"),
                "pageNumber": e.page_number,
                "chunkId": str(e.chunk_id) if e.chunk_id else None,
                "evidenceSnippet": e.evidence_snippet,
                "frequency": e.frequency,
                "mentions": e.source_mentions_json or [],
            }
            for e in filtered_entities
        ]

        edges_out = [
            {
                "id": str(r.id),
                "source": str(r.source_entity_id),
                "target": str(r.target_entity_id),
                "relationship": r.relationship_type,
                "documentId": str(r.document_id) if r.document_id else None,
                "documentName": doc_titles.get(str(r.document_id), "Cross-Document") if r.document_id else "Cross-Document",
                "pageNumber": r.page_number,
                "chunkId": str(r.chunk_id) if r.chunk_id else None,
                "evidenceSnippet": r.evidence_snippet,
                "confidence": round(float(r.confidence), 2),
                "verifiedByEvidence": bool(r.verified_by_evidence),
                "isCrossDocument": bool(r.is_cross_document),
            }
            for r in rels
        ]

        type_counts = defaultdict(int)
        for n in nodes_out:
            type_counts[n["entityType"]] += 1

        cross_doc_count = sum(1 for e in edges_out if e["isCrossDocument"])
        return {
            "nodes": nodes_out,
            "edges": edges_out,
            "stats": {
                "entityCount": len(nodes_out),
                "relationshipCount": len(edges_out),
                "crossDocumentLinkCount": cross_doc_count,
                "typeCounts": dict(type_counts),
                "documentCount": len({n["documentId"] for n in nodes_out}),
            },
        }

    @classmethod
    def get_related_context(
        cls,
        db: Session,
        user_id: str,
        query: str,
        document_ids: Optional[List[str]] = None,
        max_hops: int = 2,
        max_chunks: int = 6,
    ) -> Dict[str, Any]:
        """
        Relationship-based graph retrieval strictly confined to authorized user documents.
        Uses NetworkX shortest-path BFS up to `max_hops` from query-matching entities.
        """
        empty = {
            "matchedEntities": [],
            "relatedEntities": [],
            "relationshipPaths": [],
            "relatedChunkIds": [],
            "crossDocLinks": [],
        }
        tokens = [
            t.lower()
            for t in re.findall(r"[\w\u0900-\u097F\-]{2,}", query or "", flags=re.UNICODE)
            if t.lower() not in cls.STOPWORDS
        ]
        if not tokens:
            return empty

        ent_stmt = select(KGEntity).where(KGEntity.user_id == user_id)
        allowed_docs: Optional[Set[str]] = None
        if document_ids:
            clean_ids = [str(d) for d in document_ids if d and d != "all"]
            if clean_ids:
                allowed_docs = set(clean_ids)
                ent_stmt = ent_stmt.where(KGEntity.document_id.in_(clean_ids))

        entities = list(db.scalars(ent_stmt).all())
        if not entities:
            return empty

        ent_by_id = {str(e.id): e for e in entities}
        rel_stmt = select(KGRelationship).where(KGRelationship.user_id == user_id)
        rels = list(db.scalars(rel_stmt).all())

        G = nx.Graph()
        for e in entities:
            G.add_node(str(e.id), label=e.label, norm=e.normalized_label, doc_id=str(e.document_id))

        for r in rels:
            s_id, t_id = str(r.source_entity_id), str(r.target_entity_id)
            if s_id in ent_by_id and t_id in ent_by_id:
                G.add_edge(
                    s_id,
                    t_id,
                    relationship=r.relationship_type,
                    snippet=r.evidence_snippet,
                    is_cross_doc=bool(r.is_cross_document),
                    chunk_id=str(r.chunk_id) if r.chunk_id else None,
                    page_number=r.page_number,
                )

        # Match seed entities from query tokens
        seeds: List[str] = []
        for e in entities:
            norm = (e.normalized_label or "").lower()
            if any(tok == norm or (len(tok) >= 3 and tok in norm) or (len(norm) >= 3 and norm in tok) for tok in tokens):
                seeds.append(str(e.id))
        if not seeds:
            return empty

        visited: Set[str] = set(seeds)
        paths_out: List[Dict[str, Any]] = []
        cross_doc_links: List[Dict[str, Any]] = []
        chunk_ids: List[str] = []

        for seed_id in seeds[:8]:
            lengths = nx.single_source_shortest_path_length(G, seed_id, cutoff=max_hops)
            for nb_id, dist in lengths.items():
                if dist == 0:
                    continue
                visited.add(nb_id)
                nb_ent = ent_by_id[nb_id]
                if nb_ent.chunk_id and str(nb_ent.chunk_id) not in chunk_ids:
                    if not allowed_docs or str(nb_ent.document_id) in allowed_docs:
                        chunk_ids.append(str(nb_ent.chunk_id))
                edge_data = G.get_edge_data(seed_id, nb_id)
                if edge_data and len(paths_out) < 12:
                    path_entry = {
                        "source": ent_by_id[seed_id].label,
                        "relationship": edge_data.get("relationship"),
                        "target": nb_ent.label,
                        "evidenceSnippet": edge_data.get("snippet"),
                        "pageNumber": edge_data.get("page_number"),
                        "isCrossDocument": edge_data.get("is_cross_doc", False),
                    }
                    paths_out.append(path_entry)
                    if edge_data.get("is_cross_doc"):
                        cross_doc_links.append(path_entry)
                    if edge_data.get("chunk_id") and edge_data["chunk_id"] not in chunk_ids:
                        chunk_ids.append(edge_data["chunk_id"])

        for sid in seeds:
            sc = ent_by_id[sid].chunk_id
            if sc and str(sc) not in chunk_ids:
                chunk_ids.append(str(sc))

        return {
            "matchedEntities": [ent_by_id[s].label for s in seeds[:10]],
            "relatedEntities": [ent_by_id[nid].label for nid in visited if nid not in seeds][:15],
            "relationshipPaths": paths_out,
            "relatedChunkIds": chunk_ids[:max_chunks],
            "crossDocLinks": cross_doc_links[:8],
        }


knowledge_graph_service = KnowledgeGraphService()

