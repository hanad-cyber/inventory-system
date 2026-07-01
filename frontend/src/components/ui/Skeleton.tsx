"use client";

import clsx from "clsx";

interface SkeletonProps {
  className?: string;
  /** Width of the skeleton */
  width?: string | number;
  /** Height of the skeleton */
  height?: string | number;
  /** Render as a circle (for avatars) */
  circle?: boolean;
}

/**
 * A single shimmer block used as a loading placeholder.
 */
export function Skeleton({ className, width, height, circle }: SkeletonProps) {
  return (
    <div
      className={clsx("nx-skeleton", circle && "!rounded-full", className)}
      style={{
        width: width ?? "100%",
        height: height ?? 16,
        minHeight: height ?? 16,
      }}
      aria-hidden="true"
    />
  );
}

/**
 * Pre-built skeleton layout for a stat/metric card.
 */
export function SkeletonStatCard() {
  return (
    <div className="nx-card-static p-5 space-y-3">
      <Skeleton width={80} height={12} />
      <Skeleton width={120} height={32} />
      <Skeleton width={100} height={12} />
    </div>
  );
}

/**
 * Pre-built skeleton layout for a table.
 */
export function SkeletonTable({ rows = 5 }: { rows?: number }) {
  return (
    <div className="space-y-2">
      {/* Header */}
      <div className="flex gap-4 px-2 py-3">
        <Skeleton width="20%" height={12} />
        <Skeleton width="30%" height={12} />
        <Skeleton width="15%" height={12} />
        <Skeleton width="15%" height={12} />
        <Skeleton width="20%" height={12} />
      </div>
      {/* Rows */}
      {Array.from({ length: rows }).map((_, i) => (
        <div
          key={i}
          className="flex gap-4 px-2 py-3"
          style={{
            borderTop: "1px solid var(--border-subtle)",
          }}
        >
          <Skeleton width="20%" height={14} />
          <Skeleton width="30%" height={14} />
          <Skeleton width="15%" height={14} />
          <Skeleton width="15%" height={14} />
          <Skeleton width="20%" height={14} />
        </div>
      ))}
    </div>
  );
}

/**
 * Pre-built skeleton layout for a chart area.
 */
export function SkeletonChart({ height = 280 }: { height?: number }) {
  return <Skeleton height={height} className="!rounded-[var(--radius-xl)]" />;
}
