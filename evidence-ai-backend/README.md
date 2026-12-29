# EvidenceAI Backend — Intelligence You Can Verify

Production-grade, asynchronous FastAPI backend for **Evidence-Aware Adaptive RAG for Document Intelligence** (MCA Final-Year Project).

Unlike naive vector search chatbots that hallucinate or rely on static top-k, EvidenceAI features **genuine adaptive multi-iteration retrieval**, **bidirectional claim-level evidence verification**, **dense-sparse hybrid retrieval**, **Reciprocal Rank Fusion (RRF)**, **calibrated composite reranking**, **entailment classification**, and **evidence-based abstention**.

---

## 1. Adaptive System Architecture

```mermaid
flowchart TD
    User([User / React Frontend]) -->|Query| FastAPIRouter[FastAPI REST API /api/chat/ask]
    FastAPIRouter --> QueryAnalyzer[1. Adaptive Query Complexity Analyzer]
    
    subgraph Adaptive Retrieval Engine
        QueryAnalyzer -->|Routing: Dense / Sparse / Hybrid & k_init| HybridRetriever[2. Hybrid Retriever]
        HybridRetriever --> DenseRetriever[3a. Dense Semantic Search 384-d]
        HybridRetriever --> SparseRetriever[3b. Lexical BM25Okapi Search]
        DenseRetriever --> RRF[4. Reciprocal Rank Fusion k=60]
        SparseRetriever --> RRF
        RRF --> Reranker[5. Lexical-Semantic Coverage Reranker]
        Reranker --> Evaluator[6. Evidence Sufficiency Evaluator]
        Evaluator -->|Insufficient & Budget Remaining| Expand[6b. Iterative Adaptive Expansion Depth +3]
        Expand --> HybridRetriever
    end

    subgraph Generation & Verification
        Evaluator -->|Sufficient: True| AnswerGen[7. Grounded Answer Generator]
        Evaluator -->|Sufficient: False Max Iterations| Abstention[7b. Honest Evidence Abstention]
        AnswerGen --> ClaimVerifier[8. Claim-Level Entailment Verifier]
        ClaimVerifier -->|Supported / Partial / Conflicting / Unsupported| CitationService[9. Citation Deep-Linking]
    end

    CitationService --> Database[(PostgreSQL / pgvector Fallback)]
    CitationService --> Response([Grounded Response + Traceable Citations])
```

---

## 2. Key Features

- **True Multi-Stage Adaptive Retrieval**:
  - Dynamically estimates query complexity to assign initial retrieval depth ($k_{init}$).
  - Performs dense semantic search using normalized 384-dimensional vectors.
  - Performs sparse lexical retrieval using `rank_bm25` (BM25Okapi).
  - Reciprocal Rank Fusion ($k = 60$) resolving score-scale variance without manual weighting.
  - If initial candidate evidence is insufficient, expands retrieval depth iteratively ($k_{next} = k + 3$) with strict deduplication and loop bounds (up to $max\_iterations = 3$).
- **Evidence Sufficiency & Honest Abstention**:
  - Checks if candidate passages substantiate the query before generation.
  - Automatically abstains with verification rationale rather than fabricating ungrounded claims.
- **Claim-Level Entailment Verification**:
  - Deconstructs answers into atomic factual claims.
  - Evaluates entailment into 4 distinct categories:
    - `Supported`
    - `Partially Supported`
    - `Conflicting`
    - `Unsupported`
- **Citation Traceability**:
  - Deep-links every factual assertion `[1]`, `[2]` directly to its source document, page number, and original excerpt.
- **Document Processing**:
  - Page-level extraction for PDF (PyMuPDF), DOCX (python-docx), and TXT.
  - Rejects image-only/scanned PDFs without extractable text layers with a clear user notification.
  - Rejects empty documents (0 readable characters) safely.
- **Real-Time Analytics & Audit Logs**:
  - Database-backed calculation of retrieval precision, recall, MRR, faithfulness, and citation accuracy.
  - Complete retrieval audit logs per inquiry stored in PostgreSQL.

---

## 3. Technology Stack

- **Framework**: Python 3.11+, FastAPI, Uvicorn, Pydantic v2
- **ORM & Database**: SQLAlchemy 2.0, PostgreSQL (pgvector support with in-memory fallback)
- **RAG & NLP**:
  - Google Gemini API (`google-genai` SDK v3.1.0)
  - `rank_bm25` (BM25Okapi)
  - PyMuPDF (`fitz`) for PDF extraction
  - `python-docx` for Word documents
  - `numpy` for vector algebra and cosine similarity
- **Security**: JWT tokens (python-jose), Bcrypt password hashing
- **Testing**: Pytest, HTTPX TestClient

---

## 4. API Specification

| Endpoint | Method | Description |
|---|---|---|
| `/api/auth/register` | `POST` | Register a new researcher account |
| `/api/auth/login` | `POST` | Authenticate and obtain JWT Bearer token |
| `/api/auth/me` | `GET` | Get current authenticated user profile |
| `/api/documents/upload` | `POST` | Upload and index PDF, DOCX, or TXT file |
| `/api/documents` | `GET` | List user documents with search and type filters |
| `/api/documents/{id}` | `GET` | Get document details and chunk counts |
| `/api/documents/{id}/chunks` | `GET` | Retrieve extracted document chunks with page numbers |
| `/api/documents/{id}/file` | `GET` | Stream or download original document file |
| `/api/documents/{id}` | `DELETE` | Cascade delete document, chunks, and citations |
| `/api/chat/ask` | `POST` | Ask question with adaptive hybrid RAG & claim verification |
| `/api/chat/sessions` | `GET` | List user chat verification sessions |
| `/api/chat/sessions` | `POST` | Create a new verification chat session |
| `/api/chat/sessions/{id}` | `GET` | Get complete session thread with citations and claims |
| `/api/chat/sessions/{id}` | `PATCH` | Rename a session thread |
| `/api/chat/sessions/{id}` | `DELETE` | Delete a session thread |
| `/api/evidence` | `GET` | Query evidence registry with verification status filters |
| `/api/citations/{id}` | `GET` | Get individual citation details for deep-linking |
| `/api/analytics` | `GET` | Get aggregated real-time metrics and verification benchmarks |
| `/api/health` | `GET` | Application and PostgreSQL health status |

---

## 5. Local Setup & Testing

### 1. Configure Environment
Copy `.env.example` to `.env`:
```powershell
cp .env.example .env
```
Configure your PostgreSQL connection string in `.env`:
```ini
DATABASE_URL=postgresql+psycopg://postgres:admin@localhost:5432/evidenceai
```
*(Optional)* Add your Gemini API key to enable Gemini LLM & embedding generation:
```ini
GEMINI_API_KEY=your_actual_key_here
```

### 2. Run Database Initializer
```powershell
.\.venv\Scripts\python scripts/init_db.py
```

### 3. Run Automated Tests
Execute the complete test suite (14/14 tests passing):
```powershell
.\.venv\Scripts\python -m pytest tests -v
```

### 4. Start Backend Server
```powershell
.\.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```
API Documentation (Swagger UI): [http://localhost:8000/docs](http://localhost:8000/docs)
