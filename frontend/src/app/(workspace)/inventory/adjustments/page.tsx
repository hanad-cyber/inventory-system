"use client";

import {
  Button,
  Card,
  Column,
  DataTable,
  Input,
  Modal,
  SkeletonTable,
  useToast,
} from "@/components/ui";
import { useWorkspaceAccess } from "@/components/workspace-shell";
import { apiRequest } from "@/lib/api";
import { sanitizeNumericInput } from "@/lib/form-validation";
import { getErrorMessage, type Adjustment, type ProductOption } from "@/lib/types";
import clsx from "clsx";
import {
  AlertTriangle,
  ArrowDown,
  ArrowUp,
  Check,
  Edit3,
  FileClock,
  RefreshCw,
  Search,
  ShieldCheck,
  User,
  X,
} from "lucide-react";
import { FormEvent, useCallback, useEffect, useMemo, useRef, useState } from "react";

export default function AdjustmentsPage() {
  const { addToast } = useToast();
  const { hasPermission } = useWorkspaceAccess();
  const [adjustments, setAdjustments] = useState<Adjustment[]>([]);
  const [products, setProducts] = useState<ProductOption[]>([]);
  const [loading, setLoading] = useState(true);
  const canApproveAdjustment = hasPermission("approve_adjustment");

  // Modal for Request
  const [requestModalOpen, setRequestModalOpen] = useState(false);
  const [requestForm, setRequestForm] = useState({
    product_id: "",
    delta_qty: "0",
    reason: "",
    note: "",
  });
  const [direction, setDirection] = useState<"increase" | "decrease">("decrease");
  const [submitting, setSubmitting] = useState(false);

  // Modal for Review
  const [reviewModalOpen, setReviewModalOpen] = useState(false);
  const [reviewTarget, setReviewTarget] = useState<{
    id: string;
    action: "approve" | "reject";
    productName: string;
  } | null>(null);
  const [reviewReason, setReviewReason] = useState("");

  // Search state for product selection
  const [productSearch, setProductSearch] = useState("");
  const [dropdownOpen, setDropdownOpen] = useState(false);

  const [refreshing, setRefreshing] = useState(false);
  const dropdownRef = useRef<HTMLDivElement>(null);

  const loadData = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    else setRefreshing(true);
    try {
      const [adjData, prodData] = await Promise.all([
        apiRequest<Adjustment[] | { results: Adjustment[] }>("/adjustments?page_size=200"),
        apiRequest<ProductOption[] | { results: ProductOption[] }>("/products"),
      ]);

      const adjList = Array.isArray(adjData) ? adjData : adjData.results ?? [];
      setAdjustments(adjList);

      const prodList = (Array.isArray(prodData)
        ? prodData
        : (prodData.results ?? [])
      ).filter(p => p.is_active !== false);

      setProducts(prodList);
    } catch (err) {
      addToast("error", getErrorMessage(err));
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, [addToast]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const filteredProducts = useMemo(() => {
    if (!productSearch.trim()) return products.slice(0, 50);
    const q = productSearch.toLowerCase();
    return products.filter(p =>
      p.name.toLowerCase().includes(q) ||
      p.sku.toLowerCase().includes(q)
    );
  }, [products, productSearch]);

  const selectedProduct = products.find(p => p.id === requestForm.product_id);

  // Ensure the search input reflects the selection if it's not being actively edited
  useEffect(() => {
    if (selectedProduct && !dropdownOpen && !productSearch) {
      setProductSearch(selectedProduct.name);
    }
  }, [selectedProduct, dropdownOpen, productSearch]);

  async function createAdjustment(event: FormEvent) {
    event.preventDefault();
    if (!requestForm.product_id) {
      addToast("error", "Please select a product first");
      return;
    }
    if (Number(requestForm.delta_qty) === 0) {
      addToast("error", "Quantity change cannot be zero");
      return;
    }

    setSubmitting(true);
    try {
      await apiRequest("/adjustments", {
        method: "POST",
        body: { ...requestForm, delta_qty: direction === "increase" ? requestForm.delta_qty : `-${requestForm.delta_qty}`, direct: canApproveAdjustment },
      });
      addToast("success", `Adjustment for ${selectedProduct?.name ?? "product"} submitted for manager review`);
      setRequestForm({ product_id: "", delta_qty: "0", reason: "", note: "" });
      setProductSearch("");
      setRequestModalOpen(false);
      await loadData(true);
    } catch (err) {
      addToast("error", getErrorMessage(err));
    } finally {
      setSubmitting(false);
    }
  }

  function openReview(id: string, action: "approve" | "reject", productName: string) {
    setReviewTarget({ id, action, productName });
    setReviewReason("");
    setReviewModalOpen(true);
  }

  async function submitReview(event: FormEvent) {
    event.preventDefault();
    if (!reviewTarget) return;

    setSubmitting(true);
    try {
      await apiRequest(`/adjustments/${reviewTarget.id}/${reviewTarget.action}`, {
        method: "POST",
        body: { reason: reviewReason },
      });
      addToast(
        "success",
        `Adjustment for ${reviewTarget.productName} ${reviewTarget.action}d  -  ${reviewTarget.action === "approve" ? "inventory updated" : "stock unchanged"}`
      );
      setReviewModalOpen(false);
      setReviewTarget(null);
      await loadData(true);
    } catch (err) {
      addToast("error", getErrorMessage(err));
    } finally {
      setSubmitting(false);
    }
  }

  const pendingAdjustments = adjustments.filter(
    (adj) => adj.status === "pending"
  );

  const columns: Column<Adjustment>[] = [
    {
      key: "created_at",
      header: "Date Requested",
      sortable: true,
      render: (a) => (
        <div className="flex flex-col">
          <span className="font-medium" style={{ color: "var(--text-primary)" }}>
            {new Date(a.created_at).toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' })}
          </span>
          <span className="text-[10px] uppercase tracking-wider" style={{ color: "var(--text-tertiary)" }}>
            {new Date(a.created_at).toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' })}
          </span>
        </div>
      ),
    },
    {
      key: "product_name",
      header: "Product Detail",
      sortable: true,
      render: (a) => (
        <div className="max-w-[200px]">
          <p className="font-semibold truncate" style={{ color: "var(--text-primary)" }}>
            {a.product_name ?? " - "}
          </p>
          <p className="text-xs font-mono" style={{ color: "var(--text-tertiary)" }}>
            {a.product_sku ?? " - "}
          </p>
        </div>
      ),
    },
    {
      key: "requester_name",
      header: "Requested By",
      sortable: true,
      render: (a) => (
        <div className="flex items-center gap-2">
          <div className="w-6 h-6 rounded-full bg-[var(--primary-50)] flex items-center justify-center">
            <User size={12} className="text-[var(--primary-600)]" />
          </div>
          <div className="flex flex-col">
            <span className="text-sm font-medium">{a.requester_name || " - "}</span>
            <span className="text-[10px] text-[var(--text-tertiary)]">{a.requested_by_email}</span>
          </div>
        </div>
      ),
    },
    {
      key: "delta_qty",
      header: "Change",
      sortable: true,
      align: "right",
      render: (a) => {
        const delta = Number(a.delta_qty);
        const isPositive = delta > 0;
        return (
          <div className="flex flex-col items-end">
            <span
              className="text-sm font-bold font-mono"
              style={{
                color: isPositive ? "var(--success-600)" : "var(--danger-600)",
              }}
            >
              {isPositive ? "+" : ""}
              {delta}
            </span>
          </div>
        );
      },
    },
    {
      key: "status",
      header: "Status",
      sortable: true,
      render: (a) => {
        if (a.status === "approved")
          return (
            <span className="inline-flex items-center gap-1.5 rounded-full bg-[var(--success-50)] px-2.5 py-1 text-xs font-bold text-[var(--success-700)] ring-1 ring-inset ring-[var(--success-200)]">
              <Check size={11} /> Approved
            </span>
          );
        if (a.status === "rejected")
          return (
            <span className="inline-flex items-center gap-1.5 rounded-full bg-[var(--danger-50)] px-2.5 py-1 text-xs font-bold text-[var(--danger-700)] ring-1 ring-inset ring-[var(--danger-200)]">
              <X size={11} /> Rejected
            </span>
          );
        return (
          <span className="inline-flex items-center gap-1.5 rounded-full bg-[var(--warning-50)] px-2.5 py-1 text-xs font-bold text-[var(--warning-700)] ring-1 ring-inset ring-[var(--warning-200)] animate-pulse">
            <AlertTriangle size={11} /> Pending
          </span>
        );
      },
    },
    {
      key: "review_note",
      header: "Review Details",
      sortable: false,
      render: (a) => {
        if (a.status === "pending") return <span className="text-xs italic text-[var(--text-tertiary)]">Awaiting Review</span>;
        return (
          <div className="max-w-[180px]">
            <div className="flex items-center gap-1.5 text-[10px] uppercase font-bold mb-0.5" style={{ color: "var(--text-tertiary)" }}>
              <ShieldCheck size={10} /> {a.status === "approved" ? "Approved By" : "Rejected By"}
            </div>
            <p className="text-xs font-medium truncate mb-1" title={a.reviewed_by_email}>
              {a.reviewed_by_email || "System"}
            </p>
            {a.review_note && (
              <p className="text-[11px] leading-tight italic p-1.5 rounded bg-[var(--gray-50)] border border-[var(--border-subtle)]" style={{ color: "var(--text-secondary)" }}>
                &quot;{a.review_note}&quot;
              </p>
            )}
          </div>
        );
      }
    },
  ];

  const [historySearch, setHistorySearch] = useState("");

  const filteredAdjustments = useMemo(() => {
    if (!historySearch.trim()) return adjustments;
    const q = historySearch.toLowerCase();
    return adjustments.filter(
      (a) =>
        a.product_name?.toLowerCase().includes(q) ||
        a.product_sku?.toLowerCase().includes(q) ||
        a.reason?.toLowerCase().includes(q) ||
        a.requester_name?.toLowerCase().includes(q) ||
        a.id.toLowerCase().includes(q)
    );
  }, [adjustments, historySearch]);

  return (
    <div className="space-y-6 pb-10">
      {/* ── Pending Approvals Section (Manager View) ── */}
      {canApproveAdjustment && pendingAdjustments.length > 0 && (
        <section>
          <div className="mb-4 flex items-center justify-between">
            <div>
              <h2 className="text-lg font-bold tracking-tight text-[var(--text-primary)]">Manager Review Queue</h2>
              <p className="text-xs text-[var(--text-tertiary)] mt-0.5">
                Requests requiring approval before stock levels are updated.
              </p>
            </div>
            <div className="flex items-center gap-2 px-3 py-1.5 bg-[var(--warning-50)] border border-[var(--warning-200)] rounded-full">
              <div className="w-1.5 h-1.5 rounded-full bg-[var(--warning-500)] animate-pulse" />
              <span className="text-[10px] font-bold text-[var(--warning-700)] uppercase tracking-wider">
                {pendingAdjustments.length} Pending
              </span>
            </div>
          </div>

          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
            {pendingAdjustments.map((adj) => {
              const delta = Number(adj.delta_qty);
              const isPositive = delta > 0;
              return (
                <Card key={adj.id} className="!p-0 overflow-hidden flex flex-col">
                  <div className="p-4 flex-1">
                    <div className="flex justify-between items-start gap-3 mb-3">
                      <div className="flex-1 min-w-0">
                        <p className="font-bold text-sm text-[var(--text-primary)] truncate">{adj.product_name}</p>
                        <p className="text-[10px] font-mono text-[var(--text-tertiary)] uppercase tracking-wider mt-0.5">{adj.product_sku}</p>
                      </div>
                      <div className={clsx(
                        "flex items-center gap-1 rounded-lg px-3 py-2",
                        isPositive ? "bg-[var(--success-50)] text-[var(--success-700)]" : "bg-[var(--danger-50)] text-[var(--danger-700)]"
                      )}>
                        {isPositive ? <ArrowUp size={14} /> : <ArrowDown size={14} />}
                        <span className="text-lg font-black font-mono leading-none">{Math.abs(delta)}</span>
                      </div>
                    </div>

                    <div className="flex items-center gap-2 mb-3 p-2 rounded-lg bg-[var(--surface-ground)]">
                      <div className="w-6 h-6 rounded-md bg-[var(--primary-50)] flex items-center justify-center">
                        <User size={11} className="text-[var(--primary-600)]" />
                      </div>
                      <div>
                        <span className="text-xs font-semibold text-[var(--text-primary)]">{adj.requester_name}</span>
                        <span className="text-[10px] text-[var(--text-tertiary)] ml-1.5">
                          {new Date(adj.created_at).toLocaleDateString(undefined, { month: "short", day: "numeric" })}
                        </span>
                      </div>
                    </div>

                    {adj.reason && (
                      <p className="text-xs leading-relaxed text-[var(--text-secondary)] p-2 rounded-lg border border-dashed border-[var(--border-default)] bg-[var(--gray-25)]">
                        {adj.reason}
                      </p>
                    )}
                  </div>

                  <div className="flex border-t border-[var(--border-subtle)] p-2 gap-2 bg-[var(--gray-25)]">
                    <Button
                      variant="ghost"
                      size="sm"
                      className="flex-1"
                      onClick={() => openReview(adj.id, "reject", adj.product_name || "Unknown")}
                      icon={<X size={14} />}
                      disabled={submitting}
                    >
                      Reject
                    </Button>
                    <Button
                      variant="success"
                      size="sm"
                      className="flex-1"
                      onClick={() => openReview(adj.id, "approve", adj.product_name || "Unknown")}
                      icon={<Check size={14} />}
                      disabled={submitting}
                    >
                      Approve
                    </Button>
                  </div>
                </Card>
              );
            })}
          </div>
        </section>
      )}

      {/* ── History Table ── */}
      <Card className="!p-0 overflow-hidden">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 p-5 border-b border-[var(--border-subtle)]">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-lg bg-[var(--gray-100)] flex items-center justify-center text-[var(--text-tertiary)]">
              <FileClock size={16} />
            </div>
            <div>
              <h3 className="text-sm font-bold text-[var(--text-primary)]">
                Adjustment Log
              </h3>
              <p className="text-[10px] text-[var(--text-tertiary)]">
                {adjustments.length} total record{adjustments.length !== 1 ? "s" : ""}
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <Input
              placeholder="Search..."
              value={historySearch}
              onChange={(e) => setHistorySearch(e.target.value)}
              leadingIcon={<Search size={16} />}
              className="w-full sm:w-60"
            />
            <Button
              variant="ghost"
              size="sm"
              icon={<RefreshCw size={14} className={refreshing ? "animate-spin" : ""} />}
              onClick={() => void loadData(true)}
              disabled={refreshing}
            >
              Refresh
            </Button>
            <Button
              onClick={() => {
                setRequestForm({ product_id: "", delta_qty: "0", reason: "", note: "" });
                setProductSearch("");
                setRequestModalOpen(true);
              }}
              icon={<Edit3 size={14} />}
              size="sm"
            >
              New Adjustment
            </Button>
          </div>
        </div>

        <div>
          {loading ? (
            <div className="p-5">
              <SkeletonTable rows={8} />
            </div>
          ) : (
            <DataTable
              columns={columns}
              data={filteredAdjustments}
              rowKey={(a) => a.id}
              emptyIcon={<FileClock size={32} />}
              emptyTitle={historySearch ? "No matches" : "No adjustments yet"}
              emptyMessage={historySearch ? "Try a different search term." : "Submit your first inventory correction request to get started."}
            />
          )}
        </div>
      </Card>

      {/* ── Request Modal ── */}
      <Modal
        open={requestModalOpen}
        onClose={() => setRequestModalOpen(false)}
        title="New Manual Adjustment"
        subtitle="Correct one product after damage, loss, recovery, internal use, or an entry mistake."
        size="md"
        footer={
          <div className="flex justify-between w-full items-center">
            <span className="text-xs text-[var(--text-tertiary)] italic">
              {canApproveAdjustment ? "This direct adjustment will be recorded immediately." : "Stock will not change until a Manager approves."}
            </span>
            <div className="flex gap-3">
              <Button
                variant="ghost"
                onClick={() => setRequestModalOpen(false)}
                disabled={submitting}
              >
                Cancel
              </Button>
              <Button
                variant="primary"
                onClick={createAdjustment}
                loading={submitting}
                disabled={!requestForm.product_id || Number(requestForm.delta_qty) === 0}
              >
                {canApproveAdjustment ? "Apply Adjustment" : "Submit for Manager Approval"}
              </Button>
            </div>
          </div>
        }
      >
        <form
          id="request-form"
          className="space-y-5"
          onSubmit={createAdjustment}
        >
          {/* Step 1: Product */}
          <div className="relative" ref={dropdownRef}>
            <Input
              label="Product"
              placeholder="Search by name or SKU..."
              autoComplete="off"
              value={productSearch}
              onFocus={() => {
                setDropdownOpen(true);
                if (selectedProduct) setProductSearch("");
              }}
              onChange={(e) => {
                setProductSearch(e.target.value);
                setDropdownOpen(true);
              }}
              leadingIcon={<Search size={16} />}
              disabled={loading || !products.length}
            />
            {/* Selected chip */}
            {selectedProduct && !dropdownOpen && (
              <div className="mt-2 flex items-center gap-2 p-2 rounded-lg bg-[var(--primary-50)] border border-[var(--primary-100)]">
                <div className="w-6 h-6 rounded-md bg-[var(--primary-100)] flex items-center justify-center text-[10px] font-bold text-[var(--primary-700)]">
                  {selectedProduct.name[0]}
                </div>
                <div className="flex-1 min-w-0">
                  <span className="text-xs font-bold text-[var(--primary-800)] truncate block">{selectedProduct.name}</span>
                  <span className="text-[10px] font-mono text-[var(--primary-600)]">
                    {selectedProduct.sku} - On hand: {selectedProduct.quantity_on_hand ?? 0}
                  </span>
                </div>
              </div>
            )}
            {dropdownOpen && (
              <>
                <div className="fixed inset-0 z-[60]" onClick={() => setDropdownOpen(false)} />
                <div className="absolute top-[68px] left-0 right-0 z-[70] bg-[var(--surface-card)] border border-[var(--border-default)] rounded-xl shadow-xl max-h-[240px] overflow-y-auto p-1">
                  {filteredProducts.length > 0 ? (
                    filteredProducts.map(p => (
                      <button
                        key={p.id}
                        type="button"
                        className={clsx(
                          "w-full text-left px-3 py-2.5 rounded-lg transition-colors flex justify-between items-center",
                          requestForm.product_id === p.id ? "bg-[var(--primary-50)] ring-1 ring-[var(--primary-200)]" : "hover:bg-[var(--gray-50)]"
                        )}
                        onClick={() => {
                          setRequestForm({ ...requestForm, product_id: p.id });
                          setProductSearch(p.name);
                          setDropdownOpen(false);
                        }}
                      >
                        <div className="min-w-0">
                          <span className="font-semibold text-sm text-[var(--text-primary)] truncate block">{p.name}</span>
                          <span className="text-[10px] font-mono text-[var(--text-tertiary)] uppercase tracking-wider">{p.sku}</span>
                        </div>
                        <div className="text-right flex-shrink-0 ml-3">
                          <div className="text-[10px] font-bold uppercase text-[var(--text-tertiary)]">Stock</div>
                          <div className="font-mono text-xs font-bold text-[var(--text-secondary)] tabular-nums">{p.quantity_on_hand ?? 0}</div>
                        </div>
                      </button>
                    ))
                  ) : (
                    <div className="p-6 text-center">
                      <Search size={20} className="mx-auto text-[var(--text-tertiary)] opacity-30 mb-1.5" />
                      <p className="text-xs text-[var(--text-secondary)]">No products found</p>
                    </div>
                  )}
                </div>
              </>
            )}
          </div>

          <div className="grid grid-cols-2 gap-2"><button type="button" onClick={() => setDirection("increase")} className={clsx("rounded-lg border p-3 text-sm font-semibold", direction === "increase" && "border-[var(--success-500)] bg-[var(--success-50)]")}>Increase Stock</button><button type="button" onClick={() => setDirection("decrease")} className={clsx("rounded-lg border p-3 text-sm font-semibold", direction === "decrease" && "border-[var(--danger-500)] bg-[var(--danger-50)]")}>Decrease Stock</button></div>
          {/* Step 2: Qty + Preview */}
          <div className="grid gap-4 md:grid-cols-2">
            <Input
              label="Quantity"
              type="text"
              placeholder="e.g. 5"
              helperText="The direction above determines whether stock increases or decreases."
              value={requestForm.delta_qty}
              inputMode="decimal"
              onChange={(e) =>
                setRequestForm({
                  ...requestForm,
                  delta_qty: sanitizeNumericInput(e.target.value, { allowNegative: false }),
                })
              }
              required
            />

            <div className="rounded-xl border border-[var(--border-subtle)] bg-[var(--surface-ground)] p-4">
              <p className="text-[10px] font-bold uppercase tracking-wider text-[var(--text-tertiary)] mb-2">Stock Preview</p>
              {selectedProduct ? (
                <div className="flex items-center gap-3">
                  <div className="text-center">
                    <p className="text-[10px] text-[var(--text-tertiary)]">Current</p>
                    <p className="font-mono text-lg font-bold text-[var(--text-primary)] tabular-nums">{selectedProduct.quantity_on_hand ?? 0}</p>
                  </div>
                  <span className="text-[var(--text-tertiary)]">to</span>
                  <div className="text-center">
                    <p className="text-[10px] text-[var(--text-tertiary)]">After</p>
                    <p className={clsx(
                      "font-mono text-lg font-bold tabular-nums",
                      Number(requestForm.delta_qty) > 0 ? "text-[var(--success-600)]" : Number(requestForm.delta_qty) < 0 ? "text-[var(--danger-600)]" : "text-[var(--text-primary)]"
                    )}>
                      {Number(selectedProduct.quantity_on_hand || 0) + (direction === "increase" ? Number(requestForm.delta_qty || 0) : -Number(requestForm.delta_qty || 0))}
                    </p>
                  </div>
                  <div className={clsx(
                    "ml-auto px-2 py-1 rounded-md text-xs font-bold",
                    direction === "increase" ? "bg-[var(--success-50)] text-[var(--success-700)]" : "bg-[var(--danger-50)] text-[var(--danger-700)]"
                  )}>
                    {direction === "increase" ? "+" : "-"}{requestForm.delta_qty || 0}
                  </div>
                </div>
              ) : (
                <p className="text-xs text-[var(--text-tertiary)]">Select a product to see preview</p>
              )}
            </div>
          </div>

          {/* Step 3: Reason */}
          <Input label="Reason" placeholder="Damaged, Missing, Recovered Stock, Other..." value={requestForm.reason} onChange={(e) => setRequestForm({ ...requestForm, reason: e.target.value })} required />
          <Input label="Note" placeholder="Explain the unusual correction" helperText="Required when the reason is Other." value={requestForm.note} onChange={(e) => setRequestForm({ ...requestForm, note: e.target.value })} required={requestForm.reason.trim().toLowerCase() === "other"}/>
        </form>
      </Modal>

      {/* ── Review Modal ── */}
      <Modal
        open={reviewModalOpen}
        onClose={() => setReviewModalOpen(false)}
        title={`${reviewTarget?.action === "approve" ? "Confirm Approval" : "Confirm Rejection"}`}
        subtitle={`You are reviewing an adjustment for ${reviewTarget?.productName}`}
        size="sm"
        footer={
          <div className="flex gap-3 w-full">
            <Button
              variant="ghost"
              className="flex-1"
              onClick={() => setReviewModalOpen(false)}
              disabled={submitting}
            >
              Cancel
            </Button>
            {canApproveAdjustment ? (
              <Button
                variant={reviewTarget?.action === "approve" ? "success" : "danger"}
                className="flex-1"
                onClick={submitReview}
                loading={submitting}
              >
                {reviewTarget?.action === "approve" ? "Approve Stock" : "Reject Request"}
              </Button>
            ) : (
              <Button variant="secondary" className="flex-1" disabled>
                Insufficient Permission
              </Button>
            )}
          </div>
        }
      >
        <form
          id="review-form"
          className="space-y-4 py-2"
          onSubmit={submitReview}
        >
          <div className="p-4 rounded-xl bg-[var(--gray-50)] border border-[var(--border-subtle)] text-sm mb-4">
            <p className="font-semibold mb-1" style={{ color: "var(--text-primary)" }}>Manager Action Required</p>
            <p style={{ color: "var(--text-secondary)" }}>
              {reviewTarget?.action === "approve"
                ? "By approving, the inventory balance will be updated immediately and a transaction record will be created."
                : "Rejecting this request will keep the current stock levels unchanged."}
            </p>
          </div>
          <Input
            label="Decision Note (Optional)"
            placeholder="Add a note for the audit trail..."
            value={reviewReason}
            onChange={(e) => setReviewReason(e.target.value)}
          />
        </form>
      </Modal>
    </div>
  );
}
