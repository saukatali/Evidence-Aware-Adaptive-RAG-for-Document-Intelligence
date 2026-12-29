import axios from 'axios';
import { API_BASE_URL } from './apiBase';

const api = axios.create({
  baseURL: API_BASE_URL,
  timeout: 120000,
});

// Attach authorization token if present
api.interceptors.request.use(
  (config) => {
    // Check both standard 'access_token' and 'evidenceai_auth_token'
    const token = localStorage.getItem('access_token') || localStorage.getItem('evidenceai_auth_token');
    
    // Only attach valid 3-part JWT tokens (filter out legacy mock tokens)
    if (token && !token.startsWith('mock_') && token.split('.').length === 3) {
      config.headers = config.headers || {};
      config.headers.Authorization = `Bearer ${token}`;
    } else if (token && token.startsWith('mock_')) {
      // Clear obsolete mock token
      localStorage.removeItem('access_token');
      localStorage.removeItem('evidenceai_auth_token');
      localStorage.removeItem('evidenceai_user');
    }

    // Handle Content-Type for FormData uploads vs JSON requests
    if (config.data instanceof FormData) {
      // Let browser/Axios set boundary automatically for multipart/form-data
      if (config.headers) {
        if (typeof config.headers.delete === 'function') {
          config.headers.delete('Content-Type');
          config.headers.delete('content-type');
        }
        delete config.headers['Content-Type'];
        delete config.headers['content-type'];
      }
    } else {
      // Default to JSON for normal requests
      config.headers = config.headers || {};
      if (!config.headers['Content-Type'] && !config.headers['content-type']) {
        config.headers['Content-Type'] = 'application/json';
      }
    }

    return config;
  },
  (error) => Promise.reject(error)
);

// Response error handler
let isRedirecting = false;

api.interceptors.response.use(
  (response) => response,
  (error) => {
    const status = error.response?.status;
    const requestUrl = error.config?.url || '';

    // Handle 401 Unauthorized
    if (status === 401) {
      // Clear all stored authentication keys
      localStorage.removeItem('access_token');
      localStorage.removeItem('evidenceai_auth_token');
      localStorage.removeItem('evidenceai_user');

      // Notify AuthContext
      window.dispatchEvent(new CustomEvent('evidenceai:unauthorized'));

      // Do not trigger redirect loop if request was to login/register endpoints
      const isAuthRequest = requestUrl.includes('/auth/login') || requestUrl.includes('/auth/register');
      // The homepage is public too, so an expired session must not push its visitors to /login
      const isPublicPage = ['/', '/login', '/register'].includes(window.location.pathname);

      if (!isAuthRequest && !isPublicPage && !isRedirecting) {
        isRedirecting = true;
        console.warn('[EvidenceAI Auth] Session invalid or expired (401). Redirecting to login.');
        window.location.href = '/login';
        setTimeout(() => {
          isRedirecting = false;
        }, 2000);
      }
    }

    return Promise.reject(error);
  }
);

export default api;
