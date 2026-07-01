"use client";

import clsx from "clsx";

type BadgeVariant =
  | "default"
  | "primary"
  | "success"
  | "warning"
  | "danger"
  | "info";

interface BadgeProps {
  variant?: BadgeVariant;
  children: React.ReactNode;
  /** Show a small colored dot before the text */
  dot?: boolean;
  /** Pulsate the dot */
  pulse?: boolean;
  className?: string;
}

const variantStyles: Record<
  BadgeVariant,
  { bg: string; text: string; dot: string }
> = {
  default: {
    bg: "bg-[var(--gray-100)]",
    text: "text-[var(--gray-600)]",
    dot: "bg-[var(--gray-400)]",
  },
  primary: {
    bg: "bg-[var(--primary-50)]",
    text: "text-[var(--primary-700)]",
    dot: "bg-[var(--primary-500)]",
  },
  success: {
    bg: "bg-[var(--success-50)]",
    text: "text-[var(--success-700)]",
    dot: "bg-[var(--success-500)]",
  },
  warning: {
    bg: "bg-[var(--warning-50)]",
    text: "text-[var(--warning-700)]",
    dot: "bg-[var(--warning-500)]",
  },
  danger: {
    bg: "bg-[var(--danger-50)]",
    text: "text-[var(--danger-700)]",
    dot: "bg-[var(--danger-500)]",
  },
  info: {
    bg: "bg-[var(--info-50)]",
    text: "text-[var(--info-600)]",
    dot: "bg-[var(--info-500)]",
  },
};

export function Badge({
  variant = "default",
  children,
  dot = false,
  pulse = false,
  className,
}: BadgeProps) {
  const styles = variantStyles[variant];

  return (
    <span
      className={clsx(
        "inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-semibold",
        styles.bg,
        styles.text,
        className,
      )}
    >
      {dot && (
        <span
          className={clsx("nx-dot", styles.dot, pulse && "nx-dot-pulse")}
        />
      )}
      {children}
    </span>
  );
}
