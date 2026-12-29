"""
EvidenceAI Phase 3 Reproducible Evaluation Suite (160 Queries).

Measures real, non-fabricated metrics across:
- Multi-hop reasoning (35 queries)
- Cross-document reasoning (30 queries)
- Table extraction & cell lookup (25 queries)
- Numerical accuracy & source validation (20 queries)
- Contradiction detection (20 claim pairs: 10 conflicting + 10 non-conflicting)
- Multilingual queries: Hindi Devanagari (15) + Hinglish (15)

Total: 160 reproducible test cases executed against local ONNX embeddings
(Xenova/multilingual-e5-base@1.0.0), Neural Cross-Encoder reranker,
Neural NLI verifier (nli-deberta-v3-xsmall), Multi-Hop controller,
and Deterministic Table Intelligence engine.
"""
import json
import math
import os
import sys
import time
from collections import defaultdict
from types import SimpleNamespace
from typing import Any, Dict, List

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import numpy as np

from app.rag.claim_verifier import claim_verifier
from app.rag.hybrid_retriever import hybrid_retriever
from app.rag.multi_hop_retriever import multi_hop_retriever
from app.rag.query_analyzer import query_analyzer
from app.rag.reranker import reranker
from app.services.embedding_service import embedding_service
from app.services.table_intelligence_service import table_intelligence_service


# --- Reproducible Multi-Domain Evaluation Corpus (8 chunks across 4 documents) ---
CORPUS_SPECS = [
    ("c1", "doc-rdbms", "RDBMS_Architecture.pdf", 1,
     "RDBMS stores structured data in tables with rows and columns using a fixed schema-on-write model. "
     "It guarantees ACID properties (Atomicity, Consistency, Isolation, Durability) for banking and OLTP workloads. "
     "PostgreSQL, MySQL, and Oracle Database are leading RDBMS platforms supporting strong concurrency via MVCC."),
    ("c2", "doc-rdbms", "RDBMS_Architecture.pdf", 2,
     "RDBMS scales vertically by upgrading CPU and RAM on a single primary server. "
     "Licensing costs for proprietary enterprise RDBMS systems are typically higher than open-source distributed clusters."),
    ("c3", "doc-hadoop", "Hadoop_BigData_Guide.pdf", 1,
     "Apache Hadoop uses HDFS (Hadoop Distributed File System) to store unstructured and semi-structured data across commodity hardware. "
     "It follows a schema-on-read model and scales horizontally by adding low-cost worker nodes for batch OLAP analytics."),
    ("c4", "doc-hadoop", "Hadoop_BigData_Guide.pdf", 2,
     "MapReduce processes petabyte-scale datasets in parallel with fault tolerance via 3x block replication. "
     "Hadoop is designed for high-throughput batch processing rather than sub-second transactional updates."),
    ("c5", "doc-evidenceai", "EvidenceAI_Spec.docx", 1,
     "EvidenceAI uses Xenova/multilingual-e5-base 768-dimensional ONNX embeddings stored in PostgreSQL with pgvector HNSW indexing. "
     "Hybrid retrieval merges dense vector search and sparse BM25 using Reciprocal Rank Fusion (RRF, k=60). "
     "The neural Cross-Encoder reranker uses cross-encoder/ms-marco-MiniLM-L-6-v2 with heuristic fallback."),
    ("c6", "doc-evidenceai", "EvidenceAI_Spec.docx", 2,
     "Claim-level evidence verification runs local Xenova/nli-deberta-v3-xsmall ONNX inference returning Supported, "
     "Partially Supported, Unsupported, or Contradicted labels. Unsupported claims are removed or trigger abstention. "
     "Phase 2 enforces Redis-backed sliding-window rate limits, SHA-256 JWT revocation, and strict DEBUG=false in production."),
    ("c7", "doc-billing", "Billing_Policy_Hinglish.txt", 1,
     "Customer ka order confirm hone ke baad delivery 5 se 7 working days mein hoti hai. "
     "Invoice aur billing PDF order details page se download kiya ja sakta hai. "
     "Refund request 14 din ke andar submit karni hoti hai aur paisa 7 business days mein wapas aata hai."),
    ("c8", "doc-finance", "Q1_Q4_Metrics.xlsx", 1,
     "Quarterly financial and benchmark results: Q1 revenue 100 cost 60 recall 0.80 latency 140ms; "
     "Q2 revenue 150 cost 80 recall 0.85 latency 120ms; Q3 revenue 200 cost 90 recall 0.91 latency 95ms; "
     "Q4 revenue 250 cost 100 recall 0.95 latency 75ms."),
]

