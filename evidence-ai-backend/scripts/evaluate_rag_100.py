"""
Reproducible 108-query Multilingual RAG & Claim Verification Evaluation Suite
for EvidenceAI (English: 56, Hinglish: 28, Multilingual Hindi/ES/FR/DE: 24).

Usage:
    cd evidence-ai-backend
    .venv\\Scripts\\python.exe scripts/evaluate_rag_100.py
"""
import math
import os
import sys
import time
from collections import defaultdict

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.models.document_chunk import DocumentChunk
from app.rag.claim_verifier import ClaimVerifier
from app.rag.hybrid_retriever import hybrid_retriever
from app.rag.neural_models import CachedOnnxCrossEncoder
from app.rag.reranker import LexicalSemanticCoverageReranker, NeuralCrossEncoderReranker
from app.services.embedding_service import embedding_service


def _dcg(rels, k):
    return sum((r / math.log2(i + 2)) for i, r in enumerate(rels[:k]))


def build_corpus():
    raw_docs = [
        ("c-rdbms-acid", "doc-rdbms", 1, "RDBMS_Guide.docx", "RDBMS guarantees strict ACID properties (Atomicity, Consistency, Isolation, Durability) for operational transactions such as banking transfers."),
        ("c-rdbms-scale", "doc-rdbms", 2, "RDBMS_Guide.docx", "RDBMS relies on vertical scaling (scale-up) on a single server with schema-on-write structured tables of rows and columns."),
        ("c-rdbms-mvcc", "doc-rdbms", 3, "RDBMS_Guide.docx", "Multi-Version Concurrency Control (MVCC) allows concurrent readers to see a consistent snapshot without blocking writers in PostgreSQL."),
        ("c-rdbms-sql", "doc-rdbms", 4, "RDBMS_Guide.docx", "Popular RDBMS platforms include MySQL for fast reads, PostgreSQL for strict SQL compliance, and Oracle Database for enterprise clustering."),
        ("c-hadoop-hdfs", "doc-hadoop", 1, "Hadoop_Architecture.docx", "Apache Hadoop uses HDFS distributed storage across clusters of commodity hardware to store massive unstructured datasets with replication."),
        ("c-hadoop-scale", "doc-hadoop", 2, "Hadoop_Architecture.docx", "Hadoop supports horizontal scaling (scale-out) and schema-on-read batch analytics powered by MapReduce and YARN resource management."),
        ("c-rag-hybrid", "doc-rag", 1, "EvidenceAI_Spec.pdf", "EvidenceAI implements hybrid retrieval combining pgvector cosine similarity search with BM25Okapi lexical scoring using Reciprocal Rank Fusion k=60."),
        ("c-rag-rerank", "doc-rag", 2, "EvidenceAI_Spec.pdf", "The neural cross-encoder reranker uses cross-encoder/ms-marco-MiniLM-L-6-v2 via ONNX Runtime with batching and LRU caching."),
        ("c-rag-nli", "doc-rag", 3, "EvidenceAI_Spec.pdf", "Claim-level evidence verification uses Xenova/nli-deberta-v3-xsmall to classify factual claims as SUPPORTED, PARTIALLY_SUPPORTED, UNSUPPORTED, or CONTRADICTED."),
        ("c-rag-abst", "doc-rag", 4, "EvidenceAI_Spec.pdf", "When retrieved evidence fails sufficiency thresholds, the abstention guard refuses to guess and returns zero fabricated citations."),
        ("c-sec-jwt", "doc-sec", 1, "Security_Policy.pdf", "Authentication uses bcrypt password hashing and HS256 JWT tokens with token_version revocation after password resets."),
        ("c-sec-otp", "doc-sec", 2, "Security_Policy.pdf", "Email verification uses 6-digit OTP codes valid for 5 minutes with a 60-second resend cooldown and a maximum of 5 verification attempts."),
        ("c-bill-deliv", "doc-billing", 1, "Billing_Guide_Hinglish.txt", "Jab customer ka order deliver ho jata hai, tab invoice PDF billing section se download ki ja sakti hai."),
        ("c-bill-days", "doc-billing", 2, "Billing_Guide_Hinglish.txt", "Standard delivery me item 3 se 5 business days me pahunch jata hai aur express shipping me 24 ghante lagte hain."),
        ("c-bill-refund", "doc-billing", 3, "Billing_Guide_Hinglish.txt", "Order cancel karne par refund 5 se 7 working days me original payment method me wapas aa jata hai."),
        ("c-bill-gst", "doc-billing", 4, "Billing_Guide_Hinglish.txt", "Har billing receipt me GST tax breakdown, order ID, seller address, aur warranty validity mention hoti hai."),
        ("c-ml-hi", "doc-multi", 1, "Multilingual_FAQ.txt", "PostgreSQL एक रिलेशनल डेटाबेस है जो ACID लेनदेन और pgvector के माध्यम से 768 आयाम वाले वेक्टर खोज का समर्थन करता है।"),
        ("c-ml-es", "doc-multi", 2, "Multilingual_FAQ.txt", "La recuperación híbrida combina búsqueda vectorial semántica en pgvector con búsqueda léxica BM25 mediante fusión recíproca RRF."),
        ("c-ml-fr", "doc-multi", 3, "Multilingual_FAQ.txt", "La vérification au niveau des affirmations classe chaque fait comme pris en charge, partiellement pris en charge, non pris en charge ou contredit."),
        ("c-ml-de", "doc-multi", 4, "Multilingual_FAQ.txt", "Die Sicherheitsrichtlinie erfordert Bcrypt-Passwort-Hashing, JWT-Tokens und eine OTP-Gültigkeit von genau fünf Minuten."),
    ]
    # Deterministic local embeddings keep evaluation 100% reproducible offline & fast
    chunks = []
    for idx, (cid, did, page, fname, text) in enumerate(raw_docs):
        emb = embedding_service._generate_dense_vector(text)
        chunks.append(DocumentChunk(
            id=cid,
            document_id=did,
            chunk_index=idx,
            page_number=page,
            content=text,
            embedding=emb,
            metadata_json={"source_filename": fname},
        ))
    return chunks


