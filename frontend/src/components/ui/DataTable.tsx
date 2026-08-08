"use client";

import clsx from "clsx";
import { getNextSortState, isTableKeyboardActivation, type SortDirection } from "@/lib/table-interactions";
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
  /** Optional persistent selected row, used when a row represents the current item. */
  selectedRowKey?: string | null;
  /** Makes the whole row keyboard-accessible and clickable. */
  onRowClick?: (row: T) => void;
}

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
  selectedRowKey = null,
  onRowClick,
}: DataTableProps<T>) {
  const [sortCol, setSortCol] = useState<string | null>(null);
  const [sortDir, setSortDir] = useState<SortDirection>("asc");

  function handleSort(key: string) {
    const next = getNextSortState(sortCol, sortDir, key);
    setSortCol(next.column);
    setSortDir(next.direction);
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
      <div className="flex flex-col items-center justify-center py-8 px-4 text-center">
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
    <div className="nx-table-shell overflow-x-auto">
      <table className="w-full text-sm" style={{ borderCollapse: "separate", borderSpacing: 0 }}>
        <thead>
          <tr>
            {columns.map((col) => (
              <th
                key={col.key}
                className={clsx(
                  "nx-table-header-cell sticky top-0 z-10 px-3 py-2.5 text-xs font-semibold uppercase tracking-wider whitespace-nowrap",
                  col.sortable && "cursor-pointer select-none focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-[var(--border-focus)]",
                  col.align === "right"
                    ? "text-right"
                    : col.align === "center"
                      ? "text-center"
                      : "text-left",
                )}
                style={{
                  width: col.width,
                }}
                onClick={col.sortable ? () => handleSort(col.key) : undefined}
                tabIndex={col.sortable ? 0 : undefined}
                aria-sort={col.sortable ? (sortCol === col.key ? (sortDir === "asc" ? "ascending" : "descending") : "none") : undefined}
                onKeyDown={col.sortable ? (event) => {
                  if (isTableKeyboardActivation(event.key)) {
                    event.preventDefault();
                    handleSort(col.key);
                  }
                } : undefined}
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
                "nx-table-row transition-colors",
                hoverable && "nx-table-row--hoverable",
                selectedRowKey === rowKey(row) && "nx-table-row--selected",
                onRowClick && "nx-table-row--clickable cursor-pointer",
              )}
              tabIndex={onRowClick ? 0 : undefined}
              aria-selected={selectedRowKey === rowKey(row) || undefined}
              onClick={onRowClick ? () => onRowClick(row) : undefined}
              onKeyDown={onRowClick ? (event) => {
                if (event.key === "Enter" || event.key === " ") {
                  event.preventDefault();
                  onRowClick(row);
                }
              } : undefined}
              style={{
                transitionDuration: "var(--duration-fast)",
              }}
            >
              {columns.map((col) => (
                <td
                  key={col.key}
                  className={clsx(
                    "nx-table-cell px-3 py-3 whitespace-nowrap align-middle",
                    col.align === "right"
                      ? "text-right"
                      : col.align === "center"
                        ? "text-center"
                        : "text-left",
                  )}
                  style={{
                    color: "var(--text-primary)",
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
