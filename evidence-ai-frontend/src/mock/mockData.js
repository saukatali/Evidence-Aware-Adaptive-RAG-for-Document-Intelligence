/**
 * EvidenceAI - Mock Data Store
 * NOTE: All data here represents sample/demonstration data for UI prototyping
 * and will seamlessly transition to FastAPI endpoints when connected.
 */

export const mockUser = {
  id: "usr_01",
  name: "John Doe",
  email: "john.doe@example.com",
  role: "Lead Researcher",
  institution: "MCA Final Project",
  plan: "Free Tier",
  avatar: "https://images.unsplash.com/photo-1534528741775-53994a69daeb?w=128&h=128&fit=crop&crop=face"
};

export const mockDocuments = [
  {
    id: "doc-1",
    name: "Research_Paper.pdf",
    type: "pdf",
    size: "2.4 MB",
    sizeBytes: 2516582,
    status: "Indexed",
    uploadedDate: "Apr 27, 2025",
    pages: 14,
    chunks: 48,
    evidenceCount: 18,
    author: "EvidenceAI Research Team",
    summary: "Investigation into Evidence-Aware Adaptive RAG with claim-level verification and dense-sparse hybrid retrieval."
  },
  {
    id: "doc-2",
    name: "Project_Report.docx",
    type: "docx",
    size: "1.8 MB",
    sizeBytes: 1887437,
    status: "Indexed",
    uploadedDate: "Apr 26, 2025",
    pages: 28,
    chunks: 92,
    evidenceCount: 34,
    author: "Document Intelligence Lab",
    summary: "System design, architectural specifications, pgvector schema, and benchmark results for adaptive document retrieval."
  },
  {
    id: "doc-3",
    name: "Notes.txt",
    type: "txt",
    size: "245 KB",
    sizeBytes: 250880,
    status: "Processed",
    uploadedDate: "Apr 25, 2025",
    pages: 4,
    chunks: 12,
    evidenceCount: 6,
    author: "Researcher Scratchpad",
    summary: "Empirical notes on hallucination detection, citation accuracy metrics, and failure case taxonomies."
  },
  {
    id: "doc-4",
    name: "Literature_Review.pdf",
    type: "pdf",
    size: "3.2 MB",
    sizeBytes: 3355443,
    status: "Indexed",
    uploadedDate: "Apr 22, 2025",
    pages: 36,
    chunks: 120,
    evidenceCount: 42,
    author: "Comparative AI Studies",
    summary: "Comprehensive survey of Self-RAG, Corrective RAG, and Grounded Generation pipelines."
  },
  {
    id: "doc-5",
    name: "Evaluation_Benchmark.pdf",
    type: "pdf",
    size: "1.5 MB",
    sizeBytes: 1572864,
    status: "Processing",
    uploadedDate: "Apr 20, 2025",
    pages: 18,
    chunks: 54,
    evidenceCount: 12,
    author: "Benchmark Working Group",
    summary: "Quantitative test sets measuring Faithfulness, Citation Precision, and Answer Relevance."
  },
  {
    id: "doc-6",
    name: "Dataset_Description.docx",
    type: "docx",
    size: "820 KB",
    sizeBytes: 839680,
    status: "Uploaded",
    uploadedDate: "Apr 18, 2025",
    pages: 10,
    chunks: 24,
    evidenceCount: 0,
    author: "Data Engineering",
    summary: "Curated dataset schema containing multi-domain enterprise documents and annotated claims."
  }
];

export const mockRecentActivity = [
  {
    id: "act-1",
    type: "document_processed",
    title: "Document \"Research_Paper.pdf\" has been processed",
    time: "2 hours ago",
    status: "success",
    docId: "doc-1"
  },
  {
    id: "act-2",
    type: "question_asked",
    title: "New question asked: \"What is RAG?\"",
    time: "3 hours ago",
    status: "info",
    chatId: "chat-1"
  },
  {
    id: "act-3",
    type: "evidence_verified",
    title: "14 Claims verified in \"Project_Report.docx\"",
    time: "5 hours ago",
    status: "success",
    docId: "doc-2"
  },
  {
    id: "act-4",
    type: "document_indexed",
    title: "Vector index synchronized with pgvector",
    time: "1 day ago",
    status: "neutral"
  }
];

