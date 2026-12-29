import api from './api';
import { mockUser } from '../mock/mockData';

// Toggle mock mode via env, defaults to live FastAPI backend (http://localhost:8000)
const USE_MOCK = import.meta.env.VITE_USE_MOCK === 'true';

const SESSION_ONLY_KEY = 'evidenceai_session_only';
const SESSION_COOKIE = 'evidenceai_session';

/**
 * "Keep me signed in" off: the token still lives in localStorage, but only counts while a session
 * cookie exists. The browser drops that cookie when it closes. It holds no secret, only a marker,
 * and unlike sessionStorage it is shared between tabs.
 */
function applySessionLifetime(remember) {
  if (remember) {
    localStorage.removeItem(SESSION_ONLY_KEY);
    document.cookie = `${SESSION_COOKIE}=; path=/; max-age=0; SameSite=Lax`;
  } else {
    localStorage.setItem(SESSION_ONLY_KEY, '1');
    document.cookie = `${SESSION_COOKIE}=1; path=/; SameSite=Lax`;
  }
}

function browserSessionEnded() {
  return (
    localStorage.getItem(SESSION_ONLY_KEY) === '1' &&
    !document.cookie.split('; ').includes(`${SESSION_COOKIE}=1`)
  );
}

export const authService = {
  login: async (email, password, { remember = true } = {}) => {
    if (USE_MOCK) {
      await new Promise((r) => setTimeout(r, 600));
      if (!email || !password) {
        throw new Error('Please provide email and password');
      }
      const user = { ...mockUser, email };
      const token = 'mock_jwt_token_evidenceai';
      localStorage.setItem('evidenceai_user', JSON.stringify(user));
      localStorage.setItem('access_token', token);
      localStorage.setItem('evidenceai_auth_token', token);
      return { user, token, access_token: token };
    }

    try {
      const response = await api.post('/api/auth/login', { email, password });
      const data = response.data;
      const token = data.token || data.access_token;
      const user = data.user;

      if (token) {
        localStorage.setItem('access_token', token);
        localStorage.setItem('evidenceai_auth_token', token);
        applySessionLifetime(remember);
      }
      if (user) {
        localStorage.setItem('evidenceai_user', JSON.stringify(user));
      }

      return {
        user,
        token,
        access_token: token,
      };
    } catch (err) {
      const data = err.response?.data;
      const error = new Error(data?.message || err.message || 'Login failed');
      error.code = data?.error_code;
      error.data = data?.data;
      throw error;
    }
  },

  register: async (name, email, password) => {
    if (USE_MOCK) {
      await new Promise((r) => setTimeout(r, 700));
      if (!name || !email || !password) {
        throw new Error('All registration fields are required');
      }
      return {
        success: true,
        verification_required: true,
        message: "We've sent a 6-digit verification code to your email address.",
        email,
        masked_email: email,
        expires_in_seconds: 300,
        resend_cooldown_seconds: 60,
        max_attempts: 5,
      };
    }

    try {
      const response = await api.post('/api/auth/register', { name, email, password });
      const data = response.data;
      // Ensure no stale auth tokens linger during pending email verification
      localStorage.removeItem('access_token');
      localStorage.removeItem('evidenceai_auth_token');
      localStorage.removeItem('evidenceai_user');
      return data;
    } catch (err) {
      const data = err.response?.data;
      const error = new Error(data?.message || err.message || 'Registration failed');
      error.code = data?.error_code;
      error.data = data?.data;
      throw error;
    }
  },

  verifyOtp: async (email, otp) => {
    try {
      const response = await api.post('/api/auth/verify-otp', { email, otp });
      return response.data;
    } catch (err) {
      const data = err.response?.data;
      const error = new Error(data?.message || err.message || 'Verification failed');
      error.code = data?.error_code;
      error.data = data?.data;
      throw error;
    }
  },

  resendOtp: async (email) => {
    try {
      const response = await api.post('/api/auth/resend-otp', { email });
      return response.data;
    } catch (err) {
      const data = err.response?.data;
      const error = new Error(data?.message || err.message || 'Failed to resend verification code');
      error.code = data?.error_code;
      error.data = data?.data;
      throw error;
    }
  },

  getVerificationStatus: async (email) => {
    const response = await api.get('/api/auth/verification-status', { params: { email } });
    return response.data;
  },

  requestPasswordReset: async (email) => {
    try {
      const response = await api.post('/api/auth/forgot-password', { email });
      return response.data;
    } catch (err) {
      const data = err.response?.data;
      const error = new Error(data?.message || err.message || 'Could not process reset request');
      error.code = data?.error_code;
      error.data = data?.data;
      throw error;
    }
  },

  resendResetOtp: async (email) => {
    try {
      const response = await api.post('/api/auth/resend-reset-otp', { email });
      return response.data;
    } catch (err) {
      const data = err.response?.data;
      const error = new Error(data?.message || err.message || 'Could not resend reset code');
      error.code = data?.error_code;
      error.data = data?.data;
      throw error;
    }
  },

  verifyResetOtp: async (email, otp) => {
    try {
      const response = await api.post('/api/auth/verify-reset-otp', { email, otp });
      return response.data;
    } catch (err) {
      const data = err.response?.data;
      const error = new Error(data?.message || err.message || 'Invalid or expired verification code');
      error.code = data?.error_code;
      error.data = data?.data;
      throw error;
    }
  },

  resetPassword: async (resetToken, newPassword, confirmPassword) => {
    try {
      const response = await api.post('/api/auth/reset-password', {
        reset_token: resetToken,
        new_password: newPassword,
        confirm_password: confirmPassword,
      });
      return response.data;
    } catch (err) {
      const data = err.response?.data;
      const error = new Error(data?.message || err.message || 'Failed to reset password');
      error.code = data?.error_code;
      error.data = data?.data;
      throw error;
    }
  },

  getCurrentUser: () => {
    try {
      const token = localStorage.getItem('access_token') || localStorage.getItem('evidenceai_auth_token');
      const stored = localStorage.getItem('evidenceai_user');

      // If no token exists or if it is a legacy mock token, the user is NOT authenticated
      if (!token || !stored || token.startsWith('mock_') || token.split('.').length !== 3) {
        return null;
      }
      return JSON.parse(stored);
    } catch {
      return null;
    }
  },

  getToken: () => {
    const token = localStorage.getItem('access_token') || localStorage.getItem('evidenceai_auth_token');
    if (!token || token.startsWith('mock_') || token.split('.').length !== 3) {
      return null;
    }
    return token;
  },

  isAuthenticated: () => {
    const token = localStorage.getItem('access_token') || localStorage.getItem('evidenceai_auth_token');
    const stored = localStorage.getItem('evidenceai_user');
    const isValidJwt = Boolean(token && !token.startsWith('mock_') && token.split('.').length === 3);
    return Boolean(isValidJwt && stored);
  },

  verifySession: async () => {
    const token = localStorage.getItem('access_token') || localStorage.getItem('evidenceai_auth_token');
    const stored = localStorage.getItem('evidenceai_user');

    if (!token || !stored || token.startsWith('mock_') || token.split('.').length !== 3 || browserSessionEnded()) {
      localStorage.removeItem('access_token');
      localStorage.removeItem('evidenceai_auth_token');
      localStorage.removeItem('evidenceai_user');
      return null;
    }

    if (USE_MOCK) {
      return JSON.parse(stored);
    }

    try {
      const response = await api.get('/api/auth/me');
      const user = response.data?.user || response.data;
      if (user) {
        localStorage.setItem('evidenceai_user', JSON.stringify(user));
        return user;
      }
      return null;
    } catch {
      // 401 Unauthorized or expired token on backend
      localStorage.removeItem('access_token');
      localStorage.removeItem('evidenceai_auth_token');
      localStorage.removeItem('evidenceai_user');
      return null;
    }
  },

  logout: async () => {
    try {
      // Notify backend if token exists
      const token = localStorage.getItem('access_token') || localStorage.getItem('evidenceai_auth_token');
      if (token && !USE_MOCK) {
        await api.post('/api/auth/logout').catch(() => {});
      }
    } finally {
      localStorage.removeItem('access_token');
      localStorage.removeItem('evidenceai_auth_token');
      localStorage.removeItem('evidenceai_user');
    }
  }
};
