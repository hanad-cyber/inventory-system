"use client";

import { Button, Card, Column, DataTable, Input, Modal, SkeletonTable, StatCard, useToast } from "@/components/ui";
import { useWorkspaceAccess } from "@/components/workspace-shell";
import { api, apiRequest } from "@/lib/api";
import { sanitizeNumericInput } from "@/lib/form-validation";
import { getErrorMessage, type ProductOption, type StockTakeLine, type StockTakeSession, type StockTakeStatus } from "@/lib/types";
import clsx from "clsx";
import {
  AlertTriangle,
  CheckCircle2,
  ClipboardCheck,
  FileClock,
  Package,
  Pencil,
  Plus,
  RefreshCw,
  Search,
  Scale,
  Trash2,
  XCircle,
} from "lucide-react";
import { FormEvent, useCallback, useEffect, useMemo, useRef, useState } from "react";

type SessionFormState = {
  title: string;
  notes: string;
};

type LineFormState = {
  product_id: string;
  counted_qty: string;
  notes: string;
};

const emptySessionForm: SessionFormState = {
  title: "",
  notes: "",
};

const emptyLineForm: LineFormState = {
  product_id: "",
  counted_qty: "",
  notes: "",
};

function formatQty(value: string | number | null | undefined): string {
  return Number(value ?? 0).toLocaleString(undefined, {
    minimumFractionDigits: 0,
    maximumFractionDigits: 2,
  });
}

