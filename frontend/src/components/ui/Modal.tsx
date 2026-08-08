"use client";

import clsx from "clsx";
import { X } from "lucide-react";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";

interface ModalProps {
  /** Whether the modal is visible */
  open: boolean;
  /** Called when the user requests to close (overlay click, Escape, X button) */
  onClose: () => void;
  /** Modal title */
  title?: string;
  /** Optional subtitle below the title */
  subtitle?: string;
  /** Modal width preset */
  size?: "sm" | "md" | "lg" | "xl";
  /** Content */
  children: ReactNode;
  /** Footer content (e.g., action buttons) */
  footer?: ReactNode;
}

const sizeStyles = {
  sm: "max-w-lg",
  md: "max-w-2xl",
  lg: "max-w-[800px]",
  xl: "max-w-[1000px]",
};

export function Modal({
  open,
  onClose,
  title,
  subtitle,
  size = "md",
  children,
  footer,
}: ModalProps) {
  const overlayRef = useRef<HTMLDivElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const [mounted, setMounted] = useState(false);

  useEffect(() => {
    setMounted(true);
  }, []);

  // Close on Escape
  const handleKeyDown = useCallback(
    (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    },
    [onClose],
  );

  useEffect(() => {
    if (open) {
      document.addEventListener("keydown", handleKeyDown);
      document.body.style.overflow = "hidden";
    }
    return () => {
      document.removeEventListener("keydown", handleKeyDown);
      document.body.style.overflow = "";
    };
  }, [open, handleKeyDown]);

  // Focus once when the dialog opens. This must not depend on onClose: pages
  // often create that callback inline, and rerunning this on each field update
  // would steal focus from the input being typed into.
  useEffect(() => {
    if (!open) return;
    const timer = window.setTimeout(() => panelRef.current?.focus(), 0);
    return () => window.clearTimeout(timer);
  }, [open]);

  // Close on overlay click
  function handleOverlayClick(e: React.MouseEvent) {
    if (e.target === overlayRef.current) {
      onClose();
    }
  }

  if (!open || !mounted) return null;

  return createPortal(
    <div
      ref={overlayRef}
      onClick={handleOverlayClick}
      className="fixed inset-0 z-[999] flex items-center justify-center p-4 sm:p-10"
      style={{
        background: "var(--surface-overlay)",
        backdropFilter: "var(--backdrop-blur)",
        WebkitBackdropFilter: "var(--backdrop-blur)",
        animation: "fadeIn var(--duration-fast) ease-out both",
      }}
      role="dialog"
      aria-modal="true"
      aria-label={title}
    >
      <div
        ref={panelRef}
        tabIndex={-1}
        className={clsx(
          "w-full flex flex-col max-h-[85vh]",
          "bg-[var(--surface-card)] rounded-[var(--radius-2xl)]",
          "shadow-[var(--shadow-xl)]",
          sizeStyles[size],
        )}
        style={{
          animation: "modalIn var(--duration-normal) ease-out both",
        }}
      >
        {/* Header */}
        {(title || true) && (
          <div
            className="flex items-start justify-between gap-4 px-6 pt-6 pb-0"
          >
            <div>
              {title && (
                <h2
                  className="text-lg font-semibold"
                  style={{ color: "var(--text-primary)" }}
                >
                  {title}
                </h2>
              )}
              {subtitle && (
                <p
                  className="mt-0.5 text-sm"
                  style={{ color: "var(--text-secondary)" }}
                >
                  {subtitle}
                </p>
              )}
            </div>
            <button
              type="button"
              onClick={onClose}
              className="flex-shrink-0 rounded-[var(--radius-md)] p-1.5 transition-colors hover:bg-[var(--gray-100)]"
              style={{ color: "var(--text-tertiary)" }}
              aria-label="Close dialog"
            >
              <X size={18} />
            </button>
          </div>
        )}

        {/* Body (scrollable) */}
        <div className="flex-1 overflow-y-auto px-6 py-5">{children}</div>

        {/* Footer */}
        {footer && (
          <div
            className="flex items-center justify-end gap-3 px-6 py-4"
            style={{ borderTop: "1px solid var(--border-subtle)" }}
          >
            {footer}
          </div>
        )}
      </div>
    </div>,
    document.body
  );
}
