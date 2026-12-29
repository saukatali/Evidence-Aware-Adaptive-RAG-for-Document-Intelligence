import re
import time
from datetime import datetime
from typing import List, Dict, Any, Optional
from sqlalchemy.orm import Session
from sqlalchemy import select

from app.models.conversation import Conversation
from app.models.message import Message
from app.models.document import Document
from app.models.citation import Citation
from app.models.user import User
from app.rag.rag_orchestrator import rag_orchestrator
from app.rag.answer_generator import answer_generator
from app.rag.claim_verifier import claim_verifier
from app.services.citation_service import citation_service
from app.core.exceptions import NotFoundException, ForbiddenException
from app.core.logging import logger
from app.core.observability import metrics


class ChatService:
    """
    Manages conversations, message threads, RAG invocation, and evidence-grounded responses.
    """

    def ask_question(
        self,
        db: Session,
        user: User,
        question: str,
        chat_id: Optional[str] = None,
        document_id: Optional[str] = None,
        document_ids: Optional[List[str]] = None,
        mode: str = "qa",
        include_history: bool = True,
        clear_context: bool = False,
        file_types: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        start_time = time.perf_counter()

        # 1. Validate Document ID(s) against User Ownership (Strict Tenant & Document Isolation)
        valid_doc_id = None
        valid_doc_ids: List[str] = []
        explicit_doc_requested = False
        invalid_doc_requested = False

        if document_ids:
            clean_req_ids = [str(did).strip() for did in document_ids if did and did != "all"]
            if clean_req_ids:
                explicit_doc_requested = True
                for did in clean_req_ids:
                    doc = db.get(Document, did)
                    if doc and doc.user_id == user.id and doc.id not in valid_doc_ids:
                        valid_doc_ids.append(doc.id)
                    elif not doc or doc.user_id != user.id:
                        invalid_doc_requested = True
                        logger.warning(
                            f"Requested document '{did}' not found or unauthorized for user {user.id}."
                        )
                if len(valid_doc_ids) == 1:
                    valid_doc_id = valid_doc_ids[0]
        elif document_id and document_id != "all":
            explicit_doc_requested = True
            doc = db.get(Document, str(document_id).strip())
            if doc and doc.user_id == user.id:
                valid_doc_id = doc.id
                valid_doc_ids = [doc.id]
            else:
                invalid_doc_requested = True
                logger.warning(
                    f"Requested document '{document_id}' not found or unauthorized for user {user.id}."
                )

        # Build user-owned document title lookup map
        user_docs = list(db.scalars(select(Document).where(Document.user_id == user.id)).all())
        doc_title_map = {str(d.id): d.title for d in user_docs}

        # Never leak corpus-wide content when an explicit document ID was missing/unauthorized
        if explicit_doc_requested and invalid_doc_requested and not valid_doc_ids:
            conv = None
            if chat_id:
                conv = db.get(Conversation, chat_id)
                if conv and conv.user_id != user.id:
                    conv = None
            if not conv:
                title_candidate = question[:45] + ("..." if len(question) > 45 else "")
                conv = Conversation(user_id=user.id, document_id=None, title=title_candidate)
                db.add(conv)
                db.commit()
                db.refresh(conv)
            user_msg = Message(
                conversation_id=conv.id,
                role="user",
                content=question.strip(),
                answer_status="asked",
            )
            db.add(user_msg)
            db.commit()
            db.refresh(user_msg)
            elapsed_ms = int((time.perf_counter() - start_time) * 1000)
            abstention_content = (
                "The selected document could not be found or you don't have access to it. "
                "Please choose another indexed document from your Documents page."
            )
            ai_msg = Message(
                conversation_id=conv.id,
                role="ai",
                content=abstention_content,
                answer_status="abstention",
                retrieval_strategy="abstention_guard",
                response_time_ms=elapsed_ms,
            )
            db.add(ai_msg)
            db.commit()
            db.refresh(ai_msg)
            timestamp_str = datetime.now().strftime("%I:%M %p").lstrip("0")
            return {
                "id": str(ai_msg.id),
                "sender": "ai",
                "text": ai_msg.content,
                "timestamp": timestamp_str,
                "createdAt": ai_msg.created_at.isoformat() if ai_msg.created_at else "",
                "messageType": "document_qa",
                "showVerification": False,
                "claims": [],
                "evidenceList": [],
                "chatId": str(conv.id),
                "conversation_id": str(conv.id),
                "documentId": None,
                "documentName": "All Documents",
                "followUpQuestions": [],
                "engineInfo": {"provider": "abstention_guard", "mode": mode},
                "retrievalDiagnostics": None,
                "activeDocumentIds": [],
            }

        # 2. Resolve or Create Conversation
        conv = None
        if chat_id:
            conv = db.get(Conversation, chat_id)
            if conv and conv.user_id != user.id:
                logger.warning(f"User {user.id} requested session {chat_id} owned by {conv.user_id}. Forking new session.")
                conv = None

        prior_history: List[Dict[str, str]] = []
        if conv and include_history and not clear_context:
            prior_history = [
                {"role": m.role, "content": m.content}
                for m in sorted(conv.messages or [], key=lambda x: x.created_at)
                if m.answer_status != "abstention"
            ][-6:]

        if not conv:
            title_candidate = question[:45] + ("..." if len(question) > 45 else "")
            conv = Conversation(
                user_id=user.id,
                document_id=valid_doc_id,
                title=title_candidate
            )
            db.add(conv)
            db.commit()
            db.refresh(conv)
        elif valid_doc_id and not conv.document_id:
            conv.document_id = valid_doc_id
            db.commit()

        # 3. Persist User Message
        user_msg = Message(
            conversation_id=conv.id,
            role="user",
            content=question.strip(),
            answer_status="asked"
        )
        db.add(user_msg)
        db.commit()
        db.refresh(user_msg)

        # 4. Classify Query Intent & Message Type (casual / general_knowledge / document_qa / research)
        target_doc = valid_doc_id or (conv.document_id if not valid_doc_ids else None)
        target_doc_ids = valid_doc_ids or ([conv.document_id] if conv.document_id else None)
        has_selected_docs = bool(valid_doc_ids or valid_doc_id)
        has_session_doc = bool(conv.document_id)

        from app.rag.query_analyzer import query_analyzer
        q_analysis = query_analyzer.analyze(
            question,
            mode=mode,
            has_selected_docs=has_selected_docs,
            has_session_doc=has_session_doc,
        )
        message_type = q_analysis.get("message_type", "document_qa")
        is_conv = q_analysis.get("is_conversational", False) or message_type == "casual"
        is_general = q_analysis.get("is_general_knowledge", False) or message_type == "general_knowledge"
        is_summary = q_analysis.get("is_summary", False)

        if is_conv or is_general:
            gen_result = answer_generator.generate_answer(
                query=question,
                passages=[],
                sufficiency={"sufficient": True},
                is_conversational=is_conv,
                is_general_knowledge=is_general,
                mode=mode,
                conversation_history=prior_history if is_general else None,
            )
            elapsed_ms = int((time.perf_counter() - start_time) * 1000)
            stored_strategy = "conversational" if is_conv else "general_knowledge"
            public_type = "casual" if is_conv else "general_knowledge"
            ai_msg = Message(
                conversation_id=conv.id,
                role="ai",
                content=gen_result["text"],
                answer_status="answered",
                retrieval_strategy=stored_strategy,
                response_time_ms=elapsed_ms
            )
            db.add(ai_msg)
            db.commit()
            db.refresh(ai_msg)

            timestamp_str = datetime.now().strftime("%I:%M %p").lstrip("0")
            return {
                "id": str(ai_msg.id),
                "sender": "ai",
                "text": ai_msg.content,
                "timestamp": timestamp_str,
                "messageType": public_type,
                "showVerification": False,
                "claims": [],
                "evidenceList": [],
                "chatId": str(conv.id),
                "conversation_id": str(conv.id),
                "followUpQuestions": [],
                "engineInfo": gen_result.get("engine_info", {}),
                "retrievalDiagnostics": None,
                "activeDocumentIds": valid_doc_ids,
            }

        # 5. Execute Adaptive Hybrid Retrieval
        retrieval_res = rag_orchestrator.retrieve_evidence(
            db=db,
            user_id=user.id,
            query=question,
            document_id=target_doc if not document_ids else None,
            document_ids=target_doc_ids,
            file_types=file_types,
            message_id=user_msg.id,
            conversation_history=prior_history,
            has_selected_docs=has_selected_docs,
            has_session_doc=has_session_doc,
            doc_title_map=doc_title_map,
        )

        passages = retrieval_res.get("passages", [])
        sufficiency = retrieval_res.get("sufficiency", {})

        # 6. Generate Grounded Answer & Verify Claims
        gen_result = answer_generator.generate_answer(
            query=question,
            passages=passages,
            sufficiency=sufficiency,
            is_conversational=False,
            is_general_knowledge=False,
            is_summary=is_summary,
            mode=mode,
            conversation_history=prior_history,
            doc_title_map=doc_title_map,
            selected_doc_count=len(target_doc_ids or []),
        )

        elapsed_ms = int((time.perf_counter() - start_time) * 1000)

        raw_strategy = retrieval_res.get("strategy", "hybrid_rrf")
        stored_strategy = (
            f"research:{raw_strategy}"[:50]
            if message_type == "research"
            else raw_strategy[:50]
        )

        # Persist AI Message
        ai_msg = Message(
            conversation_id=conv.id,
            role="ai",
            content=gen_result["text"],
            answer_status=gen_result["answer_status"],
            retrieval_strategy=stored_strategy,
            response_time_ms=elapsed_ms
        )
        db.add(ai_msg)
        db.commit()
        db.refresh(ai_msg)

        # 7. Persist Citations (Only if passages exist and not abstaining)
        citations = []
        if passages and not gen_result.get("is_abstention"):
            try:
                citations = citation_service.persist_citations(
                    db=db,
                    message_id=ai_msg.id,
                    passages=passages,
                    claims=gen_result.get("claims", [])
                )
            except Exception as e:
                logger.warning(f"Error persisting citations for message {ai_msg.id}: {e}")

        # 8. Format Evidence List and Bind Claims to Persisted Citation IDs
        evidence_list = self._format_evidence_items(citations, db=db)
        bound_claims = self._bind_claims_to_citations(gen_result.get("claims", []), citations)

        timestamp_str = datetime.now().strftime("%I:%M %p").lstrip("0")

        adaptive_meta = retrieval_res.get("adaptive", {})
        diag_meta = retrieval_res.get("diagnostics", {})
        ver_summary = gen_result.get("verification_summary") or {}
        gen_latency_ms = int(gen_result.get("generation_latency_ms", 0) or 0)
        ver_latency_ms = int(gen_result.get("verification_latency_ms", ver_summary.get("verification_latency_ms", 0)) or 0)

        formatted_response = {
            "id": str(ai_msg.id),
            "sender": "ai",
            "text": ai_msg.content,
            "timestamp": timestamp_str,
            "messageType": message_type,
            "isAbstention": bool(gen_result.get("is_abstention", False)),
            "showVerification": bool(bound_claims or evidence_list) and (
                not gen_result.get("is_abstention", False) or bool(bound_claims)
            ),
            "claims": bound_claims,
            "evidenceList": evidence_list,
            "verificationSummary": ver_summary or None,
            "chatId": str(conv.id),
            "conversation_id": str(conv.id),
            "documentId": str(conv.document_id) if conv.document_id else None,
            "documentName": doc_title_map.get(str(conv.document_id), "All Documents") if conv.document_id else "All Documents",
            "followUpQuestions": gen_result.get("follow_up_questions", []),
            "engineInfo": gen_result.get("engine_info", {}),
            "retrievalDiagnostics": {
                "strategy": raw_strategy,
                "complexity": diag_meta.get("complexity", "simple"),
                "strategy_reason": diag_meta.get("strategy_reason", ""),
                "iterations_executed": adaptive_meta.get("iterations_executed", 1),
                "expanded": adaptive_meta.get("expanded", False),
                "rewritten_query": diag_meta.get("rewritten_query", question),
                "sub_queries": diag_meta.get("sub_queries", []),
                "deduplicated_count": diag_meta.get("deduplicated_count", 0),
                "filtered_irrelevant_count": diag_meta.get("filtered_irrelevant_count", 0),
                "top_rerank_score": diag_meta.get("top_rerank_score", 0.0),
                "avg_term_coverage": diag_meta.get("avg_term_coverage", 0.0),
                "reranker_used": diag_meta.get("reranker_used", "heuristic_fallback"),
                "reranker_model": diag_meta.get("reranker_model"),
                "reranker_fallback_used": bool(diag_meta.get("reranker_fallback_used", False)),
                "reranker_fallback_reason": diag_meta.get("reranker_fallback_reason"),
                "rerank_batch_count": int(diag_meta.get("rerank_batch_count", 0) or 0),
                "verification_method": ver_summary.get("verification_method"),
                "verification_model": ver_summary.get("model"),
                "verification_fallback_used": bool(ver_summary.get("fallback_used", False)),
                "verification_fallback_reason": ver_summary.get("fallback_reason"),
                "answer_corrected": bool(ver_summary.get("corrected", False)),
                "removed_claims_count": int(ver_summary.get("removed_claims_count", 0) or 0),
                "unique_documents_hit": diag_meta.get("unique_documents_hit", 0),
                "slide_expansion_used": diag_meta.get("slide_expansion_used", False),
                "graph_related_slides": diag_meta.get("graph_related_slides", []),
                "target_slide_numbers": diag_meta.get("target_slide_numbers", []),
                "confidence_score": sufficiency.get("confidence_score", 0.0),
                "retrieval_latency_ms": int(diag_meta.get("retrieval_latency_ms", 0) or 0),
                "rerank_latency_ms": int(diag_meta.get("rerank_latency_ms", 0) or 0),
                "generation_latency_ms": gen_latency_ms,
                "verification_latency_ms": ver_latency_ms,
                "latency_ms": elapsed_ms,
                "faithfulness": gen_result.get("faithfulness", 0.0),
            },
            "multiHopTrace": retrieval_res.get("multiHopTrace") or [],
            "missingEvidenceGaps": retrieval_res.get("missingEvidenceGaps") or [],
            "tableEvidence": retrieval_res.get("tableEvidence") or [],
            "reasoningDiagnostics": retrieval_res.get("reasoningDiagnostics"),
            "graphContext": retrieval_res.get("graphContext"),
            "activeDocumentIds": target_doc_ids or [],
        }

        logger.info(f"Answer delivered for message_id={ai_msg.id} in {elapsed_ms}ms with {len(evidence_list)} citations")
        ret_ms = int(diag_meta.get("retrieval_latency_ms", 0) or 0)
        rr_ms = int(diag_meta.get("rerank_latency_ms", 0) or 0)
        metrics.observe_latency("retrieval", ret_ms)
        metrics.observe_latency("reranking", rr_ms)
        metrics.observe_latency("generation", gen_latency_ms)
        metrics.observe_latency("verification", ver_latency_ms)
        metrics.observe_latency("end_to_end", elapsed_ms)
        metrics.log_event(
            "rag_query_completed",
            strategy=raw_strategy,
            complexity=diag_meta.get("complexity"),
            abstention=bool(gen_result.get("is_abstention", False)),
            retrieval_ms=ret_ms,
            rerank_ms=rr_ms,
            generation_ms=gen_latency_ms,
            verification_ms=ver_latency_ms,
            total_ms=elapsed_ms,
            citations=len(evidence_list),
            reranker=diag_meta.get("reranker_used"),
            verifier=ver_summary.get("verification_method"),
        )
        return formatted_response

    def get_chat_sessions(self, db: Session, user_id: str) -> List[Dict[str, Any]]:
        stmt = (
            select(Conversation)
            .where(Conversation.user_id == user_id)
            .order_by(Conversation.updated_at.desc())
        )
        conversations = list(db.scalars(stmt).all())
        sessions = []

        for conv in conversations:
            doc_name = conv.document.title if conv.document else "All Documents"
            messages = [self._format_message(m) for m in conv.messages]
            last_msg = messages[-1]["text"] if messages else "No messages yet"
            sessions.append({
                "id": str(conv.id),
                "conversation_id": str(conv.id),
                "title": conv.title,
                "createdAt": conv.created_at.strftime("%Y-%m-%d %H:%M") if conv.created_at else "",
                "createdAtIso": conv.created_at.isoformat() if conv.created_at else "",
                "updatedAt": conv.updated_at.strftime("%Y-%m-%d %H:%M") if conv.updated_at else "",
                "updatedAtIso": conv.updated_at.isoformat() if conv.updated_at else "",
                "documentId": str(conv.document_id) if conv.document_id else None,
                "documentName": doc_name,
                "lastMessage": last_msg[:60],
                "messages": messages
            })

        return sessions

    def get_chat_by_id(self, db: Session, user_id: str, chat_id: str) -> Dict[str, Any]:
        conv = db.get(Conversation, chat_id)
        if not conv:
            raise NotFoundException(f"Conversation '{chat_id}' not found")
        if conv.user_id != user_id:
            raise ForbiddenException("Unauthorized access to this conversation")

        doc_name = conv.document.title if conv.document else "All Documents"
        return {
            "id": str(conv.id),
            "conversation_id": str(conv.id),
            "title": conv.title,
            "createdAt": conv.created_at.strftime("%Y-%m-%d %H:%M") if conv.created_at else "",
            "createdAtIso": conv.created_at.isoformat() if conv.created_at else "",
            "documentId": str(conv.document_id) if conv.document_id else None,
            "documentName": doc_name,
            "messages": [self._format_message(m) for m in conv.messages]
        }

    def create_session(
        self,
        db: Session,
        user_id: str,
        title: Optional[str] = None,
        document_id: Optional[str] = None
    ) -> Dict[str, Any]:
        valid_doc_id = None
        doc_name = "All Documents"
        if document_id and document_id != "all":
            doc = db.get(Document, document_id)
            if doc and doc.user_id == user_id:
                valid_doc_id = doc.id
                doc_name = doc.title

        conv = Conversation(
            user_id=user_id,
            document_id=valid_doc_id,
            title=title or "New Verification Session"
        )
        db.add(conv)
        db.commit()
        db.refresh(conv)

        return {
            "id": str(conv.id),
            "conversation_id": str(conv.id),
            "title": conv.title,
            "createdAt": conv.created_at.strftime("%Y-%m-%d %H:%M"),
            "createdAtIso": conv.created_at.isoformat() if conv.created_at else "",
            "documentId": str(conv.document_id) if conv.document_id else None,
            "documentName": doc_name,
            "messages": []
        }

    def rename_session(self, db: Session, user_id: str, chat_id: str, new_title: str) -> bool:
        conv = db.get(Conversation, chat_id)
        if not conv:
            raise NotFoundException(f"Conversation '{chat_id}' not found")
        if conv.user_id != user_id:
            raise ForbiddenException("Unauthorized access")

        conv.title = new_title.strip()
        db.commit()
        return True

    def delete_session(self, db: Session, user_id: str, chat_id: str) -> bool:
        conv = db.get(Conversation, chat_id)
        if not conv:
            raise NotFoundException(f"Conversation '{chat_id}' not found")
        if conv.user_id != user_id:
            raise ForbiddenException("Unauthorized access")

        db.delete(conv)
        db.commit()
        return True

    def clear_session_messages(self, db: Session, user_id: str, chat_id: str) -> bool:
        conv = db.get(Conversation, chat_id)
        if not conv:
            raise NotFoundException(f"Conversation '{chat_id}' not found")
        if conv.user_id != user_id:
            raise ForbiddenException("Unauthorized access")

        for msg in list(conv.messages or []):
            db.delete(msg)
        db.commit()
        return True

    def _format_evidence_items(
        self,
        citations: List[Citation],
        db: Optional[Session] = None
    ) -> List[Dict[str, Any]]:
        """Serialize persisted Citation rows into canonical EvidenceItemDTO dictionaries."""
        formatted: List[Dict[str, Any]] = []
        for cit in citations:
            doc_obj = getattr(cit, "document", None)
            if doc_obj is None and db is not None and cit.document_id:
                doc_obj = db.get(Document, cit.document_id)
            formatted.append(citation_service.format_evidence_item(cit, doc=doc_obj))
        return formatted

    def _bind_claims_to_citations(
        self,
        claims: List[Dict[str, Any]],
        citations: List[Citation]
    ) -> List[Dict[str, Any]]:
        """Bind claim DTOs to persisted Citation.id values while preserving ordered citationRefs."""
        by_ref: Dict[str, str] = {}
        by_chunk: Dict[str, str] = {}
        chunk_to_ref: Dict[str, str] = {}
        by_cit_id: Dict[str, str] = {}
        cit_id_to_ref: Dict[str, str] = {}

        for cit in citations:
            cit_id_str = str(cit.id)
            by_cit_id[cit_id_str] = cit_id_str
            if cit.citation_ref:
                by_ref[cit.citation_ref] = cit_id_str
                cit_id_to_ref[cit_id_str] = cit.citation_ref
            if cit.chunk_id:
                chunk_str = str(cit.chunk_id)
                by_chunk[chunk_str] = cit_id_str
                if cit.citation_ref:
                    chunk_to_ref[chunk_str] = cit.citation_ref

        bound_claims: List[Dict[str, Any]] = []
        for raw_claim in claims:
            claim = dict(raw_claim)
            claim.pop("chunk_ids", None)

            if claim.get("status") == "Unsupported":
                claim["evidenceId"] = None
                claim["evidenceIds"] = []
                claim["citationRefs"] = []
                claim["evidence_id"] = None
                claim["citation_ref"] = None
                claim["supportingEvidence"] = None
                bound_claims.append(claim)
                continue

            evidence_ids: List[str] = []
            matched_refs: List[str] = []

            raw_refs = claim.get("citationRefs")
            if raw_refs is None:
                single_ref = claim.get("citation_ref")
                raw_refs = [single_ref] if single_ref else []

            for ref in raw_refs:
                if ref in by_ref:
                    evidence_ids.append(by_ref[ref])
                    matched_refs.append(ref)

            if not evidence_ids:
                candidate_ids = list(raw_claim.get("chunk_ids") or [])
                for candidate_field in ("evidenceId", "evidence_id"):
                    val = claim.get(candidate_field)
                    if val:
                        candidate_ids.append(val)
                for cid in candidate_ids:
                    cid_str = str(cid)
                    if cid_str in by_cit_id:
                        evidence_ids.append(by_cit_id[cid_str])
                        if cit_id_to_ref.get(cid_str):
                            matched_refs.append(cit_id_to_ref[cid_str])
                    elif cid_str in by_chunk:
                        evidence_ids.append(by_chunk[cid_str])
                        recovered_ref = chunk_to_ref.get(cid_str)
                        if recovered_ref:
                            matched_refs.append(recovered_ref)

            evidence_ids = list(dict.fromkeys(evidence_ids))
            matched_refs = list(dict.fromkeys(matched_refs))

            primary_id = evidence_ids[0] if evidence_ids else None
            primary_ref = matched_refs[0] if matched_refs else None

            claim["evidenceId"] = primary_id
            claim["evidenceIds"] = evidence_ids
            claim["citationRefs"] = matched_refs
            claim["evidence_id"] = primary_id
            claim["citation_ref"] = primary_ref
            bound_claims.append(claim)

        return bound_claims

    @staticmethod
    def _infer_historical_message_type(
        msg: Message,
        ordered_citations: List[Citation],
    ) -> str:
        if msg.role != "ai":
            return "user"
        strategy = (msg.retrieval_strategy or "").lower()
        if strategy == "conversational":
            return "casual"
        if strategy == "general_knowledge":
            return "general_knowledge"
        if strategy.startswith("research"):
            return "research"
        if not ordered_citations and msg.answer_status == "answered":
            content_low = (msg.content or "").strip().lower()
            if (
                "how can i help you today" in content_low
                or "you're welcome" in content_low
                or content_low.startswith("hello! i am **evidenceai**")
                or content_low.startswith("i'm **evidenceai**")
            ):
                return "casual"
        return "document_qa"

    def _reconstruct_historical_claims(
        self,
        msg: Message,
        ordered_citations: List[Citation]
    ) -> List[Dict[str, Any]]:
        """Reconstruct canonical AIClaimDTO items for reloaded messages while preserving legacy DB rows."""
        if msg.role != "ai" or msg.answer_status == "abstention":
            return []

        inferred_type = self._infer_historical_message_type(msg, ordered_citations)
        if inferred_type in ("casual", "general_knowledge"):
            return []

        content = msg.content or ""

        if not ordered_citations:
            if msg.answer_status != "answered":
                return []
            unlinked, _ = claim_verifier.verify_claims(content, [])
            for claim in unlinked:
                if re.search(r'\[\d+\]', content):
                    claim["explanation"] = "Source document or excerpt for this saved claim is no longer available."
            return self._bind_claims_to_citations(unlinked, [])

        # Deterministic spreadsheet replies save exact calculated claim text on the primary citation
        if (
            "Based on deterministic spreadsheet" in content
            or "Deterministic filter verified" in content
        ):
            primary_cit = ordered_citations[0]
            inline_refs = list(dict.fromkeys(re.findall(r'\[\d+\]', content)))
            available_refs = {c.citation_ref for c in ordered_citations if c.citation_ref}
            matched_refs = [r for r in inline_refs if r in available_refs]
            if not matched_refs and primary_cit.citation_ref:
                matched_refs = [primary_cit.citation_ref]
            spreadsheet_claim = {
                "id": "claim-num-1",
                "text": primary_cit.claim_text,
                "status": primary_cit.verification_status or "Supported",
                "citationRefs": matched_refs,
                "evidence_id": str(primary_cit.id),
            }
            return self._bind_claims_to_citations([spreadsheet_claim], ordered_citations)

        reconstructed_passages = [
            {
                "id": str(cit.id),
                "chunk_id": str(cit.chunk_id) if cit.chunk_id else None,
                "passage": cit.source_text or "",
                "score": float(cit.similarity_score or 0.0),
                "rerank_score": float(cit.reranking_score or cit.similarity_score or 0.0),
                "page": cit.page_number or 1,
                "documentName": (
                    cit.document.title if getattr(cit, "document", None) else "Deleted or Unavailable Document"
                ),
                "metadata_json": (
                    cit.chunk.metadata_json
                    if getattr(cit, "chunk", None) and isinstance(cit.chunk.metadata_json, dict)
                    else {}
                ),
            }
            for cit in ordered_citations
        ]

        verified_claims, _ = claim_verifier.verify_claims(content, reconstructed_passages)

        # Distinguish regenerated/live messages from manually constructed legacy 1-to-1 citation records
        cit_by_ref = {cit.citation_ref: cit for cit in ordered_citations if cit.citation_ref}
        has_matching_persisted_claim = any(
            any(
                " ".join((cit.claim_text or "").lower().split()) == " ".join(vc["text"].lower().split())
                for cit in ordered_citations
            )
            for vc in verified_claims
        )

        if not verified_claims or not has_matching_persisted_claim:
            legacy_claims = [
                {
                    "id": f"claim-{cit.citation_index}",
                    "text": cit.claim_text,
                    "status": cit.verification_status,
                    "citationRefs": [cit.citation_ref] if cit.citation_ref else [],
                    "evidenceId": str(cit.id),
                }
                for cit in ordered_citations
            ]
            return self._bind_claims_to_citations(legacy_claims, ordered_citations)

        # Preserve seeded or persisted citation ownership/status when claim text matches an owning DB citation
        extracted_with_refs = claim_verifier._extract_claims_with_refs(content)
        cit_by_claim_text = {
            " ".join((cit.claim_text or "").lower().split()): cit
            for cit in ordered_citations
            if cit.claim_text
        }
        for idx_vc, vc in enumerate(verified_claims):
            refs = vc.get("citationRefs") or []
            if not refs and idx_vc < len(extracted_with_refs):
                refs = extracted_with_refs[idx_vc].get("citationRefs") or []

            vc_norm = " ".join(vc["text"].lower().split())
            owning_cit = cit_by_claim_text.get(vc_norm)
            if owning_cit and owning_cit.verification_status != "Unsupported":
                vc["status"] = owning_cit.verification_status
                resolved_refs = [r for r in refs if r in cit_by_ref] or (
                    [owning_cit.citation_ref] if owning_cit.citation_ref else []
                )
                vc["citationRefs"] = resolved_refs
                vc["citation_ref"] = resolved_refs[0] if resolved_refs else owning_cit.citation_ref
                vc["evidence_id"] = str(owning_cit.id)
            elif len(refs) == 1 and refs[0] in cit_by_ref:
                matched_cit = cit_by_ref[refs[0]]
                if " ".join((matched_cit.claim_text or "").lower().split()) == vc_norm:
                    vc["status"] = matched_cit.verification_status

        return self._bind_claims_to_citations(verified_claims, ordered_citations)

    def _format_message(self, msg: Message) -> Dict[str, Any]:
        time_str = msg.created_at.strftime("%I:%M %p").lstrip("0") if msg.created_at else ""
        ordered_citations = sorted(msg.citations or [], key=lambda c: c.citation_index)
        message_type = self._infer_historical_message_type(msg, ordered_citations)
        citations_list = (
            [] if message_type in ("casual", "general_knowledge") else self._format_evidence_items(ordered_citations)
        )
        claims_list = self._reconstruct_historical_claims(msg, ordered_citations)
        show_verification = bool(
            message_type not in ("casual", "general_knowledge")
            and msg.answer_status != "abstention"
            and (claims_list or citations_list)
        )

        return {
            "id": str(msg.id),
            "sender": msg.role,
            "text": msg.content,
            "timestamp": time_str,
            "createdAt": msg.created_at.isoformat() if msg.created_at else "",
            "messageType": message_type,
            "isAbstention": msg.answer_status == "abstention",
            "showVerification": show_verification,
            "claims": claims_list,
            "evidenceList": citations_list
        }


chat_service = ChatService()