function formatDateTime(value?: string | null): string {
  if (!value) return " - ";
  return new Date(value).toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

const statusConfig: Record<string, { icon: React.ReactNode; label: string; classes: string }> = {
  draft: {
    icon: <FileClock size={12} />,
    label: "Draft",
    classes: "bg-[var(--gray-100)] text-[var(--gray-700)] ring-[var(--gray-200)]",
  },
  in_progress: {
    icon: <RefreshCw size={12} />,
    label: "In Progress",
    classes: "bg-[var(--primary-50)] text-[var(--primary-700)] ring-[var(--primary-200)]",
  },
  pending_review: {
    icon: <FileClock size={12} />,
    label: "Pending Review",
    classes: "bg-[var(--warning-50)] text-[var(--warning-700)] ring-[var(--warning-200)]",
  },
  completed: {
    icon: <CheckCircle2 size={12} />,
    label: "Completed",
    classes: "bg-[var(--success-50)] text-[var(--success-700)] ring-[var(--success-200)]",
  },
  cancelled: {
    icon: <XCircle size={12} />,
    label: "Cancelled",
    classes: "bg-[var(--danger-50)] text-[var(--danger-700)] ring-[var(--danger-200)]",
  },
};

function StatusBadge({ status }: { status: StockTakeStatus }) {
  const cfg = statusConfig[status] ?? statusConfig.draft;
  return (
    <span className={clsx("inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-bold ring-1 ring-inset", cfg.classes)}>
      {cfg.icon} {cfg.label}
    </span>
  );
}

export default function StockTakePage() {
  const { addToast } = useToast();
  const { hasPermission } = useWorkspaceAccess();
  const canManageStockTake = hasPermission("manage_stock_take");
  const canCompleteStockTake = hasPermission("complete_stock_take");

  const searchInputRef = useRef<HTMLInputElement>(null);

  const [sessions, setSessions] = useState<StockTakeSession[]>([]);
  const [activeSession, setActiveSession] = useState<StockTakeSession | null>(null);
  const [products, setProducts] = useState<ProductOption[]>([]);

  const [loadingSessions, setLoadingSessions] = useState(true);
  const [loadingSession, setLoadingSession] = useState(false);
  const [loadingProducts, setLoadingProducts] = useState(true);
  const [savingSession, setSavingSession] = useState(false);
  const [savingLine, setSavingLine] = useState(false);
  const [completing, setCompleting] = useState(false);
  const [refreshing, setRefreshing] = useState(false);

  const [selectedSessionId, setSelectedSessionId] = useState<string | null>(null);
  const [sessionModalOpen, setSessionModalOpen] = useState(false);
  const [sessionForm, setSessionForm] = useState<SessionFormState>(emptySessionForm);
  const [lineForm, setLineForm] = useState<LineFormState>(emptyLineForm);

  const [searchQuery, setSearchQuery] = useState("");
  const [searchDropdownOpen, setSearchDropdownOpen] = useState(false);

  const loadSessions = useCallback(async (silent = false) => {
    if (!silent) setLoadingSessions(true);
    try {
      const data = await api.stockTakeSessions();
      const list = Array.isArray(data) ? data : data.results ?? [];
      setSessions(list);
    } catch (err) {
      addToast("error", getErrorMessage(err));
    } finally {
      setLoadingSessions(false);
    }
  }, [addToast]);

  const loadSession = useCallback(
    async (sessionId: string, silent = false) => {
      if (!silent) {
        setActiveSession(null);
        setLoadingSession(true);
      }
      try {
        const data = await api.stockTakeSession(sessionId);
        setActiveSession(data);
      } catch (err) {
        addToast("error", getErrorMessage(err));
        setActiveSession(null);
      } finally {
        setLoadingSession(false);
      }
    },
    [addToast],
  );

  const loadProducts = useCallback(async () => {
    setLoadingProducts(true);
    try {
      const data = await apiRequest<ProductOption[] | { results: ProductOption[] }>("/products");
      const list = Array.isArray(data) ? data : data.results ?? [];
      setProducts(list);
    } catch (err) {
      addToast("error", getErrorMessage(err));
    } finally {
      setLoadingProducts(false);
    }
  }, [addToast]);

  useEffect(() => {
    void loadSessions();
    void loadProducts();
  }, [loadProducts, loadSessions]);

  const defaultSession = useMemo(() => {
    return (
      sessions.find((session) => session.status === "in_progress") ??
      sessions.find((session) => session.status === "draft") ??
      sessions[0] ??
      null
    );
  }, [sessions]);

  useEffect(() => {
    if (!selectedSessionId && defaultSession) {
      setSelectedSessionId(defaultSession.id);
    }
  }, [defaultSession, selectedSessionId]);

  useEffect(() => {
    if (!selectedSessionId) {
      setActiveSession(null);
      return;
    }
    void loadSession(selectedSessionId);
  }, [loadSession, selectedSessionId]);

  const filteredProducts = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return products;
    return products.filter(
      (product) =>
        product.name.toLowerCase().includes(q) || product.sku.toLowerCase().includes(q),
    );
  }, [products, searchQuery]);

  const selectedProduct = useMemo(
    () => products.find((product) => product.id === lineForm.product_id) ?? null,
    [lineForm.product_id, products],
  );

  const activeLine = useMemo(() => {
    if (!activeSession || !lineForm.product_id) return null;
    return activeSession.lines?.find((line) => line.product === lineForm.product_id) ?? null;
  }, [activeSession, lineForm.product_id]);

  const pendingLines = activeSession?.lines?.filter((line) => line.counted_qty == null) ?? [];
  const lineProgress =
    activeSession && activeSession.line_count > 0
      ? Math.round((activeSession.counted_line_count / activeSession.line_count) * 100)
      : 0;
  const varianceValue = Number(activeSession?.total_variance_qty ?? 0);
  const isSessionActive = activeSession && ["draft", "in_progress"].includes(activeSession.status);
  const isPendingReview = activeSession?.status === "pending_review";

  // Global stats from all sessions
  const globalStats = useMemo(() => {
    const total = sessions.length;
    const active = sessions.filter(s => s.status === "in_progress" || s.status === "draft").length;
    const completed = sessions.filter(s => s.status === "completed").length;
    const totalVariance = sessions.reduce((sum, s) => sum + Math.abs(Number(s.total_variance_qty ?? 0)), 0);
    const lastCompleted = sessions
      .filter((session) => session.completed_at)
      .sort((a, b) => new Date(b.completed_at ?? 0).getTime() - new Date(a.completed_at ?? 0).getTime())[0];
    return { total, active, completed, totalVariance, lastCompletedAt: lastCompleted?.completed_at ?? null };
  }, [sessions]);

  function resetSessionForm() {
    setSessionForm(emptySessionForm);
    setSessionModalOpen(false);
  }

  function resetLineForm() {
    setLineForm(emptyLineForm);
    setSearchQuery("");
    setSearchDropdownOpen(false);
  }

  function resumeSession(sessionId: string) {
    setSelectedSessionId(sessionId);
    resetLineForm();
  }

  function prepareLineForm(product: ProductOption) {
    const existingLine = activeSession?.lines?.find((line) => line.product === product.id);
    setLineForm({
      product_id: product.id,
      counted_qty: existingLine?.counted_qty ?? "",
      notes: existingLine?.notes ?? "",
    });
    setSearchQuery("");
    setSearchDropdownOpen(false);
    searchInputRef.current?.blur();
  }

  async function handleRefresh() {
    setRefreshing(true);
    try {
      await Promise.all([
        loadSessions(true),
        loadProducts(),
        selectedSessionId ? loadSession(selectedSessionId, true) : Promise.resolve(),
      ]);
    } finally {
      setRefreshing(false);
    }
  }

  async function submitSession(event: FormEvent) {
    event.preventDefault();
    if (!sessionForm.title.trim()) {
      addToast("error", "Session title is required.");
      return;
    }

    setSavingSession(true);
    try {
      const session = await api.createStockTakeSession({
        title: sessionForm.title.trim(),
        notes: sessionForm.notes.trim(),
      });
      addToast("success", "Stock take session created");
      resetSessionForm();
      resetLineForm();
      setActiveSession(session);
      setSelectedSessionId(session.id);
      await loadSessions(true);
    } catch (err) {
      addToast("error", getErrorMessage(err));
    } finally {
      setSavingSession(false);
    }
  }

  async function submitLine(event: FormEvent) {
    event.preventDefault();
    if (!selectedSessionId) {
      addToast("error", "Select a stock take session first.");
      return;
    }

    if (!lineForm.product_id) {
      addToast("error", "Select a product to count.");
      return;
    }

    const countedQty = Number(lineForm.counted_qty);
    if (!Number.isFinite(countedQty) || countedQty < 0) {
      addToast("error", "Counted quantity must be a valid non-negative number.");
      return;
    }

    setSavingLine(true);
    try {
      const session = await api.upsertStockTakeLine(selectedSessionId, {
        product_id: lineForm.product_id,
        counted_qty: countedQty.toFixed(2),
        notes: lineForm.notes.trim(),
      });
      setActiveSession(session);
      resetLineForm();
      await loadSessions(true);
      addToast("success", "Count saved");
    } catch (err) {
      addToast("error", getErrorMessage(err));
    } finally {
      setSavingLine(false);
    }
  }

  async function removeLine(line: StockTakeLine) {
    if (!selectedSessionId) return;

    const confirmed = window.confirm(`Remove ${line.product_sku ?? "this product"} from the stock take?`);
    if (!confirmed) return;

    setSavingLine(true);
    try {
      const session = await api.deleteStockTakeLine(selectedSessionId, line.id);
      setActiveSession(session);
      await loadSessions(true);
      addToast("success", "Line removed");
    } catch (err) {
      addToast("error", getErrorMessage(err));
    } finally {
      setSavingLine(false);
    }
  }

  async function completeSession() {
    if (!selectedSessionId || !activeSession) return;

    if (pendingLines.length > 0) {
      addToast("error", `${pendingLines.length} product(s) still need a counted quantity.`);
      return;
    }

    if (!activeSession.line_count) {
      addToast("error", "Add at least one counted product before completing the session.");
      return;
    }

    const confirmed = window.confirm(
      `Approve and complete "${activeSession.title}"? This will update inventory quantities to match the approved physical count.`
    );
    if (!confirmed) return;

    setCompleting(true);
    try {
      const session = await api.completeStockTakeSession(selectedSessionId);
      setActiveSession(session);
      await loadSessions(true);
      addToast("success", "Stock take completed  -  inventory adjusted");
    } catch (err) {
      addToast("error", getErrorMessage(err));
    } finally {
      setCompleting(false);
    }
  }

  async function submitForReview() {
    if (!selectedSessionId) return;
    setCompleting(true);
    try {
      const session = await api.submitStockTakeSession(selectedSessionId);
      setActiveSession(session); await loadSessions(true);
      addToast("success", "Stock take submitted. Waiting for Manager review.");
    } catch (err) { addToast("error", getErrorMessage(err)); }
    finally { setCompleting(false); }
  }

  async function requestRecount() {
    if (!selectedSessionId) return;
    const reason = window.prompt("Explain what needs to be recounted:");
    if (!reason?.trim()) return;
    setCompleting(true);
    try {
      const session = await api.requestStockTakeRecount(selectedSessionId, reason);
      setActiveSession(session); await loadSessions(true);
      addToast("success", "Recount requested. The clerk can update the count.");
    } catch (err) { addToast("error", getErrorMessage(err)); }
    finally { setCompleting(false); }
  }

  // ── Session history columns ──
  const sessionColumns: Column<StockTakeSession>[] = [
    {
      key: "title",
      header: "Session",
      sortable: true,
      render: (session) => (
        <div className="space-y-1">
          <div className="flex items-center gap-2">
            <p className="font-semibold text-[var(--text-primary)] truncate max-w-[180px]">{session.title}</p>
            <StatusBadge status={session.status} />
          </div>
          <p className="text-[10px] text-[var(--text-tertiary)] uppercase tracking-wider">
            {new Date(session.started_at).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" })}
          </p>
        </div>
      ),
    },
    {
      key: "line_count",
      header: "Progress",
      sortable: true,
      render: (session) => {
        const pct = session.line_count > 0 ? Math.round((session.counted_line_count / session.line_count) * 100) : 0;
        return (
          <div className="space-y-1.5 min-w-[100px]">
            <div className="flex items-center justify-between">
              <span className="text-xs font-medium text-[var(--text-secondary)] tabular-nums">
                {session.counted_line_count}/{session.line_count}
              </span>
              <span className="text-[10px] font-bold text-[var(--text-tertiary)] tabular-nums">{pct}%</span>
            </div>
            <div className="h-1.5 overflow-hidden rounded-full bg-[var(--gray-200)]">
              <div
                className={clsx(
                  "h-full rounded-full transition-all",
                  pct >= 100 ? "bg-[var(--success-500)]" : pct > 0 ? "bg-[var(--primary-500)]" : "bg-[var(--gray-300)]"
                )}
                style={{ width: `${pct}%` }}
              />
            </div>
          </div>
        );
      },
    },
    {
      key: "total_variance_qty",
      header: "Variance",
      align: "right",
      sortable: false,
      render: (session) => {
        const variance = Number(session.total_variance_qty ?? 0);
        return (
          <span
            className="font-mono text-xs font-bold"
            style={{ color: variance === 0 ? "var(--text-tertiary)" : variance > 0 ? "var(--warning-700)" : "var(--danger-600)" }}
          >
            {variance >= 0 ? "+" : ""}{formatQty(variance)}
          </span>
        );
      },
    },
    {
      key: "actions",
      header: "",
      align: "right",
      render: (session) => (
        <Button
          variant={session.id === selectedSessionId ? "secondary" : "ghost"}
          size="sm"
          onClick={() => resumeSession(session.id)}
        >
          {session.id === selectedSessionId ? "Active" : session.status === "completed" ? "View" : "Resume"}
        </Button>
      ),
    },
  ];

  // ── Line columns ──
  const lineColumns: Column<StockTakeLine>[] = [
    {
      key: "product_name",
      header: "Product",
      sortable: true,
      render: (line) => (
        <div>
          <p className="font-semibold text-sm text-[var(--text-primary)]">{line.product_name ?? " - "}</p>
          <p className="text-[10px] font-mono text-[var(--text-tertiary)] uppercase tracking-wider">{line.product_sku ?? " - "}</p>
        </div>
      ),
    },
    {
      key: "system_qty_snapshot",
      header: "System",
      align: "right",
      sortable: false,
      render: (line) => (
        <span className="font-mono text-sm text-[var(--text-secondary)] tabular-nums">
          {formatQty(line.system_qty_snapshot)}
        </span>
      ),
    },
    {
      key: "counted_qty",
      header: "Counted",
      align: "right",
      sortable: false,
      render: (line) =>
        line.counted_qty == null ? (
          <span className="inline-flex items-center gap-1 text-[10px] font-bold text-[var(--warning-600)]">
            <AlertTriangle size={10} /> Pending
          </span>
        ) : (
          <span className="font-mono text-sm font-semibold text-[var(--text-primary)] tabular-nums">
            {formatQty(line.counted_qty)}
          </span>
        ),
    },
    {
      key: "variance_qty",
      header: "Variance",
      align: "right",
      sortable: false,
      render: (line) => {
        if (line.counted_qty == null) return <span className="text-xs text-[var(--text-tertiary)]"> - </span>;
        const variance = Number(line.variance_qty ?? 0);
        return (
          <span
            className={clsx(
              "font-mono text-xs font-bold",
              variance === 0 ? "text-[var(--success-600)]" : variance > 0 ? "text-[var(--warning-700)]" : "text-[var(--danger-600)]"
            )}
          >
            {variance >= 0 ? "+" : ""}{formatQty(variance)}
          </span>
        );
      },
    },
    {
      key: "actions",
      header: "",
      align: "right",
      render: (line) => (
        <div className="flex items-center justify-end gap-1">
          <button
            type="button"
            className="p-1.5 rounded-lg text-[var(--text-tertiary)] hover:text-[var(--primary-600)] hover:bg-[var(--primary-50)] transition-colors disabled:opacity-30"
            onClick={() => {
              const product = products.find((item) => item.id === line.product);
              if (product) prepareLineForm(product);
            }}
            title="Edit"
            disabled={savingLine || !isSessionActive}
          >
            <Pencil size={13} />
          </button>
          <button
            type="button"
            className="p-1.5 rounded-lg text-[var(--text-tertiary)] hover:text-[var(--danger-600)] hover:bg-[var(--danger-50)] transition-colors disabled:opacity-30"
            onClick={() => removeLine(line)}
            title="Remove"
            disabled={savingLine || !isSessionActive}
          >
            <Trash2 size={13} />
          </button>
        </div>
      ),
    },
  ];

  return (
    <div className="space-y-6 pb-10">
      {/* ── Stats Row ── */}
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
        <StatCard
          label="Total Sessions"
          value={globalStats.total}
          icon={<ClipboardCheck size={20} />}
          variant="primary"
          trend="All time"
        />
        <StatCard
          label="Active / Draft"
          value={globalStats.active}
          icon={<RefreshCw size={20} />}
          variant="warning"
          trend="In progress"
        />
        <StatCard
          label="Completed"
          value={globalStats.completed}
          icon={<CheckCircle2 size={20} />}
          variant="success"
          trend="Finished counts"
        />
        <StatCard
          label="Abs. Variance"
          value={formatQty(globalStats.totalVariance)}
          icon={<Scale size={20} />}
          variant={globalStats.totalVariance > 0 ? "danger" : "default"}
          trend={globalStats.lastCompletedAt ? `Last done ${formatDateTime(globalStats.lastCompletedAt)}` : "No completed count yet"}
        />
      </div>
      <div className="rounded-xl border border-[var(--warning-200)] bg-[var(--warning-50)] px-4 py-3 text-sm text-[var(--warning-800)]">
        <span className="font-bold">Stock take guide:</span> pause sales if possible, start a session, count real shelf stock, review variance, then complete. Completing posts inventory adjustments, so only finish after checking the counts.
      </div>

      <div className="grid gap-6 xl:grid-cols-12">
        {/* ── Main Panel ── */}
        <Card className={clsx("!p-0 overflow-hidden flex flex-col", activeSession ? "xl:col-span-8" : "xl:col-span-12")}>
          {/* Header */}
          <div className="flex flex-col gap-4 p-5 border-b border-[var(--border-subtle)] sm:flex-row sm:items-start sm:justify-between">
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-lg font-bold tracking-tight text-[var(--text-primary)]">
                  {activeSession ? activeSession.title : "Stock Take"}
                </h2>
                {activeSession ? (
                  <StatusBadge status={activeSession.status} />
                ) : (
                  <span className="inline-flex items-center gap-1 rounded-full bg-[var(--gray-100)] px-2.5 py-1 text-[10px] font-bold text-[var(--text-tertiary)] ring-1 ring-inset ring-[var(--gray-200)]">
                    No session selected
                  </span>
                )}
              </div>
              {activeSession ? (
                <p className="mt-1 text-xs text-[var(--text-tertiary)]">
                  Started {formatDateTime(activeSession.started_at)}
                  {activeSession.completed_at ? ` - Completed ${formatDateTime(activeSession.completed_at)}` : ""}
                  {activeSession.notes ? ` - ${activeSession.notes}` : ""}
                </p>
              ) : (
                <p className="mt-1 text-sm text-[var(--text-secondary)]">
                  Count real products on the shelf and compare them with the system quantity.
                </p>
              )}
            </div>
            <div className="flex flex-wrap gap-2 flex-shrink-0">
              <Button
                type="button"
                variant="ghost"
                size="sm"
                icon={<RefreshCw size={14} className={refreshing ? "animate-spin" : ""} />}
                onClick={() => void handleRefresh()}
                disabled={refreshing}
              >
                Refresh
              </Button>
              <Button
                type="button"
                size="sm"
                icon={<Plus size={14} />}
                onClick={() => setSessionModalOpen(true)}
                disabled={!canManageStockTake}
              >
                New Session
              </Button>
            </div>
          </div>

          <div className="p-5">
            {activeSession ? (
              <div className="space-y-5">
                {/* ── Progress + Complete card ── */}
                <div className="rounded-xl border border-[var(--border-subtle)] overflow-hidden">
                  <div className="p-4 space-y-3">
                    <div className="flex items-center justify-between gap-4">
                      <div className="flex items-center gap-3">
                        <div className="w-10 h-10 rounded-lg bg-[var(--primary-50)] flex items-center justify-center text-[var(--primary-600)]">
                          <ClipboardCheck size={20} />
                        </div>
                        <div>
                          <p className="text-sm font-bold text-[var(--text-primary)]">Count Progress</p>
                          <p className="text-xs text-[var(--text-tertiary)]">
                            {activeSession.counted_line_count} of {activeSession.line_count} lines counted - {activeSession.remaining_line_count} remaining
                          </p>
                        </div>
                      </div>
                      <span className="text-2xl font-bold tabular-nums text-[var(--text-primary)]">{lineProgress}%</span>
                    </div>
                    <div className="h-2.5 overflow-hidden rounded-full bg-[var(--gray-200)]">
                      <div
                        className={clsx(
                          "h-full rounded-full transition-all duration-500",
                          lineProgress >= 100 ? "bg-[var(--success-500)]" : lineProgress > 0 ? "bg-[var(--primary-500)]" : "bg-[var(--gray-300)]"
                        )}
                        style={{ width: `${lineProgress}%` }}
                      />
                    </div>
                    <div className="grid grid-cols-3 gap-3">
                      <div className="rounded-lg bg-[var(--surface-ground)] p-3 text-center">
                        <p className="text-[10px] font-bold uppercase tracking-wider text-[var(--text-tertiary)]">Expected</p>
                        <p className="mt-1 font-mono text-base font-bold text-[var(--text-primary)] tabular-nums">{formatQty(activeSession.total_expected_qty)}</p>
                      </div>
                      <div className="rounded-lg bg-[var(--surface-ground)] p-3 text-center">
                        <p className="text-[10px] font-bold uppercase tracking-wider text-[var(--text-tertiary)]">Counted</p>
                        <p className="mt-1 font-mono text-base font-bold text-[var(--text-primary)] tabular-nums">{formatQty(activeSession.total_counted_qty)}</p>
                      </div>
                      <div className="rounded-lg bg-[var(--surface-ground)] p-3 text-center">
                        <p className="text-[10px] font-bold uppercase tracking-wider text-[var(--text-tertiary)]">Variance</p>
                        <p className={clsx(
                          "mt-1 font-mono text-base font-bold tabular-nums",
                          varianceValue === 0 ? "text-[var(--success-600)]" : varianceValue > 0 ? "text-[var(--warning-700)]" : "text-[var(--danger-600)]"
                        )}>
                          {varianceValue >= 0 ? "+" : ""}{formatQty(varianceValue)}
                        </p>
                      </div>
                    </div>
                  </div>
                  {(isSessionActive || (isPendingReview && canCompleteStockTake)) && (
                    <div className="flex items-center justify-between gap-3 border-t border-[var(--border-subtle)] bg-[var(--gray-25)] px-4 py-3">
                      <div className="text-xs text-[var(--text-tertiary)]">
                        {pendingLines.length > 0
                          ? `${pendingLines.length} product(s) still need counts before completing`
                          : "All products counted  -  ready for Manager review"}
                      </div>
                      <div className="flex gap-2">
                      {isPendingReview && canCompleteStockTake && <Button type="button" variant="ghost" size="sm" onClick={() => void requestRecount()} disabled={completing}>Request recount</Button>}
                      <Button
                        type="button"
                        variant={canCompleteStockTake ? "success" : "primary"}
                        size="sm"
                        icon={<CheckCircle2 size={14} />}
                        onClick={() => void (isPendingReview && canCompleteStockTake ? completeSession() : submitForReview())}
                        loading={completing}
                        disabled={pendingLines.length > 0 || !activeSession.line_count || (isPendingReview ? !canCompleteStockTake : !canManageStockTake)}
                      >
                        {isPendingReview && canCompleteStockTake ? "Approve and Update Inventory" : "Submit for Manager Review"}
                      </Button>
                      </div>
                    </div>
                  )}
                </div>

                {/* ── Count Form ── */}
                {isSessionActive && (
                  <div className="rounded-xl border border-[var(--border-subtle)] p-5">
                    <div className="mb-4">
                      <h3 className="text-sm font-bold text-[var(--text-primary)]">Record Count</h3>
                      <p className="text-xs text-[var(--text-tertiary)]">
                        Search for a product, enter the physical count, then save.
                      </p>
                    </div>

                    <form className="space-y-4" onSubmit={submitLine}>
                      <div className="relative">
                        <Input
                          ref={searchInputRef}
                          label="Product"
                          placeholder="Search by name or SKU..."
                          value={searchQuery}
                          onFocus={() => setSearchDropdownOpen(true)}
                          onChange={(event) => {
                            setSearchQuery(event.target.value);
                            setSearchDropdownOpen(true);
                          }}
                          leadingIcon={<Search size={16} />}
                          disabled={loadingProducts || !products.length}
                        />
                        {/* Selected product chip */}
                        {selectedProduct && !searchDropdownOpen && (
                          <div className="mt-2 flex items-center gap-2 p-2.5 rounded-lg bg-[var(--primary-50)] border border-[var(--primary-100)]">
                            <Package size={14} className="text-[var(--primary-600)] flex-shrink-0" />
                            <div className="flex-1 min-w-0">
                              <span className="text-xs font-bold text-[var(--primary-800)] truncate block">
                                {selectedProduct.name}
                              </span>
                              <span className="text-[10px] font-mono text-[var(--primary-600)]">
                                {selectedProduct.sku} - System: {formatQty(selectedProduct.quantity_on_hand ?? 0)}
                                {activeLine ? ` - Last count: ${activeLine.counted_qty ?? " - "}` : ""}
                              </span>
                            </div>
                          </div>
                        )}

                        {searchDropdownOpen && (
                          <>
                            <div className="fixed inset-0 z-40" onClick={() => setSearchDropdownOpen(false)} />
                            <div className="absolute left-0 right-0 top-[68px] z-50 max-h-[240px] overflow-y-auto rounded-xl border border-[var(--border-default)] bg-[var(--surface-card)] shadow-xl p-1">
                              {filteredProducts.length === 0 ? (
                                <div className="p-6 text-center">
                                  <Search size={20} className="mx-auto text-[var(--text-tertiary)] opacity-30 mb-1.5" />
                                  <p className="text-xs text-[var(--text-secondary)]">No products found</p>
                                </div>
                              ) : (
                                filteredProducts.map((product) => {
                                  const existsInSession = activeSession.lines?.some(l => l.product === product.id);
                                  return (
                                    <button
                                      key={product.id}
                                      type="button"
                                      className={clsx(
                                        "flex w-full items-center justify-between rounded-lg px-3 py-2.5 text-left text-sm transition-colors",
                                        lineForm.product_id === product.id
                                          ? "bg-[var(--primary-50)] ring-1 ring-[var(--primary-200)]"
                                          : "hover:bg-[var(--gray-50)]"
                                      )}
                                      onClick={() => prepareLineForm(product)}
                                    >
                                      <div className="min-w-0">
                                        <div className="font-semibold text-[var(--text-primary)] truncate">{product.name}</div>
                                        <div className="text-[10px] font-mono text-[var(--text-tertiary)] uppercase tracking-wider">{product.sku}</div>
                                      </div>
                                      <div className="flex items-center gap-2 flex-shrink-0 ml-3">
                                        {existsInSession && (
                                          <span className="text-[9px] font-bold px-1.5 py-0.5 rounded bg-[var(--success-50)] text-[var(--success-700)]">
                                            Counted
                                          </span>
                                        )}
                                        <div className="text-right">
                                          <div className="text-[10px] font-bold uppercase text-[var(--text-tertiary)]">On hand</div>
                                          <div className="font-mono text-xs font-bold text-[var(--text-secondary)] tabular-nums">{formatQty(product.quantity_on_hand ?? 0)}</div>
                                        </div>
                                      </div>
                                    </button>
                                  );
                                })
                              )}
                            </div>
                          </>
                        )}
                      </div>

                      <div className="grid gap-4 sm:grid-cols-2">
                        <Input
                          label="Counted Quantity"
                          type="text"
                          min="0"
                          step="0.01"
                          placeholder="0.00"
                          value={lineForm.counted_qty}
                          inputMode="decimal"
                          onChange={(event) =>
                            setLineForm((prev) => ({
                              ...prev,
                              counted_qty: sanitizeNumericInput(event.target.value, { allowDecimal: true }),
                            }))
                          }
                          required
                          error={
                            lineForm.product_id && lineForm.counted_qty === ""
                              ? "Enter the physical count"
                              : undefined
                          }
                        />
                        <Input
                          label="Line Note"
                          placeholder="Optional note"
                          value={lineForm.notes}
                          onChange={(event) => setLineForm((prev) => ({ ...prev, notes: event.target.value }))}
                        />
                      </div>

                      <div className="flex items-center gap-3">
                        <Button
                          type="submit"
                          variant="primary"
                          icon={<Scale size={14} />}
                          loading={savingLine}
                          disabled={!canManageStockTake || !lineForm.product_id}
                        >
                          {activeLine ? "Update Count" : "Save Count"}
                        </Button>
                        <Button
                          type="button"
                          variant="ghost"
                          size="sm"
                          onClick={resetLineForm}
                          disabled={savingLine}
                        >
                          Clear
                        </Button>
                      </div>
                    </form>
                  </div>
                )}

                {/* ── Session Lines Table ── */}
                <div className="rounded-xl border border-[var(--border-subtle)] overflow-hidden">
                  <div className="flex items-center justify-between gap-3 border-b border-[var(--border-subtle)] px-5 py-3.5">
                    <div className="flex items-center gap-2.5">
                      <div className="w-8 h-8 rounded-lg bg-[var(--gray-100)] flex items-center justify-center text-[var(--text-tertiary)]">
                        <Package size={16} />
                      </div>
                      <div>
                        <h3 className="text-sm font-bold text-[var(--text-primary)]">Counted Products</h3>
                        <p className="text-[10px] text-[var(--text-tertiary)]">
                          {activeSession.lines?.length ?? 0} item{(activeSession.lines?.length ?? 0) !== 1 ? "s" : ""}
                          {pendingLines.length > 0 ? ` - ${pendingLines.length} pending` : ""}
                        </p>
                      </div>
                    </div>
                  </div>

                  <div>
                    {loadingSession ? (
                      <div className="p-5">
                        <SkeletonTable rows={4} />
                      </div>
                    ) : activeSession.lines?.length ? (
                      <DataTable
                        columns={lineColumns}
                        data={activeSession.lines}
                        rowKey={(line) => line.id}
                        emptyIcon={<ClipboardCheck size={32} />}
                        emptyTitle="No lines yet"
                        emptyMessage="Counted products will appear here."
                      />
                    ) : (
                      <div className="p-10 text-center">
                        <ClipboardCheck size={28} className="mx-auto text-[var(--text-tertiary)] opacity-30" />
                        <p className="mt-3 text-sm font-semibold text-[var(--text-secondary)]">No products counted yet</p>
                        <p className="mt-1 text-xs text-[var(--text-tertiary)]">
                          {isSessionActive ? "Use the form above to start entering counts." : "This session has no counted products."}
                        </p>
                      </div>
                    )}
                  </div>
                </div>
              </div>
            ) : loadingSession ? (
              <div className="p-5">
                <SkeletonTable rows={6} />
              </div>
            ) : (
              <div className="rounded-xl border border-dashed border-[var(--border-default)] bg-[var(--surface-ground)] p-10 text-center">
                <ClipboardCheck size={36} className="mx-auto text-[var(--text-tertiary)] opacity-40" />
                <h3 className="mt-4 text-base font-bold text-[var(--text-primary)]">
                  {sessions.length > 0 ? "Select a session" : "No stock take sessions"}
                </h3>
                <p className="mt-2 text-sm text-[var(--text-secondary)] max-w-md mx-auto">
                  {sessions.length > 0
                    ? "Choose a session from the history panel on the right to view or resume counting."
                    : "Start a new count when sales are paused, then count real shelf quantities and compare them with the system."}
                </p>
                <Button
                  type="button"
                  className="mt-5"
                  icon={<Plus size={14} />}
                  onClick={() => setSessionModalOpen(true)}
                  disabled={!canManageStockTake}
                >
                  New Session
                </Button>
              </div>
            )}
          </div>
        </Card>

        {/* ── History Panel ── */}
        <Card className={clsx("!p-0 overflow-hidden flex flex-col", activeSession ? "xl:col-span-4" : "xl:col-span-12 hidden")}>
          <div className="flex items-center justify-between gap-3 border-b border-[var(--border-subtle)] px-5 py-4">
            <div className="flex items-center gap-2.5">
              <div className="w-8 h-8 rounded-lg bg-[var(--gray-100)] flex items-center justify-center text-[var(--text-tertiary)]">
                <FileClock size={16} />
              </div>
              <div>
                <h3 className="text-sm font-bold text-[var(--text-primary)]">Session History</h3>
                <p className="text-[10px] text-[var(--text-tertiary)]">{sessions.length} session{sessions.length !== 1 ? "s" : ""}</p>
              </div>
            </div>
          </div>

          <div className="flex-1 overflow-auto">
            {loadingSessions ? (
              <div className="p-4">
                <SkeletonTable rows={6} />
              </div>
            ) : sessions.length === 0 ? (
              <div className="p-8 text-center">
                <FileClock size={28} className="mx-auto text-[var(--text-tertiary)] opacity-30" />
                <p className="mt-3 text-sm font-semibold text-[var(--text-secondary)]">No sessions yet</p>
                <p className="mt-1 text-xs text-[var(--text-tertiary)]">Create your first stock take to get started.</p>
              </div>
            ) : (
              <DataTable
                columns={sessionColumns}
                data={sessions}
                rowKey={(session) => session.id}
                emptyIcon={<FileClock size={32} />}
                emptyTitle="No stock takes yet"
                emptyMessage="Start the first count to build your audit trail."
              />
            )}
          </div>
        </Card>

        {/* Show history panel when no session is active */}
        {!activeSession && sessions.length > 0 && (
          <Card className="xl:col-span-12 !p-0 overflow-hidden flex flex-col">
            <div className="flex items-center justify-between gap-3 border-b border-[var(--border-subtle)] px-5 py-4">
              <div className="flex items-center gap-2.5">
                <div className="w-8 h-8 rounded-lg bg-[var(--gray-100)] flex items-center justify-center text-[var(--text-tertiary)]">
                  <FileClock size={16} />
                </div>
                <div>
                  <h3 className="text-sm font-bold text-[var(--text-primary)]">Session History</h3>
                  <p className="text-[10px] text-[var(--text-tertiary)]">{sessions.length} session{sessions.length !== 1 ? "s" : ""}</p>
                </div>
              </div>
            </div>
            <DataTable
              columns={sessionColumns}
              data={sessions}
              rowKey={(session) => session.id}
              emptyIcon={<FileClock size={32} />}
              emptyTitle="No stock takes yet"
              emptyMessage="Start the first count."
            />
          </Card>
        )}
      </div>

      {/* ── Create Session Modal ── */}
      <Modal
        open={sessionModalOpen}
        onClose={resetSessionForm}
        title="Start Stock Take"
        subtitle="Create a new cycle count session."
        size="md"
        footer={
          <>
            <Button variant="ghost" onClick={resetSessionForm} disabled={savingSession}>
              Cancel
            </Button>
            <Button
              variant="primary"
              icon={<Plus size={14} />}
              onClick={submitSession}
              loading={savingSession}
              disabled={!sessionForm.title.trim()}
            >
              Create Session
            </Button>
          </>
        }
      >
        <form className="space-y-4" onSubmit={submitSession}>
          <Input
            label="Session Title"
            placeholder="e.g. May 2026 cycle count"
            value={sessionForm.title}
            onChange={(event) => setSessionForm((prev) => ({ ...prev, title: event.target.value }))}
            required
            error={sessionForm.title.length > 0 && sessionForm.title.trim().length === 0 ? "Title cannot be blank" : undefined}
          />
          <Input
            label="Notes"
            placeholder="Optional  -  e.g. Warehouse A, Shelf 1-5"
            value={sessionForm.notes}
            onChange={(event) => setSessionForm((prev) => ({ ...prev, notes: event.target.value }))}
          />
        </form>
      </Modal>
    </div>
  );
}
