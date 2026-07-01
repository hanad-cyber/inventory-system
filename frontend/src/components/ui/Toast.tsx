"use client";

import clsx from "clsx";
import { CheckCircle, Info, AlertTriangle, X } from "lucide-react";
import {
  createContext,
  useCallback,
  useContext,
  useMemo,
  useState,
  type ReactNode,
} from "react";

/* ═══════════════════════════════════════
   Types
   ═══════════════════════════════════════ */

type ToastType = "success" | "error" | "info" | "warning";

interface ToastItem {
  id: string;
  type: ToastType;
  message: string;
  /** Auto-dismiss duration in ms. Defaults to 4000. */
  duration?: number;
}

interface ToastContextValue {
  toasts: ToastItem[];
  addToast: (type: ToastType, message: string, duration?: number) => void;
  removeToast: (id: string) => void;
}

/* ═══════════════════════════════════════
   Context
   ═══════════════════════════════════════ */

const ToastContext = createContext<ToastContextValue | null>(null);

export function useToast() {
  const ctx = useContext(ToastContext);
  if (!ctx) {
    throw new Error("useToast must be used within <ToastProvider>");
  }
  return ctx;
}

/* ═══════════════════════════════════════
   Provider
   ═══════════════════════════════════════ */

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<ToastItem[]>([]);

  const removeToast = useCallback((id: string) => {
    setToasts((prev) => prev.filter((t) => t.id !== id));
  }, []);

  const addToast = useCallback(
    (type: ToastType, message: string, duration = 4000) => {
      const id = `${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;
      setToasts((prev) => [...prev, { id, type, message, duration }]);

      // Auto-dismiss
      if (duration > 0) {
        setTimeout(() => removeToast(id), duration);
      }
    },
    [removeToast],
  );

  const value = useMemo(
    () => ({ toasts, addToast, removeToast }),
    [toasts, addToast, removeToast],
  );

  return (
    <ToastContext.Provider value={value}>
      {children}
      <ToastContainer toasts={toasts} onDismiss={removeToast} />
    </ToastContext.Provider>
  );
}

/* ═══════════════════════════════════════
   Visual Components
   ═══════════════════════════════════════ */

const typeConfig: Record<
  ToastType,
  { icon: ReactNode; bg: string; border: string; text: string }
> = {
  success: {
    icon: <CheckCircle size={18} />,
    bg: "bg-[var(--success-50)]",
    border: "border-[var(--success-500)]",
    text: "text-[var(--success-700)]",
  },
  error: {
    icon: <AlertTriangle size={18} />,
    bg: "bg-[var(--danger-50)]",
    border: "border-[var(--danger-500)]",
    text: "text-[var(--danger-700)]",
  },
  warning: {
    icon: <AlertTriangle size={18} />,
    bg: "bg-[var(--warning-50)]",
    border: "border-[var(--warning-500)]",
    text: "text-[var(--warning-700)]",
  },
  info: {
    icon: <Info size={18} />,
    bg: "bg-[var(--info-50)]",
    border: "border-[var(--info-500)]",
    text: "text-[var(--info-600)]",
  },
};

function ToastContainer({
  toasts,
  onDismiss,
}: {
  toasts: ToastItem[];
  onDismiss: (id: string) => void;
}) {
  if (!toasts.length) return null;

  return (
    <div className="fixed bottom-5 right-5 z-[9999] flex flex-col gap-2.5 max-w-sm">
      {toasts.map((toast) => {
        const config = typeConfig[toast.type];
        return (
          <div
            key={toast.id}
            className={clsx(
              "flex items-start gap-3 rounded-[var(--radius-lg)] border-l-[3px] px-4 py-3 shadow-lg",
              config.bg,
              config.border,
            )}
            style={{
              animation:
                "slideInUp var(--duration-smooth) var(--ease-out-expo) both",
            }}
            role="alert"
          >
            <span className={clsx("mt-0.5 flex-shrink-0", config.text)}>
              {config.icon}
            </span>
            <p
              className={clsx("flex-1 text-sm font-medium", config.text)}
            >
              {toast.message}
            </p>
            <button
              type="button"
              onClick={() => onDismiss(toast.id)}
              className={clsx(
                "flex-shrink-0 rounded-md p-0.5 transition-opacity hover:opacity-70",
                config.text,
              )}
              aria-label="Dismiss notification"
            >
              <X size={14} />
            </button>
          </div>
        );
      })}
    </div>
  );
}
