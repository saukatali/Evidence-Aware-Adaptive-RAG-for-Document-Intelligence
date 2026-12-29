import api from './api';

export const intelligenceService = {
  getWorkspaceGraph: async ({ documentIds = [], entityType = 'ALL', search = '', limitNodes = 100 } = {}) => {
    const params = { limit_nodes: limitNodes };
    if (documentIds.length > 0) params.document_ids = documentIds.join(',');
    if (entityType && entityType !== 'ALL') params.entity_type = entityType;
    if (search.trim()) params.search = search.trim();
    const response = await api.get('/api/graph', { params });
    return response.data;
  },

  getDocumentGraph: async (documentId, { entityType = 'ALL', search = '' } = {}) => {
    const params = {};
    if (entityType && entityType !== 'ALL') params.entity_type = entityType;
    if (search.trim()) params.search = search.trim();
    const response = await api.get(`/api/documents/${documentId}/graph`, { params });
    return response.data;
  },

  rebuildGraph: async (documentId = null) => {
    const response = await api.post('/api/graph/rebuild', {
      document_id: documentId || null,
    });
    return response.data;
  },

  getDocumentTables: async (documentId) => {
    const response = await api.get(`/api/documents/${documentId}/tables`);
    return response.data;
  },

  queryDocumentTables: async (documentId, query) => {
    const response = await api.post(`/api/documents/${documentId}/tables/query`, { query });
    return response.data;
  },

  updateDocumentVersion: async (documentId, { versionGroup, versionNumber }) => {
    const response = await api.patch(`/api/documents/${documentId}/version`, {
      version_group: versionGroup || null,
      version_number: versionNumber || null,
    });
    return response.data;
  },

  compareVersions: async ({ oldDocumentId, newDocumentId }) => {
    const response = await api.post('/api/research/version-diff', {
      old_document_id: oldDocumentId,
      new_document_id: newDocumentId,
    });
    return response.data;
  },
};

