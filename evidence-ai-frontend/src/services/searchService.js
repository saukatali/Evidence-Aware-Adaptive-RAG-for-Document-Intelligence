import api from './api';

export const searchService = {
  globalSearch: async ({ q, mode = 'hybrid', type = 'all', documentId = 'all', scope = 'all', limit = 15 }) => {
    const params = {
      q,
      mode,
      scope,
      limit,
    };
    if (type && type !== 'all') params.type = type;
    if (documentId && documentId !== 'all') params.document_id = documentId;

    const response = await api.get('/api/search', { params });
    return response.data;
  },
};