export const mockAdaptiveRetrievalSteps = [
  { step: 1, name: "Query Analysis", description: "Classifies query intent, complexity, and domain requirements." },
  { step: 2, name: "Query Expansion", description: "Generates multi-perspective sub-queries and synonym mappings." },
  { step: 3, name: "Semantic Search", description: "Dense vector retrieval over pgvector embeddings using Sentence Transformers." },
  { step: 4, name: "Keyword Search", description: "Sparse BM25 lexical search targeting specific entities and exact terminology." },
  { step: 5, name: "Hybrid Retrieval", description: "Reciprocal Rank Fusion (RRF) harmonizes dense and sparse ranking signals." },
  { step: 6, name: "Reranking", description: "Cross-encoder neural reranker scores top passages for semantic alignment." },
  { step: 7, name: "Evidence Verification", description: "Validates passage support level: Supported, Partially Supported, Unsupported, Conflicting." },
  { step: 8, name: "Grounded Generation", description: "Produces final verified answer constrained strictly to authenticated evidence." }
];

export const mockChatSessions = [
  {
    id: "chat-1",
    title: "What is RAG and why is Evidence Verification critical?",
    createdAt: "2025-04-27 10:14",
    documentId: "doc-1",
    documentName: "Research_Paper.pdf",
    messages: [
      {
        id: "msg-1",
        sender: "user",
        text: "What are the main objectives mentioned in the uploaded document?",
        timestamp: "10:14 AM"
      },
      {
        id: "msg-2",
        sender: "ai",
        text: "The document identifies three primary objectives for Evidence-Aware Adaptive RAG:\n\n1. **Improve retrieval accuracy** through adaptive hybrid retrieval combining dense vector similarity with sparse BM25 lexical matching.\n2. **Verify generated answers using original evidence**, ensuring every factual claim is strictly traceable to authentic source passages.\n3. **Reduce unsupported AI responses (hallucinations)** by rejecting low-confidence extrapolations and highlighting evidence gaps.",
        timestamp: "10:15 AM",
        claims: [
          {
            id: "claim-1",
            text: "Improve retrieval accuracy through adaptive hybrid retrieval combining dense vector similarity with sparse BM25 lexical matching.",
            status: "Supported",
            evidenceId: "ev-1"
          },
          {
            id: "claim-2",
            text: "Verify generated answers using original evidence, ensuring every factual claim is strictly traceable to authentic source passages.",
            status: "Supported",
            evidenceId: "ev-2"
          },
          {
            id: "claim-3",
            text: "Reduce unsupported AI responses (hallucinations) by rejecting low-confidence extrapolations and highlighting evidence gaps.",
            status: "Partially Supported",
            evidenceId: "ev-3"
          }
        ],
        evidenceList: [
          {
            id: "ev-1",
            citationRef: "[1]",
            documentId: "doc-1",
            documentName: "Research_Paper.pdf",
            page: 3,
            relevanceScore: 0.94,
            status: "Supported",
            passage: "Section 1.2 — 'The primary objective of this architecture is to enhance retrieval precision by synergizing dense transformer embeddings with sparse lexical tokens, thereby adapting retrieval depth dynamically to document density.'",
            claimAssociation: "Improve retrieval accuracy through adaptive hybrid retrieval."
          },
          {
            id: "ev-2",
            citationRef: "[2]",
            documentId: "doc-1",
            documentName: "Research_Paper.pdf",
            page: 5,
            relevanceScore: 0.91,
            status: "Supported",
            passage: "Section 2.4 — 'Evidence verification requires bidirectional claim-to-passage alignment: every generative sentence must be substantiated by a verified excerpt extracted directly from the ingested corpus.'",
            claimAssociation: "Verify generated answers using original evidence."
          },
          {
            id: "ev-3",
            citationRef: "[3]",
            documentId: "doc-2",
            documentName: "Project_Report.docx",
            page: 12,
            relevanceScore: 0.78,
            status: "Partially Supported",
            passage: "Section 4.1 — 'Grounded answering mitigates hallucination rates under controlled test benchmarks, though ambiguous entity definitions may still yield indeterminate verification labels.'",
            claimAssociation: "Reduce unsupported AI responses (hallucinations)."
          }
        ]
      }
    ]
  },
  {
    id: "chat-2",
    title: "System Architecture and Vector Store Schema",
    createdAt: "2025-04-26 15:30",
    documentId: "doc-2",
    documentName: "Project_Report.docx",
    messages: [
      {
        id: "msg-3",
        sender: "user",
        text: "How is pgvector integrated with the FastAPI backend?",
        timestamp: "3:30 PM"
      },
      {
        id: "msg-4",
        sender: "ai",
        text: "The backend uses PostgreSQL with the pgvector extension enabled. Document chunks are stored with 384-dimensional Sentence Transformer embeddings. An HNSW index is constructed using cosine distance to ensure sub-50ms nearest neighbor queries across multi-thousand document collections.",
        timestamp: "3:31 PM",
        claims: [
          {
            id: "claim-4",
            text: "Document chunks are stored with 384-dimensional Sentence Transformer embeddings using pgvector with HNSW indexing.",
            status: "Supported",
            evidenceId: "ev-4"
          }
        ],
        evidenceList: [
          {
            id: "ev-4",
            citationRef: "[1]",
            documentId: "doc-2",
            documentName: "Project_Report.docx",
            page: 18,
            relevanceScore: 0.96,
            status: "Supported",
            passage: "Section 3.3 — 'The storage subsystem employs PostgreSQL 16 with pgvector. Dense embeddings generated via sentence-transformers/all-MiniLM-L6-v2 are indexed using HNSW (m=16, ef_construction=64) to accelerate approximate nearest neighbor retrieval.'",
            claimAssociation: "pgvector integration with HNSW indexing."
          }
        ]
      }
    ]
  },
  {
    id: "chat-3",
    title: "Comparative Analysis of Retrieval Precision",
    createdAt: "2025-04-24 11:20",
    documentId: "doc-4",
    documentName: "Literature_Review.pdf",
    messages: [
      {
        id: "msg-5",
        sender: "user",
        text: "What does the literature state regarding hybrid vs pure dense retrieval?",
        timestamp: "11:20 AM"
      },
      {
        id: "msg-6",
        sender: "ai",
        text: "Empirical studies consistently report that pure dense retrieval suffers from vocabulary mismatch and rare acronym omission. Hybrid systems that blend sparse BM25 with dense semantic search yield a 14% to 22% improvement in Mean Reciprocal Rank (MRR) on technical document domains.",
        timestamp: "11:21 AM",
        claims: [
          {
            id: "claim-5",
            text: "Pure dense retrieval suffers on rare acronyms and lexical exact matching.",
            status: "Supported",
            evidenceId: "ev-5"
          },
          {
            id: "claim-6",
            text: "Hybrid systems yield a 14% to 22% improvement in MRR across technical corpora.",
            status: "Supported",
            evidenceId: "ev-6"
          }
        ],
        evidenceList: [
          {
            id: "ev-5",
            citationRef: "[1]",
            documentId: "doc-4",
            documentName: "Literature_Review.pdf",
            page: 8,
            relevanceScore: 0.92,
            status: "Supported",
            passage: "Section 2.1 — 'Dense vector models fail to recall critical technical alphanumeric codes and specific citations where semantic proximity diverges from exact string matches.'",
            claimAssociation: "Pure dense retrieval vocabulary mismatch."
          },
          {
            id: "ev-6",
            citationRef: "[2]",
            documentId: "doc-4",
            documentName: "Literature_Review.pdf",
            page: 14,
            relevanceScore: 0.89,
            status: "Supported",
            passage: "Section 3.4 — 'Across four benchmark evaluation corpora, hybrid pipelines demonstrated an MRR increase ranging between +0.14 and +0.22 compared to standalone bi-encoder retrieval.'",
            claimAssociation: "MRR improvement in hybrid systems."
          }
        ]
      }
    ]
  }
];

