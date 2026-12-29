import api from './api';

export const researchService = {
  compareDocuments: async ({ documentIds, topic = '', mode = 'compare' }) => {
    const response = await api.post('/api/research/compare', {
      document_ids: documentIds,
      topic: topic || null,
      mode,
    });
    return response.data;
  },
};

