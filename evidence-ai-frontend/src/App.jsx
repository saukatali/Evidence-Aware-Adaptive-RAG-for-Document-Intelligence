import { Suspense, lazy, useEffect } from 'react';
import { BrowserRouter, Routes, Route, Navigate, useLocation } from 'react-router-dom';
import { Toaster } from 'react-hot-toast';
import { MotionConfig } from 'motion/react';
import { AuthProvider, useAuth } from './context/AuthContext';
import { LoadingProvider } from './context/LoadingContext';
import { useBootLoader } from './context/useBootLoader';
import { ThemeProvider } from './context/ThemeContext';
import ErrorBoundary from './components/common/ErrorBoundary';
import ScrollToTop from './components/common/ScrollToTop';
import LoadingSpinner from './components/common/LoadingSpinner';
import AuthShell from './components/auth/AuthShell';

// Each route is its own download, so the homepage never pulls in charts or the research studio,
// and the application never pulls in the homepage's WebGL engine.
const Landing = lazy(() => import('./landing/Landing'));
const Login = lazy(() => import('./pages/Login'));
const Register = lazy(() => import('./pages/Register'));
const VerifyOtp = lazy(() => import('./pages/VerifyOtp'));
const ForgotPassword = lazy(() => import('./pages/ForgotPassword'));
const ResetVerifyOtp = lazy(() => import('./pages/ResetVerifyOtp'));
const ResetPassword = lazy(() => import('./pages/ResetPassword'));
const AppLayout = lazy(() => import('./components/layout/AppLayout'));
const Dashboard = lazy(() => import('./pages/Dashboard'));
const GlobalSearch = lazy(() => import('./pages/GlobalSearch'));
const Documents = lazy(() => import('./pages/Documents'));
const DocumentViewer = lazy(() => import('./pages/DocumentViewer'));
const Assistant = lazy(() => import('./pages/Assistant'));
const EvidenceCenter = lazy(() => import('./pages/EvidenceCenter'));
const ChatHistory = lazy(() => import('./pages/ChatHistory'));
const ExportCenter = lazy(() => import('./pages/ExportCenter'));
const Analytics = lazy(() => import('./pages/Analytics'));
const Settings = lazy(() => import('./pages/Settings'));

function SessionCheck() {
  const loader = useBootLoader();
  const isLoaderActive = Boolean(loader?.isActive);

  useEffect(() => {
    if (isLoaderActive) {
      loader.markMilestone('engineReady', true);
    }
  }, [isLoaderActive, loader]);

  if (isLoaderActive) {
    return null;
  }
  return (
    <div className="min-h-screen flex items-center justify-center bg-canvas">
      <LoadingSpinner size="lg" text="Verifying session..." />
    </div>
  );
}

/**
 * Signals LoadingProvider when a non-landing route subtree has resolved Suspense & mounted.
 */
function RouteBootSignal({ children }) {
  const loader = useBootLoader();
  const { isInitializing } = useAuth();
  const { pathname } = useLocation();

  useEffect(() => {
    if (!loader || !loader.isActive || pathname === '/') return;
    loader.markMilestone('engineReady', true);
    if (!isInitializing) {
      loader.markMilestone('particlesOrAuthReady', true);
      loader.markMilestone('interactiveReady', true);
    }
  }, [loader, isInitializing, pathname]);

  return children;
}

function ProtectedRoute({ children }) {
  const { isAuthenticated, isInitializing } = useAuth();

  if (isInitializing) return <SessionCheck />;
  if (!isAuthenticated) return <Navigate to="/login" replace />;
  return children;
}

/** Sign-in pages: a visitor with a valid session goes straight to the dashboard. */
function GuestRoute({ children }) {
  const { isAuthenticated, isInitializing } = useAuth();
  const loader = useBootLoader();

  if (isInitializing && loader?.isActive) {
    return <SessionCheck />;
  }
  return isAuthenticated ? <Navigate to="/dashboard" replace /> : children;
}

function AppRoutes() {
  return (
    <Routes>
      <Route path="/" element={<Landing />} />
      <Route
        element={
          <GuestRoute>
            <RouteBootSignal>
              <AuthShell />
            </RouteBootSignal>
          </GuestRoute>
        }
      >
        <Route path="/login" element={<Login />} />
        <Route path="/register" element={<Register />} />
        <Route path="/verify-email" element={<VerifyOtp />} />
        <Route path="/forgot-password" element={<ForgotPassword />} />
        <Route path="/forgot-password/verify" element={<ResetVerifyOtp />} />
        <Route path="/forgot-password/reset" element={<ResetPassword />} />
      </Route>

      <Route
        element={
          <ProtectedRoute>
            <RouteBootSignal>
              <AppLayout />
            </RouteBootSignal>
          </ProtectedRoute>
        }
      >
        <Route path="/dashboard" element={<Dashboard />} />
        <Route path="/search" element={<GlobalSearch />} />
        <Route path="/documents" element={<Documents />} />
        <Route path="/documents/:id" element={<DocumentViewer />} />
        <Route path="/assistant" element={<Assistant />} />
        <Route path="/workspace" element={<Navigate to="/assistant" replace />} />
        <Route path="/evidence" element={<EvidenceCenter />} />
        <Route path="/history" element={<ChatHistory />} />
        <Route path="/exports" element={<ExportCenter />} />
        <Route path="/analytics" element={<Analytics />} />
        <Route path="/settings" element={<Settings />} />
      </Route>

      <Route path="*" element={<Navigate to="/dashboard" replace />} />
    </Routes>
  );
}

export default function App() {
  return (
    <ErrorBoundary>
      <MotionConfig reducedMotion="user">
        <ThemeProvider>
          <AuthProvider>
            <BrowserRouter>
              <LoadingProvider>
                <ScrollToTop />
                <Toaster
                  position="top-right"
                  toastOptions={{
                    duration: 3000,
                    style: {
                      background: 'var(--toast-bg)',
                      color: 'var(--text-primary)',
                      border: '1px solid var(--toast-border)',
                      borderRadius: '10px',
                      fontSize: '13px',
                      fontWeight: '500',
                    },
                  }}
                />
                <Suspense fallback={null}>
                  <AppRoutes />
                </Suspense>
              </LoadingProvider>
            </BrowserRouter>
          </AuthProvider>
        </ThemeProvider>
      </MotionConfig>
    </ErrorBoundary>
  );
}
