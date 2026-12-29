# EvidenceAI — Evidence-Aware Adaptive RAG for Document Intelligence

**EvidenceAI** is a full-stack, enterprise-grade **Evidence-Aware Adaptive RAG (Retrieval-Augmented Generation)** platform built with **FastAPI**, **React (Vite)**, **PostgreSQL + pgvector**, and **local ONNX Runtime models**. It ingests multi-format documents (including scanned PDFs up to **80 MB** via hybrid OCR), retrieves passages with hybrid semantic + keyword search, reranks evidence with a neural cross-encoder, and verifies factual claims individually against source passages using a neural NLI model before delivering answers.

---

## Key Features

- **Adaptive Query Understanding & Routing:** Classifies queries (simple, complex, comparative, multi-hop) and adapts retrieval depth and expansion strategies dynamically.
- **Hybrid Retrieval + RRF Fusion:** Combines **pgvector** dense vector search (`768`-d `Xenova/multilingual-e5-base@1.0.0` ONNX embeddings) with **BM25** lexical search via **Reciprocal Rank Fusion (RRF)** and strict per-user/per-document isolation.
- **Neural Cross-Encoder Reranking:** Reranks candidate chunks using `cross-encoder/ms-marco-MiniLM-L-6-v2` (ONNX Runtime) with batching and heuristic fallback when unavailable.
- **Claim-Level NLI Evidence Verification:** Decomposes generated answers into factual claims and verifies each against retrieved evidence using `Xenova/nli-deberta-v3-xsmall` (ONNX Runtime), labeling claims as **Supported**, **Partially Supported**, **Unsupported**, or **Contradicted**—with abstention when evidence is insufficient.
- **Natural Conversational Output:** Renders clean, ChatGPT-style Markdown answers by default while keeping full sources, page/slide references, evidence snippets, and verification diagnostics available on demand.
- **Multi-Hop & Cross-Document Intelligence:**
  - Multi-hop query decomposition with provenance across documents.
  - Document-aware **Knowledge Graph** extraction & interactive explorer.
  - Structured **Table Extraction & Numerical Validation** (PDF, DOCX, PPTX, XLSX).
  - Cross-document comparison, contradiction detection, and document version diffing.
- **Large Document Upload (80 MB) + Hybrid OCR:**
  - Supports **PDF, DOCX, DOC, PPTX, PPT, XLSX, XLS, and TXT** up to `80 MB` per file (`MAX_UPLOAD_SIZE_MB=80`).
  - Streaming `.part` uploads with atomic replacement, magic-byte validation, and background processing states (`uploaded → queued → extracting → ocr_processing → chunking → embedding → indexing → completed`).
  - Automatic **Tesseract OCR** (`eng+hin`, English + Hindi + Hinglish, `200` DPI) only for scanned/image-only PDF pages; searchable PDFs use direct PyMuPDF extraction.
- **Slide / PPT Study Studio:** Extracts PPTX slides, shapes, tables, chart data, speaker notes, and slide-level concept graphs.
- **Security & Enterprise Infrastructure:**
  - JWT auth with email OTP verification, password reset, token revocation, and strict per-user document isolation.
  - **Redis** support for rate limiting, OTP limits, token revocation, and shared caching (with process-local in-memory fallback for local dev).
  - **Gemini** reliability layer (`gemini-3.5-flash` / `gemini-3.5-flash-lite`) with exponential backoff, jitter, `Retry-After`, timeouts, and circuit-breaker cooldowns.

---

## Architecture Overview

```mermaid
flowchart LR
    U["User Query / Upload"] --> FE["React + Vite Frontend"]
    FE --> API["FastAPI Backend"]
    API --> ING["Ingestion + Hybrid PDF/OCR"]
    ING --> CH["Chunking + ONNX E5 (768-d)"]
    CH --> DB[("PostgreSQL + pgvector")]
    API --> QA["Adaptive Query Analysis"]
    QA --> RET["Hybrid Search (pgvector + BM25) + RRF"]
    DB --> RET
    RET --> RR["Cross-Encoder Reranker (ONNX)"]
    RR --> GEN["LLM Answer Generation (Gemini)"]
    GEN --> VER["Claim-Level NLI Verifier (ONNX)"]
    VER --> RESP["Verified Answer + Sources + Claims"]
    RESP --> FE
```

