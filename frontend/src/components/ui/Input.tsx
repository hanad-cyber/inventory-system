"use client";

import clsx from "clsx";
import { passwordInputType, passwordToggleLabel, togglePasswordVisibility } from "@/lib/password-visibility";
import { Eye, EyeOff } from "lucide-react";
import { forwardRef, useState, type InputHTMLAttributes, type ReactNode } from "react";

export interface InputProps extends InputHTMLAttributes<HTMLInputElement> {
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
  /** Interactive content displayed inside the input on the right side. */
  trailingAction?: ReactNode;
}

export const Input = forwardRef<HTMLInputElement, InputProps>(
  ({ label, helperText, error, leadingIcon, trailingIcon, trailingAction, className, id, ...props }, ref) => {
    const inputId = id || (label ? label.toLowerCase().replace(/\s+/g, "-") : undefined);
    const hasError = Boolean(error);
    const [isPasswordVisible, setIsPasswordVisible] = useState(false);
    const isPasswordField = props.type === "password";
    const passwordLabel = passwordToggleLabel(isPasswordVisible);
    const passwordToggle = isPasswordField ? (
      <button
        type="button"
        aria-label={passwordLabel}
        title={passwordLabel}
        onMouseDown={(event) => event.preventDefault()}
        onClick={() => setIsPasswordVisible((visible) => togglePasswordVisibility(visible))}
        className="flex h-8 w-8 items-center justify-center rounded-[var(--radius-sm)] text-[var(--text-tertiary)] transition-colors hover:text-[var(--text-primary)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--border-focus)] disabled:pointer-events-none disabled:opacity-50"
        disabled={props.disabled}
      >
        {isPasswordVisible ? <EyeOff size={17} aria-hidden="true" /> : <Eye size={17} aria-hidden="true" />}
      </button>
    ) : null;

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
            aria-invalid={hasError || undefined}
            aria-describedby={(error || helperText) ? `${inputId}-description` : undefined}
            className={clsx(
              "w-full text-sm font-normal outline-none transition-colors",
              "py-2.5 px-3",
              leadingIcon && "pl-10",
              (trailingIcon || trailingAction || passwordToggle) && "pr-10",
              "rounded-[var(--radius-lg)]",
              "border",
              hasError
                ? "border-[var(--danger-500)] focus:border-[var(--danger-500)] focus-visible:shadow-[var(--shadow-glow-danger)]"
                : "border-[var(--border-default)] focus:border-[var(--border-focus)] focus-visible:shadow-[var(--shadow-glow-primary)]",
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
            type={isPasswordField ? passwordInputType(isPasswordVisible) : props.type}
          />
          {trailingIcon && (
            <span
              className="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2"
              style={{ color: "var(--text-tertiary)" }}
            >
              {trailingIcon}
            </span>
          )}
          {(trailingAction || passwordToggle) && (
            <span className="absolute right-2 top-1/2 -translate-y-1/2">
              {trailingAction || passwordToggle}
            </span>
          )}
        </div>
        {(error || helperText) && (
          <p
            id={`${inputId}-description`}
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
