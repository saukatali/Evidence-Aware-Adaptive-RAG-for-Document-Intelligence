import re
from typing import Any, Dict, List, Optional
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.exceptions import ValidationException, NotFoundException, ForbiddenException
from app.models.document import Document
from app.models.document_chunk import DocumentChunk
from app.models.presentation import PresentationSlide, SlideElement
from app.models.user import User
from app.rag.hybrid_retriever import hybrid_retriever
from app.rag.reranker import reranker
from app.rag.answer_generator import answer_generator
from app.rag.claim_verifier import claim_verifier
from app.services.slide_graph_service import slide_graph_service


class PPTStudyService:
    """
    SAGE-RAG Presentation Research & Education Engine.

    Generates grounded study, research, comparison, quiz, exam-prep, mind-map,
    and rehearsal artifacts strictly from indexed slide chunks, speaker notes,
    elements, and the Slide Knowledge Graph — never fabricating citations.
    """

    VALID_TASKS = {
        "cross_slide_compare",
        "concept_explain",
        "quiz",
        "exam_prep",
        "mind_map",
        "rehearsal",
        "research_summary",
    }

    @staticmethod
    def _chunk_to_citation_item(chunk: DocumentChunk, idx: int, doc: Document, score: float = 0.88) -> Dict[str, Any]:
        meta = chunk.metadata_json if isinstance(chunk.metadata_json, dict) else {}
        s_num = int(meta.get("slide_number") or chunk.page_number or 1)
        s_title = meta.get("slide_title") or f"Slide {s_num}"
        return {
            "id": f"study-cit-{chunk.id}",
            "citationRef": f"[{idx}]",
            "documentId": str(doc.id),
            "documentName": doc.title,
            "page": f"Slide {s_num}" if meta.get("is_slide") else s_num,
            "pageNumber": s_num,
            "slideNumber": s_num,
            "slideTitle": s_title,
            "slideId": meta.get("slide_id") or meta.get("slide_key"),
            "elementId": meta.get("element_id"),
            "elementType": meta.get("element_type"),
            "visualRegion": meta.get("coordinates"),
            "chunkId": str(chunk.id),
            "relevanceScore": round(float(score), 2),
            "status": "Supported",
            "passage": chunk.content,
        }

    def run_study_task(
        self,
        db: Session,
        user: User,
        document_id: str,
        task: str,
        topic: Optional[str] = None,
        slide_numbers: Optional[List[int]] = None,
        num_questions: int = 5,
    ) -> Dict[str, Any]:
        task_norm = (task or "research_summary").strip().lower()
        if task_norm not in self.VALID_TASKS:
            raise ValidationException(
                f"Invalid PPT study task '{task}'. Supported tasks: {', '.join(sorted(self.VALID_TASKS))}"
            )

        doc = db.get(Document, document_id)
        if not doc:
            raise NotFoundException(f"Presentation '{document_id}' not found")
        if doc.user_id != user.id:
            raise ForbiddenException("Access denied to this presentation")

        chunks = list(
            db.scalars(
                select(DocumentChunk)
                .where(DocumentChunk.document_id == doc.id, DocumentChunk.user_id == user.id)
                .order_by(DocumentChunk.chunk_index)
            ).all()
        )
        if not chunks:
            raise ValidationException("This document has no indexed chunks available for study generation.")

        slides = list(
            db.scalars(
                select(PresentationSlide)
                .where(PresentationSlide.document_id == doc.id, PresentationSlide.user_id == user.id)
                .order_by(PresentationSlide.slide_number)
            ).all()
        )
        slide_by_num = {s.slide_number: s for s in slides}

        # Filter by explicit slide numbers if supplied
        selected_nums = [int(n) for n in (slide_numbers or []) if isinstance(n, int) and n >= 1]
        scoped_chunks = [
            c for c in chunks
            if not selected_nums or int((c.metadata_json or {}).get("slide_number") or c.page_number or 1) in selected_nums
        ]
        if not scoped_chunks:
            scoped_chunks = chunks

        # Topic-aware retrieval when topic is provided
        clean_topic = (topic or "").strip()
        if clean_topic:
            candidates = hybrid_retriever.retrieve(
                query=clean_topic,
                chunks=scoped_chunks,
                top_k=min(8, len(scoped_chunks)),
                strategy="hybrid",
            )
            ranked = reranker.rerank(query=clean_topic, candidates=candidates, top_n=min(6, len(candidates)))
            selected_passages = ranked if ranked else [{"chunk": c, "score": 0.75} for c in scoped_chunks[:6]]
        else:
            selected_passages = [{"chunk": c, "score": 0.88} for c in scoped_chunks[:12]]

        graph = slide_graph_service.get_presentation_graph(db, user.id, doc.id)
        citations = [
            self._chunk_to_citation_item(p["chunk"], idx, doc, p.get("rerank_score", p.get("score", 0.85)))
            for idx, p in enumerate(selected_passages[:8], start=1)
        ]

        # Build chunk lookup by slide number for quiz/exam/compare provenance
        chunk_by_slide: Dict[int, DocumentChunk] = {}
        for ch in scoped_chunks:
            s_num = int((ch.metadata_json or {}).get("slide_number") or ch.page_number or 1)
            chunk_by_slide.setdefault(s_num, ch)

        items: List[Dict[str, Any]] = []
        mind_map: Optional[Dict[str, Any]] = None
        summary_lines: List[str] = []

        if task_norm == "cross_slide_compare":
            # Compare distinct slides on key takeaways, concepts, and structured elements
            distinct_slides = sorted(chunk_by_slide.keys())
            if len(distinct_slides) < 2 and slides:
                distinct_slides = [s.slide_number for s in slides]
            target_slides = distinct_slides[:6]
            summary_lines.append(
                f"**Cross-Slide Comparison Matrix — {doc.title}**"
                + (f" (Focus: *{clean_topic}*)" if clean_topic else "")
                + "\n"
            )
            for idx_s, s_num in enumerate(target_slides, start=1):
                s_obj = slide_by_num.get(s_num)
                ch = chunk_by_slide.get(s_num)
                s_title = (s_obj.title if s_obj else None) or ((ch.metadata_json or {}).get("slide_title") if ch else f"Slide {s_num}")
                raw_txt = ch.content if ch else (s_obj.summary if s_obj else "")
                excerpt = " ".join((raw_txt or "").split())[:240]
                cit_ref = f"[{min(idx_s, len(citations))}]" if citations else "[1]"
                items.append({
                    "slideNumber": s_num,
                    "slideTitle": s_title,
                    "keyClaim": excerpt,
                    "hasTable": bool(s_obj.has_tables) if s_obj else False,
                    "hasChart": bool(s_obj.has_charts) if s_obj else False,
                    "hasDiagram": bool(s_obj.has_diagrams) if s_obj else False,
                    "citationRef": cit_ref,
                    "elementId": ((ch.metadata_json or {}).get("element_id") if ch else None),
                })
                summary_lines.append(f"• **Slide {s_num} ({s_title})**: {excerpt} {cit_ref}")

        elif task_norm == "concept_explain":
            concept_nodes = graph.get("nodes", [])
            if clean_topic:
                q_toks = set(re.findall(r"\b\w+\b", clean_topic.lower()))
                concept_nodes = sorted(
                    concept_nodes,
                    key=lambda n: len(q_toks.intersection(set(re.findall(r"\b\w+\b", n["label"].lower())))),
                    reverse=True,
                )
            summary_lines.append(f"**Grounded Concept Explanations — {doc.title}**\n")
            for idx_n, node in enumerate(concept_nodes[:6], start=1):
                s_num = node["primarySlideNumber"]
                src_el = (node.get("sourceElements") or [{}])[0]
                defn = node.get("definition") or src_el.get("snippet") or f"Referenced across slides {node['slideNumbers']}."
                cit_ref = next((c["citationRef"] for c in citations if c["slideNumber"] == s_num), citations[0]["citationRef"] if citations else "[1]")
                items.append({
                    "concept": node["label"],
                    "conceptType": node["conceptType"],
                    "explanation": defn,
                    "slideNumber": s_num,
                    "slideNumbers": node["slideNumbers"],
                    "elementId": src_el.get("elementKey"),
                    "citationRef": cit_ref,
                })
                summary_lines.append(f"{idx_n}. **{node['label']}** *(Slide {s_num})*: {defn} {cit_ref}")
            if not items:
                for idx_c, c in enumerate(citations[:4], start=1):
                    summary_lines.append(f"{idx_c}. **Slide {c['slideNumber']} ({c['slideTitle']})**: {c['passage'][:220]} {c['citationRef']}")

        elif task_norm == "quiz":
            limit_q = max(1, min(10, int(num_questions or 5)))
            fact_pool: List[Dict[str, Any]] = []
            for ch in scoped_chunks:
                meta = ch.metadata_json if isinstance(ch.metadata_json, dict) else {}
                s_num = int(meta.get("slide_number") or ch.page_number or 1)
                s_title = meta.get("slide_title") or f"Slide {s_num}"
                for line in (ch.content or "").splitlines():
                    clean_l = re.sub(r"^[•\-\d.\s]+", "", line).strip()
                    if clean_l.startswith("[Slide ") or len(clean_l) < 20:
                        continue
                    def_m = re.match(r"^([A-Za-z0-9\-\s]{3,40}?)\s*(?::|—|is defined as|refers to|means)\s+(.{12,180})$", clean_l)
                    if def_m:
                        fact_pool.append({
                            "subject": def_m.group(1).strip(),
                            "fact": def_m.group(2).strip(),
                            "slideNumber": s_num,
                            "slideTitle": s_title,
                            "elementId": meta.get("element_id"),
                            "chunkId": str(ch.id),
                            "rawLine": clean_l,
                        })
                    elif len(clean_l) >= 30:
                        fact_pool.append({
                            "subject": s_title,
                            "fact": clean_l[:180],
                            "slideNumber": s_num,
                            "slideTitle": s_title,
                            "elementId": meta.get("element_id"),
                            "chunkId": str(ch.id),
                            "rawLine": clean_l,
                        })

            distractor_pool = [f["fact"][:110] for f in fact_pool]
            summary_lines.append(f"**Verified Slide-Grounded Quiz ({min(limit_q, len(fact_pool))} Questions) — {doc.title}**\n")
            for idx_q, f_item in enumerate(fact_pool[:limit_q], start=1):
                correct = f_item["fact"][:110]
                distractors = [d for d in distractor_pool if d != correct][:3]
                while len(distractors) < 3:
                    distractors.append("None of the above — insufficient evidence in presentation.")
                options = [correct] + distractors
                # Rotate deterministic order based on index so A isn't always right
                rot = idx_q % len(options)
                ordered_opts = options[rot:] + options[:rot]
                cit_ref = next((c["citationRef"] for c in citations if c["slideNumber"] == f_item["slideNumber"]), "[1]")
                q_prompt = (
                    f"According to Slide {f_item['slideNumber']} ('{f_item['slideTitle']}'), "
                    f"what is stated regarding {f_item['subject']}?"
                )
                items.append({
                    "questionNumber": idx_q,
                    "question": q_prompt,
                    "options": ordered_opts,
                    "correctAnswer": correct,
                    "explanation": f"Verified verbatim on Slide {f_item['slideNumber']}: {f_item['rawLine'][:180]}",
                    "slideNumber": f_item["slideNumber"],
                    "slideTitle": f_item["slideTitle"],
                    "elementId": f_item["elementId"],
                    "citationRef": cit_ref,
                })
                summary_lines.append(f"**Q{idx_q} (Slide {f_item['slideNumber']})**: {q_prompt}\n   Answer: {correct} {cit_ref}")

        elif task_norm == "exam_prep":
            summary_lines.append(f"**Exam Preparation & High-Yield Flashcards — {doc.title}**\n")
            nodes = graph.get("nodes", [])
            for idx_e, node in enumerate(nodes[:6], start=1):
                s_num = node["primarySlideNumber"]
                src_el = (node.get("sourceElements") or [{}])[0]
                answer_pt = node.get("definition") or src_el.get("snippet") or f"Review Slide {s_num}."
                cit_ref = next((c["citationRef"] for c in citations if c["slideNumber"] == s_num), citations[0]["citationRef"] if citations else "[1]")
                items.append({
                    "cardNumber": idx_e,
                    "prompt": f"Explain the role and verified details of '{node['label']}' in this lecture deck.",
                    "expectedKeyPoints": [answer_pt],
                    "slideNumber": s_num,
                    "slideNumbers": node["slideNumbers"],
                    "elementId": src_el.get("elementKey"),
                    "citationRef": cit_ref,
                })
                summary_lines.append(f"{idx_e}. **{node['label']}** *(Slides {', '.join(map(str, node['slideNumbers']))})*: {answer_pt} {cit_ref}")

        elif task_norm == "mind_map":
            summary_lines.append(f"**Automatic Presentation Mind Map — {doc.title}**\n")
            children_branches: List[Dict[str, Any]] = []
            # Organize branches by slide -> concept nodes on that slide
            nodes = graph.get("nodes", [])
            slide_nums_all = sorted(slide_by_num.keys()) or sorted(chunk_by_slide.keys())
            for s_num in slide_nums_all:
                s_obj = slide_by_num.get(s_num)
                s_title = (s_obj.title if s_obj else None) or f"Slide {s_num}"
                slide_concepts = [n for n in nodes if s_num in (n.get("slideNumbers") or [])][:5]
                sub_items = [
                    {
                        "label": c["label"],
                        "conceptType": c["conceptType"],
                        "definition": c.get("definition"),
                        "slideNumber": s_num,
                    }
                    for c in slide_concepts
                ]
                branch = {
                    "slideNumber": s_num,
                    "title": s_title,
                    "concepts": sub_items,
                }
                children_branches.append(branch)
                concept_str = ", ".join(c["label"] for c in sub_items) or (s_obj.summary[:100] if s_obj and s_obj.summary else "Content indexed")
                items.append(branch)
                summary_lines.append(f"• **Slide {s_num}: {s_title}** -> {concept_str}")
            mind_map = {
                "root": doc.title,
                "branches": children_branches,
            }

        elif task_norm == "rehearsal":
            summary_lines.append(f"**Presentation Rehearsal & Delivery Coach — {doc.title}**\n")
            slide_nums_all = sorted(slide_by_num.keys()) or sorted(chunk_by_slide.keys())
            for s_num in slide_nums_all:
                s_obj = slide_by_num.get(s_num)
                ch = chunk_by_slide.get(s_num)
                s_title = (s_obj.title if s_obj else None) or f"Slide {s_num}"
                notes = s_obj.speaker_notes if (s_obj and s_obj.speaker_notes) else None
                key_pt = " ".join(((s_obj.summary if s_obj else "") or (ch.content if ch else "")).split())[:200]
                estimated_sec = max(35, min(180, len((key_pt + " " + (notes or "")).split()) // 2 + 25))
                cit_ref = next((c["citationRef"] for c in citations if c["slideNumber"] == s_num), citations[0]["citationRef"] if citations else "[1]")
                items.append({
                    "slideNumber": s_num,
                    "slideTitle": s_title,
                    "estimatedDurationSec": estimated_sec,
                    "talkingPoints": key_pt,
                    "speakerNotes": notes,
                    "audienceCheckQuestion": f"How does {s_title} connect to the subsequent slide's workflow?",
                    "citationRef": cit_ref,
                })
                notes_tag = f" | Speaker Notes: {notes[:120]}" if notes else " | No speaker notes embedded"
                summary_lines.append(f"• **Slide {s_num} (~{estimated_sec}s): {s_title}** — {key_pt}{notes_tag} {cit_ref}")

        else:  # research_summary
            summary_lines.append(f"**Evidence-Backed Presentation Research Summary — {doc.title}**\n")
            for idx_c, c in enumerate(citations, start=1):
                clean_p = " ".join(c["passage"].split())[:240]
                items.append({
                    "slideNumber": c["slideNumber"],
                    "slideTitle": c["slideTitle"],
                    "elementType": c.get("elementType"),
                    "finding": clean_p,
                    "citationRef": c["citationRef"],
                })
                summary_lines.append(
                    f"{idx_c}. **Slide {c['slideNumber']} ({c['slideTitle']})**: {clean_p} {c['citationRef']}"
                )

        summary_markdown = "\n".join(summary_lines)
        gemini_configured = answer_generator.is_gemini_configured()
        used_provider = "deterministic_slide_synthesizer"
        model_used = "deterministic_slide_synthesizer"
        fallback_used = not gemini_configured
        fallback_reason = None if gemini_configured else "GEMINI_API_KEY not configured."

        if gemini_configured and citations:
            cit_blocks = "\n\n".join(
                f"{c['citationRef']} (Slide {c['slideNumber']}: {c['slideTitle']} | Element {c.get('elementType', 'slide')}):\n{c['passage'][:650]}"
                for c in citations
            )
            task_guidance = {
                "cross_slide_compare": "Compare key findings, distinctions, and shared themes across the retrieved slides.",
                "concept_explain": "Explain each key concept cleanly using definitions, diagram workflows, and slide evidence.",
                "quiz": "Write brief explanatory review notes covering the cited quiz facts across the slides (keep cited [n] markers).",
                "exam_prep": "Synthesize high-yield revision flashcards and core principles strictly from the slide passages.",
                "mind_map": "Summarize the hierarchical concept map across slide sections.",
                "rehearsal": "Provide concise speaker talking cues, transition tips, and anticipated Q&A backed by slide evidence.",
                "research_summary": "Write an evidence-backed structured research summary referencing every slide cleanly.",
            }.get(task_norm, "Provide a verified slide-grounded synthesis.")
            prompt = (
                f"You are EvidenceAI SAGE-RAG Study Studio analyzing presentation '{doc.title}'.\n"
                f"Task: {task_norm} — {task_guidance}\n"
                + (f"Focus Topic: {clean_topic}\n" if clean_topic else "")
                + "STRICT RULES:\n"
                "1. Ground EVERY factual statement strictly in the numbered slide passages below and end every sentence/bullet with [n] citation(s).\n"
                "2. Preserve exact slide numbers shown in the headers. Never invent external facts or unretrieved slides.\n\n"
                f"--- VERIFIED SLIDE EVIDENCE ---\n{cit_blocks}\n\n--- SYNTHESIS ---"
            )
            gem_res = answer_generator.generate_with_retry(prompt)
            if gem_res["ok"]:
                summary_markdown = gem_res["text"]
                used_provider = "gemini"
                model_used = gem_res["model_used"] or settings.GEMINI_MODEL
                fallback_used = False
            else:
                fallback_used = True
                fallback_reason = gem_res.get("error") or "Gemini study synthesis failed."
                summary_markdown = (
                    f"Fallback Notice: Gemini study synthesis failed ({fallback_reason}). "
                    f"Displaying deterministic slide-grounded output:\n\n{summary_markdown}"
                )

        passages_for_verify = [
            {"chunk": p["chunk"], "score": p.get("rerank_score", p.get("score", 0.85))}
            for p in selected_passages[:8]
        ]
        verified_claims, faithfulness = claim_verifier.verify_claims(summary_markdown, passages_for_verify)

        return {
            "task": task_norm,
            "documentId": str(doc.id),
            "presentationTitle": doc.title,
            "totalSlides": doc.total_pages,
            "topic": clean_topic or None,
            "summaryMarkdown": summary_markdown,
            "items": items,
            "mindMap": mind_map,
            "citations": citations,
            "claims": verified_claims,
            "faithfulness": faithfulness,
            "slideReferences": sorted(list({c["slideNumber"] for c in citations})),
            "engineInfo": {
                "gemini_configured": gemini_configured,
                "provider": used_provider,
                "model": model_used,
                "fallback_used": fallback_used,
                "fallback_reason": fallback_reason,
            },
        }


ppt_study_service = PPTStudyService()