def build_queries():
    # (lang, query, relevant_ids) — 108 total labeled queries: 56 en, 28 hinglish, 24 multilingual
    en = [
        ("What guarantees ACID transactions in RDBMS?", ["c-rdbms-acid"]),
        ("Explain Atomicity Consistency Isolation Durability", ["c-rdbms-acid"]),
        ("Which database properties protect banking transfers?", ["c-rdbms-acid"]),
        ("Does RDBMS enforce ACID compliance?", ["c-rdbms-acid"]),
        ("How does RDBMS scale on a single server?", ["c-rdbms-scale"]),
        ("Does RDBMS use schema-on-write or schema-on-read?", ["c-rdbms-scale"]),
        ("Describe vertical scaling in relational databases", ["c-rdbms-scale"]),
        ("How are rows and columns structured in RDBMS?", ["c-rdbms-scale"]),
        ("What is MVCC in PostgreSQL?", ["c-rdbms-mvcc"]),
        ("How do concurrent readers avoid blocking writers?", ["c-rdbms-mvcc"]),
        ("Explain Multi-Version Concurrency Control snapshot", ["c-rdbms-mvcc"]),
        ("Which concurrency control mechanism does PostgreSQL use?", ["c-rdbms-mvcc"]),
        ("Which RDBMS is known for fast reads?", ["c-rdbms-sql"]),
        ("List popular relational database platforms", ["c-rdbms-sql"]),
        ("Which database offers enterprise clustering?", ["c-rdbms-sql"]),
        ("What makes PostgreSQL popular for SQL compliance?", ["c-rdbms-sql"]),
        ("How does Apache Hadoop store unstructured datasets?", ["c-hadoop-hdfs"]),
        ("Explain HDFS distributed storage with replication", ["c-hadoop-hdfs"]),
        ("Where does Hadoop run commodity hardware clusters?", ["c-hadoop-hdfs"]),
        ("Which storage layer powers Apache Hadoop?", ["c-hadoop-hdfs"]),
        ("How does Hadoop achieve horizontal scaling?", ["c-hadoop-scale"]),
        ("What are MapReduce and YARN used for?", ["c-hadoop-scale"]),
        ("Explain schema-on-read batch analytics in Hadoop", ["c-hadoop-scale"]),
        ("Compare scale-out architecture in Hadoop", ["c-hadoop-scale"]),
        ("What is the RRF k parameter in EvidenceAI?", ["c-rag-hybrid"]),
        ("How does hybrid retrieval combine pgvector and BM25?", ["c-rag-hybrid"]),
        ("Explain Reciprocal Rank Fusion k=60", ["c-rag-hybrid"]),
        ("Which lexical scorer pairs with pgvector cosine search?", ["c-rag-hybrid"]),
        ("Which neural cross-encoder model performs reranking?", ["c-rag-rerank"]),
        ("How does ms-marco-MiniLM-L-6-v2 run locally?", ["c-rag-rerank"]),
        ("What caching speeds up the ONNX reranker?", ["c-rag-rerank"]),
        ("Describe ONNX Runtime batching for reranking", ["c-rag-rerank"]),
        ("Which NLI model verifies factual claims?", ["c-rag-nli"]),
        ("List the four claim verification statuses", ["c-rag-nli"]),
        ("How does Xenova nli-deberta-v3-xsmall classify claims?", ["c-rag-nli"]),
        ("How are contradicted claims detected?", ["c-rag-nli"]),
        ("When does the abstention guard trigger?", ["c-rag-abst"]),
        ("What happens when evidence fails sufficiency thresholds?", ["c-rag-abst"]),
        ("Does abstention emit fabricated citations?", ["c-rag-abst"]),
        ("How does EvidenceAI refuse to guess?", ["c-rag-abst"]),
        ("Which password hashing algorithm is used?", ["c-sec-jwt"]),
        ("How are JWT tokens revoked after password reset?", ["c-sec-jwt"]),
        ("Explain token_version and HS256 JWT authentication", ["c-sec-jwt"]),
        ("How does bcrypt secure user passwords?", ["c-sec-jwt"]),
        ("How long is the email OTP valid?", ["c-sec-otp"]),
        ("What is the OTP resend cooldown duration?", ["c-sec-otp"]),
        ("How many OTP verification attempts are allowed?", ["c-sec-otp"]),
        ("Describe 6-digit email verification OTP rules", ["c-sec-otp"]),
        ("How do RDBMS and Hadoop differ on scaling?", ["c-rdbms-scale", "c-hadoop-scale"]),
        ("Compare vertical scale-up vs horizontal scale-out", ["c-rdbms-scale", "c-hadoop-scale"]),
        ("Compare hybrid retrieval and neural reranking", ["c-rag-hybrid", "c-rag-rerank"]),
        ("How do JWT auth and OTP verification work together?", ["c-sec-jwt", "c-sec-otp"]),
        ("How does EvidenceAI prevent hallucinated answers?", ["c-rag-nli", "c-rag-abst"]),
        ("Compare RDBMS ACID properties and MVCC concurrency", ["c-rdbms-acid", "c-rdbms-mvcc"]),
        ("What billing invoice can be downloaded after order delivery?", ["c-bill-deliv"]),
        ("How many business days does standard delivery take?", ["c-bill-days"]),
    ]

    hinglish = [
        ("Customer ka order deliver hone ke baad invoice kaise download kare?", ["c-bill-deliv"]),
        ("Order deliver hone par billing PDF kaha milti hai?", ["c-bill-deliv"]),
        ("Billing section se invoice download kab kar sakte hain?", ["c-bill-deliv"]),
        ("Delivered order ka invoice PDF milega kya?", ["c-bill-deliv"]),
        ("Standard delivery me item kitne dino me pahunchta hai?", ["c-bill-days"]),
        ("Express shipping me order kitne ghante me deliver hota hai?", ["c-bill-days"]),
        ("Delivery time 3 se 5 business days kiska hai?", ["c-bill-days"]),
        ("Fast delivery kitne time me hoti hai?", ["c-bill-days"]),
        ("Order cancel karne par refund kitne dino me wapas aata hai?", ["c-bill-refund"]),
        ("Refund kis payment method me credit hota hai?", ["c-bill-refund"]),
        ("Cancel order refund time 5 se 7 working days hai kya?", ["c-bill-refund"]),
        ("Agar order cancel karu to paisa kab wapas milega?", ["c-bill-refund"]),
        ("Billing receipt me kya kya details mention hoti hain?", ["c-bill-gst"]),
        ("Receipt me GST tax breakdown aur warranty hota hai kya?", ["c-bill-gst"]),
        ("Order ID aur seller address billing receipt me dikhta hai?", ["c-bill-gst"]),
        ("Warranty validity receipt me kaha hoti hai?", ["c-bill-gst"]),
        ("RDBMS me ACID properties kya hoti hain?", ["c-rdbms-acid"]),
        ("RDBMS vertical scaling kaise karta hai?", ["c-rdbms-scale"]),
        ("PostgreSQL me MVCC ka kaam kya hai?", ["c-rdbms-mvcc"]),
        ("MySQL aur Oracle me kya fark hai?", ["c-rdbms-sql"]),
        ("Hadoop HDFS kaise kaam karta hai?", ["c-hadoop-hdfs"]),
        ("Hadoop horizontal scaling aur MapReduce batao", ["c-hadoop-scale"]),
        ("Hybrid retrieval me pgvector aur BM25 kaise milte hain?", ["c-rag-hybrid"]),
        ("Neural reranker ka model naam kya hai?", ["c-rag-rerank"]),
        ("Claim verification kaunse 4 status deta hai?", ["c-rag-nli"]),
        ("Abstention guard kab trigger hota hai?", ["c-rag-abst"]),
        ("Password reset ke baad JWT token revoke kaise hota hai?", ["c-sec-jwt"]),
        ("Email OTP kitne minute valid rehta hai?", ["c-sec-otp"]),
    ]

    multilingual = [
        ("PostgreSQL में ACID और pgvector वेक्टर खोज कैसे काम करती है?", ["c-ml-hi"]),
        ("768 आयाम वाले वेक्टर समर्थन वाला डेटाबेस कौन सा है?", ["c-ml-hi"]),
        ("क्या PostgreSQL एक रिलेशनल डेटाबेस है?", ["c-ml-hi"]),
        ("pgvector के माध्यम से वेक्टर खोज", ["c-ml-hi"]),
        ("रिलेशनल डेटाबेस और ACID लेनदेन की जानकारी", ["c-ml-hi"]),
        ("ACID लेनदेन का समर्थन कौन करता है?", ["c-ml-hi"]),
        ("¿Cómo combina la recuperación híbrida pgvector y BM25?", ["c-ml-es"]),
        ("Explica la fusión recíproca RRF en búsqueda vectorial", ["c-ml-es"]),
        ("¿Qué es la búsqueda léxica BM25 combinada con pgvector?", ["c-ml-es"]),
        ("búsqueda vectorial semántica en español", ["c-ml-es"]),
        ("combinación de pgvector con BM25", ["c-ml-es"]),
        ("fusión recíproca RRF", ["c-ml-es"]),
        ("Comment fonctionne la vérification au niveau des affirmations ?", ["c-ml-fr"]),
        ("Quelles sont les catégories de vérification des faits ?", ["c-ml-fr"]),
        ("Affirmations prises en charge ou contredites", ["c-ml-fr"]),
        ("vérification des affirmations et faits", ["c-ml-fr"]),
        ("partiellement pris en charge ou non pris en charge", ["c-ml-fr"]),
        ("classe chaque fait en français", ["c-ml-fr"]),
        ("Was erfordert die Sicherheitsrichtlinie für Passwörter?", ["c-ml-de"]),
        ("Wie lange ist der OTP-Code gültig laut Richtlinie?", ["c-ml-de"]),
        ("Bcrypt-Passwort-Hashing und JWT-Tokens", ["c-ml-de"]),
        ("OTP-Gültigkeit von fünf Minuten", ["c-ml-de"]),
        ("Sicherheitsrichtlinie JWT Tokens", ["c-ml-de"]),
        ("Wie schützt Bcrypt die Passwörter?", ["c-ml-de"]),
    ]

    all_q = (
        [("en", q, rel) for q, rel in en]
        + [("hinglish", q, rel) for q, rel in hinglish]
        + [("multilingual", q, rel) for q, rel in multilingual]
    )
    assert len(all_q) == 108, f"Expected 108 queries, got {len(all_q)}"
    return all_q


