import io
import random
import re
import time
from typing import List, Dict, Any, Optional
from app.core.config import settings
from app.core.logging import logger
from app.core.observability import metrics
from app.rag.claim_verifier import claim_verifier
from app.services.spreadsheet_service import spreadsheet_service

try:
    from google import genai
    from google.genai import types as genai_types
    _GENAI_AVAILABLE = True
except ImportError:
    _GENAI_AVAILABLE = False


class AnswerGenerator:
    """
    Evidence-grounded answer generation engine.
    Supports Gemini API synthesis with conversation memory & specialized research modes
    (qa, executive_summary, technical_summary, compare, structured_table, research_outline),
    plus a deterministic citation-grounded fallback synthesizer and evidence abstention.
    """

    MODE_INSTRUCTIONS = {
        "qa": (
            "Answer in a clear, simple, natural, conversational style like ChatGPT. "
            "Start directly with the answer using short paragraphs, clean bullet points (- **Label:** detail) "
            "when listing points, and bold formatting for key terms. Avoid formal report headings."
        ),
        "executive_summary": (
            "Write a concise Executive Summary with clear Markdown headings covering the main finding, "
            "key takeaways as bullet points, and practical implications grounded solely in the passages."
        ),
        "technical_summary": (
            "Write a Technical Summary highlighting methodology, parameters, quantitative figures, architecture details, "
            "and explicit constraints stated in the passages."
        ),
        "compare": (
            "Perform a Cross-Document Comparison clearly contrasting agreements, distinct coverage, and any conflicting "
            "or diverging details across the sources."
        ),
        "structured_table": (
            "Organize the retrieved findings into a clear Markdown table comparing Aspect and Detail "
            "(include Source Document only if helpful or requested), followed by brief key observations."
        ),
        "research_outline": (
            "Create a structured hierarchical Research Outline (I., II., III. with sub-points) organizing all grounded concepts."
        ),
    }

    FORMAL_REPORT_PATTERN = re.compile(
        r'\b(executive\s+summary|formal\s+report|research\s+summary|technical\s+summary|'
        r'technical\s+brief|research\s+outline|structured\s+table|academic\s+report|full\s+report)\b',
        re.IGNORECASE,
    )
    SOURCE_REQUEST_PATTERN = re.compile(
        r'\b(sources?|references?|cite|citations?|which\s+(?:doc|docs|document|documents|file|files|pdf|pdfs|page|pages|slide|slides)|'
        r'where\s+did\s+(?:this|that|it)\s+come\s+from|source\s+names?|document\s+titles?)\b',
        re.IGNORECASE,
    )
    BOILERPLATE_HEADING_PATTERN = re.compile(
        r'^(?:#{1,6}\s*|\*\*\s*)?(?:\(\d+\)\s*)?'
        r'(?:executive\s+summary|core\s+thesis(?:\s*/\s*findings?)?|key\s+verified\s+takeaways?|'
        r'operational\s+implications?|evidence\s+supported|source\s+verification|verified\s+output)'
        r'(?:\s*\*\*)?[:\s—–-]*$',
        re.IGNORECASE,
    )

    def __init__(self):
        self._genai_client = None
        self._last_api_key = None
        self.last_probe_result: Optional[Dict[str, Any]] = None
        # Provider reliability / circuit-breaker telemetry
        self._consecutive_failures = 0
        self._quota_exhausted_until = 0.0
        self._total_requests = 0
        self._total_failures = 0
        self._total_retries = 0
        self._last_error: Optional[str] = None

    def get_provider_health(self) -> Dict[str, Any]:
        now = time.monotonic()
        circuit_open = self._quota_exhausted_until > now
        return {
            "configured": self.is_gemini_configured(),
            "primary_model": settings.GEMINI_MODEL,
            "fallback_model": getattr(settings, "GEMINI_FALLBACK_MODEL", settings.GEMINI_MODEL),
            "quota_circuit_open": circuit_open,
            "cooldown_remaining_sec": round(max(0.0, self._quota_exhausted_until - now), 1),
            "total_requests": self._total_requests,
            "total_failures": self._total_failures,
            "total_retries": self._total_retries,
            "consecutive_failures": self._consecutive_failures,
            "last_error": self._last_error,
        }

    @staticmethod
    def _extract_retry_after_seconds(exc: Exception) -> Optional[float]:
        """Parse Retry-After header or Google retryDelay hint without failing on unexpected shapes."""
        resp = getattr(exc, "response", None)
        headers = getattr(resp, "headers", None) if resp is not None else None
        if headers:
            ra = headers.get("retry-after") or headers.get("Retry-After")
            if ra:
                try:
                    return float(ra)
                except ValueError:
                    pass
        m = re.search(r"retry(?:delay| in)['\":\s]+(\d+(?:\.\d+)?)\s*s", str(exc), re.IGNORECASE)
        if m:
            try:
                return float(m.group(1))
            except ValueError:
                return None
        return None

    def _get_client(self):
        api_key = (settings.GEMINI_API_KEY or "").strip()
        if not _GENAI_AVAILABLE or not api_key:
            return None
        if self._genai_client is None or self._last_api_key != api_key:
            try:
                timeout_ms = int(getattr(settings, "GEMINI_TIMEOUT_SECONDS", 25)) * 1000
                self._genai_client = genai.Client(
                    api_key=api_key,
                    http_options=genai_types.HttpOptions(timeout=timeout_ms),
                )
                self._last_api_key = api_key
                logger.info(f"Initialized Google GenAI client (primary={settings.GEMINI_MODEL})")
            except Exception as e:
                logger.warning(f"Could not initialize GenAI client: {e}")
                return None
        return self._genai_client

    def is_gemini_configured(self) -> bool:
        return bool(_GENAI_AVAILABLE and settings.GEMINI_API_KEY and settings.GEMINI_API_KEY.strip())

    def generate_with_retry(
        self,
        contents: Any,
        model_override: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Execute Gemini generate_content with:
        - Exponential backoff + jitter
        - Respect for Retry-After hints (bounded)
        - Transient-only retries (never retries hard daily quota exhaustion)
        - Quota cooldown circuit breaker + fallback model
        """
        client = self._get_client()
        if not client:
            return {
                "ok": False,
                "text": "",
                "model_used": None,
                "error": "GEMINI_API_KEY is not configured or google-genai SDK unavailable.",
            }

        now = time.monotonic()
        if self._quota_exhausted_until > now:
            rem = int(self._quota_exhausted_until - now)
            return {
                "ok": False,
                "text": "",
                "model_used": settings.GEMINI_MODEL,
                "error": f"Gemini quota cooldown active ({rem}s remaining).",
            }

        primary = (model_override or settings.GEMINI_MODEL).strip()
        fallback = (getattr(settings, "GEMINI_FALLBACK_MODEL", "") or "").strip()
        models_to_try = [primary] + ([fallback] if fallback and fallback != primary else [])
        max_retries = max(0, int(getattr(settings, "GEMINI_MAX_RETRIES", 2)))
        max_delay = float(getattr(settings, "GEMINI_MAX_RETRY_DELAY_SECONDS", 8.0))
        cooldown_sec = int(getattr(settings, "GEMINI_QUOTA_COOLDOWN_SECONDS", 60))
        last_error = "Unknown Gemini error"
        self._total_requests += 1
        metrics.inc("gemini_requests")

        for model_name in models_to_try:
            for attempt in range(max_retries + 1):
                try:
                    response = client.models.generate_content(
                        model=model_name,
                        contents=contents,
                    )
                    text = (getattr(response, "text", None) or "").strip()
                    if text:
                        self._consecutive_failures = 0
                        self._last_error = None
                        return {
                            "ok": True,
                            "text": text,
                            "model_used": model_name,
                            "error": None,
                        }
                    last_error = f"Empty response returned by {model_name}"
                except Exception as e:
                    err_str = str(e)
                    err_upper = err_str.upper()
                    last_error = f"{model_name}: {err_str[:180]}"
                    is_daily_quota = any(
                        tok in err_upper
                        for tok in ("PER_DAY", "DAILY LIMIT", "BILLING", "QUOTA EXCEEDED FOR METRIC")
                    )
                    is_transient = not is_daily_quota and any(
                        tok in err_upper
                        for tok in ("429", "500", "502", "503", "504", "UNAVAILABLE", "TIMEOUT", "DEADLINE", "RESOURCE_EXHAUSTED")
                    )
                    if is_daily_quota:
                        metrics.inc("gemini_quota_exhaustions")
                        # Open circuit breaker only after all candidate models hit daily quota
                        if model_name == models_to_try[-1]:
                            self._quota_exhausted_until = time.monotonic() + cooldown_sec
                        break
                    if is_transient and attempt < max_retries:
                        retry_after = self._extract_retry_after_seconds(e)
                        backoff = retry_after if retry_after is not None else (0.5 * (2 ** attempt))
                        delay = min(max_delay, max(0.1, backoff) + random.uniform(0.0, 0.4))
                        self._total_retries += 1
                        metrics.inc("gemini_retries")
                        time.sleep(delay)
                        continue
                    break

        self._consecutive_failures += 1
        self._total_failures += 1
        self._last_error = last_error
        metrics.inc("gemini_failures")
        return {
            "ok": False,
            "text": "",
            "model_used": primary,
            "error": last_error,
        }

    def probe_live_capabilities(self, test_vision: bool = True) -> Dict[str, Any]:
        """Run a harmless live check on Gemini text and optional multimodal vision without exposing credentials."""
        if not self.is_gemini_configured():
            res = {
                "gemini_api": "Not configured",
                "gemini_text_generation": "Not configured",
                "gemini_vision": "Not configured",
                "text_model": settings.GEMINI_MODEL,
                "vision_model": getattr(settings, "GEMINI_VISION_MODEL", settings.GEMINI_MODEL),
                "details": "GEMINI_API_KEY is empty in backend .env.",
            }
            self.last_probe_result = res
            return res

        text_res = self.generate_with_retry("Reply with one word: CONNECTED")
        text_status = "Available" if text_res["ok"] else "Error"
        vision_status = "Not tested"
        vision_err = None

        if test_vision and text_res["ok"]:
            try:
                from PIL import Image, ImageDraw
                buf = io.BytesIO()
                img = Image.new("RGB", (200, 70), color=(255, 255, 255))
                draw = ImageDraw.Draw(img)
                draw.rectangle([8, 8, 192, 62], outline=(30, 80, 200), width=2)
                draw.text((20, 26), "EVIDENCE OK", fill=(0, 0, 0))
                img.save(buf, format="PNG")
                vis_res = self.generate_with_retry(
                    contents=[
                        genai_types.Part.from_bytes(data=buf.getvalue(), mime_type="image/png"),
                        "Extract exact text visible in this image.",
                    ],
                    model_override=getattr(settings, "GEMINI_VISION_MODEL", settings.GEMINI_MODEL),
                )
                vision_status = "Available" if vis_res["ok"] else "Error"
                vision_err = vis_res.get("error")
            except Exception as e:
                vision_status = "Error"
                vision_err = str(e)[:160]
        elif test_vision and not text_res["ok"]:
            vision_status = "Error"
            vision_err = text_res.get("error")

        res = {
            "gemini_api": "Available" if text_res["ok"] else "Error",
            "gemini_text_generation": text_status,
            "gemini_vision": vision_status,
            "text_model": text_res.get("model_used") or settings.GEMINI_MODEL,
            "vision_model": getattr(settings, "GEMINI_VISION_MODEL", settings.GEMINI_MODEL),
            "details": text_res.get("error") or vision_err or "Live Gemini API & Vision verified.",
        }
        self.last_probe_result = res
        return res

    @classmethod
    def _requests_formal_report(cls, query: str, mode: str) -> bool:
        if (mode or "qa").lower() != "qa":
            return True
        return bool(cls.FORMAL_REPORT_PATTERN.search(query or ""))

    @classmethod
    def _requests_sources(cls, query: str) -> bool:
        return bool(cls.SOURCE_REQUEST_PATTERN.search(query or ""))

    @staticmethod
    def _strip_inline_citations(text: str) -> str:
        """Remove inline numeric citation markers like [1], [2], [1, 2] outside code blocks and inline code."""
        if not text:
            return ""
        segments = re.split(r'(```[\s\S]*?```|`[^`\n]+`)', text)
        cleaned_segments = []
        for seg in segments:
            if (seg.startswith("```") and seg.endswith("```")) or (seg.startswith("`") and seg.endswith("`")):
                cleaned_segments.append(seg)
                continue
            # Remove bracketed numeric references like [1], [2], [1, 3], [1][2]
            seg = re.sub(r'[ \t]*\[\s*\d+(?:\s*[,;\-–]\s*\d+)*\s*\](?:\s*\[\s*\d+(?:\s*[,;\-–]\s*\d+)*\s*\])*', '', seg)
            # Clean empty parentheses left behind, e.g., "()"
            seg = re.sub(r'[ \t]*\(\s*\)', '', seg)
            # Remove stray spaces before punctuation
            seg = re.sub(r'[ \t]+([.,;:!?])', r'\1', seg)
            # Collapse repeated inline spaces without touching leading indentation
            seg = "\n".join(
                re.sub(r'(?<=\S)[ \t]{2,}', ' ', line).rstrip()
                for line in seg.splitlines()
            )
            cleaned_segments.append(seg)
        result = "".join(cleaned_segments)
        return re.sub(r'\n{3,}', '\n\n', result).strip()

    @classmethod
    def _strip_boilerplate_headings(cls, text: str) -> str:
        """Strip unrequested formal-report section headings from normal conversational answers."""
        if not text:
            return ""
        out_lines = []
        for line in text.splitlines():
            stripped = line.strip()
            if stripped and cls.BOILERPLATE_HEADING_PATTERN.match(stripped):
                continue
            out_lines.append(line)
        return re.sub(r'\n{3,}', '\n\n', "\n".join(out_lines)).strip()

    @staticmethod
    def _build_readable_sources(
        passages: List[Dict[str, Any]],
        doc_title_map: Optional[Dict[str, str]] = None,
    ) -> List[str]:
        """Format readable document titles (and page/slide info) without raw [n] markers."""
        doc_title_map = doc_title_map or {}
        labels: List[str] = []
        for p in passages[:5]:
            chunk = p.get("chunk")
            meta = getattr(chunk, "metadata_json", None) if chunk else p.get("metadata_json") or {}
            doc_id = str(chunk.document_id) if chunk else str(p.get("document_id", ""))
            doc_name = (
                doc_title_map.get(doc_id)
                or (meta.get("source_filename") if isinstance(meta, dict) else None)
                or "Uploaded Document"
            )
            sheet_name = meta.get("sheet_name") if isinstance(meta, dict) else None
            is_slide = bool(meta.get("is_slide")) if isinstance(meta, dict) else False
            if sheet_name:
                loc = f"Sheet: {sheet_name}"
            elif is_slide:
                s_num = meta.get("slide_number") or getattr(chunk, "page_number", p.get("page", 1))
                loc = f"Slide {s_num}"
            else:
                loc = f"Page {getattr(chunk, 'page_number', p.get('page', 1))}"
            label = f"{doc_name} ({loc})"
            if label not in labels:
                labels.append(label)
        return labels

    @staticmethod
    def _normalize_citation_tokens(text: str) -> str:
        """Split comma-grouped bracket references like [1, 2] into discrete [1] [2] tokens."""
        return re.sub(
            r'\[(\d+(?:\s*,\s*\d+)+)\]',
            lambda m: " ".join(f"[{n.strip()}]" for n in m.group(1).split(",") if n.strip()),
            text or "",
        )

    @staticmethod
    def _build_casual_reply(query: str) -> str:
        """Return a natural, concise conversational response matching the user's tone."""
        q_clean = re.sub(r'[^\w\s\']', '', (query or "").lower()).strip()

        if re.search(r'^good\s+(morning|afternoon|evening|night)', q_clean):
            part = re.search(r'good\s+(morning|afternoon|evening|night)', q_clean).group(1)
            if part == "night":
                return "Good night! Feel free to reach out whenever you're ready to continue."
            return f"Good {part}! How can I help you today?"

        if re.search(r'^(how\s+(are\s+you|r\s+u|do\s+you\s+do|is\s+it\s+going|s\s+it\s+going|s\s+everything|kese\s+ho|kaise\s+ho))', q_clean):
            return "I'm doing great, thank you for asking! How can I help you today?"

        if re.search(r'^(thanks|thank\s+you|thx|ty|appreciated)\b', q_clean):
            return "You're welcome! Let me know if there's anything else I can help you with."

        if re.search(r'^(bye|goodbye|see\s+you|see\s+ya|take\s+care|cya)\b', q_clean):
            return "Goodbye! Feel free to come back anytime."

        if re.search(r'^(ok|okay|alright|cool|great|awesome|nice|got\s+it|sounds\s+good|no\s+problem|np)\b', q_clean):
            return "Sounds good! Let me know what you'd like to explore next."

        if re.search(r'^(who\s+(are\s+you|r\s+u)|what\s+are\s+you|what\s+can\s+you\s+do|what\s+is\s+evidenceai|help)', q_clean):
            return (
                "I'm **EvidenceAI**, your document research assistant. You can ask general questions or "
                "select your uploaded PDF, DOCX, PPTX, or spreadsheet files in the Context Bar for "
                "citation-grounded answers and claim verification."
            )

        return "Hello! How can I help you today?"

    def _generate_general_knowledge_answer(
        self,
        query: str,
        conversation_history: Optional[List[Dict[str, str]]] = None,
        use_llm: bool = True,
    ) -> Dict[str, Any]:
        """Answer general conceptual questions without document retrieval or artificial citations."""
        gemini_configured = self.is_gemini_configured()
        history_section = ""
        if conversation_history:
            hist_lines = [
                f"- {turn.get('role', 'user').upper()}: {str(turn.get('content', ''))[:240]}"
                for turn in conversation_history[-4:]
                if turn.get("content")
            ]
            if hist_lines:
                history_section = "Recent conversation:\n" + "\n".join(hist_lines) + "\n\n"

        prompt = (
            "You are a helpful, accurate AI assistant in EvidenceAI.\n"
            "Answer the user's general knowledge question clearly and concisely using clean Markdown.\n"
            "IMPORTANT: Do not invent document citations like [1] or claim to inspect uploaded files, "
            "and optionally mention at the end that you can check their uploaded documents if they ask about them.\n\n"
            f"{history_section}"
            f"Question: {query}\n"
            "Answer:"
        )

        answer_text = None
        provider = "general_knowledge_fallback"
        model_used = "general_knowledge_fallback"
        fallback_reason = None

        if use_llm and (gemini_configured or self._get_client() is not None):
            gem_res = self.generate_with_retry(prompt)
            if gem_res["ok"]:
                answer_text = self._normalize_citation_tokens(gem_res["text"])
                provider = "gemini_general"
                model_used = gem_res["model_used"] or settings.GEMINI_MODEL
            else:
                fallback_reason = gem_res.get("error")

        if not answer_text:
            q_lower = (query or "").lower()
            if "hybrid retrieval" in q_lower:
                answer_text = (
                    "**Hybrid retrieval** combines **dense semantic search** (vector embeddings capturing "
                    "meaning and paraphrases) with **sparse lexical search** (such as BM25 matching exact keywords, "
                    "acronyms, and numbers), typically merging both rankings via Reciprocal Rank Fusion (RRF).\n\n"
                    "If you'd like me to check whether your uploaded documents discuss hybrid retrieval, select a "
                    "document or ask *\"Does my document mention hybrid retrieval?\"*."
                )
            else:
                answer_text = (
                    f"This looks like a general knowledge question (`{query}`), so no uploaded document search was triggered.\n\n"
                    "If you want a grounded answer strictly backed by your uploaded files with citations and claim verification, "
                    "select a document in the Corpus Context menu or mention your document explicitly."
                )

        return {
            "text": answer_text,
            "answer_status": "answered",
            "message_type": "general_knowledge",
            "claims": [],
            "faithfulness": None,
            "is_abstention": False,
            "follow_up_questions": [],
            "engine_info": {
                "gemini_configured": gemini_configured,
                "provider": provider,
                "model": model_used,
                "mode": "general_knowledge",
                "fallback_used": provider != "gemini_general" and gemini_configured,
                "fallback_reason": fallback_reason,
            },
        }

    def generate_answer(
        self,
        query: str,
        passages: List[Dict[str, Any]],
        sufficiency: Dict[str, Any],
        is_conversational: bool = False,
        is_general_knowledge: bool = False,
        is_summary: bool = False,
        mode: str = "qa",
        conversation_history: Optional[List[Dict[str, str]]] = None,
        doc_title_map: Optional[Dict[str, str]] = None,
        use_llm: bool = True,
        selected_doc_count: int = 0,
    ) -> Dict[str, Any]:
        normalized_mode = (mode or "qa").lower()
        if normalized_mode not in self.MODE_INSTRUCTIONS:
            normalized_mode = "qa"
        gemini_configured = self.is_gemini_configured()

        if is_conversational:
            return {
                "text": self._build_casual_reply(query),
                "answer_status": "answered",
                "message_type": "casual",
                "claims": [],
                "faithfulness": None,
                "is_abstention": False,
                "follow_up_questions": [],
                "engine_info": {
                    "gemini_configured": gemini_configured,
                    "provider": "conversational_router",
                    "model": settings.GEMINI_MODEL if gemini_configured else "conversational_router",
                    "mode": normalized_mode,
                }
            }

        if is_general_knowledge:
            return self._generate_general_knowledge_answer(
                query=query,
                conversation_history=conversation_history,
                use_llm=use_llm,
            )

        # Evidence-Based Abstention Check
        if not sufficiency.get("sufficient", False) or not passages:
            logger.info(f"Triggering evidence-based abstention for query: '{query}'")
            if selected_doc_count == 1:
                abstention_text = "I couldn't find sufficient supporting evidence in the selected document."
            elif selected_doc_count > 1:
                abstention_text = "I couldn't find sufficient supporting evidence in the selected documents."
            elif not passages:
                abstention_text = (
                    f"I couldn't find any uploaded document content to answer **\"{query}\"**.\n\n"
                    f"I abstain from guessing when no document is available—please upload or select a relevant file and ask again."
                )
            else:
                abstention_text = (
                    f"I couldn't find sufficient supporting evidence in your uploaded documents for **\"{query}\"**, "
                    f"so I'll abstain from guessing."
                )
            return {
                "text": abstention_text,
                "answer_status": "abstention",
                "claims": [],
                "faithfulness": 0.0,
                "is_abstention": True,
                "follow_up_questions": [],
                "engine_info": {
                    "gemini_configured": gemini_configured,
                    "provider": "abstention_guard",
                    "model": settings.GEMINI_MODEL if gemini_configured else "grounded_synthesizer",
                    "mode": normalized_mode,
                }
            }

        # Deterministic Spreadsheet Calculation Check
        num_result = spreadsheet_service.evaluate_query(query, passages)
        if num_result:
            logger.info(f"Deterministic spreadsheet calculation resolved query='{query[:35]}...'")
            return {
                "text": num_result["text"],
                "answer_status": "answered",
                "claims": num_result["claims"],
                "faithfulness": 100.0,
                "is_abstention": False,
                "follow_up_questions": self._generate_followup_questions(query, passages, doc_title_map),
                "engine_info": {
                    "gemini_configured": gemini_configured,
                    "provider": "deterministic_spreadsheet",
                    "model": "exact_pandas_evaluator",
                    "mode": normalized_mode,
                }
            }

        # Build Grounded Context Blocks using readable document titles (no [1] markers in normal chat)
        wants_formal_report = self._requests_formal_report(query, normalized_mode)
        wants_sources = self._requests_sources(query)
        doc_title_map = doc_title_map or {}
        context_blocks = []
        for idx, p in enumerate(passages, start=1):
            chunk = p.get("chunk")
            content = " ".join((chunk.content if chunk else p.get("passage", "")).split())
            meta = getattr(chunk, "metadata_json", None) if chunk else p.get("metadata_json") or {}
            doc_id = str(chunk.document_id) if chunk else str(p.get("document_id", ""))
            doc_title = doc_title_map.get(doc_id) or (
                meta.get("source_filename") if isinstance(meta, dict) else None
            ) or "Uploaded Document"
            sheet_name = meta.get("sheet_name") if isinstance(meta, dict) else None
            is_slide = bool(meta.get("is_slide")) if isinstance(meta, dict) else False
            if sheet_name:
                pos = f"{doc_title} (Sheet: {sheet_name})"
            elif is_slide:
                s_num = meta.get("slide_number") or getattr(chunk, "page_number", p.get("page", 1))
                s_title = meta.get("slide_title")
                pos = f"{doc_title} (Slide {s_num}" + (f": {s_title}" if s_title else "") + ")"
            elif chunk and hasattr(chunk, "page_number"):
                pos = f"{doc_title} (Page {chunk.page_number})"
            else:
                pos = f"{doc_title} (Page {p.get('page', 1)})"

            neighbor = p.get("neighbor_context")
            block = f"Source {idx} — {pos}:\n{content}"
            if neighbor:
                block += f"\nAdjacent context: {neighbor}"
            context_blocks.append(block)

        combined_context = "\n\n".join(context_blocks)

        history_section = ""
        if conversation_history:
            trimmed_hist = conversation_history[-4:]
            hist_lines = [
                f"- {turn.get('role', 'user').upper()}: {str(turn.get('content', ''))[:260]}"
                for turn in trimmed_hist
                if turn.get("content")
            ]
            if hist_lines:
                history_section = "Recent conversation:\n" + "\n".join(hist_lines) + "\n\n"

        mode_instruction = self.MODE_INSTRUCTIONS.get(normalized_mode, self.MODE_INSTRUCTIONS["qa"])

        source_rule = (
            "At the end, include a brief **Sources** list naming the readable document titles (and page/slide numbers) you used — do NOT use raw numbered brackets like [1], [2], [3]."
            if wants_sources
            else "Do NOT include inline citation numbers (like [1], [2], [3]), source IDs, or reference lists inside the answer."
        )

        heading_rule = (
            "Use clean, helpful Markdown headings matching the requested report format."
            if wants_formal_report
            else (
                "Do NOT use headings like 'Executive Summary', 'Core Thesis/Finding', 'Key Verified Takeaways', "
                "'Operational Implications', 'Evidence Supported', or 'Source Verification'. "
                "Start directly with the answer in natural, simple, ChatGPT-style language using short paragraphs, "
                "simple bullet points (- **Point:** detail) where helpful, and bold key terms. "
                "Keep the answer concise and easy to read unless the user asks for more detail."
            )
        )

        prompt = (
            f"You are a helpful, friendly, and clear AI assistant (similar in tone and clarity to ChatGPT).\n"
            f"Answer the user's question accurately using ONLY the document excerpts provided below.\n"
            f"FORMAT: {mode_instruction}\n\n"
            f"STYLE & ACCURACY RULES:\n"
            f"1. {heading_rule}\n"
            f"2. {source_rule}\n"
            f"3. Write in plain, approachable language with relevant examples from the documents when helpful.\n"
            f"4. Never invent facts, numbers, or claims that are not supported by the document excerpts below. "
            f"If the requested information is not in the excerpts, say clearly that it could not be found in the uploaded documents.\n"
            f"5. If the user writes in Hinglish or another language, reply naturally in the same language or simple clear English matching their preference.\n"
            f"6. Use recent conversation only to resolve references/pronouns; factual answers must still come from the excerpts.\n\n"
            f"{history_section}"
            f"DOCUMENT EXCERPTS:\n"
            f"{combined_context}\n\n"
            f"USER QUESTION:\n"
            f"{query}\n\n"
            f"ANSWER:"
        )

        answer_text = None
        used_provider = "grounded_fallback"
        model_used = "grounded_fallback"
        can_call_gemini = bool(use_llm and (gemini_configured or self._get_client() is not None))
        fallback_used = not can_call_gemini
        fallback_reason = None if can_call_gemini else (
            "Deterministic synthesis selected for evaluation." if (gemini_configured and not use_llm) else "GEMINI_API_KEY not configured."
        )

        gen_start = time.perf_counter()
        if can_call_gemini:
            gem_res = self.generate_with_retry(prompt)
            if gem_res["ok"]:
                raw_text = gem_res["text"].strip()
                cleaned_text = self._strip_inline_citations(raw_text)
                if not wants_formal_report:
                    cleaned_text = self._strip_boilerplate_headings(cleaned_text)
                answer_text = cleaned_text or raw_text
                used_provider = "gemini"
                model_used = gem_res["model_used"] or settings.GEMINI_MODEL
                fallback_used = False
                logger.info(f"Generated clean grounded output via Gemini API ({model_used}, mode={normalized_mode})")
            else:
                fallback_used = True
                fallback_reason = gem_res.get("error") or "Gemini request failed."
                logger.warning(f"Gemini generation fallback triggered ({fallback_reason})")

        if not answer_text:
            synthesized = self._synthesize_grounded_answer(
                query,
                passages,
                is_summary=is_summary,
                mode=normalized_mode,
                doc_title_map=doc_title_map,
                include_sources=wants_sources,
            )
            if can_call_gemini and fallback_reason:
                answer_text = (
                    f"Fallback Notice: Gemini synthesis failed ({fallback_reason}). "
                    f"Showing answer directly from your documents:\n\n{synthesized}"
                )
            else:
                answer_text = synthesized
        generation_latency_ms = int((time.perf_counter() - gen_start) * 1000)

        # Claim-Level Evidence Verification + Answer Correction + Citation Mapping
        verified_claims, faithfulness = claim_verifier.verify_claims(answer_text, passages)
        correction = claim_verifier.correct_answer(
            answer_text,
            verified_claims,
            selected_doc_count=selected_doc_count,
        )
        verification_meta = dict(getattr(claim_verifier, "last_verification_meta", {}) or {})
        verification_latency_ms = int(verification_meta.get("verification_latency_ms", 0) or 0)

        if correction.get("should_abstain"):
            logger.info(f"Claim-level verifier triggered abstention for query: '{query}'")
            return {
                "text": correction["text"],
                "answer_status": "abstention",
                "claims": verified_claims,
                "faithfulness": faithfulness,
                "is_abstention": True,
                "follow_up_questions": [],
                "verification_summary": verification_meta,
                "generation_latency_ms": generation_latency_ms,
                "verification_latency_ms": verification_latency_ms,
                "engine_info": {
                    "gemini_configured": gemini_configured,
                    "provider": "abstention_guard",
                    "model": model_used,
                    "mode": normalized_mode,
                    "fallback_used": fallback_used,
                    "fallback_reason": fallback_reason,
                    "verification_method": verification_meta.get("verification_method"),
                    "verification_fallback_used": bool(verification_meta.get("fallback_used", False)),
                    "verification_fallback_reason": verification_meta.get("fallback_reason"),
                },
            }

        final_answer_text = correction["text"]
        followups = self._generate_followup_questions(query, passages, doc_title_map)

        return {
            "text": final_answer_text,
            "answer_status": "answered",
            "claims": verified_claims,
            "faithfulness": faithfulness,
            "is_abstention": False,
            "follow_up_questions": followups,
            "verification_summary": verification_meta,
            "generation_latency_ms": generation_latency_ms,
            "verification_latency_ms": verification_latency_ms,
            "engine_info": {
                "gemini_configured": gemini_configured,
                "provider": used_provider,
                "model": model_used,
                "mode": normalized_mode,
                "fallback_used": fallback_used,
                "fallback_reason": fallback_reason,
                "verification_method": verification_meta.get("verification_method"),
                "verification_model": verification_meta.get("model"),
                "verification_fallback_used": bool(verification_meta.get("fallback_used", False)),
                "verification_fallback_reason": verification_meta.get("fallback_reason"),
                "answer_corrected": bool(correction.get("corrected", False)),
                "removed_claims_count": int(correction.get("removed_claims_count", 0) or 0),
            }
        }

    def _synthesize_grounded_answer(
        self,
        query: str,
        passages: List[Dict[str, Any]],
        is_summary: bool = False,
        mode: str = "qa",
        doc_title_map: Optional[Dict[str, str]] = None,
        include_sources: bool = False,
    ) -> str:
        """
        Synthesizes clean, natural, document-grounded responses strictly from retrieved passages
        for offline / fallback resilience without cluttering prose with [n] citation numbers.
        """
        doc_title_map = doc_title_map or {}
        top_items = passages[: min(5, len(passages))]

        extracted_snippets = []
        q_words = set(re.findall(r'\b\w+\b', query.lower())) - {
            "what", "is", "the", "for", "in", "of", "to", "a", "an", "are", "and", "compare"
        }

        for idx, p in enumerate(top_items, start=1):
            chunk = p.get("chunk")
            content = chunk.content if chunk else p.get("passage", "")
            meta = getattr(chunk, "metadata_json", None) if chunk else p.get("metadata_json") or {}
            doc_id = str(chunk.document_id) if chunk else str(p.get("document_id", ""))
            doc_name = doc_title_map.get(doc_id) or (
                meta.get("source_filename") if isinstance(meta, dict) else None
            ) or "Source Document"
            sheet_name = meta.get("sheet_name") if isinstance(meta, dict) else None
            is_slide = bool(meta.get("is_slide")) if isinstance(meta, dict) else False
            if sheet_name:
                loc = f"Sheet: {sheet_name}"
            elif is_slide:
                s_num = meta.get("slide_number") or getattr(chunk, "page_number", p.get("page", 1))
                s_title = meta.get("slide_title")
                loc = f"Slide {s_num}" + (f" ({s_title})" if s_title else "")
            else:
                loc = f"Page {getattr(chunk, 'page_number', p.get('page', 1))}"

            is_table = meta.get("is_table", False) if isinstance(meta, dict) else False
            if is_table:
                clean_lines = [
                    l.strip() for l in content.split("\n")
                    if l.strip() and not l.startswith("|-") and l.strip() != "Records:"
                ]
                header_or_meta = [l for l in clean_lines if l.startswith("[") or l.startswith("Headers:") or l.startswith("Summary Statistics:")]
                row_lines = [l for l in clean_lines if l not in header_or_meta]
                scored_rows = []
                for rl in row_lines:
                    rl_words = set(re.findall(r'\b\w+\b', rl.lower()))
                    scored_rows.append((len(q_words.intersection(rl_words)), rl))
                scored_rows.sort(key=lambda x: x[0], reverse=True)
                picked_rows = [rl for _, rl in scored_rows[:3]]
                combined_table = header_or_meta[:2] + picked_rows
                summary = " ".join(combined_table) if combined_table else content[:240]
            else:
                raw_sentences = [s.strip() for s in re.split(r'\n+|(?<=[.!?])\s+', content) if len(s.strip()) > 12]
                scored = []
                for s in raw_sentences:
                    s_words = set(re.findall(r'\b\w+\b', s.lower()))
                    scored.append((len(q_words.intersection(s_words)), s))
                scored.sort(key=lambda x: x[0], reverse=True)
                best = [s for sc, s in scored if sc > 0][:2] or raw_sentences[:2]
                summary = " ".join(best) if best else content[:200]

            summary = summary.strip().replace("|", "/")
            if not summary.endswith("."):
                summary += "."

            extracted_snippets.append({
                "idx": idx,
                "doc_name": doc_name,
                "loc": loc,
                "summary": summary,
            })

        source_footer = ""
        if include_sources:
            readable = self._build_readable_sources(top_items, doc_title_map)
            if readable:
                source_footer = "\n\n**Sources:**\n" + "\n".join(f"- {s}" for s in readable)

        if mode == "structured_table":
            rows = [
                "| Source Document | Location | Key Detail |",
                "|---|---|---|",
            ]
            for item in extracted_snippets:
                rows.append(
                    f"| {item['doc_name']} | {item['loc']} | {item['summary'][:180]} |"
                )
            return "\n".join(rows)

        if mode == "executive_summary":
            lines = ["### Executive Summary\n"]
            for item in extracted_snippets[:4]:
                lines.append(f"- **{item['doc_name']} ({item['loc']}):** {item['summary']}")
            return "\n".join(lines)

        if mode == "technical_summary":
            lines = ["### Technical Summary\n"]
            for item in extracted_snippets[:4]:
                lines.append(f"- **{item['doc_name']} ({item['loc']}):** {item['summary']}")
            return "\n".join(lines)

        if mode == "compare":
            lines = []
            for item in extracted_snippets:
                lines.append(f"- **{item['doc_name']} ({item['loc']}):** {item['summary']}")
            return "\n".join(lines)

        if mode == "research_outline":
            roman = ["I", "II", "III", "IV", "V"]
            lines = []
            for pos, item in enumerate(extracted_snippets):
                numeral = roman[pos] if pos < len(roman) else str(pos + 1)
                lines.append(f"{numeral}. **{item['doc_name']} ({item['loc']})**\n   - {item['summary']}")
            return "\n".join(lines)

        if is_summary and len(extracted_snippets) > 1:
            intro = extracted_snippets[0]["summary"]
            bullets = [f"- {item['summary']}" for item in extracted_snippets[1:4]]
            return f"{intro}\n\nHere are the main points:\n\n" + "\n".join(bullets) + source_footer

        if len(extracted_snippets) == 1:
            return extracted_snippets[0]["summary"] + source_footer

        bullets = [f"- {item['summary']}" for item in extracted_snippets[:3]]
        return "\n".join(bullets) + source_footer

    @staticmethod
    def _generate_followup_questions(
        query: str,
        passages: List[Dict[str, Any]],
        doc_title_map: Optional[Dict[str, str]] = None,
    ) -> List[str]:
        """Derive up to 3 grounded follow-up questions from actual retrieved terms and sources."""
        if not passages:
            return []
        doc_title_map = doc_title_map or {}
        combined_text = " ".join((p.get("chunk").content if p.get("chunk") else p.get("passage", "")) for p in passages[:3])
        acronyms = list(dict.fromkeys(re.findall(r'\b[A-Z]{2,}[A-Z0-9\-]*\b', combined_text)))
        filtered_terms = [t for t in acronyms if t not in {"PDF", "DOCX", "PAGE", "SHEET", "THE", "AND", "FOR"}][:3]

        suggestions: List[str] = []
        if filtered_terms:
            suggestions.append(f"What specific quantitative evidence or criteria does the corpus state about {filtered_terms[0]}?")
        if len(filtered_terms) > 1:
            suggestions.append(f"How do {filtered_terms[0]} and {filtered_terms[1]} interact according to these passages?")

        unique_docs = []
        for p in passages:
            ch = p.get("chunk")
            did = str(ch.document_id) if ch else str(p.get("document_id", ""))
            dname = doc_title_map.get(did)
            if dname and dname not in unique_docs:
                unique_docs.append(dname)
        if len(unique_docs) >= 2:
            suggestions.append(f"Compare claims between {unique_docs[0]} and {unique_docs[1]} on this topic.")
        elif len(suggestions) < 2:
            suggestions.append(f"Summarize the limitations or edge cases related to: {query[:60]}?")

        return suggestions[:3]


answer_generator = AnswerGenerator()
