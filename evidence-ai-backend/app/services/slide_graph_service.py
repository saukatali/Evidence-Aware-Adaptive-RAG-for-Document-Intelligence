import re
from collections import defaultdict
from typing import Any, Dict, List, Optional, Tuple
from sqlalchemy import select, delete
from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundException, ForbiddenException
from app.core.logging import logger
from app.models.document import Document
from app.models.presentation import (
    PresentationSlide,
    SlideElement,
    SlideConcept,
    SlideConceptEdge,
)


class SlideGraphService:
    """
    SAGE-RAG Genuine Slide-Level Concept & Relationship Knowledge Graph.

    Unlike corpus-level document cosine similarity graphs, this extracts concepts
    (main_topic, subtopic, technical_concept, entity, definition) and typed
    inter-concept relationships directly from individual slides, tables, charts,
    diagrams, and speaker notes, mapping every concept node and edge back to its
    originating slide number and element reference.
    """

    STOPWORDS = {
        "the", "and", "for", "that", "this", "with", "from", "are", "was", "were",
        "been", "have", "has", "had", "not", "but", "what", "which", "when", "where",
        "who", "will", "can", "could", "should", "would", "into", "about", "their",
        "there", "these", "those", "also", "such", "more", "most", "other", "some",
        "than", "then", "them", "they", "its", "over", "under", "between", "using",
        "used", "use", "slide", "overview", "summary", "introduction", "agenda",
        "conclusion", "next", "steps", "page", "table", "chart", "figure", "notes",
    }

    @classmethod
    def _normalize_label(cls, text: str) -> str:
        cleaned = re.sub(r"\s+", " ", re.sub(r"[^a-zA-Z0-9\-\s]", " ", text)).strip().lower()
        return cleaned[:120]

    @classmethod
    def _extract_slide_candidates(
        cls,
        slide_num: int,
        slide_title: str,
        elements: List[Dict[str, Any]],
    ) -> Tuple[List[Dict[str, Any]], List[Tuple[str, str, str, int, str]]]:
        """Extract typed concepts and explicit intra-slide relationships from a single slide."""
        concepts: List[Dict[str, Any]] = []
        raw_edges: List[Tuple[str, str, str, int, str]] = []

        clean_title = (slide_title or f"Slide {slide_num}").strip()
        is_generic_title = clean_title.lower().startswith("slide ")
        main_topic_label = "" if is_generic_title else clean_title

        if main_topic_label and len(main_topic_label) >= 3:
            concepts.append({
                "label": main_topic_label[:120],
                "concept_type": "main_topic",
                "definition": None,
                "slide_number": slide_num,
                "element_key": elements[0]["element_key"] if elements else f"s{slide_num}-title",
                "element_type": "title",
                "snippet": main_topic_label[:200],
            })

        for el in elements:
            el_type = el.get("element_type", "text_block")
            el_key = el.get("element_key", f"s{slide_num}-el")
            txt = (el.get("text_content") or "").strip()
            struct = el.get("structured_json") or {}
            if not txt:
                continue

            # 1. Diagram sequential flows -> flows_to edges + technical concepts
            diag_nodes = struct.get("diagram_nodes") if isinstance(struct, dict) else None
            if el_type == "diagram" and isinstance(diag_nodes, list) and len(diag_nodes) >= 2:
                clean_nodes = [n.strip() for n in diag_nodes if n and len(n.strip()) >= 2]
                for node_lbl in clean_nodes:
                    concepts.append({
                        "label": node_lbl[:100],
                        "concept_type": "technical_concept",
                        "definition": None,
                        "slide_number": slide_num,
                        "element_key": el_key,
                        "element_type": "diagram",
                        "snippet": f"Diagram workflow step: {node_lbl}",
                    })
                for idx in range(len(clean_nodes) - 1):
                    raw_edges.append((
                        clean_nodes[idx][:100],
                        clean_nodes[idx + 1][:100],
                        "flows_to",
                        slide_num,
                        f"Slide {slide_num} diagram pipeline: {clean_nodes[idx]} -> {clean_nodes[idx + 1]}",
                    ))

            # 2. Explicit definitions ("Term: Definition" or "Term is defined as / refers to ...")
            for line in txt.splitlines():
                clean_line = re.sub(r"^[•\-\d.\s]+", "", line).strip()
                if not clean_line or len(clean_line) < 10:
                    continue

                def_match = re.match(
                    r"^([A-Z][A-Za-z0-9\-\s]{2,42}?)\s*(?::|—|\-\s+|is defined as|refers to|means)\s+(.{10,220})$",
                    clean_line,
                )
                if def_match:
                    term = def_match.group(1).strip()
                    defn = def_match.group(2).strip()
                    norm_term = cls._normalize_label(term)
                    if norm_term and norm_term not in cls.STOPWORDS and len(term.split()) <= 5:
                        concepts.append({
                            "label": term,
                            "concept_type": "definition",
                            "definition": defn,
                            "slide_number": slide_num,
                            "element_key": el_key,
                            "element_type": el_type,
                            "snippet": clean_line[:220],
                        })
                        if main_topic_label and cls._normalize_label(main_topic_label) != norm_term:
                            raw_edges.append((
                                main_topic_label[:120],
                                term,
                                "defines",
                                slide_num,
                                clean_line[:180],
                            ))

            # 3. Indented bullets -> subtopics
            bullets = struct.get("bullets") if isinstance(struct, dict) else None
            if isinstance(bullets, list):
                for b in bullets:
                    b_text = (b.get("text") or "").strip()
                    if not b_text:
                        continue
                    head_phrase = re.split(r"[:(\u2014\-]", b_text)[0].strip()
                    if 3 <= len(head_phrase) <= 65 and len(head_phrase.split()) <= 6:
                        norm_h = cls._normalize_label(head_phrase)
                        if norm_h and norm_h not in cls.STOPWORDS:
                            ctype = "subtopic" if b.get("level", 0) > 0 else "technical_concept"
                            concepts.append({
                                "label": head_phrase,
                                "concept_type": ctype,
                                "definition": b_text if b_text != head_phrase else None,
                                "slide_number": slide_num,
                                "element_key": el_key,
                                "element_type": el_type,
                                "snippet": b_text[:220],
                            })
                            if main_topic_label and cls._normalize_label(main_topic_label) != norm_h:
                                raw_edges.append((
                                    main_topic_label[:120],
                                    head_phrase,
                                    "contains_subtopic",
                                    slide_num,
                                    f"Slide {slide_num} links '{main_topic_label}' -> '{head_phrase}'",
                                ))

            # 4. Technical acronyms & multi-word TitleCase domain concepts
            acronyms = re.findall(r"\b[A-Z]{2,}[A-Z0-9\-]{0,10}\b", txt)
            for acr in acronyms:
                if acr.lower() not in cls.STOPWORDS and acr not in {"PPTX", "PDF", "DOCX", "CSV"}:
                    concepts.append({
                        "label": acr,
                        "concept_type": "entity",
                        "definition": None,
                        "slide_number": slide_num,
                        "element_key": el_key,
                        "element_type": el_type,
                        "snippet": txt[:180],
                    })

            phrases = re.findall(r"\b([A-Z][a-zA-Z0-9\-]+(?:\s+[A-Z][a-zA-Z0-9\-]+){1,2})\b", txt)
            for ph in phrases:
                norm_ph = cls._normalize_label(ph)
                first_tok = ph.split()[0].lower()
                if norm_ph and first_tok not in cls.STOPWORDS and len(ph) >= 5:
                    concepts.append({
                        "label": ph,
                        "concept_type": "technical_concept",
                        "definition": None,
                        "slide_number": slide_num,
                        "element_key": el_key,
                        "element_type": el_type,
                        "snippet": txt[:180],
                    })
                    if main_topic_label and cls._normalize_label(main_topic_label) != norm_ph:
                        raw_edges.append((
                            main_topic_label[:120],
                            ph,
                            "uses",
                            slide_num,
                            f"Slide {slide_num} references '{ph}' within '{main_topic_label}'",
                        ))

        return concepts, raw_edges

    @classmethod
    def build_and_persist_graph(
        cls,
        db: Session,
        user_id: str,
        document_id: str,
        slides_data: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        """Extract slide-level concept nodes and typed edges and persist into PostgreSQL."""
        # Clear previous graph for this document cleanly (idempotent rebuilds)
        db.execute(
            delete(SlideConceptEdge).where(
                SlideConceptEdge.document_id == document_id,
                SlideConceptEdge.user_id == user_id,
            )
        )
        db.execute(
            delete(SlideConcept).where(
                SlideConcept.document_id == document_id,
                SlideConcept.user_id == user_id,
            )
        )
        db.flush()

        aggregated: Dict[str, Dict[str, Any]] = {}
        raw_edges: List[Tuple[str, str, str, int, str]] = []
        slide_to_norms: Dict[int, List[str]] = defaultdict(list)

        type_priority = {
            "main_topic": 5,
            "definition": 4,
            "subtopic": 3,
            "technical_concept": 2,
            "entity": 1,
        }

        for slide in slides_data:
            s_num = int(slide.get("slide_number", 1))
            s_title = slide.get("title") or f"Slide {s_num}"
            elements = slide.get("elements", [])
            s_concepts, s_edges = cls._extract_slide_candidates(s_num, s_title, elements)
            raw_edges.extend(s_edges)

            for cand in s_concepts:
                norm = cls._normalize_label(cand["label"])
                if not norm or len(norm) < 2 or norm in cls.STOPWORDS:
                    continue

                if norm not in aggregated:
                    aggregated[norm] = {
                        "label": cand["label"],
                        "normalized_label": norm,
                        "concept_type": cand["concept_type"],
                        "definition": cand.get("definition"),
                        "primary_slide_number": s_num,
                        "slide_numbers": [s_num],
                        "source_elements": [{
                            "slideNumber": s_num,
                            "elementKey": cand["element_key"],
                            "elementType": cand["element_type"],
                            "snippet": cand["snippet"],
                        }],
                        "frequency": 1,
                    }
                else:
                    entry = aggregated[norm]
                    entry["frequency"] += 1
                    if s_num not in entry["slide_numbers"]:
                        entry["slide_numbers"].append(s_num)
                    if type_priority.get(cand["concept_type"], 0) > type_priority.get(entry["concept_type"], 0):
                        entry["concept_type"] = cand["concept_type"]
                        entry["label"] = cand["label"]
                    if cand.get("definition") and not entry.get("definition"):
                        entry["definition"] = cand["definition"]
                    if len(entry["source_elements"]) < 8:
                        entry["source_elements"].append({
                            "slideNumber": s_num,
                            "elementKey": cand["element_key"],
                            "elementType": cand["element_type"],
                            "snippet": cand["snippet"],
                        })

                if norm not in slide_to_norms[s_num]:
                    slide_to_norms[s_num].append(norm)

        # Keep top most informative concepts up to 60 per deck to keep graph crisp
        ranked_entries = sorted(
            aggregated.values(),
            key=lambda x: (type_priority.get(x["concept_type"], 0), x["frequency"], len(x["slide_numbers"])),
            reverse=True,
        )[:60]
        kept_norms = {e["normalized_label"] for e in ranked_entries}

        concept_objs: Dict[str, SlideConcept] = {}
        for entry in ranked_entries:
            obj = SlideConcept(
                document_id=document_id,
                user_id=user_id,
                label=entry["label"][:255],
                normalized_label=entry["normalized_label"][:255],
                concept_type=entry["concept_type"],
                definition=entry.get("definition"),
                primary_slide_number=entry["primary_slide_number"],
                slide_numbers_json=sorted(entry["slide_numbers"]),
                source_elements_json=entry["source_elements"],
                frequency=entry["frequency"],
            )
            db.add(obj)
            concept_objs[entry["normalized_label"]] = obj

        db.flush()

        # Persist explicit directional relationships first
        edge_seen = set()
        persisted_edges = 0
        for src_lbl, tgt_lbl, rel_type, s_num, snippet in raw_edges:
            sn = cls._normalize_label(src_lbl)
            tn = cls._normalize_label(tgt_lbl)
            if sn not in kept_norms or tn not in kept_norms or sn == tn:
                continue
            key = (sn, tn, rel_type, s_num)
            if key in edge_seen:
                continue
            edge_seen.add(key)
            edge = SlideConceptEdge(
                document_id=document_id,
                user_id=user_id,
                source_concept_id=concept_objs[sn].id,
                target_concept_id=concept_objs[tn].id,
                relationship_type=rel_type,
                evidence_slide_number=s_num,
                evidence_snippet=snippet[:300],
                weight=1.0,
            )
            db.add(edge)
            persisted_edges += 1

        # Add co-occurrence links on same slide so every slide forms a navigable subgraph
        for s_num, norms in slide_to_norms.items():
            filtered = [n for n in norms if n in kept_norms]
            if len(filtered) < 2:
                continue
            anchor = filtered[0]
            for other in filtered[1:6]:
                if anchor == other:
                    continue
                if any((anchor, other, rt, s_num) in edge_seen for rt in ("contains_subtopic", "defines", "uses", "flows_to", "co_occurs_on_slide")):
                    continue
                edge_seen.add((anchor, other, "co_occurs_on_slide", s_num))
                db.add(
                    SlideConceptEdge(
                        document_id=document_id,
                        user_id=user_id,
                        source_concept_id=concept_objs[anchor].id,
                        target_concept_id=concept_objs[other].id,
                        relationship_type="co_occurs_on_slide",
                        evidence_slide_number=s_num,
                        evidence_snippet=f"Both appear on Slide {s_num}",
                        weight=0.75,
                    )
                )
                persisted_edges += 1

        db.commit()
        logger.info(
            f"Built Slide Knowledge Graph for document {document_id}: "
            f"{len(concept_objs)} concepts, {persisted_edges} relationships"
        )
        return cls.get_presentation_graph(db, user_id, document_id)

    @classmethod
    def get_presentation_graph(
        cls,
        db: Session,
        user_id: str,
        document_id: str,
        slide_number: Optional[int] = None,
        search: Optional[str] = None,
    ) -> Dict[str, Any]:
        doc = db.get(Document, document_id)
        if not doc:
            raise NotFoundException(f"Document '{document_id}' not found")
        if doc.user_id != user_id:
            raise ForbiddenException("Access denied to this presentation graph")

        concepts = list(
            db.scalars(
                select(SlideConcept)
                .where(
                    SlideConcept.document_id == document_id,
                    SlideConcept.user_id == user_id,
                )
                .order_by(SlideConcept.primary_slide_number, SlideConcept.frequency.desc())
            ).all()
        )
        edges = list(
            db.scalars(
                select(SlideConceptEdge).where(
                    SlideConceptEdge.document_id == document_id,
                    SlideConceptEdge.user_id == user_id,
                )
            ).all()
        )

        # Optional filtering by slide or search query
        q_lower = (search or "").strip().lower()
        filtered_nodes = []
        kept_ids = set()
        for c in concepts:
            s_nums = c.slide_numbers_json if isinstance(c.slide_numbers_json, list) else [c.primary_slide_number]
            if slide_number is not None and slide_number not in s_nums:
                continue
            if q_lower and q_lower not in c.label.lower() and q_lower not in (c.definition or "").lower():
                continue
            kept_ids.add(str(c.id))
            filtered_nodes.append({
                "id": str(c.id),
                "label": c.label,
                "conceptType": c.concept_type,
                "definition": c.definition,
                "primarySlideNumber": c.primary_slide_number,
                "slideNumbers": s_nums,
                "frequency": c.frequency,
                "sourceElements": c.source_elements_json or [],
            })

        filtered_edges = []
        for e in edges:
            if str(e.source_concept_id) in kept_ids and str(e.target_concept_id) in kept_ids:
                filtered_edges.append({
                    "id": str(e.id),
                    "source": str(e.source_concept_id),
                    "target": str(e.target_concept_id),
                    "relationship": e.relationship_type,
                    "evidenceSlideNumber": e.evidence_slide_number,
                    "evidenceSnippet": e.evidence_snippet,
                    "weight": round(float(e.weight), 2),
                })

        type_counts = defaultdict(int)
        for n in filtered_nodes:
            type_counts[n["conceptType"]] += 1

        return {
            "documentId": str(doc.id),
            "presentationTitle": doc.title,
            "totalSlides": doc.total_pages,
            "nodes": filtered_nodes,
            "edges": filtered_edges,
            "stats": {
                "conceptCount": len(filtered_nodes),
                "relationshipCount": len(filtered_edges),
                "typeCounts": dict(type_counts),
            },
        }

    @classmethod
    def get_query_related_slides(
        cls,
        db: Session,
        user_id: str,
        document_ids: Optional[List[str]],
        query: str,
    ) -> List[int]:
        """Look up slide numbers connected via the Slide Knowledge Graph to tokens/entities in the query."""
        tokens = [
            t.lower()
            for t in re.findall(r"\b[a-zA-Z0-9\-]{3,}\b", query or "")
            if t.lower() not in cls.STOPWORDS
        ]
        if not tokens:
            return []

        stmt = select(SlideConcept).where(SlideConcept.user_id == user_id)
        if document_ids:
            stmt = stmt.where(SlideConcept.document_id.in_(document_ids))
        concepts = list(db.scalars(stmt).all())
        if not concepts:
            return []

        matched_ids = set()
        related_slides = set()
        for c in concepts:
            norm = (c.normalized_label or "").lower()
            if any(tok in norm or norm in tok for tok in tokens):
                matched_ids.add(c.id)
                for sn in (c.slide_numbers_json or []):
                    related_slides.add(int(sn))

        if matched_ids:
            edge_stmt = select(SlideConceptEdge).where(
                SlideConceptEdge.user_id == user_id,
            )
            if document_ids:
                edge_stmt = edge_stmt.where(SlideConceptEdge.document_id.in_(document_ids))
            edges = list(db.scalars(edge_stmt).all())
            by_id = {c.id: c for c in concepts}
            for e in edges:
                if e.source_concept_id in matched_ids and e.target_concept_id in by_id:
                    for sn in (by_id[e.target_concept_id].slide_numbers_json or []):
                        related_slides.add(int(sn))
                elif e.target_concept_id in matched_ids and e.source_concept_id in by_id:
                    for sn in (by_id[e.source_concept_id].slide_numbers_json or []):
                        related_slides.add(int(sn))

        return sorted(related_slides)


slide_graph_service = SlideGraphService()

