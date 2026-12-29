import { createContext, useContext, useState, useEffect } from 'react';
import { authService } from '../services/authService';

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(false);
  const [isInitializing, setIsInitializing] = useState(true);

  useEffect(() => {
    // Validate session on mount against backend /api/auth/me
    let mounted = true;

    const initAuth = async () => {
      try {
        const verifiedUser = await authService.verifySession();
        if (mounted) {
          setUser(verifiedUser);
        }
      } catch {
        if (mounted) {
          setUser(null);
        }
      } finally {
        if (mounted) {
          setIsInitializing(false);
        }
      }
    };

    initAuth();

    // Listen for unauthorized events from api interceptor
    const handleUnauthorized = () => {
      if (mounted) {
        setUser(null);
      }
    };

    window.addEventListener('evidenceai:unauthorized', handleUnauthorized);
    return () => {
      mounted = false;
      window.removeEventListener('evidenceai:unauthorized', handleUnauthorized);
    };
  }, []);

  const login = async (email, password, options) => {
    setLoading(true);
    try {
      const res = await authService.login(email, password, options);
      setUser(res.user);
      return res;
    } finally {
      setLoading(false);
    }
  };

  const register = async (name, email, password) => {
    setLoading(true);
    try {
      const res = await authService.register(name, email, password);
      // Do not authenticate until email OTP is verified
      if (!res.verification_required && res.user) {
        setUser(res.user);
      }
      return res;
    } finally {
      setLoading(false);
    }
  };

  const logout = async () => {
    await authService.logout();
    setUser(null);
  };

  const updateProfile = (data) => {
    const updated = { ...user, ...data };
    setUser(updated);
    localStorage.setItem('evidenceai_user', JSON.stringify(updated));
  };

  const isAuthenticated = Boolean(user && authService.getToken());

  return (
    <AuthContext.Provider
      value={{
        user,
        loading,
        isInitializing,
        isAuthenticated,
        login,
        register,
        logout,
        updateProfile,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
}