export const mockEvidenceRegistry = [
  {
    id: "ev-1",
    citationRef: "[1]",
    documentId: "doc-1",
    documentName: "Research_Paper.pdf",
    page: 3,
    status: "Supported",
    relevanceScore: 0.94,
    claim: "Improve retrieval accuracy through adaptive hybrid retrieval combining dense vector similarity with sparse BM25 lexical matching.",
    passage: "The primary objective of this architecture is to enhance retrieval precision by synergizing dense transformer embeddings with sparse lexical tokens, thereby adapting retrieval depth dynamically to document density.",
    verifiedDate: "Apr 27, 2025"
  },
  {
    id: "ev-2",
    citationRef: "[2]",
    documentId: "doc-1",
    documentName: "Research_Paper.pdf",
    page: 5,
    status: "Supported",
    relevanceScore: 0.91,
    claim: "Verify generated answers using original evidence, ensuring every factual claim is strictly traceable to authentic source passages.",
    passage: "Evidence verification requires bidirectional claim-to-passage alignment: every generative sentence must be substantiated by a verified excerpt extracted directly from the ingested corpus.",
    verifiedDate: "Apr 27, 2025"
  },
  {
    id: "ev-3",
    citationRef: "[3]",
    documentId: "doc-2",
    documentName: "Project_Report.docx",
    page: 12,
    status: "Partially Supported",
    relevanceScore: 0.78,
    claim: "Reduce unsupported AI responses (hallucinations) by rejecting low-confidence extrapolations and highlighting evidence gaps.",
    passage: "Grounded answering mitigates hallucination rates under controlled test benchmarks, though ambiguous entity definitions may still yield indeterminate verification labels.",
    verifiedDate: "Apr 26, 2025"
  },
  {
    id: "ev-4",
    citationRef: "[4]",
    documentId: "doc-2",
    documentName: "Project_Report.docx",
    page: 18,
    status: "Supported",
    relevanceScore: 0.96,
    claim: "Document chunks are stored with 384-dimensional Sentence Transformer embeddings using pgvector with HNSW indexing.",
    passage: "The storage subsystem employs PostgreSQL 16 with pgvector. Dense embeddings generated via sentence-transformers/all-MiniLM-L6-v2 are indexed using HNSW (m=16, ef_construction=64) to accelerate approximate nearest neighbor retrieval.",
    verifiedDate: "Apr 26, 2025"
  },
  {
    id: "ev-5",
    citationRef: "[5]",
    documentId: "doc-3",
    documentName: "Notes.txt",
    page: 2,
    status: "Unsupported",
    relevanceScore: 0.42,
    claim: "EvidenceAI guarantees 100% elimination of semantic drift across zero-shot prompts.",
    passage: "Note: Semantic drift remains an unresolved open research challenge in unsupervised prompt transfers; complete elimination is not theoretically achievable with current bi-encoders.",
    verifiedDate: "Apr 25, 2025"
  },
  {
    id: "ev-6",
    citationRef: "[6]",
    documentId: "doc-4",
    documentName: "Literature_Review.pdf",
    page: 22,
    status: "Conflicting",
    relevanceScore: 0.68,
    claim: "Keyword BM25 search always outperforms vector retrieval on short queries.",
    passage: "Contradictory findings: Roberts et al. (2023) show dense bi-encoders outperforming BM25 on queries under 5 words, while Chen et al. (2024) observe BM25 dominance when rare entities are present.",
    verifiedDate: "Apr 24, 2025"
  }
];

