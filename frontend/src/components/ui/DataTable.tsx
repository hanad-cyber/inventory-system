"use client";

import clsx from "clsx";
import { ArrowUpDown } from "lucide-react";
import { useMemo, useState, type ReactNode } from "react";

/* ═══════════════════════════════════════
   Types
   ═══════════════════════════════════════ */

export interface Column<T> {
  /** Unique key for this column, also used for data access */
  key: string;
  /** Display header */
  header: string;
  /** Whether the column is sortable */
  sortable?: boolean;
  /** Custom cell renderer */
  render?: (row: T) => ReactNode;
  /** Column alignment */
  align?: "left" | "center" | "right";
  /** Column width hint */
  width?: string;
}

interface DataTableProps<T> {
  columns: Column<T>[];
  data: T[];
  /** Unique key for each row */
  rowKey: (row: T) => string;
  /** Displayed when data is empty */
  emptyIcon?: ReactNode;
  emptyTitle?: string;
  emptyMessage?: string;
  /** Whether to show hover effect on rows */
  hoverable?: boolean;
}

type SortDirection = "asc" | "desc";

/* ═══════════════════════════════════════
   Component
   ═══════════════════════════════════════ */

export function DataTable<T extends object>({
  columns,
  data,
  rowKey,
  emptyIcon,
  emptyTitle = "No data yet",
  emptyMessage = "Items will appear here once available.",
  hoverable = true,
}: DataTableProps<T>) {
  const [sortCol, setSortCol] = useState<string | null>(null);
  const [sortDir, setSortDir] = useState<SortDirection>("asc");

  function handleSort(key: string) {
    if (sortCol === key) {
      setSortDir((d) => (d === "asc" ? "desc" : "asc"));
    } else {
      setSortCol(key);
      setSortDir("asc");
    }
  }

  const sortedData = useMemo(() => {
    if (!sortCol) return data;
    const col = columns.find((c) => c.key === sortCol);
    if (!col?.sortable) return data;

    return [...data].sort((a, b) => {
      const aVal = (a as Record<string, unknown>)[sortCol];
      const bVal = (b as Record<string, unknown>)[sortCol];

      // Handle null/undefined
      if (aVal == null && bVal == null) return 0;
      if (aVal == null) return 1;
      if (bVal == null) return -1;

      // Numeric comparison
      if (typeof aVal === "number" && typeof bVal === "number") {
        return sortDir === "asc" ? aVal - bVal : bVal - aVal;
      }

      // String comparison
      const aStr = String(aVal).toLowerCase();
      const bStr = String(bVal).toLowerCase();
      const cmp = aStr.localeCompare(bStr);
      return sortDir === "asc" ? cmp : -cmp;
    });
  }, [data, sortCol, sortDir, columns]);

  // Empty state
  if (!data.length) {
    return (
      <div className="flex flex-col items-center justify-center py-12 px-4 text-center">
        {emptyIcon && (
          <div
            className="mb-3"
            style={{ color: "var(--text-tertiary)" }}
          >
            {emptyIcon}
          </div>
        )}
        <p
          className="text-sm font-semibold"
          style={{ color: "var(--text-secondary)" }}
        >
          {emptyTitle}
        </p>
        <p
          className="mt-1 text-xs"
          style={{ color: "var(--text-tertiary)" }}
        >
          {emptyMessage}
        </p>
      </div>
    );
  }

  return (
    <div className="overflow-x-auto rounded-[var(--radius-lg)] border border-[var(--border-subtle)]">
      <table className="w-full text-sm" style={{ borderCollapse: "separate", borderSpacing: 0 }}>
        <thead>
          <tr>
            {columns.map((col) => (
              <th
                key={col.key}
                className={clsx(
                  "sticky top-0 z-10 px-3 py-2.5 text-xs font-semibold uppercase tracking-wider whitespace-nowrap",
                  col.sortable && "cursor-pointer select-none",
                  col.align === "right"
                    ? "text-right"
                    : col.align === "center"
                      ? "text-center"
                      : "text-left",
                )}
                style={{
                  color: "var(--text-tertiary)",
                  borderBottom: "1px solid var(--border-default)",
                  background: "var(--surface-raised)",
                  width: col.width,
                }}
                onClick={col.sortable ? () => handleSort(col.key) : undefined}
              >
                <span className="inline-flex items-center gap-1">
                  {col.header}
                  {col.sortable && (
                    <ArrowUpDown
                      size={12}
                      className={clsx(
                        "transition-opacity",
                        sortCol === col.key
                          ? "opacity-100"
                          : "opacity-30",
                      )}
                    />
                  )}
                </span>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {sortedData.map((row) => (
            <tr
              key={rowKey(row)}
              className={clsx(
                "transition-colors",
                hoverable && "hover:bg-[var(--gray-50)]",
              )}
              style={{
                transitionDuration: "var(--duration-fast)",
              }}
            >
              {columns.map((col) => (
                <td
                  key={col.key}
                  className={clsx(
                    "px-3 py-3 whitespace-nowrap align-middle",
                    col.align === "right"
                      ? "text-right"
                      : col.align === "center"
                        ? "text-center"
                        : "text-left",
                  )}
                  style={{
                    color: "var(--text-primary)",
                    borderBottom: "1px solid var(--border-subtle)",
                  }}
                >
                  {col.render
                    ? col.render(row)
                    : ((row as Record<string, ReactNode>)[col.key] ?? "-")}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
