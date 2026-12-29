import api from './api';
import { mockAnalyticsData } from '../mock/mockData';

const USE_MOCK = import.meta.env.VITE_USE_MOCK === 'true';

export const analyticsService = {
  getAnalytics: async () => {
    if (USE_MOCK) {
      await new Promise((r) => setTimeout(r, 300));
      return { data: mockAnalyticsData };
    }
    const response = await api.get('/api/analytics');
    return response.data;
  },

  getBenchmarkDataset: async () => {
    if (USE_MOCK) {
      return { data: { name: 'Mock Dataset', systems: [], cases: [] } };
    }
    const response = await api.get('/api/benchmarks/dataset');
    return response.data;
  },

  runBenchmark: async ({ k = 5, documentId = null, customCases = null, useLlm = false } = {}) => {
    if (USE_MOCK) {
      return { data: null };
    }
    const response = await api.post('/api/benchmarks/run', {
      k,
      document_id: documentId || undefined,
      custom_cases: customCases || undefined,
      use_llm: useLlm,
    }, { timeout: 180000 });
    return response.data;
  },
};

