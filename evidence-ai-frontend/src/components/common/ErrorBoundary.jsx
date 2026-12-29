import React from 'react';
import { AlertTriangle, RefreshCw, Home } from 'lucide-react';

export default class ErrorBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false, error: null };
  }

  static getDerivedStateFromError(error) {
    return { hasError: true, error };
  }

  componentDidCatch(error, errorInfo) {
    console.error('[EvidenceAI ErrorBoundary caught an error]:', error, errorInfo);
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="min-h-screen bg-canvas flex items-center justify-center p-6 text-ink">
          <div className="surface-elevated max-w-lg w-full rounded-2xl p-8 text-center space-y-5">
            <div className="w-12 h-12 mx-auto rounded-xl bg-rose-500/15 text-rose-500 flex items-center justify-center border border-rose-500/30">
              <AlertTriangle size={24} />
            </div>
            <div className="space-y-1.5">
              <h1 className="page-title text-2xl">Something went wrong</h1>
              <p className="text-sm text-inkMuted leading-relaxed">
                An unexpected interface error occurred. Reload or return to the overview console.
              </p>
            </div>
            {this.state.error?.message && (
              <div className="p-3 surface-muted rounded-xl text-left overflow-x-auto text-[12px] font-mono text-rose-500">
                {this.state.error.toString()}
              </div>
            )}
            <div className="flex items-center justify-center gap-3">
              <button
                type="button"
                onClick={() => window.location.reload()}
                className="inline-flex items-center gap-2 px-4 py-2 rounded-lg btn-primary text-xs font-semibold"
              >
                <RefreshCw size={14} />
                <span>Reload</span>
              </button>
              <button
                type="button"
                onClick={() => {
                  window.location.href = '/dashboard';
                }}
                className="inline-flex items-center gap-2 px-4 py-2 rounded-lg btn-secondary text-xs font-semibold"
              >
                <Home size={14} />
                <span>Overview</span>
              </button>
            </div>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}
