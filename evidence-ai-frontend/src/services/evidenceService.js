import api from './api';
import { mockEvidenceRegistry } from '../mock/mockData';
import { filterEvidenceItems } from '../utils/evidenceStatus';

const USE_MOCK = import.meta.env.VITE_USE_MOCK === 'true';
let localEvidence = [...mockEvidenceRegistry];

export const evidenceService = {
  getEvidence: async (filters = {}) => {
    if (USE_MOCK) {
      await new Promise((r) => setTimeout(r, 200));
      const results = filterEvidenceItems(localEvidence, filters);
      return { data: results, count: results.length };
    }
    const response = await api.get('/api/evidence', { params: filters });
    return response.data;
  },

  getCitationById: async (id) => {
    if (USE_MOCK) {
      await new Promise((r) => setTimeout(r, 150));
      const ev = localEvidence.find((e) => e.id === id) || localEvidence[0];
      return { data: ev };
    }
    const response = await api.get(`/api/citations/${id}`);
    return response.data;
  }
};

