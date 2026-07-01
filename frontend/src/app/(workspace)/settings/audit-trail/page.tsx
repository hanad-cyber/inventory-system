"use client";

import { Card, Column, DataTable, Input, PaginationControls, SkeletonTable, useToast } from "@/components/ui";
import { api } from "@/lib/api";
import { getErrorMessage } from "@/lib/types";
import { FileSearch, Search } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { useDebounce } from "@/lib/use-debounce";

interface AuditEvent {
  id: string;
  actor_email: string | null;
  actor_role: string | null;
  event_type: string;
  entity_type: string;
  entity_id: string | null;
  metadata: Record<string, unknown>;
  created_at: string;
}

function formatDateTime(value: string): string {
  return new Date(value).toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function formatEventType(type: string): string {
  return type
    .replace(/_/g, " ")
    .replace(/\b\w/g, (c) => c.toUpperCase());
}

function getEventColor(type: string): string {
  if (type.includes("create") || type.includes("add")) return "var(--success-700)";
  if (type.includes("delete") || type.includes("reject")) return "var(--danger-700)";
  if (type.includes("update") || type.includes("edit")) return "var(--info-700)";
  if (type.includes("complete") || type.includes("approve")) return "var(--success-700)";
  if (type.includes("sale")) return "var(--primary-700)";
  return "var(--text-tertiary)";
}

function getEventBg(type: string): string {
  if (type.includes("create") || type.includes("add")) return "var(--success-50)";
  if (type.includes("delete") || type.includes("reject")) return "var(--danger-50)";
  if (type.includes("update") || type.includes("edit")) return "var(--info-50)";
  if (type.includes("complete") || type.includes("approve")) return "var(--success-50)";
  if (type.includes("sale")) return "var(--primary-50)";
  return "var(--gray-50)";
}

export default function AuditTrailPage() {
  const { addToast } = useToast();
  const [events, setEvents] = useState<AuditEvent[]>([]);
  const [loading, setLoading] = useState(true);
  const [page, setPage] = useState(1);
  const [totalCount, setTotalCount] = useState(0);
  const [searchQuery, setSearchQuery] = useState("");
  const debouncedSearch = useDebounce(searchQuery, 300);
  const pageSize = 25;

  const loadEvents = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    try {
      const data = await api.auditTrail({
        page,
        pageSize,
        q: debouncedSearch,
      });
      setEvents(data.results ?? []);
      setTotalCount(data.count ?? 0);
    } catch (err) {
      addToast("error", getErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [addToast, page, debouncedSearch]);

  useEffect(() => {
    void loadEvents();
  }, [loadEvents]);

  const columns: Column<AuditEvent>[] = [
    {
      key: "event_type",
      header: "Event",
      sortable: false,
      render: (event) => (
        <span
          className="inline-flex items-center px-2.5 py-1 rounded-full text-[10px] font-bold tracking-wider uppercase"
          style={{
            background: getEventBg(event.event_type),
            color: getEventColor(event.event_type),
          }}
        >
          {formatEventType(event.event_type)}
        </span>
      ),
    },
    {
      key: "entity_type",
      header: "Entity",
      sortable: false,
      render: (event) => (
        <span className="text-sm font-medium" style={{ color: "var(--text-secondary)" }}>
          {event.entity_type}
        </span>
      ),
    },
    {
      key: "actor",
      header: "User",
      sortable: false,
      render: (event) => (
        <div className="min-w-0">
          <p className="text-sm font-medium truncate" style={{ color: "var(--text-primary)" }}>
            {event.actor_email ?? "System"}
          </p>
          {event.actor_role && (
            <p className="text-[10px] uppercase font-semibold tracking-wider" style={{ color: "var(--text-tertiary)" }}>
              {event.actor_role}
            </p>
          )}
        </div>
      ),
    },
    {
      key: "metadata",
      header: "Details",
      sortable: false,
      render: (event) => {
        const meta = event.metadata ?? {};
        const entries = Object.entries(meta).slice(0, 2);
        return (
          <div className="space-y-0.5">
            {entries.map(([k, v]) => (
              <p key={k} className="text-xs truncate" style={{ color: "var(--text-tertiary)" }}>
                <span className="font-medium">{k}:</span> {String(v).slice(0, 40)}
              </p>
            ))}
          </div>
        );
      },
    },
    {
      key: "created_at",
      header: "When",
      sortable: false,
      align: "right",
      render: (event) => (
        <span className="text-xs font-medium whitespace-nowrap" style={{ color: "var(--text-tertiary)" }}>
          {formatDateTime(event.created_at)}
        </span>
      ),
    },
  ];

  return (
    <div className="space-y-5 pb-10">
      <Card className="!p-1">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 p-5 border-b border-[var(--border-subtle)]">
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-lg bg-[var(--primary-50)] flex items-center justify-center">
              <FileSearch size={18} className="text-[var(--primary-600)]" />
            </div>
            <div>
              <h2 className="text-base font-bold text-[var(--text-primary)]">Audit Trail</h2>
              <p className="text-xs" style={{ color: "var(--text-tertiary)" }}>
                Track who did what and when across the system.
              </p>
            </div>
          </div>

          <Input
            placeholder="Search events, entities, users..."
            value={searchQuery}
            onChange={(e) => {
              setSearchQuery(e.target.value);
              setPage(1);
            }}
            leadingIcon={<Search size={16} />}
            className="sm:max-w-xs"
          />
        </div>

        <div className="p-1">
          {loading ? (
            <div className="p-4">
              <SkeletonTable rows={5} />
            </div>
          ) : (
            <DataTable
              columns={columns}
              data={events}
              rowKey={(e) => e.id}
              emptyIcon={<FileSearch size={32} />}
              emptyTitle="No audit events"
              emptyMessage={
                searchQuery
                  ? "No events match your search query."
                  : "No audit events recorded yet. Actions will appear here as users perform them."
              }
            />
          )}
        </div>

        <PaginationControls
          page={page}
          pageSize={pageSize}
          totalCount={totalCount}
          loading={loading}
          onPageChange={setPage}
        />
      </Card>
    </div>
  );
}
