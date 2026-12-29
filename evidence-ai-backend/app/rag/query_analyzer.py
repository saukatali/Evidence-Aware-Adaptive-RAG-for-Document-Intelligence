import re
from typing import Dict, Any, List
from app.core.logging import logger


class QueryAnalyzer:
    """
    Analyzes user queries to determine optimal retrieval strategy, query rewriting,
    sub-query decomposition for multi-part questions, and intent classification.
    """

    GREETING_TOKENS = {
        "hi", "hello", "hellow", "hey", "hola", "namaste", "salam", "assalam",
        "good morning", "good afternoon", "good evening", "good night", "howdy", "sup", "yo",
        "who are you", "what are you", "what can you do", "help", "what is evidenceai",
        "hii", "hiii", "helloo", "hlo", "helo", "kese ho", "kaise ho", "thanks", "thank you",
        "thx", "ty", "bye", "goodbye", "see you", "see ya", "ok", "okay", "cool", "great"
    }

    CASUAL_FULL_PATTERNS = [
        r'^(?:h+e+l+o+w*|h+i+e*|h+e+y+a*|hola|howdy|sup|yo|greetings|namaste|sala+m|assalam|ada+b)(?:\s+(?:there|evidenceai|ai|bot|assistant|friend|everyone|all))?$',
        r'^good\s+(?:morning|afternoon|evening|day|night)(?:\s+(?:evidenceai|ai|everyone))?$',
        r'^(?:gm|gn)$',
        r'^how\s+(?:are\s+you(?:\s+doing)?(?:\s+today)?|r\s+u|do\s+you\s+do|is\s+it\s+going|s\s+it\s+going|s\s+everything|kese\s+ho|kaise\s+ho)$',
        r'^what\s*s\s*up$|^wazzup$',
        r'^(?:who|what)\s+(?:are\s+you|r\s+u)$',
        r'^what\s+can\s+you\s+do(?:\s+for\s+me)?$',
        r'^what\s+is\s+evidenceai$',
        r'^help(?:\s+me)?$',
        r'^(?:thanks?(?:\s+you)?|thank\s+you)(?:\s+(?:very\s+much|so\s+much|a\s+lot|again))?$',
        r'^(?:thx|ty|appreciated)$',
        r'^(?:ok|okay|alright|cool|great|awesome|nice|got\s+it|sounds\s+good|no\s+problem|np)$',
        r'^(?:bye|goodbye|see\s+you(?:\s+later|\s+soon)?|see\s+ya|take\s+care|cya)$',
    ]

    EXPLICIT_DOC_PATTERNS = [
        r'\b(?:my|this|the|uploaded|selected|attached|provided|our|current)\s+(?:\w+\s+){0,2}(?:doc|docs|document|documents|file|files|pdf|pdfs|ppt|pptx|deck|presentations?|slides?|paper|papers|reports?|spreadsheets?|excel|worksheets?|csv|notes?|resume|cv|corpus|material|materials|source|sources|uploads?)\b',
        r'\b(?:slides?|pages?|sheets?|worksheets?|tables?|charts?|graphs?|diagrams?|figures?|sections?|chapters?)\s*(?:#|number|no\.?)?\s*\d+\b',
        r'\b(?:speaker\s+notes|according\s+to|does\s+(?:my|this|the)\b.*\bmention|mentioned\s+in|covered\s+in|stated\s+in|cited\s+in|from\s+(?:my|the\s+uploaded)|in\s+(?:my|the)\s+(?:doc|document|file|ppt|pdf|slide|slides))\b',
    ]

    STRICT_RESEARCH_PATTERNS = [
        r'\b(summarize|summary|overview|executive\s+summary|technical\s+summary|research\s+outline|outline|main\s+topic|main\s+topics|main\s+objective|main\s+objectives|key\s+points|key\s+findings|takeaways|compare|comparison|contrast|contradict|contradictions|cross[- ]document|cross[- ]slide|structured\s+table)\b',
    ]

    GENERAL_KNOWLEDGE_PATTERNS = [
        r'^(?:what\s+(?:is|are|was|were)\s+(?:an?\s+)?[a-z][a-z0-9\s\-/]{2,70}|define\s+[a-z][a-z0-9\s\-/]{2,60}|explain\s+(?:what\s+is\s+|how\s+)?[a-z][a-z0-9\s\-/]{2,70}|how\s+(?:does|do)\s+[a-z][a-z0-9\s\-/]{2,65}\s+work|why\s+(?:is|are|does|do)\s+[a-z][a-z0-9\s\-/]{2,70})$',
    ]

    # True whole-document summary / overview requests only.
    # NOTE: generic phrases like "this document" or "this pdf" are kept strictly in
    # EXPLICIT_DOC_PATTERNS so specific factual questions (e.g. "CEO salary in this document?")
    # never bypass evidence sufficiency / hallucination control.
    SUMMARY_PATTERNS = [
        r'\b(summarize|summary|overview|main\s+topic|main\s+topics|main\s+objective|main\s+objectives|key\s+points|key\s+topics|important\s+topics)\b',
        r'\b(what\s+is\s+this\s+(?:document|file|pdf|deck|presentation)\s+about|about\s+this\s+(?:document|file|pdf)|what\s+does\s+this\s+(?:document|file|pdf)\s+(?:cover|contain|say))\b',
        r'\b(contents?\s+of\s+(?:this|the)\s+(?:document|file|pdf|presentation|deck)|explain\s+this\s+(?:document|file|pdf)|tell\s+me\s+about\s+this\s+(?:document|file|pdf)|what\s+is\s+in\s+this\s+(?:document|file|pdf)|theme\s+of|purpose\s+of|gist|takeaway|takeaways|briefly\s+explain)\b',
        r'\b(summarize|overview|what\s+is\s+covered|what\s+is\s+discussed)\s+(?:on\s+|in\s+)?slides?\s*(?:#|number|no\.?)?\s*\d+\b',
    ]

    COMPARISON_PATTERNS = [
        r'\b(compare|comparison|contrast|versus|vs\.?|difference|differences|similarities|contradict|contradiction|conflict|disagree)\b'
    ]

    EXACT_PATTERNS = [
        r'\b\d+(?:\.\d+)?%?\b',
        r'\b[A-Z]{2,}\b',
        r'"[^"]+"',
        r'[\w\-]+_[\w\-]+',
        r'\b(v\d+|\d+\.\d+)\b',
        r'\b(?:section|chapter|table|fig|page)\s+\d+\b',
    ]
    CASE_SENSITIVE_EXACT_PATTERNS = {r'\b[A-Z]{2,}\b'}
    PRONOUN_REF_PATTERN = re.compile(
        r'\b(it|its|they|their|them|this|that|these|those|iska|iski|iske|uska|uski|uske|ye|wo)\b',
        re.IGNORECASE,
    )
    TOPIC_STOPWORDS = {
        "what", "is", "are", "was", "were", "the", "a", "an", "in", "on", "of", "for", "to",
        "and", "or", "with", "explain", "describe", "tell", "me", "about", "simple", "terms",
        "please", "can", "you", "could", "summarize", "summary", "this", "that", "document",
        "doc", "file", "pdf", "docx", "ppt", "pptx", "sheet", "muje", "mujhe", "ka", "ki",
        "ke", "baare", "bare", "do", "batao", "give", "how", "does", "do", "why",
    }

    CONCEPTUAL_WORDS = {
        "why", "how", "explain", "describe", "compare", "overview", "concept",
        "philosophy", "architecture", "relationship", "difference", "background"
    }

    REWRITE_PREFIXES = [
        r'^(could you please|can you please|please|could you|can you|would you|tell me about|tell me|explain to me|i want to know|let me know)\s+',
    ]

    @classmethod
    def _extract_topic_from_history(cls, conversation_history: List[Dict[str, str]] | None) -> str:
        """Extract key subject terms from the most recent user turn for follow-up pronoun resolution."""
        if not conversation_history:
            return ""
        for turn in reversed(conversation_history):
            if str(turn.get("role", "")).lower() != "user":
                continue
            prev_text = str(turn.get("content", "")).strip()
            if not prev_text:
                continue
            tokens = [
                t for t in re.findall(r'\b[a-zA-Z0-9_\-]+\b', prev_text)
                if len(t) >= 2 and t.lower() not in cls.TOPIC_STOPWORDS
            ]
            if tokens:
                return " ".join(tokens[:4])
        return ""

    @classmethod
    def rewrite_query(
        cls,
        query: str,
        conversation_history: List[Dict[str, str]] | None = None,
    ) -> str:
        """Strip polite conversational filler and resolve short follow-up pronouns from session history."""
        rewritten = " ".join((query or "").strip().split())
        for pattern in cls.REWRITE_PREFIXES:
            rewritten = re.sub(pattern, "", rewritten, flags=re.IGNORECASE).strip()
        rewritten = rewritten or (query or "").strip()

        if conversation_history and len(rewritten.split()) <= 10:
            has_pronoun = bool(cls.PRONOUN_REF_PATTERN.search(rewritten))
            if has_pronoun:
                topic = cls._extract_topic_from_history(conversation_history)
                if topic and not any(tok.lower() in rewritten.lower() for tok in topic.split()):
                    rewritten = f"{rewritten.rstrip('?!.')} {topic}"
        return rewritten

    @classmethod
    def build_sub_queries(cls, rewritten_query: str) -> List[str]:
        """Decompose compound/comparative queries into up to 2 focused retrieval sub-queries."""
        if not rewritten_query:
            return []
        base_clean = rewritten_query.strip(" ?!.,;")
        clauses = [
            c.strip(" ?!.,;")
            for c in re.split(r'\b(?:and also|as well as|versus|vs\.?|compared to|compared with)\b|\?', base_clean, flags=re.IGNORECASE)
            if len(c.strip(" ?!.,;")) >= 10
        ]
        if len(clauses) <= 1 and len(base_clean.split()) >= 6 and " and " in base_clean.lower():
            # Strip leading comparison verb when decomposing "compare X and Y"
            split_target = re.sub(r'^(?:compare|contrast)\s+(?:between\s+)?', '', base_clean, flags=re.IGNORECASE)
            parts = [
                c.strip(" ?!.,;")
                for c in re.split(r'\s+and\s+', split_target, maxsplit=1, flags=re.IGNORECASE)
                if len(c.strip(" ?!.,;")) >= 6
            ]
            if len(parts) == 2:
                clauses = parts

        unique_clauses: List[str] = []
        seen = set()
        for cl in clauses:
            norm = cl.lower()
            if norm not in seen and norm != base_clean.lower():
                seen.add(norm)
                unique_clauses.append(cl)
        return unique_clauses[:2]

    def analyze(
        self,
        query: str,
        mode: str = "qa",
        has_selected_docs: bool = False,
        has_session_doc: bool = False,
        conversation_history: List[Dict[str, str]] | None = None,
    ) -> Dict[str, Any]:
        query_clean = (query or "").strip()
        query_lower = query_clean.lower()
        normalized_space = " ".join(query_lower.split())
        cleaned_punct = re.sub(r'[^\w\s]', '', normalized_space).strip()
        words = query_clean.split()
        word_count = len(words)
        normalized_mode = (mode or "qa").strip().lower()

        has_explicit_doc_ref = any(
            re.search(pat, query_lower) for pat in self.EXPLICIT_DOC_PATTERNS
        )
        # Preserve workspace domain retrieval when queries mention EvidenceAI outside pure intro greetings
        if re.search(r'\bevidenceai\b', query_lower) and cleaned_punct not in {
            "what is evidenceai",
            "who are you",
            "hi evidenceai",
            "hello evidenceai",
            "hey evidenceai",
        }:
            has_explicit_doc_ref = True

        has_strict_research_kw = any(
            re.search(pat, query_lower) for pat in self.STRICT_RESEARCH_PATTERNS
        )

        is_conversational = (
            not has_explicit_doc_ref
            and not has_strict_research_kw
            and (
                cleaned_punct in self.GREETING_TOKENS
                or any(re.search(pat, cleaned_punct) for pat in self.CASUAL_FULL_PATTERNS)
            )
        )

        if is_conversational:
            return {
                "query": query_clean,
                "rewritten_query": query_clean,
                "sub_queries": [],
                "intent": "conversational",
                "message_type": "casual",
                "requires_retrieval": False,
                "requires_verification": False,
                "strategy": "conversational",
                "is_conversational": True,
                "is_general_knowledge": False,
                "is_summary": False,
                "is_comparison": False,
                "is_numerical": False,
                "recommended_top_k": 0,
                "has_exact_tokens": False,
                "has_conceptual_tokens": False,
                "reason": "User query is casual conversation or greeting."
            }

        # Strip optional leading greeting filler from mixed utterances (e.g., "Hi, summarize slide 2")
        effective_query = re.sub(
            r'^(?:hi|hello|hey|thanks|thank you)[\s,!.:-]+',
            '',
            query_clean,
            flags=re.IGNORECASE,
        ).strip() or query_clean
        effective_lower = effective_query.lower()

        is_summary = any(re.search(pat, effective_lower) for pat in self.SUMMARY_PATTERNS)
        is_comparison = any(re.search(pat, effective_lower) for pat in self.COMPARISON_PATTERNS)

        rewritten = self.rewrite_query(effective_query, conversation_history=conversation_history)
        sub_queries = self.build_sub_queries(rewritten)

        # Slide-aware PPT signals
        raw_slide_nums = re.findall(r'\bslides?\s*(?:#|number|no\.?)?\s*(\d+)\b', effective_lower)
        target_slide_numbers = []
        for sn in raw_slide_nums:
            try:
                val = int(sn)
                if val >= 1 and val not in target_slide_numbers:
                    target_slide_numbers.append(val)
            except ValueError:
                pass
        is_cross_slide = (
            len(target_slide_numbers) >= 2
            or bool(re.search(r'\b(across slides|cross[- ]slide|all slides|multiple slides|compare slides|between slides)\b', effective_lower))
        )
        if target_slide_numbers or is_cross_slide:
            has_explicit_doc_ref = True

        requested_element_type = None
        if re.search(r'\b(speaker notes|notes)\b', effective_lower):
            requested_element_type = "speaker_notes"
        elif re.search(r'\b(diagram|flowchart|workflow|pipeline)\b', effective_lower):
            requested_element_type = "diagram"
        elif re.search(r'\b(chart|graph|plot|series)\b', effective_lower):
            requested_element_type = "chart"
        elif re.search(r'\b(table|rows?|columns?)\b', effective_lower):
            requested_element_type = "table"
        elif re.search(r'\b(image|picture|figure|screenshot)\b', effective_lower):
            requested_element_type = "image"

        exact_matches = []
        for pat in self.EXACT_PATTERNS:
            flags = 0 if pat in self.CASE_SENSITIVE_EXACT_PATTERNS else re.IGNORECASE
            found = re.findall(pat, effective_query, flags)
            if found:
                exact_matches.extend(found)

        has_exact = len(exact_matches) > 0
        has_conceptual = any(w.lower() in self.CONCEPTUAL_WORDS for w in effective_query.split())
        is_multi_evidence = bool(sub_queries) or is_summary or is_cross_slide or (
            word_count >= 10 and (" and " in effective_lower or "," in effective_query)
        )

        if is_comparison or is_cross_slide:
            complexity = "comparative"
            strategy = "hybrid"
            recommended_top_k = 7
            reason = "Comparative query requires hybrid RRF retrieval across multiple contrasting passages."
        elif is_multi_evidence:
            complexity = "multi_evidence"
            strategy = "hybrid"
            recommended_top_k = 6 if not is_summary else 5
            reason = "Multi-part or holistic query benefits from hybrid RRF combining semantic and lexical recall."
        elif has_conceptual and not has_exact and word_count >= 8:
            complexity = "complex"
            strategy = "dense"
            recommended_top_k = 5
            reason = "Conceptual explanation query prioritizes dense semantic similarity."
        elif has_exact and not has_conceptual and word_count <= 5:
            complexity = "simple"
            strategy = "hybrid" if word_count >= 3 else "sparse"
            recommended_top_k = 3
            reason = "Short factual query with exact identifier/acronym uses focused top-k retrieval."
        else:
            complexity = "simple" if word_count <= 6 else "complex"
            strategy = "hybrid"
            recommended_top_k = 3 if complexity == "simple" else 5
            reason = "Query combines semantic intent with specific terms; using Reciprocal Rank Fusion."

        NUMERICAL_TERMS = {
            "average", "avg", "mean", "highest", "maximum", "max", "lowest",
            "minimum", "min", "total", "sum", "count", "below", "above", "under", "over"
        }
        is_num = any(t in effective_lower for t in NUMERICAL_TERMS)

        if is_num:
            intent = "numerical"
        elif is_comparison:
            intent = "comparative"
        elif is_summary:
            intent = "document_summary"
        elif has_conceptual:
            intent = "conceptual"
        elif has_exact:
            intent = "lexical"
        else:
            intent = "factual"

        is_research_mode = normalized_mode in {
            "executive_summary",
            "technical_summary",
            "compare",
            "structured_table",
            "research_outline",
        }

        # Distinguish open general-knowledge definitional queries from document-grounded questions
        cleaned_eff = re.sub(r'[^\w\s\-/]', '', effective_lower).strip()
        is_general_pattern = any(
            re.search(pat, cleaned_eff) for pat in self.GENERAL_KNOWLEDGE_PATTERNS
        )
        doc_specific_noun = bool(
            re.search(r'\b(dimension|dimensions|threshold|score|precision|recall|mrr|ndcg|coverage|latency|value|constant|rate)\b', cleaned_eff)
        )
        is_general_knowledge = bool(
            is_general_pattern
            and normalized_mode == "qa"
            and not has_selected_docs
            and not has_session_doc
            and not has_explicit_doc_ref
            and not is_summary
            and not is_comparison
            and not is_num
            and not doc_specific_noun
            and word_count <= 10
        )

        if is_general_knowledge:
            message_type = "general_knowledge"
            requires_retrieval = False
            requires_verification = False
        elif is_research_mode or is_summary or is_comparison or is_cross_slide or has_strict_research_kw:
            message_type = "research"
            requires_retrieval = True
            requires_verification = True
        else:
            message_type = "document_qa"
            requires_retrieval = True
            requires_verification = True

        result = {
            "query": query_clean,
            "rewritten_query": rewritten,
            "sub_queries": sub_queries,
            "intent": intent,
            "complexity": complexity,
            "message_type": message_type,
            "requires_retrieval": requires_retrieval,
            "requires_verification": requires_verification,
            "strategy": strategy,
            "is_conversational": False,
            "is_general_knowledge": is_general_knowledge,
            "is_summary": is_summary,
            "is_comparison": is_comparison,
            "is_numerical": is_num,
            "recommended_top_k": recommended_top_k,
            "has_exact_tokens": has_exact,
            "has_conceptual_tokens": has_conceptual,
            "target_slide_numbers": target_slide_numbers,
            "is_cross_slide": is_cross_slide,
            "requested_element_type": requested_element_type,
            "reason": reason
        }
        logger.debug(
            f"Query analysis result for '{query_clean[:40]}...': type={message_type} strategy={strategy} intent={intent}"
        )
        return result


query_analyzer = QueryAnalyzer()