EVAL_HEADERS = ["Quarter", "Revenue", "Cost", "Recall", "Latency_ms"]
EVAL_ROWS = [
    {"Quarter": "Q1", "Revenue": "100", "Cost": "60", "Recall": "0.80", "Latency_ms": "140"},
    {"Quarter": "Q2", "Revenue": "150", "Cost": "80", "Recall": "0.85", "Latency_ms": "120"},
    {"Quarter": "Q3", "Revenue": "200", "Cost": "90", "Recall": "0.91", "Latency_ms": "95"},
    {"Quarter": "Q4", "Revenue": "250", "Cost": "100", "Recall": "0.95", "Latency_ms": "75"},
]


def _build_chunks():
    texts = [s[4] for s in CORPUS_SPECS]
    vecs = embedding_service.embed_documents(texts)
    chunks = []
    for (cid, did, fname, pnum, text), vec in zip(CORPUS_SPECS, vecs):
        chunks.append(
            SimpleNamespace(
                id=cid,
                document_id=did,
                page_number=pnum,
                chunk_index=int(cid[1:]),
                content=text,
                embedding=vec,
                metadata_json={"source_filename": fname, "page_number": pnum},
            )
        )
    return chunks


def _dcg(relevances: List[int]) -> float:
    return sum((2 ** rel - 1) / math.log2(idx + 2) for idx, rel in enumerate(relevances))


def _retrieval_metrics(ranked_ids: List[str], gold_ids: List[str], k: int = 3):
    top_k = ranked_ids[:k]
    hits = [1 if cid in gold_ids else 0 for cid in top_k]
    p_at_k = sum(hits) / k
    r_at_k = sum(hits) / len(gold_ids) if gold_ids else 0.0
    mrr = 0.0
    for idx, cid in enumerate(ranked_ids):
        if cid in gold_ids:
            mrr = 1.0 / (idx + 1)
            break
    ideal = _dcg([1] * min(k, len(gold_ids)))
    ndcg = (_dcg(hits) / ideal) if ideal > 0 else 0.0
    return p_at_k, r_at_k, mrr, ndcg