---

## Tech Stack

| Layer | Technologies |
| --- | --- |
| **Frontend** | React 19, Vite 8, Tailwind CSS, React Router 7, Recharts, Motion, Lucide Icons, oxlint |
| **Backend** | Python, FastAPI, SQLAlchemy 2, Psycopg 3, Alembic, Uvicorn |
| **Database & Vector Store** | PostgreSQL (`pg17` / `pg18`) + `pgvector` (`vector(768)`) |
| **Caching & Rate Limiting** | Redis 7 (with in-memory dev fallback) |
| **Embeddings (Local ONNX)** | `Xenova/multilingual-e5-base@1.0.0` (`768`-d, multilingual EN/HI/Hinglish) |
| **Reranker (Local ONNX)** | `cross-encoder/ms-marco-MiniLM-L-6-v2` |
| **NLI Verifier (Local ONNX)** | `Xenova/nli-deberta-v3-xsmall` |
| **LLM Generation** | Google Gemini (`gemini-3.5-flash`, fallback `gemini-3.5-flash-lite`) |
| **OCR & Parsing** | Tesseract OCR (`eng+hin`), PyMuPDF, OpenCV, `python-pptx`, `python-docx`, `openpyxl` |
| **Deployment** | Docker, Docker Compose, Nginx (`85m` upload body limit, `300s` timeouts) |

---

## Repository Structure

```text
.
├── evidence-ai-backend/
│   ├── alembic/                 # Database migrations (pgvector, OTP, KG, tables, OCR state)
│   ├── app/
│   │   ├── api/routes/          # Auth, Documents, Chat, Research, Evidence, Intelligence, PPT, Analytics, Health
│   │   ├── core/                # Config, Security, Redis client, Logging, Observability
│   │   ├── models/              # SQLAlchemy models (users, docs, chunks, claims, KG, tables, slides)
│   │   ├── rag/                 # Adaptive retriever, hybrid search, reranker, NLI verifier, generator
│   │   └── services/            # Document/OCR, embeddings, KG, table intelligence, cross-doc, OTP
│   ├── scripts/                 # Benchmarks & evaluation suites
│   ├── tests/                   # Pytest suite (auth, RAG, Phase 3, 80 MB upload & OCR)
│   ├── Dockerfile
│   └── requirements.txt
├── evidence-ai-frontend/
│   ├── public/                  # Brand logos, favicons, vendor assets
│   ├── src/
│   │   ├── components/          # Layout, Auth, Documents, Assistant, Intelligence, PPT, Brand SVG
│   │   ├── context/             # AuthContext, LoadingContext (360° intro), ThemeContext
│   │   ├── landing/             # Public landing experience
│   │   ├── pages/               # Dashboard, Documents, Viewer, Assistant, Evidence Center, Analytics, Settings
│   │   └── services/            # API service clients
│   ├── tests/                   # Node test runner suite (33 frontend tests)
│   ├── Dockerfile
│   └── nginx.conf
├── docker-compose.yml           # PostgreSQL (pgvector) + Redis + Backend + Frontend
├── .env.docker.example          # Secret-free Docker environment template
├── evidenceai_schema.sql        # Reference SQL schema
└── INTEGRATION_REPORT.md
```

---

## Local Development Setup

### Prerequisites
- **Python 3.11+**
- **Node.js 20+**
- **PostgreSQL 16+** with the **`pgvector`** extension (database name: `Evidence_v2`)
- **Tesseract OCR** (optional, required for scanned PDFs; place `eng.traineddata` and `hin.traineddata` in `evidence-ai-backend/storage/tessdata/`)
- **Redis** (optional locally; backend falls back to in-memory rate limiting/cache if unavailable)

### 1. Clone & Configure Environment

```bash
git clone https://github.com/saukatali/Evidence-Aware-Adaptive-RAG-for-Document-Intelligence.git
cd Evidence-Aware-Adaptive-RAG-for-Document-Intelligence
```

Copy the environment templates and fill in your local credentials:

```powershell
# Backend
Copy-Item evidence-ai-backend\.env.example evidence-ai-backend\.env

# Frontend
Copy-Item evidence-ai-frontend\.env.example evidence-ai-frontend\.env
```

