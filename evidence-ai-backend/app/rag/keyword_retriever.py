import re
from typing import List, Dict, Any
from rank_bm25 import BM25Okapi
from app.models.document_chunk import DocumentChunk
from app.core.logging import logger


class KeywordRetriever:
    """
    Performs sparse lexical retrieval using the BM25Okapi algorithm
    over tokenized document chunks.
    """

    @staticmethod
    def _tokenize(text: str) -> List[str]:
        # Lowercase and split on non-alphanumeric characters
        tokens = re.findall(r'\b[a-zA-Z0-9_\-]+\b', text.lower())
        return tokens

    def retrieve(
        self,
        query: str,
        chunks: List[DocumentChunk],
        top_k: int = 10
    ) -> List[Dict[str, Any]]:
        if not chunks:
            return []

        query_tokens = self._tokenize(query)
        if not query_tokens:
            return []

        # Tokenize chunk corpus
        corpus = [self._tokenize(chunk.content) for chunk in chunks]
        bm25 = BM25Okapi(corpus)

        raw_scores = bm25.get_scores(query_tokens)
        max_score = max(raw_scores) if len(raw_scores) > 0 and max(raw_scores) > 0 else 1.0

        scored_candidates = []
        for idx, score in enumerate(raw_scores):
            # Normalize BM25 score to 0..1 range.
            # Okapi BM25 yields negative raw scores when df > N/2 in small corpora;
            # clip at 0.0 and fall back to token overlap ONLY when query terms actually occur.
            norm_score = max(0.0, float(score / max_score)) if max_score > 0 else 0.0
            if norm_score == 0.0 and len(corpus) > idx:
                chunk_tokens = corpus[idx]
                overlap = len(set(query_tokens).intersection(chunk_tokens))
                if overlap > 0:
                    norm_score = min(1.0, round(overlap / len(set(query_tokens)), 3))

            # Exclude strictly zero-match chunks so irrelevant passages never pollute RRF fusion
            if norm_score <= 0.0 and float(score) <= 0.0:
                continue

            scored_candidates.append({
                "chunk": chunks[idx],
                "score": norm_score,
                "raw_bm25_score": float(score),
                "strategy": "sparse"
            })

        # Sort descending by normalized score, then raw BM25 score
        scored_candidates.sort(key=lambda x: (x["score"], x["raw_bm25_score"]), reverse=True)
        top_results = scored_candidates[:top_k]

        # Attach sparse 1-indexed rank
        for rank, item in enumerate(top_results, start=1):
            item["rank"] = rank

        logger.debug(f"Sparse BM25 retrieval retrieved {len(top_results)} candidates (top raw score: {top_results[0]['raw_bm25_score'] if top_results else 0.0:.3f})")
        return top_results


keyword_retriever = KeywordRetriever()