def _build_retrieval_queries():
    # (category, query, gold_chunk_ids, expected_keyword_in_top)
    multihop = [
        ("multi_hop", "Compare RDBMS ACID transactions and Hadoop HDFS horizontal scaling", ["c1", "c3"], "acid"),
        ("multi_hop", "How does schema-on-write in RDBMS differ from schema-on-read in Hadoop?", ["c1", "c3"], "schema"),
        ("multi_hop", "Contrast vertical scaling in RDBMS and commodity worker node scaling in Hadoop", ["c2", "c3"], "scaling"),
        ("multi_hop", "Explain PostgreSQL MVCC concurrency and EvidenceAI pgvector HNSW indexing", ["c1", "c5"], "hnsw"),
        ("multi_hop", "Combine EvidenceAI embedding model details with its Redis rate limiting security", ["c5", "c6"], "redis"),
        ("multi_hop", "How do BM25 and Reciprocal Rank Fusion work with the Cross-Encoder reranker?", ["c5"], "bm25"),
        ("multi_hop", "What happens to unsupported claims after ONNX NLI verification?", ["c6"], "unsupported"),
        ("multi_hop", "Compare OLTP transactional workloads in RDBMS against batch OLAP in Hadoop", ["c1", "c3"], "olap"),
        ("multi_hop", "Explain Hadoop 3x block replication and why it avoids sub-second transactions", ["c4"], "replication"),
        ("multi_hop", "Compare RDBMS licensing costs and Hadoop low-cost commodity nodes", ["c2", "c3"], "cost"),
        ("multi_hop", "Link EvidenceAI multilingual embeddings to its claim verification labels", ["c5", "c6"], "nli"),
        ("multi_hop", "Which workloads suit PostgreSQL versus MapReduce?", ["c1", "c4"], "mapreduce"),
        ("multi_hop", "Explain Q1 revenue vs Q4 revenue alongside latency reduction", ["c8"], "revenue"),
        ("multi_hop", "How does billing delivery timeframe relate to refund processing days?", ["c7"], "refund"),
        ("multi_hop", "What is the relationship between HNSW indexing and 768-dimensional embeddings?", ["c5"], "768"),
        ("multi_hop", "Compare Oracle Database concurrency and Apache Hadoop fault tolerance", ["c1", "c4"], "fault"),
        ("multi_hop", "How does Phase 2 protect JWT tokens and enforce production DEBUG settings?", ["c6"], "jwt"),
        ("multi_hop", "Explain MySQL structured tables and HDFS unstructured data storage", ["c1", "c3"], "hdfs"),
        ("multi_hop", "Contrast RDBMS single server scale-up and MapReduce parallel petabyte processing", ["c2", "c4"], "petabyte"),
        ("multi_hop", "How does RRF k=60 combine dense search and BM25 before reranking?", ["c5"], "rrf"),
        ("multi_hop", "Connect delivery days in billing policy with invoice PDF download instructions", ["c7"], "invoice"),
        ("multi_hop", "Compare recall improvement from Q1 to Q4 with latency changes", ["c8"], "recall"),
        ("multi_hop", "Explain ACID durability and EvidenceAI abstention on unsupported claims", ["c1", "c6"], "abstain"),
        ("multi_hop", "How are Hadoop clusters scaled compared to enterprise RDBMS licensing?", ["c2", "c3"], "horizontal"),
        ("multi_hop", "Link cross-encoder ms-marco model with heuristic fallback handling", ["c5"], "fallback"),
        ("multi_hop", "Compare structured banking records with semi-structured analytics data", ["c1", "c3"], "banking"),
        ("multi_hop", "Describe DeBERTa NLI inference and SHA-256 token revocation together", ["c6"], "deberta"),
        ("multi_hop", "How does Q2 revenue compare to Q3 cost and latency?", ["c8"], "150"),
        ("multi_hop", "Explain Atomicity Isolation and multi-node fault tolerance", ["c1", "c4"], "isolation"),
        ("multi_hop", "Link Xenova multilingual-e5-base with PostgreSQL pgvector storage", ["c5"], "multilingual"),
        ("multi_hop", "Compare fixed schema databases and schema-on-read big data platforms", ["c1", "c3"], "read"),
        ("multi_hop", "Combine refund window days with business day payout timing", ["c7"], "14"),
        ("multi_hop", "Compare RDBMS CPU RAM upgrades against Hadoop worker nodes", ["c2", "c3"], "ram"),
        ("multi_hop", "Explain BM25 lexical search and neural reranking pipeline order", ["c5"], "reranker"),
        ("multi_hop", "Contrast Q1 latency with Q4 revenue and recall", ["c8"], "250"),
    ]

    cross_doc = [
        ("cross_doc", "Which document mentions PostgreSQL?", ["c1", "c5"], "postgresql"),
        ("cross_doc", "Compare PostgreSQL usage in RDBMS architecture versus EvidenceAI", ["c1", "c5"], "pgvector"),
        ("cross_doc", "Contrast structured RDBMS tables with EvidenceAI hybrid retrieval", ["c1", "c5"], "tables"),
        ("cross_doc", "Which sources discuss latency or speed?", ["c8", "c4"], "latency"),
        ("cross_doc", "Compare RDBMS and Hadoop for data analytics", ["c1", "c3"], "olap"),
        ("cross_doc", "Find cost and hardware tradeoffs across RDBMS and Hadoop documents", ["c2", "c3"], "hardware"),
        ("cross_doc", "How do RDBMS transactions differ from Hadoop batch jobs?", ["c1", "c4"], "batch"),
        ("cross_doc", "Compare evidence verification with transactional integrity guarantees", ["c1", "c6"], "integrity"),
        ("cross_doc", "Where are embeddings and databases discussed together?", ["c5"], "embeddings"),
        ("cross_doc", "Summarize database platforms across all documents", ["c1", "c5"], "mysql"),
        ("cross_doc", "Compare Q3 recall metrics against EvidenceAI reranker model", ["c5", "c8"], "0.91"),
        ("cross_doc", "Which document describes refund and invoice downloads?", ["c7"], "download"),
        ("cross_doc", "Contrast vertical and horizontal scalability approaches across files", ["c2", "c3"], "vertical"),
        ("cross_doc", "Where is Redis mentioned in the corpus?", ["c6"], "redis"),
        ("cross_doc", "Compare MVCC concurrency with 3x block replication", ["c1", "c4"], "mvcc"),
        ("cross_doc", "Which file covers schema-on-read storage?", ["c3"], "hdfs"),
        ("cross_doc", "Find all references to security and access control", ["c6"], "jwt"),
        ("cross_doc", "Compare customer policy timelines and system latency metrics", ["c7", "c8"], "days"),
        ("cross_doc", "What role does pgvector play compared to HDFS?", ["c3", "c5"], "pgvector"),
        ("cross_doc", "Compare open-source distributed clusters with Oracle Database", ["c1", "c2"], "oracle"),
        ("cross_doc", "Which documents explain fallback behavior?", ["c5", "c6"], "fallback"),
        ("cross_doc", "Contrast fixed schema-on-write and quarterly tabular metrics", ["c1", "c8"], "schema"),
        ("cross_doc", "Where are ONNX models specified in the knowledge base?", ["c5", "c6"], "onnx"),
        ("cross_doc", "Compare MapReduce fault tolerance with ACID rollback guarantees", ["c1", "c4"], "acid"),
        ("cross_doc", "Which file mentions commodity hardware?", ["c3"], "commodity"),
        ("cross_doc", "Compare Q4 revenue growth with enterprise RDBMS licensing costs", ["c2", "c8"], "licensing"),
        ("cross_doc", "Where is order confirmation delivery discussed?", ["c7"], "order"),
        ("cross_doc", "Compare BM25 keyword search with structured SQL tables", ["c1", "c5"], "bm25"),
        ("cross_doc", "Identify all neural models across EvidenceAI specification", ["c5", "c6"], "minilm"),
        ("cross_doc", "Compare billing PDF downloads with Phase 2 production hardening", ["c6", "c7"], "pdf"),
    ]

    table_lookup = [
        ("table_lookup", "What was Q1 revenue in the metrics table?", ["c8"], "100"),
        ("table_lookup", "What was Q2 revenue?", ["c8"], "150"),
        ("table_lookup", "What was Q3 revenue?", ["c8"], "200"),
        ("table_lookup", "What was Q4 revenue?", ["c8"], "250"),
        ("table_lookup", "What was Q1 cost?", ["c8"], "60"),
        ("table_lookup", "What was Q2 cost?", ["c8"], "80"),
        ("table_lookup", "What was Q3 cost?", ["c8"], "90"),
        ("table_lookup", "What was Q4 cost?", ["c8"], "100"),
        ("table_lookup", "What was Q1 recall score?", ["c8"], "0.80"),
        ("table_lookup", "What was Q2 recall score?", ["c8"], "0.85"),
        ("table_lookup", "What was Q3 recall score?", ["c8"], "0.91"),
        ("table_lookup", "What was Q4 recall score?", ["c8"], "0.95"),
        ("table_lookup", "What was Q1 latency in ms?", ["c8"], "140"),
        ("table_lookup", "What was Q2 latency in ms?", ["c8"], "120"),
        ("table_lookup", "What was Q3 latency in ms?", ["c8"], "95"),
        ("table_lookup", "What was Q4 latency in ms?", ["c8"], "75"),
        ("table_lookup", "Show quarterly financial benchmark results", ["c8"], "quarterly"),
        ("table_lookup", "List revenue and cost for Q1 and Q2", ["c8"], "revenue"),
        ("table_lookup", "Which quarter has recall 0.95?", ["c8"], "q4"),
        ("table_lookup", "Which quarter has latency 140ms?", ["c8"], "q1"),
        ("table_lookup", "Look up cost value for Q3", ["c8"], "90"),
        ("table_lookup", "Look up revenue for Q2", ["c8"], "150"),
        ("table_lookup", "Compare Q3 recall and Q4 recall in table", ["c8"], "0.91"),
        ("table_lookup", "Find Q4 latency and cost figures", ["c8"], "75"),
        ("table_lookup", "What metrics are tracked across Q1 to Q4?", ["c8"], "latency"),
    ]

    hindi_devanagari = [
        ("hindi", "RDBMS क्या है और यह डेटा कैसे स्टोर करता है?", ["c1"], "rdbms"),
        ("hindi", "RDBMS में ACID गुण क्या होते हैं?", ["c1"], "acid"),
        ("hindi", "Hadoop में HDFS का उपयोग किस लिए होता है?", ["c3"], "hdfs"),
        ("hindi", "MapReduce बड़े डेटासेट को कैसे प्रोसेस करता है?", ["c4"], "mapreduce"),
        ("hindi", "EvidenceAI कौन सा embedding मॉडल उपयोग करता है?", ["c5"], "e5"),
        ("hindi", "BM25 और RRF कैसे काम करते हैं?", ["c5"], "rrf"),
        ("hindi", "Unsupported claims के साथ क्या किया जाता है?", ["c6"], "unsupported"),
        ("hindi", "ग्राहक को ऑर्डर कितने दिनों में डिलीवर होता है?", ["c7"], "5"),
        ("hindi", "रिफंड कितने दिनों के अंदर सबमिट करना होता है?", ["c7"], "14"),
        ("hindi", "Q4 का revenue कितना था?", ["c8"], "250"),
        ("hindi", "Q1 की latency कितनी थी?", ["c8"], "140"),
        ("hindi", "RDBMS की scaling और Hadoop की scaling में अंतर बताओ", ["c2", "c3"], "scaling"),
        ("hindi", "Redis का उपयोग किस काम के लिए किया गया है?", ["c6"], "redis"),
        ("hindi", "इनवॉइस पीडीएफ कहां से डाउनलोड कर सकते हैं?", ["c7"], "invoice"),
        ("hindi", "PostgreSQL और pgvector का क्या काम है?", ["c5"], "pgvector"),
    ]

    hinglish = [
        ("hinglish", "customer ka order kitne dino me deliver hota hai?", ["c7"], "5"),
        ("hinglish", "invoice aur billing pdf kaise download kare?", ["c7"], "invoice"),
        ("hinglish", "refund kitne din ke andar submit karna hota hai?", ["c7"], "14"),
        ("hinglish", "refund ka paisa kitne din me wapas aata hai?", ["c7"], "7"),
        ("hinglish", "rdbms me data kaise store hota hai?", ["c1"], "tables"),
        ("hinglish", "acid properties kyun zaroori hai banking me?", ["c1"], "acid"),
        ("hinglish", "rdbms vertical scaling kaise karta hai?", ["c2"], "cpu"),
        ("hinglish", "hadoop hdfs unstructured data kaise store karta hai?", ["c3"], "hdfs"),
        ("hinglish", "mapreduce fault tolerance kaise maintain karta hai?", ["c4"], "replication"),
        ("hinglish", "evidenceai konsa embedding model use karta hai?", ["c5"], "multilingual"),
        ("hinglish", "cross encoder reranker model ka naam kya hai?", ["c5"], "minilm"),
        ("hinglish", "unsupported claims verify hone ke baad kya hota hai?", ["c6"], "unsupported"),
        ("hinglish", "phase 2 me jwt aur redis security kya hai?", ["c6"], "jwt"),
        ("hinglish", "q4 ka revenue aur recall kitna tha?", ["c8"], "250"),
        ("hinglish", "q1 se q4 me latency kaise kam hui?", ["c8"], "75"),
    ]

    return multihop + cross_doc + table_lookup + hindi_devanagari + hinglish