def build_claim_eval_set(chunk_map):
    def p(cid):
        c = chunk_map[cid]
        return {"chunk": c, "documentName": c.metadata_json["source_filename"], "rerank_score": 0.9}

    return [
        # English (12)
        ("en", "RDBMS guarantees strict ACID properties for banking transfers.", [p("c-rdbms-acid")], "SUPPORTED", "c-rdbms-acid"),
        ("en", "Relational databases ensure atomic, consistent, isolated, and durable transactions.", [p("c-rdbms-acid")], "SUPPORTED", "c-rdbms-acid"),
        ("en", "PostgreSQL MVCC lets concurrent readers see consistent snapshots without blocking writers.", [p("c-rdbms-mvcc")], "SUPPORTED", "c-rdbms-mvcc"),
        ("en", "EvidenceAI pairs pgvector cosine search with BM25Okapi using RRF k=60.", [p("c-rag-hybrid")], "SUPPORTED", "c-rag-hybrid"),
        ("en", "Email OTP codes stay valid for 5 minutes with up to 5 attempts.", [p("c-sec-otp")], "SUPPORTED", "c-sec-otp"),
        ("en", "RDBMS guarantees ACID properties with 99.99% uptime SLA.", [p("c-rdbms-acid")], "PARTIALLY_SUPPORTED", "c-rdbms-acid"),
        ("en", "Email OTP codes stay valid for 15 minutes with up to 5 attempts.", [p("c-sec-otp")], "PARTIALLY_SUPPORTED", "c-sec-otp"),
        ("en", "RDBMS uses horizontal scaling across thousands of commodity nodes.", [p("c-rdbms-scale")], "CONTRADICTED", "c-rdbms-scale"),
        ("en", "Apache Hadoop never uses HDFS distributed storage.", [p("c-hadoop-hdfs")], "CONTRADICTED", "c-hadoop-hdfs"),
        ("en", "The abstention guard always fabricates random citations.", [p("c-rag-abst")], "CONTRADICTED", "c-rag-abst"),
        ("en", "Quantum teleportation accelerates rocket propulsion in Mars orbit.", [p("c-rdbms-acid"), p("c-hadoop-hdfs")], "UNSUPPORTED", None),
        ("en", "The CEO earns eight million dollars in annual stock options.", [p("c-sec-jwt"), p("c-bill-deliv")], "UNSUPPORTED", None),
        # Hinglish (6)
        ("hinglish", "When a customer order is delivered, the invoice PDF can be downloaded from billing.", [p("c-bill-deliv")], "SUPPORTED", "c-bill-deliv"),
        ("hinglish", "Standard delivery takes 3 to 5 business days.", [p("c-bill-days")], "SUPPORTED", "c-bill-days"),
        ("hinglish", "Standard delivery takes 3 to 5 business days and costs 500 rupees.", [p("c-bill-days")], "PARTIALLY_SUPPORTED", "c-bill-days"),
        ("hinglish", "Express shipping takes 72 hours to deliver orders.", [p("c-bill-days")], "PARTIALLY_SUPPORTED", "c-bill-days"),
        ("hinglish", "Order cancellation refunds take 90 working days instead of 5 to 7 days.", [p("c-bill-refund")], "PARTIALLY_SUPPORTED", "c-bill-refund"),
        ("hinglish", "Billing receipts include drone tracking coordinates for every parcel.", [p("c-bill-gst")], "UNSUPPORTED", None),
        # Multilingual (6)
        ("multilingual", "La recuperación híbrida combina pgvector con BM25 mediante RRF.", [p("c-ml-es")], "SUPPORTED", "c-ml-es"),
        ("multilingual", "Die Sicherheitsrichtlinie erfordert Bcrypt-Passwort-Hashing und JWT-Tokens.", [p("c-ml-de")], "SUPPORTED", "c-ml-de"),
        ("multilingual", "La vérification classe les faits comme pris en charge ou contredit.", [p("c-ml-fr")], "SUPPORTED", "c-ml-fr"),
        ("multilingual", "PostgreSQL supports ACID transactions and 768-dimensional vectors.", [p("c-ml-hi")], "SUPPORTED", "c-ml-hi"),
        ("multilingual", "Die Sicherheitsrichtlinie erlaubt unverschlüsselte Passwörter ohne JWT.", [p("c-ml-de")], "CONTRADICTED", "c-ml-de"),
        ("multilingual", "La fusión RRF sirve para cocinar arroz con mariscos.", [p("c-ml-es")], "UNSUPPORTED", None),
    ]


