"use client";

import clsx from "clsx";
import { ChevronDown } from "lucide-react";
import { forwardRef, type ReactNode, type SelectHTMLAttributes } from "react";

interface SelectProps extends SelectHTMLAttributes<HTMLSelectElement> {
  label?: string;
  helperText?: string;
  error?: string;
  /** Options to render */
  options: Array<{ value: string; label: string }>;
  /** Placeholder option when no value is selected */
  placeholder?: string;
  /** Icon displayed on the left side */
  leadingIcon?: ReactNode;
}

export const Select = forwardRef<HTMLSelectElement, SelectProps>(
  (
    {
      label,
      helperText,
      error,
      options,
      placeholder,
      leadingIcon,
      className,
      id,
      ...props
    },
    ref,
  ) => {
    const selectId =
      id || (label ? label.toLowerCase().replace(/\s+/g, "-") : undefined);
    const hasError = Boolean(error);

    return (
      <div className="flex flex-col gap-1.5">
        {label && (
          <label
            htmlFor={selectId}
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
          <select
            ref={ref}
            id={selectId}
            className={clsx(
              "w-full appearance-none text-sm font-normal outline-none transition-colors",
              "py-2.5 pr-10",
              leadingIcon ? "pl-10" : "pl-3",
              "rounded-[var(--radius-lg)]",
              "border",
              hasError
                ? "border-[var(--danger-500)] focus:border-[var(--danger-500)] focus-visible:shadow-[var(--shadow-glow-danger)]"
                : "border-[var(--border-default)] focus:border-[var(--border-focus)] focus-visible:shadow-[var(--shadow-glow-primary)]",
              "bg-[var(--surface-card)]",
              "disabled:opacity-50 disabled:cursor-not-allowed disabled:bg-[var(--gray-50)]",
              className,
            )}
            style={{
              color: "var(--text-primary)",
              transitionDuration: "var(--duration-normal)",
            }}
            {...props}
          >
            {placeholder && (
              <option value="" disabled>
                {placeholder}
              </option>
            )}
            {options.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
          <ChevronDown
            size={16}
            className="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2"
            style={{ color: "var(--text-tertiary)" }}
          />
        </div>
        {(error || helperText) && (
          <p
            className="text-xs"
            style={{
              color: hasError ? "var(--danger-500)" : "var(--text-tertiary)",
            }}
          >
            {error || helperText}
          </p>
        )}
      </div>
    );
  },
);

Select.displayName = "Select";
