import React from 'react';
import { AlertTriangle, RotateCcw } from 'lucide-react';

interface State {
  hasError: boolean;
  message: string;
}

/** Global React error boundary preventing unhandled render exceptions from blanking the PWA. */
export class ErrorBoundary extends React.Component<{ children: React.ReactNode }, State> {
  state: State = { hasError: false, message: '' };

  static getDerivedStateFromError(error: Error): State {
    return { hasError: true, message: error.message || 'Unexpected application error' };
  }

  componentDidCatch(error: Error, info: React.ErrorInfo): void {
    console.error('UI ErrorBoundary caught:', error, info);
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="min-h-screen bg-background text-foreground flex items-center justify-center p-4">
          <div className="max-w-sm w-full bg-surface border border-border rounded-2xl p-6 space-y-4 text-center shadow-lg">
            <AlertTriangle className="w-8 h-8 text-red-500 mx-auto" />
            <h1 className="text-lg font-extrabold">Something went wrong</h1>
            <p className="text-xs text-muted">{this.state.message}</p>
            <button
              onClick={() => window.location.reload()}
              className="w-full h-10 bg-foreground text-background rounded-xl text-xs font-bold flex items-center justify-center gap-2 cursor-pointer"
            >
              <RotateCcw className="w-3.5 h-3.5" />
              <span>Reload App</span>
            </button>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}