NUMERICAL_CASES = [
    ("What is the average Revenue?", "Revenue", 175.0),
    ("Calculate the total Revenue", "Revenue", 700.0),
    ("What is the maximum Revenue?", "Revenue", 250.0),
    ("What is the minimum Revenue?", "Revenue", 100.0),
    ("How many rows of Revenue exist?", "Revenue", 4.0),
    ("What is the average Cost?", "Cost", 82.5),
    ("Calculate the total Cost", "Cost", 330.0),
    ("What is the highest Cost?", "Cost", 100.0),
    ("What is the lowest Cost?", "Cost", 60.0),
    ("Count the Cost entries", "Cost", 4.0),
    ("What is the average Recall?", "Recall", 0.8775),
    ("What is the sum of Recall?", "Recall", 3.51),
    ("What is the maximum Recall?", "Recall", 0.95),
    ("What is the minimum Recall?", "Recall", 0.80),
    ("What is the average Latency_ms?", "Latency_ms", 107.5),
    ("What is the total Latency_ms?", "Latency_ms", 430.0),
    ("What is the highest Latency_ms?", "Latency_ms", 140.0),
    ("What is the lowest Latency_ms?", "Latency_ms", 75.0),
    ("What is the difference in Revenue between Q4 and Q1?", "Revenue", 150.0),
    ("What is the ratio of Revenue for Q4 and Q1?", "Revenue", 2.5),
]

