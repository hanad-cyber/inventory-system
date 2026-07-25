"use client";

import clsx from "clsx";
import { forwardRef, type InputHTMLAttributes, type ReactNode } from "react";

interface InputProps extends InputHTMLAttributes<HTMLInputElement> {
  /** Label displayed above the input */
  label?: string;
  /** Helper text displayed below the input */
  helperText?: string;
  /** Error message  -  overrides helperText and applies error styling */
  error?: string;
  /** Icon displayed inside the input on the left side */
  leadingIcon?: ReactNode;
  /** Icon displayed inside the input on the right side */
  trailingIcon?: ReactNode;
}

export const Input = forwardRef<HTMLInputElement, InputProps>(
  ({ label, helperText, error, leadingIcon, trailingIcon, className, id, ...props }, ref) => {
    const inputId = id || (label ? label.toLowerCase().replace(/\s+/g, "-") : undefined);
    const hasError = Boolean(error);

    return (
      <div className="flex flex-col gap-1.5">
        {label && (
          <label
            htmlFor={inputId}
            className="text-sm font-medium"
            style={{ color: "var(--text-primary)" }}
          >
            {label}
          </label>
        )}
        <div className="relative">
          {leadingIcon && (
            <span
              className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2"
              style={{ color: "var(--text-tertiary)" }}
            >
              {leadingIcon}
            </span>
          )}
          <input
            ref={ref}
            id={inputId}
            className={clsx(
              "w-full text-sm font-normal outline-none transition-all",
              "py-2.5 px-3",
              leadingIcon && "pl-10",
              trailingIcon && "pr-10",
              "rounded-[var(--radius-lg)]",
              "border",
              hasError
                ? "border-[var(--danger-500)] focus:shadow-[var(--shadow-glow-danger)]"
                : "border-[var(--border-default)] focus:border-[var(--border-focus)] focus:shadow-[var(--shadow-glow-primary)]",
              "bg-[var(--surface-card)]",
              "placeholder:text-[var(--text-tertiary)]",
              "disabled:opacity-50 disabled:cursor-not-allowed disabled:bg-[var(--gray-50)]",
              className,
            )}
            style={{
              color: "var(--text-primary)",
              transitionDuration: "var(--duration-normal)",
            }}
            {...props}
          />
          {trailingIcon && (
            <span
              className="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2"
              style={{ color: "var(--text-tertiary)" }}
            >
              {trailingIcon}
            </span>
          )}
        </div>
        {(error || helperText) && (
          <p
            className="text-xs"
            style={{ color: hasError ? "var(--danger-500)" : "var(--text-tertiary)" }}
          >
            {error || helperText}
          </p>
        )}
      </div>
    );
  },
);

Input.displayName = "Input";
