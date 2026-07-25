"use client";

import {
  Badge,
  Button,
  Card,
  Column,
  DataTable,
  Input,
  Modal,
  Select,
  SkeletonTable,
  StatCard,
  useToast,
} from "@/components/ui";
import { useWorkspaceAccess } from "@/components/workspace-shell";
import { api, apiRequest } from "@/lib/api";
import { formatCurrency } from "@/lib/currency";
import { sanitizeNumericInput } from "@/lib/form-validation";
import {
  getErrorMessage,
  type Product,
  type PurchaseOrder,
  type PurchaseOrderLine,
  type Supplier,
} from "@/lib/types";
import clsx from "clsx";
import {
  CheckCircle2,
  Clock,
  FileText,
  PackagePlus,
  RefreshCw,
  Search,
  Send,
  Truck,
  X,
  XCircle,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { useDebounce } from "@/lib/use-debounce";

type OrderLineDraft = {
  product_id: string;
  qty_ordered: string;
  unit_cost: string;
};

type ReceiveDraft = Record<string, { qty_received: string; unit_cost: string }>;

const statusOptions = [
  { value: "", label: "All statuses" },
  { value: "draft", label: "Draft" },
  { value: "ordered", label: "Ordered" },
  { value: "partially_received", label: "Partially received" },
  { value: "received", label: "Received" },
  { value: "cancelled", label: "Cancelled" },
];

const statusConfig: Record<string, { icon: React.ReactNode; label: string; classes: string }> = {
  draft: {
    icon: <FileText size={12} />,
    label: "Draft",
    classes: "bg-[var(--gray-100)] text-[var(--gray-700)] ring-[var(--gray-200)]",
  },
  ordered: {
    icon: <Send size={12} />,
    label: "Ordered",
    classes: "bg-[var(--primary-50)] text-[var(--primary-700)] ring-[var(--primary-200)]",
  },
  partially_received: {
    icon: <Clock size={12} />,
    label: "Partial",
    classes: "bg-[var(--warning-50)] text-[var(--warning-700)] ring-[var(--warning-200)]",
  },
  received: {
    icon: <CheckCircle2 size={12} />,
    label: "Received",
    classes: "bg-[var(--success-50)] text-[var(--success-700)] ring-[var(--success-200)]",
  },
  cancelled: {
    icon: <XCircle size={12} />,
    label: "Cancelled",
    classes: "bg-[var(--danger-50)] text-[var(--danger-700)] ring-[var(--danger-200)]",
  },
};

function StatusBadge({ status }: { status: string }) {
  const cfg = statusConfig[status] ?? statusConfig.draft;
  return (
    <span className={clsx("inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-bold ring-1 ring-inset", cfg.classes)}>
      {cfg.icon} {cfg.label}
    </span>
  );
}

function remainingQty(line: PurchaseOrderLine) {
  return Math.max(0, Number(line.remaining_qty ?? 0));
}

function formatOrderLine(line: PurchaseOrderLine) {
  return {
    name: line.product_name || line.product_sku || "Unknown item",
    qty: Number(line.qty_ordered ?? 0),
    received: Number(line.qty_received ?? 0),
    remaining: remainingQty(line),
    unitCost: Number(line.unit_cost ?? 0),
  };
}

function formatShortDate(value?: string | null) {
  if (!value) return " - ";
  return new Date(value).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });
}

function getDeliveryTiming(order: PurchaseOrder) {
  if (!order.expected_at) {
    return null;
  }

  const expected = new Date(order.expected_at);
  expected.setHours(0, 0, 0, 0);
  const compareDate = order.received_at ? new Date(order.received_at) : new Date();
  compareDate.setHours(0, 0, 0, 0);
  const days = Math.round((compareDate.getTime() - expected.getTime()) / 86_400_000);

  if (order.status === "received") {
    if (days < 0) return { label: `Early by ${Math.abs(days)} day${Math.abs(days) === 1 ? "" : "s"}`, classes: "bg-[var(--success-50)] text-[var(--success-700)] ring-[var(--success-200)]" };
    if (days === 0) return { label: "On time", classes: "bg-[var(--primary-50)] text-[var(--primary-700)] ring-[var(--primary-200)]" };
    return { label: `Late by ${days} day${days === 1 ? "" : "s"}`, classes: "bg-[var(--danger-50)] text-[var(--danger-700)] ring-[var(--danger-200)]" };
  }

  if (["ordered", "partially_received"].includes(order.status) && days > 0) {
    return { label: `Overdue by ${days} day${days === 1 ? "" : "s"}`, classes: "bg-[var(--danger-50)] text-[var(--danger-700)] ring-[var(--danger-200)]" };
  }

  return null;
}