CONTRADICTION_CASES = [
    # (premise, hypothesis, expected_contradiction)
    ("RDBMS scales vertically on a single primary server.", "RDBMS cannot scale vertically on a single server.", True),
    ("EvidenceAI uses 768-dimensional ONNX embeddings.", "EvidenceAI uses 128-dimensional ONNX embeddings.", True),
    ("Refund request must be submitted within 14 days.", "Refund requests are never accepted after 2 days.", True),
    ("Hadoop uses HDFS to store unstructured data.", "Hadoop never uses HDFS and only supports relational tables.", True),
    ("Phase 2 enforces DEBUG=false in production.", "Phase 2 requires DEBUG=true in production mode.", True),
    ("Q4 revenue reached 250 with latency of 75ms.", "Q4 revenue dropped to 50 with latency of 500ms.", True),
    ("MapReduce processes datasets with 3x block replication.", "MapReduce disables replication and keeps zero backup copies.", True),
    ("Customer delivery takes 5 to 7 working days.", "Customer delivery always takes 60 working days.", True),
    ("Hybrid retrieval merges dense vectors and BM25 using RRF.", "Hybrid retrieval completely avoids BM25 keyword search.", True),
    ("PostgreSQL supports strong concurrency via MVCC.", "PostgreSQL does not support MVCC concurrency.", True),
    # Non-contradicting / entailed / aligned pairs
    ("RDBMS guarantees ACID properties for transactional workloads.", "ACID transactions are guaranteed by RDBMS systems.", False),
    ("Apache Hadoop uses HDFS across commodity hardware.", "Hadoop stores data in HDFS on low-cost worker nodes.", False),
    ("EvidenceAI uses Xenova/multilingual-e5-base 768-d embeddings.", "The embedding model in EvidenceAI produces 768-dimensional vectors.", False),
    ("Hybrid retrieval combines dense search and BM25 via RRF.", "Reciprocal Rank Fusion merges vector and BM25 rankings.", False),
    ("Unsupported claims are removed or trigger abstention.", "Claims without evidence may be removed by the verifier.", False),
    ("Customer delivery takes 5 to 7 working days.", "Orders arrive in five to seven working days after confirmation.", False),
    ("Invoice PDF can be downloaded from order details.", "Customers download their billing PDF from the order details page.", False),
    ("Q4 recall reached 0.95 with 75ms latency.", "Recall was 0.95 and latency was 75ms in Q4.", False),
    ("Redis powers sliding-window rate limits in Phase 2.", "Phase 2 applies rate limiting backed by Redis.", False),
    ("PostgreSQL supports MVCC concurrency control.", "MVCC provides concurrent access in PostgreSQL.", False),
]