export const mockAnalyticsData = {
  // Demonstration / Sample benchmarks until connected to real FastAPI evaluation run
  totalDocuments: 12,
  totalQuestions: 48,
  evidenceCoverage: 94.2,
  avgResponseTime: "1.8s",
  retrievalPrecision: 89.4,
  retrievalRecall: 86.1,
  mrrScore: 0.842,
  faithfulnessScore: 92.7,
  citationAccuracy: 95.1,

  questionsTrend: [
    { day: "Mon", questions: 6, verified: 6 },
    { day: "Tue", questions: 9, verified: 8 },
    { day: "Wed", questions: 14, verified: 13 },
    { day: "Thu", questions: 11, verified: 10 },
    { day: "Fri", questions: 18, verified: 17 },
    { day: "Sat", questions: 12, verified: 11 },
    { day: "Sun", questions: 15, verified: 15 }
  ],

  verificationDistribution: [
    { name: "Supported", value: 68, color: "#16A34A" },
    { name: "Partially Supported", value: 20, color: "#D97706" },
    { name: "Unsupported", value: 7, color: "#DC2626" },
    { name: "Conflicting", value: 5, color: "#EA580C" }
  ],

  retrievalComparison: [
    { metric: "Precision@5", dense: 74, sparse: 68, hybrid: 89 },
    { metric: "Recall@5", dense: 78, sparse: 62, hybrid: 86 },
    { metric: "MRR", dense: 72, sparse: 65, hybrid: 84 },
    { metric: "Faithfulness", dense: 79, sparse: 70, hybrid: 93 },
    { metric: "Citation Acc.", dense: 81, sparse: 72, hybrid: 95 }
  ],

  documentProcessingActivity: [
    { name: "Week 1", pdf: 4, docx: 2, txt: 1 },
    { name: "Week 2", pdf: 6, docx: 3, txt: 2 },
    { name: "Week 3", pdf: 9, docx: 5, txt: 3 },
    { name: "Week 4", pdf: 12, docx: 6, txt: 4 }
  ]
};

