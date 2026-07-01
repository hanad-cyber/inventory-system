"use client";

import clsx from "clsx";
import type { ReactNode } from "react";

type StatVariant = "default" | "primary" | "success" | "warning" | "danger";

interface StatCardProps {
  label: string;
  value: string | number;
  trend?: string;
  trendDirection?: "up" | "down" | "neutral";
  icon?: ReactNode;
  variant?: StatVariant;
  className?: string;
}

const variantStyles: Record<StatVariant, { iconBg: string; iconText: string }> = {
  default: {
    iconBg: "bg-[var(--gray-100)]",
    iconText: "text-[var(--gray-600)]",
  },
  primary: {
    iconBg: "bg-[var(--primary-50)]",
    iconText: "text-[var(--primary-600)]",
  },
  success: {
    iconBg: "bg-[var(--success-50)]",
    iconText: "text-[var(--success-600)]",
  },
  warning: {
    iconBg: "bg-[var(--warning-50)]",
    iconText: "text-[var(--warning-600)]",
  },
  danger: {
    iconBg: "bg-[var(--danger-50)]",
    iconText: "text-[var(--danger-600)]",
  },
};

const trendColors = {
  up: "text-[var(--success-600)]",
  down: "text-[var(--danger-500)]",
  neutral: "text-[var(--text-tertiary)]",
};

export function StatCard({
  label,
  value,
  trend,
  trendDirection = "neutral",
  icon,
  variant = "default",
  className,
}: StatCardProps) {
  const styles = variantStyles[variant];

  return (
    <div className={clsx("nx-card-static relative overflow-hidden p-5", className)}>
      <div
        className="pointer-events-none absolute inset-x-0 top-0 h-px"
        style={{
          background:
            "linear-gradient(90deg, rgba(31,95,170,0) 0%, rgba(31,95,170,0.24) 50%, rgba(31,95,170,0) 100%)",
        }}
      />
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0 flex-1">
          <p
            className="truncate text-xs font-medium uppercase tracking-wider"
            style={{ color: "var(--text-tertiary)" }}
          >
            {label}
          </p>
          <p
            className="mt-2 text-2xl font-bold tracking-tight"
            style={{
              color: "var(--text-primary)",
              fontFamily: "var(--font-display)",
            }}
          >
            {value}
          </p>
          {trend && (
            <p
              className={clsx(
                "mt-1.5 text-xs font-semibold",
                trendColors[trendDirection],
              )}
            >
              {trendDirection === "up" && "+ "}
              {trendDirection === "down" && "- "}
              {trend}
            </p>
          )}
        </div>

        {icon && (
          <div
            className={clsx(
              "flex h-10 w-10 flex-shrink-0 items-center justify-center rounded-[var(--radius-lg)] ring-1 ring-black/5",
              styles.iconBg,
              styles.iconText,
            )}
          >
            {icon}
          </div>
        )}
      </div>
    </div>
  );
}