def run_retrieval_eval(chunks, queries, reranker_obj, k=3):
    orig_embed = embedding_service.embed_text
    embedding_service.embed_text = embedding_service._generate_dense_vector
    try:
        buckets = defaultdict(lambda: {"p": [], "r": [], "mrr": [], "ndcg": [], "lat": []})
        all_b = {"p": [], "r": [], "mrr": [], "ndcg": [], "lat": []}
        for lang, q, rel_ids in queries:
            t0 = time.perf_counter()
            cands = hybrid_retriever.retrieve(q, chunks, top_k=10, strategy="hybrid")
            ranked = reranker_obj.rerank(q, cands, top_n=k, filter_irrelevant=False)
            elapsed = (time.perf_counter() - t0) * 1000.0
            rel_set = set(rel_ids)
            got = [x["chunk"].id for x in ranked[:k]]
            hits = [1 if cid in rel_set else 0 for cid in got]
            p_k = sum(hits) / k
            r_k = sum(hits) / len(rel_set)
            rr = next((1.0 / (idx + 1) for idx, h in enumerate(hits) if h), 0.0)
            ideal = [1] * min(len(rel_set), k)
            ndcg = _dcg(hits, k) / _dcg(ideal, k) if ideal else 0.0
            for target in (buckets[lang], all_b):
                target["p"].append(p_k)
                target["r"].append(r_k)
                target["mrr"].append(rr)
                target["ndcg"].append(ndcg)
                target["lat"].append(elapsed)
    finally:
        embedding_service.embed_text = orig_embed

    def summarize(b):
        n = len(b["p"])
        return {
            "n": n,
            "precision@3": round(sum(b["p"]) / n, 3),
            "recall@3": round(sum(b["r"]) / n, 3),
            "mrr": round(sum(b["mrr"]) / n, 3),
            "ndcg@3": round(sum(b["ndcg"]) / n, 3),
            "avg_ms": round(sum(b["lat"]) / n, 1),
        }

    return {"overall": summarize(all_b), **{k_l: summarize(v) for k_l, v in buckets.items()}}