def main():
    print("Building local ONNX corpus embeddings...")
    chunks = _build_chunks()
    ret_queries = _build_retrieval_queries()
    total_cases = len(ret_queries) + len(NUMERICAL_CASES) + len(CONTRADICTION_CASES)
    print(f"Running {total_cases} reproducible Phase 3 evaluation cases...")

    cat_stats = defaultdict(lambda: {"p3": [], "r3": [], "mrr": [], "ndcg3": [], "cit_ok": [], "ans_ok": [], "lat_ms": []})

    for cat, query, gold_ids, expected_kw in ret_queries:
        t0 = time.perf_counter()
        analysis = query_analyzer.analyze(query)
        hops = multi_hop_retriever.decompose_query(query, analysis)
        raw_pool: Dict[str, Any] = {}
        for h in hops:
            hits = hybrid_retriever.retrieve(query=h["subQuery"], chunks=chunks, top_k=5, strategy="hybrid")
            for hit in hits:
                cid = hit["chunk"].id
                if cid not in raw_pool or hit["score"] > raw_pool[cid]["score"]:
                    raw_pool[cid] = hit
        reranked = reranker.rerank(query=query, candidates=list(raw_pool.values()), top_n=5, query_analysis=analysis, filter_irrelevant=False)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0

        ranked_ids = [p["chunk"].id for p in reranked]
        p3, r3, mrr, ndcg3 = _retrieval_metrics(ranked_ids, gold_ids, k=3)
        top3_text = " ".join(p["chunk"].content.lower() for p in reranked[:3])
        ans_ok = 1.0 if expected_kw.lower() in top3_text else 0.0
        cit_ok = 1.0 if (reranked and reranked[0]["chunk"].id in gold_ids) else 0.0

        st = cat_stats[cat]
        st["p3"].append(p3)
        st["r3"].append(r3)
        st["mrr"].append(mrr)
        st["ndcg3"].append(ndcg3)
        st["cit_ok"].append(cit_ok)
        st["ans_ok"].append(ans_ok)
        st["lat_ms"].append(elapsed_ms)

    # Numerical accuracy evaluation (20 queries)
    num_correct = 0
    num_validated = 0
    num_lats = []
    for query, expected_col, expected_val in NUMERICAL_CASES:
        t0 = time.perf_counter()
        matched_idxs = [
            i for i, r in enumerate(EVAL_ROWS)
            if r["Quarter"].lower() in query.lower()
        ]
        # Preserve query order for pairwise diff/ratio (e.g., "between Q4 and Q1")
        if len(matched_idxs) >= 2:
            matched_idxs.sort(key=lambda i: query.lower().find(EVAL_ROWS[i]["Quarter"].lower()))
        calc = table_intelligence_service._evaluate_and_validate_calculation(query, EVAL_HEADERS, EVAL_ROWS, matched_idxs)
        num_lats.append((time.perf_counter() - t0) * 1000.0)
        if calc and calc["validated"]:
            num_validated += 1
        if calc and calc["targetColumn"] == expected_col and abs(calc["result"] - expected_val) <= 0.05:
            num_correct += 1

    # Contradiction detection evaluation (20 claim pairs)
    con_tp = con_tn = con_fp = con_fn = 0
    con_lats = []
    t0 = time.perf_counter()
    pairs = [(p, h) for p, h, _ in CONTRADICTION_CASES]
    logits, _, err = claim_verifier._nli_encoder.predict_batch(pairs)
    con_batch_ms = (time.perf_counter() - t0) * 1000.0
    con_lats.append(con_batch_ms / len(pairs))
    nli_ok = bool(err is None and logits is not None and len(logits) == len(pairs))
    for idx, (premise, hyp, expected_is_contra) in enumerate(CONTRADICTION_CASES):
        if nli_ok:
            probs = claim_verifier._map_nli_probs(logits[idx])
            pred = probs["contradiction"] >= 0.55 and probs["contradiction"] > probs["entailment"]
        else:
            st_lbl, _, _ = claim_verifier._evaluate_entailment(hyp, premise, 0.4)
            pred = st_lbl == "Conflicting"
        if expected_is_contra and pred:
            con_tp += 1
        elif not expected_is_contra and not pred:
            con_tn += 1
        elif not expected_is_contra and pred:
            con_fp += 1
        else:
            con_fn += 1

    con_acc = (con_tp + con_tn) / len(CONTRADICTION_CASES)
    con_prec = con_tp / (con_tp + con_fp) if (con_tp + con_fp) else 0.0
    con_rec = con_tp / (con_tp + con_fn) if (con_tp + con_fn) else 0.0
    con_f1 = (2 * con_prec * con_rec / (con_prec + con_rec)) if (con_prec + con_rec) else 0.0

    # Faithfulness check via live NLI claim verifier on 10 grounded answers from retrieved passages
    faithful_samples = [
        ("RDBMS guarantees ACID properties for banking workloads.", [chunks[0]]),
        ("Apache Hadoop uses HDFS across commodity hardware.", [chunks[2]]),
        ("MapReduce uses 3x block replication for fault tolerance.", [chunks[3]]),
        ("EvidenceAI uses 768-dimensional ONNX embeddings with pgvector HNSW.", [chunks[4]]),
        ("Phase 2 enforces Redis-backed sliding-window rate limits.", [chunks[5]]),
        ("Customer delivery happens in 5 to 7 working days.", [chunks[6]]),
        ("Q4 revenue was 250 with latency 75ms.", [chunks[7]]),
        ("RDBMS scales vertically by upgrading CPU and RAM.", [chunks[1]]),
        ("Claim verification uses Xenova/nli-deberta-v3-xsmall ONNX.", [chunks[5]]),
        ("Refund request must be submitted within 14 days.", [chunks[6]]),
    ]
    faith_scores = []
    for ans_txt, ch_list in faithful_samples:
        passages = [{"chunk": c, "score": 0.9, "rerank_score": 0.9} for c in ch_list]
        _, f_score = claim_verifier.verify_claims(ans_txt, passages)
        faith_scores.append(f_score)

    all_p3, all_r3, all_mrr, all_ndcg3, all_cit, all_ans, all_lat = [], [], [], [], [], [], []
    summary_by_cat = {}
    for cat, st in cat_stats.items():
        all_p3.extend(st["p3"])
        all_r3.extend(st["r3"])
        all_mrr.extend(st["mrr"])
        all_ndcg3.extend(st["ndcg3"])
        all_cit.extend(st["cit_ok"])
        all_ans.extend(st["ans_ok"])
        all_lat.extend(st["lat_ms"])
        summary_by_cat[cat] = {
            "count": len(st["p3"]),
            "precision_at_3": round(float(np.mean(st["p3"])), 4),
            "recall_at_3": round(float(np.mean(st["r3"])), 4),
            "mrr": round(float(np.mean(st["mrr"])), 4),
            "ndcg_at_3": round(float(np.mean(st["ndcg3"])), 4),
            "citation_accuracy": round(float(np.mean(st["cit_ok"])), 4),
            "answer_correctness": round(float(np.mean(st["ans_ok"])), 4),
            "avg_latency_ms": round(float(np.mean(st["lat_ms"])), 1),
        }

    report = {
        "total_cases": total_cases,
        "embedding_model": f"{embedding_service.model_name}@{embedding_service.model_version}",
        "reranker_backend": "neural_cross_encoder" if reranker._cross_encoder.is_available() else "heuristic_fallback",
        "nli_verifier_backend": "neural_nli" if nli_ok else "heuristic_fallback",
        "retrieval_overall": {
            "queries": len(ret_queries),
            "precision_at_3": round(float(np.mean(all_p3)), 4),
            "recall_at_3": round(float(np.mean(all_r3)), 4),
            "mrr": round(float(np.mean(all_mrr)), 4),
            "ndcg_at_3": round(float(np.mean(all_ndcg3)), 4),
            "citation_accuracy": round(float(np.mean(all_cit)), 4),
            "answer_correctness": round(float(np.mean(all_ans)), 4),
            "avg_latency_ms": round(float(np.mean(all_lat)), 1),
            "p95_latency_ms": round(float(np.percentile(all_lat, 95)), 1),
        },
        "by_category": summary_by_cat,
        "numerical_accuracy": {
            "cases": len(NUMERICAL_CASES),
            "exact_match_accuracy": round(num_correct / len(NUMERICAL_CASES), 4),
            "source_validation_rate": round(num_validated / len(NUMERICAL_CASES), 4),
            "avg_latency_ms": round(float(np.mean(num_lats)), 2),
        },
        "contradiction_detection": {
            "cases": len(CONTRADICTION_CASES),
            "accuracy": round(con_acc, 4),
            "precision": round(con_prec, 4),
            "recall": round(con_rec, 4),
            "f1": round(con_f1, 4),
            "tp": con_tp, "tn": con_tn, "fp": con_fp, "fn": con_fn,
            "batch_total_ms": round(con_batch_ms, 1),
        },
        "faithfulness_mean_pct": round(float(np.mean(faith_scores)), 2),
    }

    out_path = os.path.join(os.path.dirname(__file__), "..", "storage", "eval_phase3_results.json")
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    print(json.dumps(report, indent=2))
    print(f"\nSaved full Phase 3 benchmark report to: {os.path.abspath(out_path)}")


if __name__ == "__main__":
    main()