export default function PurchaseOrdersPage() {
  const { addToast } = useToast();
  const { hasPermission } = useWorkspaceAccess();
  const canManageInventory = hasPermission("manage_inventory");
  const [orders, setOrders] = useState<PurchaseOrder[]>([]);
  const [suppliers, setSuppliers] = useState<Supplier[]>([]);
  const [products, setProducts] = useState<Product[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [query, setQuery] = useState("");
  const debouncedQuery = useDebounce(query, 300);
  const [statusFilter, setStatusFilter] = useState("");

  const [createOpen, setCreateOpen] = useState(false);
  const [supplierId, setSupplierId] = useState("");
  const [expectedAt, setExpectedAt] = useState("");
  const [notes, setNotes] = useState("");
  const [draftLine, setDraftLine] = useState<OrderLineDraft>({
    product_id: "",
    qty_ordered: "1",
    unit_cost: "0",
  });
  const [lines, setLines] = useState<OrderLineDraft[]>([]);

  const [receiveOrder, setReceiveOrder] = useState<PurchaseOrder | null>(null);
  const [receiveDraft, setReceiveDraft] = useState<ReceiveDraft>({});

  const loadOrders = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    else setRefreshing(true);
    try {
      const data = await api.purchaseOrders({
        q: debouncedQuery.trim(),
        status: statusFilter,
        pageSize: 100,
      });
      setOrders(Array.isArray(data) ? data : data.results ?? []);
    } catch (err) {
      addToast("error", getErrorMessage(err));
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, [addToast, debouncedQuery, statusFilter]);

  useEffect(() => {
    void loadOrders();
  }, [loadOrders]);

  useEffect(() => {
    async function loadOptions() {
      try {
        const [supplierData, productData] = await Promise.all([
          apiRequest<Supplier[] | { results: Supplier[] }>("/suppliers?page_size=200"),
          apiRequest<Product[] | { results: Product[] }>("/products?page_size=200"),
        ]);
        const supplierRows = Array.isArray(supplierData) ? supplierData : supplierData.results ?? [];
        const productRows = (Array.isArray(productData) ? productData : productData.results ?? []).filter(
          (product) => product.is_active,
        );
        setSuppliers(supplierRows);
        setProducts(productRows);
        setSupplierId((prev) => prev || supplierRows[0]?.id || "");
        setDraftLine((prev) => ({ ...prev, product_id: prev.product_id || productRows[0]?.id || "" }));
      } catch (err) {
        addToast("error", getErrorMessage(err));
      }
    }

    void loadOptions();
  }, [addToast]);

  // Stats
  const stats = useMemo(() => {
    const draft = orders.filter(o => o.status === "draft").length;
    const ordered = orders.filter(o => o.status === "ordered").length;
    const partial = orders.filter(o => o.status === "partially_received").length;
    const received = orders.filter(o => o.status === "received").length;
    return { total: orders.length, draft, active: ordered + partial, received };
  }, [orders]);

  const productOptions = useMemo(
    () => products.map((product) => ({ value: product.id, label: `${product.sku} - ${product.name}` })),
    [products],
  );
  const supplierOptions = useMemo(
    () => suppliers.map((supplier) => ({ value: supplier.id, label: supplier.name })),
    [suppliers],
  );

  function addDraftLine() {
    if (!draftLine.product_id || Number(draftLine.qty_ordered) <= 0 || Number(draftLine.unit_cost) < 0) {
      addToast("error", "Choose a product, quantity, and valid unit cost.");
      return;
    }
    if (lines.some((line) => line.product_id === draftLine.product_id)) {
      addToast("error", "This product is already on the purchase order.");
      return;
    }
    setLines((prev) => [...prev, draftLine]);
    setDraftLine({
      product_id: products[0]?.id || "",
      qty_ordered: "1",
      unit_cost: "0",
    });
  }

  async function createOrder(event?: { preventDefault: () => void }) {
    event?.preventDefault();
    if (!supplierId || lines.length === 0) {
      addToast("error", "Select a supplier and add at least one product line.");
      return;
    }

    setSaving(true);
    try {
      await api.createPurchaseOrder({
        supplier_id: supplierId,
        expected_at: expectedAt || undefined,
        notes,
        lines,
      });
      addToast("success", "Purchase order created");
      setCreateOpen(false);
      setExpectedAt("");
      setNotes("");
      setLines([]);
      await loadOrders(true);
    } catch (err) {
      addToast("error", getErrorMessage(err));
    } finally {
      setSaving(false);
    }
  }

  async function runOrderAction(action: () => Promise<PurchaseOrder>, successText: string) {
    setSaving(true);
    try {
      await action();
      addToast("success", successText);
      setReceiveOrder(null);
      await loadOrders(true);
    } catch (err) {
      addToast("error", getErrorMessage(err));
    } finally {
      setSaving(false);
    }
  }

  function openReceive(order: PurchaseOrder) {
    const draft: ReceiveDraft = {};
    for (const line of order.lines) {
      if (remainingQty(line) > 0) {
        draft[line.id] = {
          qty_received: String(remainingQty(line)),
          unit_cost: line.unit_cost,
        };
      }
    }
    setReceiveDraft(draft);
    setReceiveOrder(order);
  }

  async function receiveStock(event?: { preventDefault: () => void }) {
    event?.preventDefault();
    if (!receiveOrder) return;

    const receiptLines = Object.entries(receiveDraft)
      .map(([line_id, value]) => ({
        line_id,
        qty_received: value.qty_received,
        unit_cost: value.unit_cost,
      }))
      .filter((line) => Number(line.qty_received) > 0);

    if (receiptLines.length === 0) {
      addToast("error", "Enter at least one received quantity.");
      return;
    }

    await runOrderAction(
      () => api.receivePurchaseOrder(receiveOrder.id, { lines: receiptLines }),
      "Received stock and updated inventory",
    );
  }

  const columns: Column<PurchaseOrder>[] = [
    {
      key: "order_no",
      header: "Order",
      sortable: true,
      render: (order) => (
        <div>
          <p className="font-mono text-xs font-bold text-[var(--text-primary)]">{order.order_no}</p>
          <p className="mt-0.5 text-[10px] text-[var(--text-tertiary)] uppercase tracking-wider">
            {new Date(order.created_at).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" })}
          </p>
        </div>
      ),
    },
    {
      key: "supplier_name",
      header: "Supplier",
      sortable: true,
      render: (order) => (
        <div className="flex items-center gap-2.5">
          <div className="w-7 h-7 rounded-lg bg-[var(--primary-50)] flex items-center justify-center text-[10px] font-bold text-[var(--primary-700)] flex-shrink-0">
            {(order.supplier_name || "?")[0].toUpperCase()}
          </div>
          <span className="text-sm font-medium text-[var(--text-primary)] truncate">{order.supplier_name || " - "}</span>
        </div>
      ),
    },
    {
      key: "status",
      header: "Status",
      sortable: true,
      render: (order) => <StatusBadge status={order.status} />,
    },
    {
      key: "items",
      header: "Items",
      render: (order) => (
        <div className="max-w-[300px]">
          {order.lines.slice(0, 2).map((line) => {
            const item = formatOrderLine(line);
            const pct = item.qty > 0 ? Math.round((item.received / item.qty) * 100) : 0;
            return (
              <div key={line.id} className="flex items-center gap-2 py-0.5">
                <div className="flex-1 min-w-0">
                  <p className="text-sm font-medium text-[var(--text-primary)] truncate">{item.name}</p>
                </div>
                <span className="text-[10px] font-mono text-[var(--text-tertiary)] tabular-nums flex-shrink-0">
                  {item.received}/{item.qty}
                </span>
                {order.status !== "draft" && order.status !== "cancelled" && (
                  <div className="w-10 h-1.5 rounded-full bg-[var(--gray-200)] flex-shrink-0 overflow-hidden">
                    <div
                      className={clsx(
                        "h-full rounded-full transition-all",
                        pct >= 100 ? "bg-[var(--success-500)]" : pct > 0 ? "bg-[var(--warning-500)]" : "bg-[var(--gray-300)]"
                      )}
                      style={{ width: `${Math.min(pct, 100)}%` }}
                    />
                  </div>
                )}
              </div>
            );
          })}
          {order.lines.length > 2 && (
            <p className="text-[10px] text-[var(--text-tertiary)] mt-0.5">
              +{order.lines.length - 2} more
            </p>
          )}
        </div>
      ),
    },
    {
      key: "expected_at",
      header: "Delivery",
      sortable: true,
      render: (order) => {
        const timing = getDeliveryTiming(order);
        return (
          <div className="space-y-1">
            <p className="text-xs text-[var(--text-secondary)]">
              Expected: {formatShortDate(order.expected_at)}
            </p>
            {order.received_at && (
              <p className="text-xs text-[var(--text-tertiary)]">
                Received: {formatShortDate(order.received_at)}
              </p>
            )}
            {timing && (
              <span className={clsx("inline-flex rounded-full px-2 py-0.5 text-[10px] font-bold ring-1 ring-inset", timing.classes)}>
                {timing.label}
              </span>
            )}
          </div>
        );
      },
    },
    {
      key: "actions",
      header: "",
      align: "right",
      render: (order) => (
        <div className="flex flex-wrap justify-end gap-1.5">
          {canManageInventory && order.status === "draft" && (
            <Button
              variant="primary"
              size="sm"
              icon={<Send size={12} />}
              onClick={() => runOrderAction(() => api.submitPurchaseOrder(order.id), "Purchase order submitted")}
              disabled={saving}
            >
              Submit
            </Button>
          )}
          {canManageInventory && ["ordered", "partially_received"].includes(order.status) && (
            <Button variant="success" size="sm" icon={<Truck size={12} />} onClick={() => openReceive(order)} disabled={saving}>
              Receive
            </Button>
          )}
          {canManageInventory && ["draft", "ordered"].includes(order.status) && (
            <Button
              variant="ghost"
              size="sm"
              icon={<X size={12} />}
              onClick={() => runOrderAction(() => api.cancelPurchaseOrder(order.id), "Purchase order cancelled")}
              disabled={saving}
            >
              Cancel
            </Button>
          )}
        </div>
      ),
    },
  ];

  return (
    <div className="space-y-5 pb-10">
      {/* Stats */}
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
        <StatCard label="Total Orders" value={stats.total} icon={<FileText size={20} />} variant="primary" />
        <StatCard label="Drafts" value={stats.draft} icon={<Clock size={20} />} variant="default" trend="Awaiting submission" />
        <StatCard label="Active" value={stats.active} icon={<Truck size={20} />} variant="warning" trend="Ordered & partial" />
        <StatCard label="Received" value={stats.received} icon={<CheckCircle2 size={20} />} variant="success" trend="Fully received" />
      </div>

      <Card className="!p-0 overflow-hidden">
        <div className="border-b border-[var(--border-subtle)] bg-[var(--primary-50)]/60 px-5 py-3 text-xs text-[var(--primary-800)]">
          <span className="font-bold">Flow:</span> Create an order, receive delivered items, and inventory increases automatically. Delivery shows early, on time, late, or overdue when an expected date is set.
        </div>
        <div className="flex flex-col gap-4 border-b border-[var(--border-subtle)] p-5 xl:flex-row xl:items-center xl:justify-between">
          <div className="grid w-full gap-3 sm:grid-cols-[minmax(0,1fr)_200px] xl:max-w-2xl">
            <Input
              placeholder="Search orders, suppliers, or products..."
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              leadingIcon={<Search size={16} />}
            />
            <Select
              options={statusOptions}
              value={statusFilter}
              onChange={(event) => setStatusFilter(event.target.value)}
            />
          </div>
          <div className="flex items-center gap-2">
            <Button
              variant="ghost"
              size="sm"
              icon={<RefreshCw size={14} className={refreshing ? "animate-spin" : ""} />}
              onClick={() => void loadOrders(true)}
              disabled={refreshing}
            >
              Refresh
            </Button>
            {canManageInventory ? (
              <Button onClick={() => setCreateOpen(true)} icon={<PackagePlus size={16} />}>
                New Order
              </Button>
            ) : (
              <Badge variant="default">Read only</Badge>
            )}
          </div>
        </div>

        <div>
          {loading ? (
            <div className="p-5">
              <SkeletonTable rows={6} />
            </div>
          ) : (
            <DataTable
              columns={columns}
              data={orders}
              rowKey={(order) => order.id}
              emptyIcon={<Truck size={32} />}
              emptyTitle="No purchase orders found"
              emptyMessage="Create purchase orders before receiving supplier stock."
            />
          )}
        </div>
      </Card>

      {/* ── Create Modal ── */}
      <Modal
        open={createOpen}
        onClose={() => !saving && setCreateOpen(false)}
        title="Create Purchase Order"
        subtitle="Plan supplier stock before receiving it into inventory."
        size="lg"
        footer={
          <>
            <Button variant="ghost" onClick={() => setCreateOpen(false)} disabled={saving}>
              Cancel
            </Button>
            <Button variant="primary" onClick={createOrder} loading={saving} disabled={!supplierId || lines.length === 0}>
              Create Order
            </Button>
          </>
        }
      >
        <form className="space-y-5" onSubmit={createOrder}>
          <div className="grid gap-4 sm:grid-cols-2">
            <Select
              label="Supplier"
              placeholder="Choose supplier"
              value={supplierId}
              onChange={(event) => setSupplierId(event.target.value)}
              options={supplierOptions}
              required
            />
            <Input
              label="Expected Date"
              type="date"
              value={expectedAt}
              onChange={(event) => setExpectedAt(event.target.value)}
            />
          </div>

          <Input label="Notes" value={notes} onChange={(event) => setNotes(event.target.value)} />

          <div className="rounded-xl border border-[var(--border-subtle)] p-4">
            <p className="text-xs font-bold uppercase tracking-wider text-[var(--text-tertiary)] mb-3">Order Lines</p>
            <div className="grid gap-3 lg:grid-cols-[minmax(0,1fr)_120px_140px_auto] lg:items-end">
              <Select
                label="Product"
                value={draftLine.product_id}
                onChange={(event) => setDraftLine((prev) => ({ ...prev, product_id: event.target.value }))}
                options={productOptions}
              />
              <Input
                label="Qty"
                type="text"
                min="0.01"
                step="0.01"
                value={draftLine.qty_ordered}
                inputMode="decimal"
                onChange={(event) =>
                  setDraftLine((prev) => ({
                    ...prev,
                    qty_ordered: sanitizeNumericInput(event.target.value, { allowDecimal: true }),
                  }))
                }
              />
              <Input
                label="Unit Cost ($)"
                type="text"
                min="0"
                step="0.01"
                value={draftLine.unit_cost}
                inputMode="decimal"
                onChange={(event) =>
                  setDraftLine((prev) => ({
                    ...prev,
                    unit_cost: sanitizeNumericInput(event.target.value, { allowDecimal: true }),
                  }))
                }
              />
              <Button type="button" variant="secondary" onClick={addDraftLine}>
                Add Line
              </Button>
            </div>

            <div className="mt-4 space-y-2">
              {lines.length === 0 ? (
                <div className="text-center py-6">
                  <PackagePlus size={24} className="mx-auto text-[var(--text-tertiary)] opacity-30 mb-2" />
                  <p className="text-sm text-[var(--text-tertiary)]">No lines added yet.</p>
                  <p className="text-xs text-[var(--text-tertiary)]">Select a product and click Add Line.</p>
                </div>
              ) : (
                lines.map((line, idx) => {
                  const product = products.find((entry) => entry.id === line.product_id);
                  const total = Number(line.qty_ordered) * Number(line.unit_cost);
                  return (
                    <div
                      key={line.product_id}
                      className="flex items-center justify-between gap-3 rounded-lg bg-[var(--surface-ground)] px-4 py-3 border border-[var(--border-subtle)]"
                    >
                      <div className="flex items-center gap-3 min-w-0">
                        <span className="w-6 h-6 rounded-md bg-[var(--primary-50)] flex items-center justify-center text-[10px] font-bold text-[var(--primary-700)] flex-shrink-0">
                          {idx + 1}
                        </span>
                        <div className="min-w-0">
                          <p className="text-sm font-semibold text-[var(--text-primary)] truncate">
                            {product?.name ?? "Unknown"}
                          </p>
                          <p className="text-[10px] font-mono text-[var(--text-tertiary)] uppercase tracking-wider">
                            {product?.sku ?? line.product_id.slice(0, 8)}
                          </p>
                        </div>
                      </div>
                      <div className="flex items-center gap-4 text-sm flex-shrink-0">
                        <span className="font-mono tabular-nums text-[var(--text-secondary)]">{line.qty_ordered} units</span>
                        <span className="font-mono tabular-nums text-[var(--text-secondary)]">{formatCurrency(line.unit_cost)}</span>
                        <span className="font-mono tabular-nums font-bold text-[var(--text-primary)]">{formatCurrency(total)}</span>
                        <button
                          type="button"
                          className="text-[var(--danger-500)] hover:text-[var(--danger-700)] transition-colors p-1 rounded-md hover:bg-[var(--danger-50)]"
                          onClick={() => setLines((prev) => prev.filter((entry) => entry.product_id !== line.product_id))}
                        >
                          <X size={14} />
                        </button>
                      </div>
                    </div>
                  );
                })
              )}
              {lines.length > 0 && (
                <div className="flex justify-end pt-2 pr-1">
                  <span className="text-xs font-bold text-[var(--text-secondary)]">
                    Total: {formatCurrency(lines.reduce((s, l) => s + Number(l.qty_ordered) * Number(l.unit_cost), 0))}
                  </span>
                </div>
              )}
            </div>
          </div>
        </form>
      </Modal>

      {/* ── Receive Modal ── */}
      <Modal
        open={Boolean(receiveOrder)}
        onClose={() => !saving && setReceiveOrder(null)}
        title="Receive Purchase Order"
        subtitle={receiveOrder ? `${receiveOrder.order_no} - ${receiveOrder.supplier_name ?? ""}` : ""}
        size="lg"
        footer={
          <>
            <Button variant="ghost" onClick={() => setReceiveOrder(null)} disabled={saving}>
              Cancel
            </Button>
            <Button variant="success" icon={<Truck size={14} />} onClick={receiveStock} loading={saving}>
              Receive Stock
            </Button>
          </>
        }
      >
        <form className="space-y-3" onSubmit={receiveStock}>
          {receiveOrder?.lines.map((line) => {
            const remaining = remainingQty(line);
            const ordered = Number(line.qty_ordered ?? 0);
            const received = Number(line.qty_received ?? 0);
            const pct = ordered > 0 ? Math.round((received / ordered) * 100) : 0;
            const draft = receiveDraft[line.id] ?? { qty_received: "0", unit_cost: line.unit_cost };
            const isComplete = remaining <= 0;

            return (
              <div
                key={line.id}
                className={clsx(
                  "rounded-xl border p-4",
                  isComplete
                    ? "border-[var(--success-200)] bg-[var(--success-50)]/30"
                    : "border-[var(--border-subtle)]"
                )}
              >
                {/* Product name + progress */}
                <div className="flex items-start justify-between gap-3 mb-3">
                  <div className="min-w-0">
                    <p className="font-semibold text-[var(--text-primary)] truncate">{line.product_name || "Unknown"}</p>
                    <p className="text-[10px] font-mono text-[var(--text-tertiary)] uppercase tracking-wider mt-0.5">
                      {line.product_sku}
                    </p>
                  </div>
                  {isComplete ? (
                    <span className="inline-flex items-center gap-1 rounded-full bg-[var(--success-100)] px-2.5 py-1 text-[10px] font-bold text-[var(--success-700)]">
                      <CheckCircle2 size={10} /> Complete
                    </span>
                  ) : (
                    <span className="text-xs font-bold tabular-nums text-[var(--text-secondary)]">
                      {received} / {ordered} received
                    </span>
                  )}
                </div>

                {/* Progress bar */}
                <div className="flex items-center gap-3 mb-3">
                  <div className="flex-1 h-2 rounded-full bg-[var(--gray-200)] overflow-hidden">
                    <div
                      className={clsx(
                        "h-full rounded-full transition-all duration-300",
                        pct >= 100 ? "bg-[var(--success-500)]" : pct > 0 ? "bg-[var(--primary-500)]" : "bg-[var(--gray-300)]"
                      )}
                      style={{ width: `${Math.min(pct, 100)}%` }}
                    />
                  </div>
                  <span className="text-[10px] font-bold tabular-nums text-[var(--text-tertiary)] w-8 text-right">{pct}%</span>
                </div>

                {/* Input fields */}
                {!isComplete && (
                  <div className="grid gap-3 md:grid-cols-[1fr_1fr]">
                    <Input
                      label={`Receive (remaining: ${remaining})`}
                      type="text"
                      min="0"
                      max={remaining}
                      step="0.01"
                      value={draft.qty_received}
                      inputMode="decimal"
                      onChange={(event) =>
                        setReceiveDraft((prev) => ({
                          ...prev,
                          [line.id]: {
                            ...draft,
                            qty_received: sanitizeNumericInput(event.target.value, { allowDecimal: true }),
                          },
                        }))
                      }
                    />
                    <Input
                      label="Unit Cost ($)"
                      type="text"
                      min="0"
                      step="0.01"
                      value={draft.unit_cost}
                      inputMode="decimal"
                      onChange={(event) =>
                        setReceiveDraft((prev) => ({
                          ...prev,
                          [line.id]: {
                            ...draft,
                            unit_cost: sanitizeNumericInput(event.target.value, { allowDecimal: true }),
                          },
                        }))
                      }
                    />
                  </div>
                )}
              </div>
            );
          })}
        </form>
      </Modal>
    </div>
  );
}