def run_claim_eval(claim_cases, verifier_obj):
    ok_total = 0
    cit_ok = 0
    cit_total = 0
    faith_grounded = []
    latencies = []
    by_lang = defaultdict(lambda: [0, 0])
    failures = []

    for lang, text, passages, expected, exp_cid in claim_cases:
        t0 = time.perf_counter()
        claims, faith = verifier_obj.verify_claims(text, passages)
        latencies.append((time.perf_counter() - t0) * 1000.0)
        pred = claims[0]["verificationStatus"] if claims else "UNSUPPORTED"
        by_lang[lang][1] += 1
        if pred == expected:
            ok_total += 1
            by_lang[lang][0] += 1
        else:
            failures.append((lang, expected, pred, text[:60]))
        if expected in ("SUPPORTED", "PARTIALLY_SUPPORTED"):
            faith_grounded.append(faith)
        if pred != "UNSUPPORTED" and expected != "UNSUPPORTED":
            cit_total += 1
            if (claims[0].get("supportingEvidence") or {}).get("chunkId") == exp_cid:
                cit_ok += 1

    return {
        "n": len(claim_cases),
        "accuracy": round(ok_total / len(claim_cases), 3),
        "citation_accuracy": round(cit_ok / max(1, cit_total), 3),
        "avg_faithfulness_grounded": round(sum(faith_grounded) / max(1, len(faith_grounded)), 1),
        "avg_verify_ms": round(sum(latencies) / len(latencies), 1),
        "by_lang": {k: f"{v[0]}/{v[1]}" for k, v in by_lang.items()},
        "failures": failures,
    }