> **Security:** Never commit `.env` files, API keys, JWT secrets, uploaded user documents, database dumps, or large ONNX weights.

### 2. Backend Setup (FastAPI)

```powershell
cd evidence-ai-backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# Apply database migrations
alembic upgrade head

# Start FastAPI server (http://127.0.0.1:8000)
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

- Health check: `http://127.0.0.1:8000/api/health`
- Interactive API docs: `http://127.0.0.1:8000/docs`

> Local ONNX model weights (`multilingual-e5-base`, `ms-marco-MiniLM-L-6-v2`, `nli-deberta-v3-xsmall`) are stored under `evidence-ai-backend/storage/models/` (excluded from Git).

### 3. Frontend Setup (React + Vite)

```powershell
cd evidence-ai-frontend
npm install
npm run dev
```

- App URL: `http://localhost:5173/`
- Tip: Append `?intro=1` to replay the animated startup splash screen during development.

---

## Docker Compose Deployment

```bash
cp .env.docker.example .env
# Edit .env and set POSTGRES_PASSWORD, REDIS_PASSWORD, JWT_SECRET_KEY (>=32 chars), and GEMINI_API_KEY

docker compose up --build -d
```

- **Frontend:** `http://localhost`
- **Backend API:** `http://localhost:8000`
- **Health Check:** `http://localhost:8000/api/health`

Persistent Docker volumes are configured for PostgreSQL (`pgdata`), Redis (`redisdata`), uploaded documents (`uploads_data`), and local ONNX models (`models_data`).

---

## Evaluation Benchmarks (Measured — 160 Cases)

Measured with `storage/eval_phase3_results.json` using `Xenova/multilingual-e5-base@1.0.0`, neural cross-encoder reranking, and neural NLI claim verification:

| Category | Cases | Recall@3 | MRR | NDCG@3 | Citation Acc. | Answer Correct. | Avg Latency |
| --- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Overall Retrieval** | 120 | **0.9583** | **0.9619** | **0.9459** | **0.9417** | **0.9417** | `139.7 ms` (`p95: 181.3 ms`) |
| Multi-Hop Reasoning | 35 | 0.9857 | 0.9857 | 0.9779 | 0.9714 | 0.9143 | `148.4 ms` |
| Cross-Document | 30 | 0.9500 | 0.9778 | 0.9366 | 0.9667 | 0.9333 | `112.9 ms` |
| Table Lookup | 25 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | `117.0 ms` |
| Hindi | 15 | 0.8000 | 0.8067 | 0.7700 | 0.7333 | 0.8667 | `141.3 ms` |
| Hinglish | 15 | 1.0000 | 0.9667 | 0.9754 | 0.9333 | 1.0000 | `209.3 ms` |

- **Numerical Accuracy (20 cases):** Exact Match `1.00` (`20/20`), Source Validation `1.00`
- **Contradiction Detection (20 cases):** Accuracy `0.95`, Precision `0.9091`, Recall `1.00`, F1 `0.9524`
- **Mean Faithfulness:** `85.0%`

---

## Testing & Verification

```powershell
# Backend tests
cd evidence-ai-backend
.\.venv\Scripts\python.exe -m pytest

# Frontend unit tests, lint, and production build
cd evidence-ai-frontend
npm test
npm run lint
npm run build
```

---

## Key API Routes

| Prefix | Purpose |
| --- | --- |
| `/api/auth` | Registration, email OTP verification, login, logout/revocation, password reset |
| `/api/documents` | Multi-format upload (`?async_mode=`), upload config, status polling, retry, preview, delete |
| `/api/chat` | Document-grounded & general conversational chat with multi-turn context |
| `/api/research` | Adaptive RAG research inquiries & diagnostics |
| `/api/evidence` | Claim-level verification records & status filtering |
| `/api/intelligence` | Knowledge Graph, extracted tables, cross-document comparison, version diffs |
| `/api/ppt` | Slide extraction, structured canvas, slide concept graphs |
| `/api/analytics` | Workspace metrics & live RAG benchmarks |
| `/api/health` | Service, database, pgvector, ONNX models, Gemini, OCR, and Redis readiness |

---

## Author

**Saukat Ali** — [Evidence-Aware Adaptive RAG for Document Intelligence](https://github.com/saukatali/Evidence-Aware-Adaptive-RAG-for-Document-Intelligence)
