"use client";

import { Component, type ErrorInfo, type ReactNode } from "react";
import { Button } from "@/components/ui";
import { AlertTriangle, RefreshCw, Home } from "lucide-react";
import Link from "next/link";

interface Props {
  children: ReactNode;
  fallback?: ReactNode;
}

interface State {
  hasError: boolean;
  error?: Error;
  errorInfo?: ErrorInfo;
}

export class ErrorBoundary extends Component<Props, State> {
  constructor(props: Props) {
    super(props);
    this.state = { hasError: false };
  }

  static getDerivedStateFromError(error: Error): State {
    return { hasError: true, error };
  }

  override componentDidCatch(error: Error, errorInfo: ErrorInfo) {
    console.error("ErrorBoundary caught an error:", error, errorInfo);
    this.setState({ errorInfo });
    
    // Log to error tracking service in production
    if (process.env.NODE_ENV === "production") {
      // TODO: Send to error tracking service
      // Example: Sentry.captureException(error, { extra: errorInfo });
    }
  }

  private handleRetry = () => {
    this.setState({ hasError: false, error: undefined, errorInfo: undefined });
    window.location.reload();
  };

  private handleGoHome = () => {
    this.setState({ hasError: false, error: undefined, errorInfo: undefined });
    window.location.href = "/dashboard";
  };

  override render() {
    if (this.state.hasError) {
      // Custom fallback UI
      return (
        <div className="min-h-screen flex items-center justify-center p-6" style={{ background: "var(--surface-ground)" }}>
          <div className="max-w-md w-full">
            <div
              className="rounded-[var(--radius-xl)] p-8 text-center"
              style={{
                background: "var(--surface-card)",
                border: "1px solid var(--danger-200)",
                boxShadow: "var(--shadow-lg)",
              }}
            >
              <div
                className="w-16 h-16 rounded-full flex items-center justify-center mx-auto mb-6"
                style={{ background: "var(--danger-50)" }}
              >
                <AlertTriangle size={32} style={{ color: "var(--danger-600)" }} />
              </div>

              <h1
                className="text-xl font-bold mb-2"
                style={{ color: "var(--text-primary)" }}
              >
                Something went wrong
              </h1>

              <p
                className="text-sm mb-6"
                style={{ color: "var(--text-secondary)" }}
              >
                An unexpected error occurred. Try refreshing the page or going back to the dashboard.
              </p>

              {process.env.NODE_ENV === "development" && this.state.error && (
                <div
                  className="mb-6 p-4 rounded-[var(--radius-lg)] text-left overflow-auto max-h-48"
                  style={{
                    background: "var(--gray-100)",
                    fontFamily: "monospace",
                    fontSize: "12px",
                  }}
                >
                  <p style={{ color: "var(--danger-600)", fontWeight: 600 }}>
                    {this.state.error.message}
                  </p>
                  {this.state.errorInfo && (
                    <pre style={{ color: "var(--text-secondary)", marginTop: "8px", whiteSpace: "pre-wrap" }}>
                      {this.state.errorInfo.componentStack}
                    </pre>
                  )}
                </div>
              )}

              <div className="flex flex-col sm:flex-row gap-3 justify-center">
                <Button
                  onClick={this.handleRetry}
                  icon={<RefreshCw size={16} />}
                  variant="primary"
                >
                  Retry
                </Button>
                <Link href="/dashboard" onClick={this.handleGoHome}>
                  <Button
                    variant="ghost"
                    icon={<Home size={16} />}
                  >
                    Go to Dashboard
                  </Button>
                </Link>
              </div>
            </div>
          </div>
        </div>
      );
    }

    return this.props.children;
  }
}

// Hook for functional components to trigger error boundary
export function useErrorBoundary() {
  return {
    throwError: (error: Error) => {
      throw error;
    },
  };
}