def main():
    chunks = build_corpus()
    chunk_map = {c.id: c for c in chunks}
    queries = build_queries()
    claim_cases = build_claim_eval_set(chunk_map)

    heur_rr = LexicalSemanticCoverageReranker()
    neural_rr = NeuralCrossEncoderReranker()
    neural_rr._cross_encoder.is_available()

    heur_ver = ClaimVerifier(nli_encoder=CachedOnnxCrossEncoder("disabled", "storage/models/none", enabled=False))
    neural_ver = ClaimVerifier()
    neural_ver._nli_encoder.is_available()

    print("=== RETRIEVAL EVALUATION (108 queries: 56 EN, 28 Hinglish, 24 Multilingual) ===")
    print("HEURISTIC:", run_retrieval_eval(chunks, queries, heur_rr, k=3))
    print("NEURAL CE:", run_retrieval_eval(chunks, queries, neural_rr, k=3))
    print("  NEURAL CE cache stats:", neural_rr._cross_encoder.cache_hits, "hits /", neural_rr._cross_encoder.cache_misses, "misses")

    print("\n=== CLAIM VERIFICATION EVALUATION (24 labeled claims: 12 EN, 6 Hinglish, 6 Multilingual) ===")
    print("HEURISTIC:", run_claim_eval(claim_cases, heur_ver))
    print("NEURAL NLI:", run_claim_eval(claim_cases, neural_ver))


if __name__ == "__main__":
    main()

