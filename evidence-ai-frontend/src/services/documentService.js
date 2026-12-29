import api from './api';
import { mockDocuments } from '../mock/mockData';

const USE_MOCK = import.meta.env.VITE_USE_MOCK === 'true';
let localDocs = [...mockDocuments];

export const MAX_UPLOAD_SIZE_MB = 80;
export const MAX_UPLOAD_SIZE_BYTES = MAX_UPLOAD_SIZE_MB * 1024 * 1024;
export const SUPPORTED_UPLOAD_EXTENSIONS = ['pdf', 'docx', 'doc', 'txt', 'xlsx', 'xls', 'pptx', 'ppt'];

export function formatFileSize(bytes = 0) {
  if (!Number.isFinite(bytes) || bytes <= 0) return '0 B';
  const mb = bytes / (1024 * 1024);
  if (mb >= 1) return `${mb.toFixed(2)} MB`;
  const kb = bytes / 1024;
  return kb >= 1 ? `${kb.toFixed(0)} KB` : `${bytes} B`;
}

export const documentService = {
  getDocuments: async (filters = {}) => {
    if (USE_MOCK) {
      await new Promise((r) => setTimeout(r, 300));
      let results = [...localDocs];
      if (filters.search) {
        const query = filters.search.toLowerCase();
        results = results.filter(
          (d) =>
            d.name.toLowerCase().includes(query) ||
            d.summary?.toLowerCase().includes(query)
        );
      }
      if (filters.type && filters.type !== 'all') {
        results = results.filter((d) => d.type.toLowerCase() === filters.type.toLowerCase());
      }
      if (filters.status && filters.status !== 'all') {
        results = results.filter((d) => d.status.toLowerCase() === filters.status.toLowerCase());
      }
      return { data: results, count: results.length };
    }
    const response = await api.get('/api/documents', { params: filters });
    return response.data;
  },

  getDocumentById: async (id) => {
    if (USE_MOCK) {
      await new Promise((r) => setTimeout(r, 150));
      const found = localDocs.find((d) => d.id === id) || localDocs[0];
      return { data: found };
    }
    const response = await api.get(`/api/documents/${id}`);
    return response.data;
  },

  getDocumentChunks: async (id) => {
    if (USE_MOCK) {
      await new Promise((r) => setTimeout(r, 150));
      return { data: [] };
    }
    const response = await api.get(`/api/documents/${id}/chunks`);
    return response.data;
  },

  getDocumentInsights: async (id) => {
    if (USE_MOCK) {
      return {
        data: {
          documentId: id,
          classification: 'Research & Academic Paper',
          summary: 'Evidence-aware RAG architecture overview.',
          keywords: ['retrieval', 'pgvector', 'verification'],
          topics: ['Adaptive Retrieval'],
          entities: { acronyms: ['RAG', 'MRR'], metrics: ['94.2%'], years: ['2026'], organizations: [] },
          suggestedQuestions: ['What are the key objectives of this document?'],
          relatedDocuments: [],
        },
      };
    }
    const response = await api.get(`/api/documents/${id}/insights`);
    return response.data;
  },

  getCorpusInsights: async () => {
    if (USE_MOCK) {
      return {
        data: {
          totalDocuments: localDocs.length,
          totalIndexed: localDocs.length,
          totalFailed: 0,
          totalVerifiedCitations: 0,
          classifications: [],
          relationships: [],
          duplicates: [],
        },
      };
    }
    const response = await api.get('/api/documents/insights/corpus');
    return response.data;
  },

  getUploadConfig: async () => {
    if (USE_MOCK) {
      return {
        data: {
          maxUploadSizeMb: MAX_UPLOAD_SIZE_MB,
          supportedFormats: SUPPORTED_UPLOAD_EXTENSIONS,
          ocr: { available: true, effective_languages: 'eng+hin' },
        },
      };
    }
    const response = await api.get('/api/documents/upload/config');
    return response.data;
  },

  uploadDocument: async (file, onProgress, options = {}) => {
    const { asyncMode = false, signal } = options || {};
    if (USE_MOCK) {
      for (let p = 20; p <= 100; p += 20) {
        await new Promise((r) => setTimeout(r, 80));
        onProgress?.(p);
      }
      const ext = file.name.split('.').pop().toLowerCase();
      const newDoc = {
        id: `doc-${Date.now()}`,
        name: file.name,
        type: ext,
        size: formatFileSize(file.size),
        sizeBytes: file.size,
        status: asyncMode ? 'Uploaded' : 'Indexed',
        processingStage: asyncMode ? 'queued' : 'completed',
        processingProgress: asyncMode ? 10 : 100,
        uploadedDate: new Date().toLocaleDateString('en-US', {
          month: 'short',
          day: 'numeric',
          year: 'numeric',
        }),
        pages: Math.max(1, Math.round(file.size / 150000)),
        chunks: Math.max(3, Math.round(file.size / 50000)),
        evidenceCount: 0,
        author: 'Uploaded Document',
        summary: 'Indexed document extracted for hybrid retrieval and verification.',
      };
      localDocs = [newDoc, ...localDocs];
      return { data: newDoc };
    }

    const formData = new FormData();
    formData.append('file', file);
    const response = await api.post('/api/documents/upload', formData, {
      params: { async_mode: asyncMode },
      timeout: 300000, // 5 min for large 80 MB uploads
      signal,
      onUploadProgress: (progressEvent) => {
        if (progressEvent.total) {
          const percent = Math.round((progressEvent.loaded * 100) / progressEvent.total);
          onProgress?.(percent);
        }
      },
    });
    return response.data;
  },

  getDocumentStatus: async (id, signal) => {
    if (USE_MOCK) {
      return {
        data: {
          id,
          status: 'Indexed',
          processingStage: 'completed',
          processingProgress: 100,
          ocrUsed: false,
          ocrPagesCount: 0,
        },
      };
    }
    const response = await api.get(`/api/documents/${id}/status`, { signal });
    return response.data;
  },

  retryDocument: async (id, asyncMode = true) => {
    if (USE_MOCK) {
      return {
        data: {
          id,
          status: 'Uploaded',
          processingStage: 'queued',
          processingProgress: 10,
        },
      };
    }
    const response = await api.post(`/api/documents/${id}/retry`, null, {
      params: { async_mode: asyncMode },
    });
    return response.data;
  },

  deleteDocument: async (id) => {
    if (USE_MOCK) {
      await new Promise((r) => setTimeout(r, 200));
      localDocs = localDocs.filter((d) => d.id !== id);
      return { success: true };
    }
    const response = await api.delete(`/api/documents/${id}`);
    return response.data;
  },

  getPresentationSlides: async (id) => {
    if (USE_MOCK) {
      return { data: { documentId: id, slides: [], totalSlides: 0 } };
    }
    const response = await api.get(`/api/documents/${id}/slides`);
    return response.data;
  },

  getSlideGraph: async (id, params = {}) => {
    if (USE_MOCK) {
      return { data: { documentId: id, nodes: [], edges: [], stats: {} } };
    }
    const response = await api.get(`/api/documents/${id}/slide-graph`, { params });
    return response.data;
  },

  getPptCapabilities: async () => {
    if (USE_MOCK) {
      return { data: { python_pptx_available: true, libreoffice_available: false, multimodal_vision_available: false } };
    }
    const response = await api.get('/api/documents/ppt/capabilities');
    return response.data;
  },

  runPptStudy: async ({ documentId, task, topic, slideNumbers, numQuestions = 5 }) => {
    if (USE_MOCK) {
      return { data: { task, documentId, summaryMarkdown: 'Mock mode study response', items: [], citations: [] } };
    }
    const response = await api.post('/api/ppt/study', {
      document_id: documentId,
      task,
      topic: topic || undefined,
      slide_numbers: slideNumbers?.length ? slideNumbers : undefined,
      num_questions: numQuestions,
    });
    return response.data;
  },
};
