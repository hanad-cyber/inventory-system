"use client";

import clsx from "clsx";
import { type ButtonHTMLAttributes, forwardRef } from "react";

type ButtonVariant = "primary" | "secondary" | "ghost" | "danger" | "success" | "warning";
type ButtonSize = "sm" | "md" | "lg";

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: ButtonSize;
  loading?: boolean;
  icon?: React.ReactNode;
}

const variantStyles: Record<ButtonVariant, string> = {
  primary:
    "bg-[var(--primary-600)] text-white hover:bg-[var(--primary-700)] active:bg-[var(--primary-800)] focus-visible:shadow-[var(--shadow-glow-primary)]",
  secondary:
    "bg-[var(--surface-card)] text-[var(--text-primary)] border border-[var(--border-default)] hover:bg-[var(--gray-50)] hover:border-[var(--border-strong)] active:bg-[var(--gray-100)]",
  ghost:
    "bg-transparent text-[var(--text-secondary)] hover:bg-[var(--gray-100)] hover:text-[var(--text-primary)] active:bg-[var(--gray-200)]",
  danger:
    "bg-[var(--danger-500)] text-white hover:bg-[var(--danger-600)] active:bg-[var(--danger-700)] focus-visible:shadow-[var(--shadow-glow-danger)]",
  success:
    "bg-[var(--success-500)] text-white hover:bg-[var(--success-600)] active:bg-[var(--success-700)] focus-visible:shadow-[var(--shadow-glow-success)]",
  warning:
    "bg-[var(--warning-500)] text-white hover:bg-[var(--warning-600)] active:bg-[var(--warning-700)] focus-visible:shadow-[var(--shadow-glow-warning)]",
};

const sizeStyles: Record<ButtonSize, string> = {
  sm: "px-3 py-1.5 text-xs gap-1.5 rounded-[var(--radius-md)]",
  md: "px-4 py-2 text-sm gap-2 rounded-[var(--radius-lg)]",
  lg: "px-5 py-2.5 text-base gap-2 rounded-[var(--radius-lg)]",
};

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(
  (
    {
      variant = "primary",
      size = "md",
      loading = false,
      disabled,
      icon,
      className,
      children,
      ...props
    },
    ref,
  ) => {
    const isDisabled = disabled || loading;

    return (
      <button
        ref={ref}
        disabled={isDisabled}
        aria-busy={loading || undefined}
        className={clsx(
          "inline-flex items-center justify-center font-semibold transition-all",
          "outline-none focus-visible:outline-none",
          "disabled:opacity-50 disabled:cursor-not-allowed",
          "active:brightness-95",
          variant === "primary" && "hover:-translate-y-px active:translate-y-0 disabled:translate-y-0",
          variantStyles[variant],
          sizeStyles[size],
          className,
        )}
        style={{
          transitionDuration: "var(--duration-normal)",
          transitionTimingFunction: "var(--ease-out-expo)",
        }}
        {...props}
      >
        {loading ? (
          <span className="nx-spinner" style={{ width: 16, height: 16 }} />
        ) : icon ? (
          <span className="flex-shrink-0">{icon}</span>
        ) : null}
        {children}
      </button>
    );
  },
);

Button.displayName = "Button";
