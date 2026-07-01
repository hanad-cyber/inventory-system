"use client";

import clsx from "clsx";
import type { ReactNode } from "react";

interface CardProps {
  children: ReactNode;
  className?: string;
  /** Optional title displayed at the top of the card */
  title?: string;
  /** Optional subtitle below the title */
  subtitle?: string;
  /** Optional action slot (e.g., a button) displayed at the top-right */
  action?: ReactNode;
  /** Card padding preset */
  padding?: "sm" | "md" | "lg";
  /** Whether the card elevates on hover */
  hoverable?: boolean;
  /** HTML id for testing */
  id?: string;
}

const paddingStyles = {
  sm: "p-4",
  md: "p-5",
  lg: "p-6",
};

export function Card({
  children,
  className,
  title,
  subtitle,
  action,
  padding = "md",
  hoverable = false,
  id,
}: CardProps) {
  return (
    <div
      id={id}
      className={clsx(
        hoverable ? "nx-card" : "nx-card-static",
        paddingStyles[padding],
        className,
      )}
    >
      {(title || action) && (
        <div className="mb-4 flex items-start justify-between gap-3">
          <div>
            {title && (
              <h3
                className="text-base font-semibold"
                style={{ color: "var(--text-primary)" }}
              >
                {title}
              </h3>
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
          {action && <div className="flex-shrink-0">{action}</div>}
        </div>
      )}
      {children}
    </div>
  );
}
