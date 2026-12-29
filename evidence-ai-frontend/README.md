# EvidenceAI — Intelligence You Can Verify

> **Final-Year MCA Project:** Evidence-Aware Adaptive RAG for Document Intelligence  
> **Product Name:** EvidenceAI  
> **Tagline:** *"Intelligence You Can Verify."*

---

## 🌟 Overview

**EvidenceAI** is a commercial-grade, modern, and light-themed SaaS frontend designed for **Evidence-Aware Adaptive Retrieval-Augmented Generation (RAG)** in document intelligence tasks. Unlike conventional AI chatbots that produce unchecked assertions, EvidenceAI ensures that **every generated claim is strictly traceable and bidirectionally grounded** in authenticated source document passages.

---

## 📸 Visual Design Standard

EvidenceAI follows a clean, minimal, commercial SaaS light theme:
- **Main Background:** `#FFFFFF`
- **Secondary Background:** `#F8FAFC`
- **Primary Blue Accent:** `#2563EB`
- **Dark Text:** `#172554`
- **Secondary / Muted Text:** `#64748B`
- **Subtle Borders:** `#E2E8F0`
- **Verification Statuses:**
  - 🟢 **Supported:** `#16A34A` (Entailed by source text)
  - 🟡 **Partially Supported:** `#D97706` (Incomplete entailment)
  - 🔴 **Unsupported:** `#DC2626` (Hallucinated / missing fact)
  - 🟠 **Conflicting:** `#EA580C` (Corpus contradiction)

---

## 🚀 Key Features & Pages

1. **Dashboard (`/dashboard`)**:
   - Welcome hero banner with stacked document graphics and verified shield.
   - 4 statistics metric cards: Total Documents, Total Questions, Evidence Coverage, and Avg Response Time.
   - Recently uploaded and indexed document cards.
   - Quick action shortcuts (Upload Document, Start Chat, View Analytics, Settings).
   - Recent activity timeline.
   - **Interactive 8-Stage Adaptive Retrieval Pipeline modal**.

2. **Documents Management (`/documents`)**:
   - Drag-and-drop document upload modal supporting PDF, DOCX, and TXT files.
   - Format filtering (PDF, DOCX, TXT) and status filtering (Indexed, Processed, Processing, Uploaded, Failed).
   - Real-time search by title and summary.
   - Grid view and List view toggles.
   - In-app document deletion and status synchronization.

3. **Document Viewer & Chunk Provenance (`/documents/:id`)**:
   - In-document reading sheet with zoom controls (75%–150%) and page navigation.
   - Dual-tab side panel: **Vector Chunks** (with token counts and cosine proximity scores) and **Document Provenance Metadata**.
   - Direct jump navigation from citation references (`?page=...&citation=...`).

4. **AI Assistant (`/assistant`)**:
   - 3-panel professional layout: Inquiry Sessions (Left), Interactive Chat (Center), and Grounding Evidence Panel (Right).
   - Corpus focus selector (switch between ingested documents).
   - Claim-level breakdown for every generative answer.
   - One-click copy, regeneration, and session clearing.

5. **Evidence Verification Center (`/evidence`)**:
   - Full registry of claims mapped to exact source passages.
   - Status filtering across Supported, Partially Supported, Unsupported, and Conflicting.
   - Cosine similarity tracking disassociated from factual entailment.
   - Direct link to inspect citations on their original page in Document Viewer.

6. **Chat History (`/history`)**:
   - Archive of previous inquiry sessions.
   - Keyword search across chat titles and documents.
   - Inline session renaming and deletion.

7. **System Analytics & Benchmarks (`/analytics`)**:
   - Recharts visual data: Inquiries & verified answers trend, 4-status verification distribution (Donut), Retrieval mechanism comparison (Dense vs Sparse vs Hybrid), and weekly ingestion activity.
   - Explicit demonstration disclaimer labeling all sample data until connected to a measured evaluation benchmark.

8. **Settings & System Configuration (`/settings`)**:
   - Researcher profile editor.
   - Password reset with validation.
   - Notification preferences (Hallucination alerts, vector sync).
   - FastAPI base URL testing and mock mode toggle.

9. **Authentication (`/login`, `/register`)**:
   - Clean light-theme login and registration forms with validation and demo pre-fills.

---

## 🛠️ Technology Stack

- **Framework:** React.js 19 + Vite 8
- **Language:** JavaScript (ES6+ Modules, JSX)
- **Styling:** Tailwind CSS v3 with customized design tokens
- **Routing:** React Router DOM v7
- **Icons:** Lucide React
- **Data Visualization:** Recharts
- **HTTP Client:** Axios (Centralized API client with mock mode toggle)
- **Notifications:** React Hot Toast + Sonner

---

## 📂 Project Architecture

```
evidence-ai-frontend/
├── index.html
├── package.json
├── postcss.config.js
├── tailwind.config.js
├── vite.config.js
├── .env.example
├── .env
├── src/
│   ├── main.jsx
│   ├── App.jsx
│   ├── index.css
│   ├── context/
│   │   └── AuthContext.jsx
│   ├── services/
│   │   ├── api.js
│   │   ├── authService.js
│   │   ├── documentService.js
│   │   ├── chatService.js
│   │   ├── evidenceService.js
│   │   └── analyticsService.js
│   ├── mock/
│   │   └── mockData.js
│   ├── components/
│   │   ├── common/
│   │   │   ├── Logo.jsx
│   │   │   ├── StatusBadge.jsx
│   │   │   ├── EvidenceBadge.jsx
│   │   │   ├── EmptyState.jsx
│   │   │   ├── LoadingSpinner.jsx
│   │   │   └── AdaptivePipelineModal.jsx
│   │   ├── layout/
│   │   │   ├── AppLayout.jsx
│   │   │   ├── Sidebar.jsx
│   │   │   └── Topbar.jsx
│   │   └── documents/
│   │       └── UploadModal.jsx
│   └── pages/
│       ├── Login.jsx
│       ├── Register.jsx
│       ├── Dashboard.jsx
│       ├── Documents.jsx
│       ├── DocumentViewer.jsx
│       ├── Assistant.jsx
│       ├── EvidenceCenter.jsx
│       ├── ChatHistory.jsx
│       ├── Analytics.jsx
│       └── Settings.jsx
```

---

## 💻 Installation & Quickstart

### Prerequisites
- Node.js (v18 or higher; tested on v22)
- npm (v9 or higher)

### 1. Navigate to the project directory
```bash
cd "d:/Evidence-Aware Adaptive RAG for Document Intelligence/evidence-ai-frontend"
```

### 2. Install dependencies (if not already installed)
```bash
npm install
```

### 3. Launch Development Server
```bash
npm run dev
```
Open your browser at `http://localhost:5173`.

### 4. Build for Production
```bash
npm run build
```

---

## 🔌 FastAPI Backend Integration Guide

When your Python FastAPI backend is ready, switch from mock mode to live API mode:

1. In `.env`, set your backend URL:
   ```env
   VITE_API_BASE_URL=http://localhost:8000
   ```
2. In `src/services/documentService.js`, `chatService.js`, `authService.js`, and `evidenceService.js`, switch `const USE_MOCK = false;`.
3. Expected backend endpoints:
   - `POST /api/auth/login` & `POST /api/auth/register`
   - `POST /api/documents/upload` (multipart/form-data)
   - `GET /api/documents` & `GET /api/documents/{id}` & `DELETE /api/documents/{id}`
   - `POST /api/chat/ask` (`{ question, document_id }`)
   - `GET /api/chat/history`
   - `GET /api/evidence`
   - `GET /api/analytics`
