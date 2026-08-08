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
import { canEditPurchaseOrderDraft, purchaseOrderSubmitLabel } from "@/lib/purchase-order-workflow";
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
  CircleHelp,
  Clock,
  Eye,
  FileText,
  PackagePlus,
  Pencil,
  RefreshCw,
  Search,
  Send,
  Trash2,
  Truck,
  X,
  XCircle,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useDebounce } from "@/lib/use-debounce";
import { useSearchParams } from "next/navigation";

type OrderLineDraft = {
  product_id: string;
  qty_ordered: string;
  unit_cost: string;
};

type ReceiveDraft = Record<string, { qty_received: string; unit_cost: string }>;

const statusOptions = [
  { value: "active", label: "Active orders" },
  { value: "all", label: "All orders" },
  { value: "draft", label: "Draft" },
  { value: "pending_approval", label: "Pending approval" },
  { value: "rejected", label: "Rejected" },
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
  pending_approval: {
    icon: <Clock size={12} />,
    label: "Pending Approval",
    classes: "bg-[var(--warning-50)] text-[var(--warning-700)] ring-[var(--warning-200)]",
  },
  rejected: {
    icon: <XCircle size={12} />,
    label: "Rejected",
    classes: "bg-[var(--danger-50)] text-[var(--danger-700)] ring-[var(--danger-200)]",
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
  if (!value) return "Not set";
  const date = new Date(`${value.slice(0, 10)}T00:00:00`);
  const day = String(date.getDate()).padStart(2, "0");
  const month = date.toLocaleDateString("en-US", { month: "short" });
  return `${day} ${month} ${date.getFullYear()}`;
}

function formatDateTime(value?: string | null) {
  if (!value) return "Not set";
  const date = new Date(value);
  return `${formatShortDate(value)}, ${date.toLocaleTimeString(undefined, {
    hour: "2-digit",
    minute: "2-digit",
  })}`;
}

function localToday(): string {
  const now = new Date();
  const year = now.getFullYear();
  const month = String(now.getMonth() + 1).padStart(2, "0");
  const day = String(now.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

function isPositiveWholeNumber(value: string): boolean {
  const quantity = Number(value);
  return /^\d+$/.test(value) && Number.isSafeInteger(quantity) && quantity > 0;
}

function moneyToCents(value: string): number | null {
  if (!/^\d+(?:\.\d{1,2})?$/.test(value)) return null;
  const [whole, fraction = ""] = value.split(".");
  const cents = Number(whole) * 100 + Number(fraction.padEnd(2, "0"));
  return Number.isSafeInteger(cents) ? cents : null;
}

function formatCents(value: number): string {
  const whole = Math.trunc(value / 100);
  const fraction = String(value % 100).padStart(2, "0");
  return `$${whole.toLocaleString("en-US")}.${fraction}`;
}

function lineTotalCents(line: OrderLineDraft): number {
  const cents = moneyToCents(line.unit_cost);
  return cents && isPositiveWholeNumber(line.qty_ordered)
    ? Number(line.qty_ordered) * cents
    : 0;
}

type FormErrors = Partial<Record<
  "supplier" | "expected_at" | "product" | "quantity" | "unit_cost" | "lines" | "notes",
  string
>>;

type OrderSummary = {
  all: number;
  cancelled: number;
  draft: number;
  pending_approval: number;
  rejected: number;
  ordered: number;
  partially_received: number;
  received: number;
};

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
  const { hasPermission, id: currentUserId, role } = useWorkspaceAccess();
  const searchParams = useSearchParams();
  const requestedOrderId = searchParams.get("order");
  const canCreatePurchaseOrders = hasPermission("create_purchase_order");
  const canApprovePurchaseOrders = hasPermission("approve_purchase_order");
  const canReceivePurchaseOrders = hasPermission("receive_purchase_order");
  const canCancelPurchaseOrders = hasPermission("cancel_purchase_order");
  const isClerk = role === "clerk";
  const [orders, setOrders] = useState<PurchaseOrder[]>([]);
  const [suppliers, setSuppliers] = useState<Supplier[]>([]);
  const [products, setProducts] = useState<Product[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [query, setQuery] = useState("");
  const debouncedQuery = useDebounce(query, 300);
  const [statusFilter, setStatusFilter] = useState("active");
  const [orderSummary, setOrderSummary] = useState<OrderSummary>({
    all: 0,
    cancelled: 0,
    draft: 0,
    pending_approval: 0,
    rejected: 0,
    ordered: 0,
    partially_received: 0,
    received: 0,
  });

  const [createOpen, setCreateOpen] = useState(false);
  const [editingOrder, setEditingOrder] = useState<PurchaseOrder | null>(null);
  const [supplierId, setSupplierId] = useState("");
  const [expectedAt, setExpectedAt] = useState("");
  const [notes, setNotes] = useState("");
  const [draftLine, setDraftLine] = useState<OrderLineDraft>({
    product_id: "",
    qty_ordered: "",
    unit_cost: "",
  });
  const [lines, setLines] = useState<OrderLineDraft[]>([]);
  const [formErrors, setFormErrors] = useState<FormErrors>({});
  const supplierRef = useRef<HTMLSelectElement>(null);
  const expectedDateRef = useRef<HTMLInputElement>(null);
  const productRef = useRef<HTMLSelectElement>(null);
  const quantityRef = useRef<HTMLInputElement>(null);
  const unitCostRef = useRef<HTMLInputElement>(null);

  const [receiveOrder, setReceiveOrder] = useState<PurchaseOrder | null>(null);
  const [receiveDraft, setReceiveDraft] = useState<ReceiveDraft>({});
  const [receiveErrors, setReceiveErrors] = useState<Record<string, string>>({});
  const [receiptKey, setReceiptKey] = useState("");
  const [viewOrder, setViewOrder] = useState<PurchaseOrder | null>(null);
  const [cancelOrder, setCancelOrder] = useState<PurchaseOrder | null>(null);
  const [cancelReason, setCancelReason] = useState("");
  const [rejectOrder, setRejectOrder] = useState<PurchaseOrder | null>(null);
  const [rejectReason, setRejectReason] = useState("");
  const [deleteOrderTarget, setDeleteOrderTarget] = useState<PurchaseOrder | null>(null);
  const [removeLineTarget, setRemoveLineTarget] = useState<{
    order: PurchaseOrder;
    line: PurchaseOrderLine;
  } | null>(null);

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
      if (!Array.isArray(data) && data.summary) {
        setOrderSummary(data.summary);
      }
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
    if (!requestedOrderId || !orders.length) return;
    const requestedOrder = orders.find((order) => order.id === requestedOrderId);
    if (requestedOrder && viewOrder?.id !== requestedOrder.id) {
      setViewOrder(requestedOrder);
    }
  }, [orders, requestedOrderId, viewOrder?.id]);

  useEffect(() => {
    async function loadOptions() {
      try {
        const [supplierData, productData] = await Promise.all([
          apiRequest<Supplier[] | { results: Supplier[] }>("/suppliers?page_size=200"),
          apiRequest<Product[] | { results: Product[] }>("/products?page_size=200"),
        ]);
        const supplierRows = (Array.isArray(supplierData) ? supplierData : supplierData.results ?? []).filter(
          (supplier) => supplier.is_active !== false,
        );
        const productRows = (Array.isArray(productData) ? productData : productData.results ?? []).filter(
          (product) => product.is_active,
        );
        setSuppliers(supplierRows);
        setProducts(productRows);
      } catch (err) {
        addToast("error", getErrorMessage(err));
      }
    }

    void loadOptions();
  }, [addToast]);

  const stats = useMemo(() => {
    return {
      all: orderSummary.all,
      cancelled: orderSummary.cancelled,
      draft: orderSummary.draft,
      active: orderSummary.ordered + orderSummary.partially_received,
      received: orderSummary.received,
    };
  }, [orderSummary]);

  function canChangeDraft(order: PurchaseOrder) {
    return canEditPurchaseOrderDraft({
      role,
      currentUserId,
      createdBy: order.created_by,
      canCreate: canCreatePurchaseOrders,
    });
  }

  const productOptions = useMemo(
    () => products.map((product) => ({ value: product.id, label: `${product.sku} - ${product.name}` })),
    [products],
  );
  const supplierOptions = useMemo(
    () => suppliers.map((supplier) => ({ value: supplier.id, label: supplier.name })),
    [suppliers],
  );

  const draftLineIsValid =
    Boolean(draftLine.product_id) &&
    isPositiveWholeNumber(draftLine.qty_ordered) &&
    (moneyToCents(draftLine.unit_cost) ?? 0) > 0 &&
    !lines.some((line) => line.product_id === draftLine.product_id);

  const orderIsReady =
    Boolean(supplierId) &&
    Boolean(expectedAt) &&
    expectedAt >= localToday() &&
    lines.length > 0;

  const receiveIsReady =
    Boolean(receiveOrder) &&
    Object.entries(receiveDraft).some(([lineId, value]) => {
      if (!value.qty_received) return false;
      const line = receiveOrder?.lines.find((entry) => entry.id === lineId);
      return (
        isPositiveWholeNumber(value.qty_received) &&
        (!line || Number(value.qty_received) <= Math.trunc(remainingQty(line))) &&
        (moneyToCents(value.unit_cost) ?? 0) > 0
      );
    });

  function addDraftLine() {
    const errors: FormErrors = {};
    if (!draftLine.product_id) errors.product = "Select a product.";
    if (!isPositiveWholeNumber(draftLine.qty_ordered)) {
      errors.quantity = "Quantity must be a whole number greater than zero.";
    }
    if ((moneyToCents(draftLine.unit_cost) ?? 0) <= 0) {
      errors.unit_cost = "Unit Cost must be greater than zero.";
    }
    if (lines.some((line) => line.product_id === draftLine.product_id)) {
      errors.product = "This product is already in the order.";
    }
    setFormErrors((current) => ({ ...current, ...errors }));
    if (Object.keys(errors).length > 0) {
      if (errors.product) productRef.current?.focus();
      else if (errors.quantity) quantityRef.current?.focus();
      else unitCostRef.current?.focus();
      return;
    }

    setLines((prev) => [...prev, { ...draftLine }]);
    setDraftLine({
      product_id: "",
      qty_ordered: "",
      unit_cost: "",
    });
    setFormErrors((current) => ({
      ...current,
      product: "",
      quantity: "",
      unit_cost: "",
      lines: "",
    }));
  }

  function openCreateOrder() {
    setEditingOrder(null);
    setSupplierId("");
    setExpectedAt("");
    setNotes("");
    setLines([]);
    setDraftLine({ product_id: "", qty_ordered: "", unit_cost: "" });
    setFormErrors({});
    setCreateOpen(true);
  }

  function openEditOrder(order: PurchaseOrder) {
    if (order.status !== "draft") return;
    setEditingOrder(order);
    setSupplierId(order.supplier);
    setExpectedAt(order.expected_at?.slice(0, 10) ?? "");
    setNotes(order.notes ?? "");
    setLines(
      order.lines.map((line) => ({
        product_id: line.product,
        qty_ordered: String(Number(line.qty_ordered)),
        unit_cost: line.unit_cost,
      })),
    );
    setDraftLine({ product_id: "", qty_ordered: "", unit_cost: "" });
    setFormErrors({});
    setViewOrder(null);
    setCreateOpen(true);
  }

  async function saveOrder(event?: { preventDefault: () => void }) {
    event?.preventDefault();
    const errors: FormErrors = {};
    if (!supplierId) errors.supplier = "Select a supplier.";
    if (!expectedAt) {
      errors.expected_at = "Select an expected delivery date.";
    } else if (expectedAt < localToday()) {
      errors.expected_at = "Expected Date cannot be before the order date.";
    }
    if (lines.length === 0) {
      errors.lines = "Add at least one product before creating the order.";
    }
    if (notes.length > 500) {
      errors.notes = "Notes must be 500 characters or fewer.";
    }
    setFormErrors((current) => ({ ...current, ...errors }));
    if (Object.keys(errors).length > 0) {
      if (errors.supplier) supplierRef.current?.focus();
      else if (errors.expected_at) expectedDateRef.current?.focus();
      else if (errors.lines) productRef.current?.focus();
      return;
    }

    setSaving(true);
    try {
      const payload = {
        supplier_id: supplierId,
        expected_at: expectedAt || undefined,
        notes,
        lines,
      };
      const savedOrder = editingOrder
        ? await api.updatePurchaseOrder(editingOrder.id, payload)
        : await api.createPurchaseOrder(payload);
      addToast(
        "success",
        editingOrder ? "Draft purchase order updated" : "Purchase order created",
      );
      setCreateOpen(false);
      setEditingOrder(null);
      setViewOrder((current) => current?.id === savedOrder.id ? savedOrder : current);
      setSupplierId("");
      setExpectedAt("");
      setNotes("");
      setLines([]);
      setDraftLine({ product_id: "", qty_ordered: "", unit_cost: "" });
      setFormErrors({});
      await loadOrders(true);
    } catch (err) {
      addToast("error", getErrorMessage(err));
    } finally {
      setSaving(false);
    }
  }

  async function runOrderAction(action: () => Promise<PurchaseOrder>, successText: string, approvalChanged = false) {
    setSaving(true);
    try {
      await action();
      addToast("success", successText);
      if (approvalChanged && typeof window !== "undefined") {
        window.dispatchEvent(new Event("purchase-order-approval-updated"));
      }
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
          qty_received: "",
          unit_cost: line.unit_cost,
        };
      }
    }
    setReceiveDraft(draft);
    setReceiveErrors({});
    setReceiptKey(crypto.randomUUID());
    setReceiveOrder(order);
  }

  async function receiveStock(event?: { preventDefault: () => void }) {
    event?.preventDefault();
    if (!receiveOrder) return;

    const errors: Record<string, string> = {};
    const receiptLines = Object.entries(receiveDraft)
      .map(([line_id, value]) => ({
        line_id,
        qty_received: value.qty_received,
        unit_cost: value.unit_cost,
      }))
      .filter((line) => line.qty_received !== "");

    if (receiptLines.length === 0) {
      setReceiveErrors({ form: "Enter at least one received quantity." });
      return;
    }

    for (const receipt of receiptLines) {
      const orderLine = receiveOrder.lines.find((line) => line.id === receipt.line_id);
      if (!isPositiveWholeNumber(receipt.qty_received)) {
        errors[receipt.line_id] = "Received quantity must be a whole number greater than zero.";
      } else if (orderLine && Number(receipt.qty_received) > Math.trunc(remainingQty(orderLine))) {
        errors[receipt.line_id] = "Received quantity cannot exceed the remaining quantity.";
      } else if ((moneyToCents(receipt.unit_cost) ?? 0) <= 0) {
        errors[`${receipt.line_id}-cost`] = "Unit Cost must be greater than zero.";
      }
    }
    setReceiveErrors(errors);
    if (Object.keys(errors).length > 0) return;

    await runOrderAction(
      () =>
        api.receivePurchaseOrder(receiveOrder.id, {
          idempotency_key: receiptKey,
          lines: receiptLines,
        }),
      "Received stock and updated inventory",
    );
  }

  async function confirmCancelOrder() {
    if (!cancelOrder) return;
    if (!cancelReason.trim()) return;
    await runOrderAction(
      () => api.cancelPurchaseOrder(cancelOrder.id, cancelReason.trim()),
      "Purchase order cancelled",
    );
    setCancelOrder(null);
    setCancelReason("");
    setViewOrder(null);
  }

  async function confirmRejectOrder() {
    if (!rejectOrder || !rejectReason.trim()) return;
    await runOrderAction(
      () => api.rejectPurchaseOrder(rejectOrder.id, rejectReason.trim()),
      "Purchase order rejected",
      true,
    );
    setRejectOrder(null);
    setRejectReason("");
    setViewOrder(null);
  }

  async function confirmDeleteOrder() {
    if (!deleteOrderTarget) return;
    setSaving(true);
    try {
      await api.deletePurchaseOrder(deleteOrderTarget.id);
      addToast("success", "Draft purchase order deleted");
      setDeleteOrderTarget(null);
      setViewOrder(null);
      await loadOrders(true);
    } catch (err) {
      addToast("error", getErrorMessage(err));
    } finally {
      setSaving(false);
    }
  }

  async function confirmRemoveDraftLine() {
    if (!removeLineTarget) return;
    setSaving(true);
    try {
      const updated = await api.deletePurchaseOrderLine(
        removeLineTarget.order.id,
        removeLineTarget.line.id,
      );
      setViewOrder(updated);
      setRemoveLineTarget(null);
      addToast("success", "Item removed from draft");
      await loadOrders(true);
    } catch (err) {
      addToast("error", getErrorMessage(err));
    } finally {
      setSaving(false);
    }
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
            {formatShortDate(order.created_at)}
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
      header: "Ordered Items",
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
          <p className="mt-1 text-[10px] font-semibold text-[var(--text-secondary)]">
            Received {order.total_quantity_received ?? "0"} of {order.total_quantity_ordered ?? "0"}
          </p>
        </div>
      ),
    },
    {
      key: "order_total",
      header: "Order Total",
      sortable: true,
      align: "right",
      render: (order) => (
        <span className="font-mono text-sm font-bold text-[var(--text-primary)]">
          {formatCurrency(order.order_total)}
        </span>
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
          <Button
            variant="ghost"
            size="sm"
            icon={<Eye size={12} />}
            onClick={() => setViewOrder(order)}
            disabled={saving}
          >
            View
          </Button>
          {canChangeDraft(order) && order.status === "draft" && (
            <Button
              variant="ghost"
              size="sm"
              icon={<Pencil size={12} />}
              onClick={() => openEditOrder(order)}
              disabled={saving}
            >
              Edit
            </Button>
          )}
          {canChangeDraft(order) && order.status === "draft" && (
            <Button
              variant="primary"
              size="sm"
              icon={<Send size={12} />}
              onClick={() => runOrderAction(() => api.submitPurchaseOrder(order.id), isClerk ? "Submitted for manager approval" : "Purchase order approved and ordered")}
              disabled={saving || order.lines.length === 0}
            >
              {purchaseOrderSubmitLabel(role)}
            </Button>
          )}
          {canApprovePurchaseOrders && order.status === "pending_approval" && (
            <>
              <Button variant="success" size="sm" onClick={() => runOrderAction(() => api.approvePurchaseOrder(order.id), "Purchase order approved", true) } disabled={saving}>Approve</Button>
              <Button variant="danger" size="sm" onClick={() => { setRejectOrder(order); setRejectReason(""); }} disabled={saving}>Reject</Button>
            </>
          )}
          {canChangeDraft(order) && order.status === "rejected" && (
            <Button variant="secondary" size="sm" onClick={() => runOrderAction(() => api.returnPurchaseOrderToDraft(order.id), "Purchase order returned to draft") } disabled={saving}>Return to Draft</Button>
          )}
          {canReceivePurchaseOrders && ["ordered", "partially_received"].includes(order.status) && (
            <Button variant="success" size="sm" icon={<Truck size={12} />} onClick={() => openReceive(order)} disabled={saving}>
              Receive
            </Button>
          )}
          {canChangeDraft(order) && order.status === "draft" && (
            <Button
              variant="danger"
              size="sm"
              icon={<Trash2 size={12} />}
              onClick={() => setDeleteOrderTarget(order)}
              disabled={saving}
            >
              Delete
            </Button>
          )}
          {canCancelPurchaseOrders && order.status === "ordered" && (
            <Button
              variant="ghost"
              size="sm"
              icon={<X size={12} />}
              onClick={() => {
                setCancelOrder(order);
                setCancelReason("");
              }}
              disabled={saving}
            >
              Cancel Order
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
        <StatCard
          label="All Orders"
          value={stats.all}
          icon={<FileText size={20} />}
          variant="primary"
          trend={`${stats.cancelled} cancelled`}
        />
        <StatCard label="Drafts" value={stats.draft} icon={<Clock size={20} />} variant="default" trend="Awaiting submission" />
        <StatCard label="Active" value={stats.active} icon={<Truck size={20} />} variant="warning" trend="Ordered & partial" />
        <StatCard label="Received" value={stats.received} icon={<CheckCircle2 size={20} />} variant="success" trend="Fully received" />
      </div>

      <Card className="!p-0 overflow-hidden">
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
            {canCreatePurchaseOrders ? (
              <Button
                onClick={openCreateOrder}
                icon={<PackagePlus size={16} />}
              >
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
        onClose={() => {
          if (!saving) {
            setCreateOpen(false);
            setEditingOrder(null);
          }
        }}
        title={editingOrder ? `Edit ${editingOrder.order_no}` : "Create Purchase Order"}
        subtitle="Order products from a supplier."
        size="lg"
        footer={
          <>
            <Button
              variant="ghost"
              onClick={() => {
                setCreateOpen(false);
                setEditingOrder(null);
              }}
              disabled={saving}
            >
              Cancel
            </Button>
            <Button
              variant="primary"
              onClick={saveOrder}
              loading={saving}
              disabled={!orderIsReady}
            >
              {editingOrder ? "Update Order" : "Create Order"}
            </Button>
          </>
        }
      >
        <form className="space-y-5" onSubmit={saveOrder}>
          <div className="grid gap-4 sm:grid-cols-2">
            <Select
              ref={supplierRef}
              id="purchase-order-supplier"
              label="Supplier"
              placeholder="Choose supplier"
              value={supplierId}
              onChange={(event) => {
                setSupplierId(event.target.value);
                setFormErrors((current) => ({ ...current, supplier: "" }));
              }}
              options={supplierOptions}
              required
              error={formErrors.supplier}
            />
            <Input
              ref={expectedDateRef}
              id="purchase-order-expected-date"
              label="Expected Date"
              type="date"
              min={localToday()}
              value={expectedAt}
              onChange={(event) => {
                setExpectedAt(event.target.value);
                setFormErrors((current) => ({ ...current, expected_at: "" }));
              }}
              required
              error={formErrors.expected_at}
            />
          </div>

          <Input
            id="purchase-order-notes"
            label="Notes (optional)"
            placeholder="Optional delivery details"
            value={notes}
            maxLength={500}
            onChange={(event) => {
              setNotes(event.target.value);
              setFormErrors((current) => ({ ...current, notes: "" }));
            }}
            error={formErrors.notes}
          />

          <div className="rounded-xl border border-[var(--border-subtle)] p-4">
            <p className="text-xs font-bold uppercase tracking-wider text-[var(--text-tertiary)] mb-3">Items</p>
            <div className="grid gap-3 lg:grid-cols-[minmax(0,1fr)_120px_140px_auto] lg:items-end">
              <Select
                ref={productRef}
                id="purchase-order-product"
                label="Product"
                placeholder="Choose product"
                value={draftLine.product_id}
                onChange={(event) => {
                  setDraftLine((prev) => ({ ...prev, product_id: event.target.value }));
                  setFormErrors((current) => ({ ...current, product: "" }));
                }}
                options={productOptions}
                error={formErrors.product}
              />
              <Input
                ref={quantityRef}
                id="purchase-order-quantity"
                label="Quantity"
                type="text"
                min="1"
                step="1"
                value={draftLine.qty_ordered}
                inputMode="numeric"
                onChange={(event) => {
                  setDraftLine((prev) => ({
                    ...prev,
                    qty_ordered: sanitizeNumericInput(event.target.value, { allowDecimal: false }),
                  }));
                  setFormErrors((current) => ({ ...current, quantity: "" }));
                }}
                error={formErrors.quantity}
              />
              <div className="space-y-1.5">
                <label
                  htmlFor="purchase-order-unit-cost"
                  className="flex items-center gap-1.5 text-sm font-medium text-[var(--text-primary)]"
                >
                  Unit Cost ($)
                  <span
                    title="Price paid to the supplier for one item."
                    aria-label="Price paid to the supplier for one item."
                    className="text-[var(--text-tertiary)]"
                  >
                    <CircleHelp size={14} />
                  </span>
                </label>
                <Input
                  ref={unitCostRef}
                  id="purchase-order-unit-cost"
                  type="text"
                  min="0.01"
                  step="0.01"
                  value={draftLine.unit_cost}
                  inputMode="decimal"
                  onChange={(event) => {
                    const next = sanitizeNumericInput(event.target.value, { allowDecimal: true });
                    const [whole, fraction] = next.split(".");
                    setDraftLine((prev) => ({
                      ...prev,
                      unit_cost:
                        fraction === undefined
                          ? whole
                          : `${whole}.${fraction.slice(0, 2)}`,
                    }));
                    setFormErrors((current) => ({ ...current, unit_cost: "" }));
                  }}
                  error={formErrors.unit_cost}
                />
              </div>
              <Button
                type="button"
                variant="secondary"
                onClick={addDraftLine}
                disabled={!draftLineIsValid}
              >
                Add Item
              </Button>
            </div>

            <div className="mt-4 space-y-2">
              {formErrors.lines && (
                <p role="alert" className="text-sm font-medium text-[var(--danger-600)]">
                  {formErrors.lines}
                </p>
              )}
              {lines.length === 0 ? (
                <div className="text-center py-6">
                  <PackagePlus size={24} className="mx-auto text-[var(--text-tertiary)] opacity-30 mb-2" />
                  <p className="text-sm text-[var(--text-tertiary)]">No products added yet.</p>
                </div>
              ) : (
                <>
                  <div className="hidden grid-cols-[minmax(0,1fr)_100px_120px_130px_48px] gap-3 px-4 text-[10px] font-bold uppercase tracking-wider text-[var(--text-tertiary)] md:grid">
                    <span>Product</span>
                    <span className="text-right">Quantity</span>
                    <span className="text-right">Unit Cost</span>
                    <span className="text-right">Item Total</span>
                    <span className="sr-only">Remove</span>
                  </div>
                  {lines.map((line) => {
                    const product = products.find((entry) => entry.id === line.product_id);
                    return (
                      <div
                        key={line.product_id}
                        className="grid gap-3 rounded-lg border border-[var(--border-subtle)] bg-[var(--surface-ground)] px-4 py-3 md:grid-cols-[minmax(0,1fr)_100px_120px_130px_48px] md:items-center"
                      >
                        <div className="min-w-0">
                          <p className="truncate text-sm font-semibold text-[var(--text-primary)]">
                            {product?.name ?? "Unknown"}
                          </p>
                          <p className="text-[10px] font-mono text-[var(--text-tertiary)] uppercase tracking-wider">
                            {product?.sku ?? line.product_id.slice(0, 8)}
                          </p>
                        </div>
                        <span className="text-right font-mono text-sm tabular-nums text-[var(--text-secondary)]">
                          {line.qty_ordered}
                        </span>
                        <span className="text-right font-mono text-sm tabular-nums text-[var(--text-secondary)]">
                          {formatCents(moneyToCents(line.unit_cost) ?? 0)}
                        </span>
                        <span className="text-right font-mono text-sm font-bold tabular-nums text-[var(--text-primary)]">
                          {formatCents(lineTotalCents(line))}
                        </span>
                        <button
                          type="button"
                          aria-label={`Remove ${product?.name ?? "product"}`}
                          className="justify-self-end rounded-md p-2 text-[var(--danger-500)] transition-colors hover:bg-[var(--danger-50)] hover:text-[var(--danger-700)]"
                          onClick={() =>
                            setLines((prev) =>
                              prev.filter((entry) => entry.product_id !== line.product_id),
                            )
                          }
                        >
                          <Trash2 size={15} />
                        </button>
                      </div>
                    );
                  })}
                </>
              )}
              {lines.length > 0 && (
                <div className="flex justify-end border-t border-[var(--border-subtle)] pt-3 pr-1">
                  <span className="text-sm font-bold text-[var(--text-primary)]">
                    Complete Order Total:{" "}
                    {formatCents(
                      lines.reduce((sum, line) => sum + lineTotalCents(line), 0),
                    )}
                  </span>
                </div>
              )}
            </div>
          </div>
        </form>
      </Modal>

      {/* Order details */}
      <Modal
        open={Boolean(viewOrder)}
        onClose={() => !saving && setViewOrder(null)}
        title={viewOrder?.order_no ?? "Purchase Order"}
        subtitle={viewOrder ? `${viewOrder.supplier_name ?? "Supplier"} · ${formatShortDate(viewOrder.expected_at)}` : ""}
        size="lg"
        footer={
          viewOrder ? (
            <>
              <Button variant="ghost" onClick={() => setViewOrder(null)} disabled={saving}>
                Close
              </Button>
              {canChangeDraft(viewOrder) && viewOrder.status === "draft" && (
                <>
                  <Button
                    variant="secondary"
                    icon={<Pencil size={14} />}
                    onClick={() => openEditOrder(viewOrder)}
                    disabled={saving}
                  >
                    Edit Draft
                  </Button>
                  <Button
                    variant="danger"
                    icon={<Trash2 size={14} />}
                    onClick={() => {
                      const order = viewOrder;
                      setViewOrder(null);
                      setDeleteOrderTarget(order);
                    }}
                    disabled={saving}
                  >
                    Delete Draft
                  </Button>
                  <Button
                    icon={<Send size={14} />}
                    onClick={() => {
                      const order = viewOrder;
                      setViewOrder(null);
                      void runOrderAction(
                        () => api.submitPurchaseOrder(order.id),
                        isClerk ? "Submitted for manager approval" : "Purchase order approved and ordered",
                      );
                    }}
                    disabled={saving || viewOrder.lines.length === 0}
                  >
                    {purchaseOrderSubmitLabel(role)}
                  </Button>
                </>
              )}
              {canApprovePurchaseOrders && viewOrder.status === "pending_approval" && (
                <>
                  <Button variant="success" onClick={() => { const order = viewOrder; setViewOrder(null); void runOrderAction(() => api.approvePurchaseOrder(order.id), "Purchase order approved", true); }} disabled={saving}>Approve</Button>
                  <Button variant="danger" onClick={() => { const order = viewOrder; setViewOrder(null); setRejectOrder(order); setRejectReason(""); }} disabled={saving}>Reject</Button>
                </>
              )}
              {canChangeDraft(viewOrder) && viewOrder.status === "rejected" && (
                <Button variant="secondary" onClick={() => { const order = viewOrder; setViewOrder(null); void runOrderAction(() => api.returnPurchaseOrderToDraft(order.id), "Purchase order returned to draft"); }} disabled={saving}>Return to Draft</Button>
              )}
              {canReceivePurchaseOrders && ["ordered", "partially_received"].includes(viewOrder.status) && (
                <Button
                  variant="success"
                  icon={<Truck size={14} />}
                  onClick={() => {
                    const order = viewOrder;
                    setViewOrder(null);
                    openReceive(order);
                  }}
                  disabled={saving}
                >
                  Receive
                </Button>
              )}
              {canCancelPurchaseOrders && viewOrder.status === "ordered" && (
                <Button
                  variant="secondary"
                  onClick={() => {
                    const order = viewOrder;
                    setViewOrder(null);
                    setCancelOrder(order);
                    setCancelReason("");
                  }}
                  disabled={saving}
                >
                  Cancel Order
                </Button>
              )}
            </>
          ) : null
        }
      >
        {viewOrder && (
          <div className="space-y-4">
            <div className="grid gap-3 rounded-xl bg-[var(--surface-ground)] p-4 sm:grid-cols-2 lg:grid-cols-5">
              <div>
                <p className="text-[10px] font-bold uppercase text-[var(--text-tertiary)]">Status</p>
                <div className="mt-1"><StatusBadge status={viewOrder.status} /></div>
              </div>
              <div>
                <p className="text-[10px] font-bold uppercase text-[var(--text-tertiary)]">Expected</p>
                <p className="mt-1 text-sm font-semibold">{formatShortDate(viewOrder.expected_at)}</p>
              </div>
              <div>
                <p className="text-[10px] font-bold uppercase text-[var(--text-tertiary)]">Received / Ordered</p>
                <p className="mt-1 text-sm font-semibold">
                  {viewOrder.total_quantity_received} / {viewOrder.total_quantity_ordered}
                </p>
              </div>
              <div>
                <p className="text-[10px] font-bold uppercase text-[var(--text-tertiary)]">Ordered Total</p>
                <p className="mt-1 text-sm font-bold">{formatCurrency(viewOrder.ordered_total)}</p>
              </div>
              <div>
                <p className="text-[10px] font-bold uppercase text-[var(--text-tertiary)]">Actual Received Total</p>
                <p className="mt-1 text-sm font-bold">{formatCurrency(viewOrder.actual_received_total)}</p>
              </div>
            </div>

            {viewOrder.status === "pending_approval" && (
              <div className="rounded-xl border border-[var(--warning-200)] bg-[var(--warning-50)] p-4 text-sm text-[var(--warning-800)]">
                <p className="font-semibold">Pending Manager Approval</p>
                <p className="mt-1">Submitted {formatDateTime(viewOrder.submitted_at)} by {viewOrder.created_by_email ?? "Unknown user"}. Review the supplier, products, costs, delivery date, and notes below.</p>
              </div>
            )}

            {viewOrder.status === "rejected" && (
              <div className="rounded-xl border border-[var(--danger-100)] bg-[var(--danger-50)] p-4 text-sm text-[var(--danger-800)]">
                <p className="font-semibold">Rejected {formatDateTime(viewOrder.rejected_at)}</p>
                <p className="mt-1">{viewOrder.rejection_reason}</p>
                <p className="mt-1 text-xs">By {viewOrder.rejected_by_email ?? "Unknown user"}</p>
              </div>
            )}

            {viewOrder.approved_at && (
              <p className="text-xs text-[var(--success-700)]">Approved by {viewOrder.approved_by_email ?? "Unknown user"} on {formatDateTime(viewOrder.approved_at)}</p>
            )}

            <div className="overflow-x-auto rounded-xl border border-[var(--border-subtle)]">
              <table className="w-full min-w-[650px] text-left text-sm">
                <thead className="bg-[var(--gray-50)] text-xs text-[var(--text-secondary)]">
                  <tr>
                    <th className="px-4 py-3">Product</th>
                    <th className="px-4 py-3 text-right">Quantity</th>
                    <th className="px-4 py-3 text-right">Received</th>
                    <th className="px-4 py-3 text-right">Ordered Unit Cost</th>
                    <th className="px-4 py-3 text-right">Ordered Total</th>
                    {viewOrder.status === "draft" && <th className="px-4 py-3 text-right">Remove</th>}
                  </tr>
                </thead>
                <tbody>
                  {viewOrder.lines.map((line) => (
                    <tr key={line.id} className="border-t border-[var(--border-subtle)]">
                      <td className="px-4 py-3">
                        <p className="font-semibold">{line.product_name}</p>
                        <p className="font-mono text-[10px] text-[var(--text-tertiary)]">{line.product_sku}</p>
                      </td>
                      <td className="px-4 py-3 text-right font-mono">{line.qty_ordered}</td>
                      <td className="px-4 py-3 text-right font-mono">{line.qty_received}</td>
                      <td className="px-4 py-3 text-right font-mono">{formatCurrency(line.ordered_unit_cost)}</td>
                      <td className="px-4 py-3 text-right font-mono font-bold">{formatCurrency(line.ordered_total)}</td>
                      {viewOrder.status === "draft" && (
                        <td className="px-4 py-3 text-right">
                          <Button
                            variant="ghost"
                            size="sm"
                            icon={<Trash2 size={13} />}
                            onClick={() => {
                              const order = viewOrder;
                              setViewOrder(null);
                              setRemoveLineTarget({ order, line });
                            }}
                            disabled={saving}
                          >
                            Remove
                          </Button>
                        </td>
                      )}
                    </tr>
                  ))}
                </tbody>
              </table>
              {viewOrder.lines.length === 0 && (
                <p className="p-5 text-center text-sm text-[var(--text-tertiary)]">
                  No products added yet.
                </p>
              )}
            </div>

            {viewOrder.receipt_history.length > 0 && (
              <div>
                <div className="mb-2 flex items-end justify-between gap-3">
                  <div>
                    <p className="text-sm font-bold text-[var(--text-primary)]">Receipt History</p>
                    <p className="text-xs text-[var(--text-secondary)]">Each delivery keeps its own quantity and actual cost.</p>
                  </div>
                  <p className="text-xs font-semibold text-[var(--text-secondary)]">
                    Actual received total: {formatCurrency(viewOrder.actual_received_total)}
                  </p>
                </div>
                <div className="overflow-x-auto rounded-xl border border-[var(--border-subtle)]">
                  <table className="w-full min-w-[900px] text-left text-sm">
                    <thead className="bg-[var(--gray-50)] text-xs text-[var(--text-secondary)]">
                      <tr>
                        <th className="px-4 py-3">Product</th>
                        <th className="px-4 py-3 text-right">Quantity Received</th>
                        <th className="px-4 py-3 text-right">Actual Unit Cost</th>
                        <th className="px-4 py-3 text-right">Actual Total</th>
                        <th className="px-4 py-3">Received</th>
                        <th className="px-4 py-3">Received By</th>
                        <th className="px-4 py-3">PO Reference</th>
                      </tr>
                    </thead>
                    <tbody>
                      {viewOrder.receipt_history.map((receipt) => (
                        <tr key={receipt.id} className="border-t border-[var(--border-subtle)]">
                          <td className="px-4 py-3">
                            <p className="font-semibold">{receipt.product_name}</p>
                            <p className="font-mono text-[10px] text-[var(--text-tertiary)]">{receipt.product_sku}</p>
                          </td>
                          <td className="px-4 py-3 text-right font-mono">{receipt.quantity_received}</td>
                          <td className="px-4 py-3 text-right font-mono">{formatCurrency(receipt.actual_unit_cost ?? 0)}</td>
                          <td className="px-4 py-3 text-right font-mono font-bold">{formatCurrency(receipt.actual_total ?? 0)}</td>
                          <td className="px-4 py-3">{formatDateTime(receipt.received_at)}</td>
                          <td className="px-4 py-3">{receipt.received_by_email}</td>
                          <td className="px-4 py-3 font-mono text-xs">{receipt.purchase_order_reference}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            {viewOrder.notes && (
              <div>
                <p className="text-xs font-bold text-[var(--text-secondary)]">Notes</p>
                <p className="mt-1 text-sm text-[var(--text-primary)]">{viewOrder.notes}</p>
              </div>
            )}

            {viewOrder.status === "cancelled" && (
              <div className="rounded-xl border border-[var(--danger-100)] bg-[var(--danger-50)] p-4 text-sm text-[var(--danger-800)]">
                <p className="font-semibold">Cancelled {formatDateTime(viewOrder.cancelled_at)}</p>
                <p className="mt-1">{viewOrder.cancellation_reason}</p>
                <p className="mt-1 text-xs">By {viewOrder.cancelled_by_email ?? "Unknown user"}</p>
              </div>
            )}
          </div>
        )}
      </Modal>

      <Modal
        open={Boolean(rejectOrder)}
        onClose={() => !saving && setRejectOrder(null)}
        title="Reject Purchase Order"
        subtitle={rejectOrder ? `${rejectOrder.order_no} will return to the clerk for correction.` : ""}
        size="sm"
        footer={<><Button variant="ghost" onClick={() => setRejectOrder(null)} disabled={saving}>Cancel</Button><Button variant="danger" onClick={confirmRejectOrder} loading={saving} disabled={!rejectReason.trim()}>Reject Order</Button></>}
      >
        <Input label="Rejection Reason" value={rejectReason} maxLength={500} onChange={(event) => setRejectReason(event.target.value)} placeholder="Why does this order need correction?" required />
      </Modal>

      {/* Cancel order confirmation */}
      <Modal
        open={Boolean(cancelOrder)}
        onClose={() => !saving && setCancelOrder(null)}
        title="Cancel Order"
        subtitle={cancelOrder ? `${cancelOrder.order_no} will remain in order history.` : ""}
        size="sm"
        footer={
          <>
            <Button variant="ghost" onClick={() => setCancelOrder(null)} disabled={saving}>
              Keep Order
            </Button>
            <Button
              variant="danger"
              onClick={confirmCancelOrder}
              loading={saving}
              disabled={!cancelReason.trim()}
            >
              Cancel Order
            </Button>
          </>
        }
      >
        <Input
          label="Cancellation Reason"
          value={cancelReason}
          maxLength={500}
          onChange={(event) => setCancelReason(event.target.value)}
          placeholder="Why is this order being cancelled?"
          required
        />
      </Modal>

      {/* Delete draft confirmation */}
      <Modal
        open={Boolean(deleteOrderTarget)}
        onClose={() => !saving && setDeleteOrderTarget(null)}
        title="Delete Draft Order"
        subtitle="This permanently deletes the draft. Received and submitted orders cannot be deleted."
        size="sm"
        footer={
          <>
            <Button variant="ghost" onClick={() => setDeleteOrderTarget(null)} disabled={saving}>
              Keep Draft
            </Button>
            <Button variant="danger" onClick={confirmDeleteOrder} loading={saving}>
              Delete Draft
            </Button>
          </>
        }
      >
        <p className="text-sm text-[var(--text-secondary)]">
          Delete <strong className="text-[var(--text-primary)]">{deleteOrderTarget?.order_no}</strong>?
        </p>
      </Modal>

      {/* Remove saved draft item confirmation */}
      <Modal
        open={Boolean(removeLineTarget)}
        onClose={() => !saving && setRemoveLineTarget(null)}
        title="Remove Item"
        subtitle="The item will be removed from this saved draft."
        size="sm"
        footer={
          <>
            <Button variant="ghost" onClick={() => setRemoveLineTarget(null)} disabled={saving}>
              Keep Item
            </Button>
            <Button variant="danger" onClick={confirmRemoveDraftLine} loading={saving}>
              Remove Item
            </Button>
          </>
        }
      >
        <p className="text-sm text-[var(--text-secondary)]">
          Remove <strong className="text-[var(--text-primary)]">{removeLineTarget?.line.product_name}</strong>?
        </p>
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
            <Button
              variant="success"
              icon={<Truck size={14} />}
              onClick={receiveStock}
              loading={saving}
              disabled={!receiveIsReady}
            >
              Receive Stock
            </Button>
          </>
        }
      >
        <form className="space-y-3" onSubmit={receiveStock}>
          {receiveErrors.form && (
            <p role="alert" className="text-sm font-medium text-[var(--danger-600)]">
              {receiveErrors.form}
            </p>
          )}
          {receiveOrder?.lines.map((line) => {
            const remaining = remainingQty(line);
            const ordered = Number(line.qty_ordered ?? 0);
            const received = Number(line.qty_received ?? 0);
            const pct = ordered > 0 ? Math.round((received / ordered) * 100) : 0;
            const draft = receiveDraft[line.id] ?? { qty_received: "", unit_cost: line.unit_cost };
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
                      min="1"
                      max={remaining}
                      step="1"
                      value={draft.qty_received}
                      inputMode="numeric"
                      onChange={(event) =>
                        setReceiveDraft((prev) => ({
                          ...prev,
                          [line.id]: {
                            ...draft,
                            qty_received: sanitizeNumericInput(event.target.value, { allowDecimal: false }),
                          },
                        }))
                      }
                      error={receiveErrors[line.id]}
                    />
                    <Input
                      label="Actual Unit Cost ($)"
                      type="text"
                      min="0.01"
                      step="0.01"
                      value={draft.unit_cost}
                      inputMode="decimal"
                      onChange={(event) => {
                        const next = sanitizeNumericInput(event.target.value, { allowDecimal: true });
                        const [whole, fraction] = next.split(".");
                        setReceiveDraft((prev) => ({
                          ...prev,
                          [line.id]: {
                            ...draft,
                            unit_cost:
                              fraction === undefined
                                ? whole
                                : `${whole}.${fraction.slice(0, 2)}`,
                          },
                        }));
                      }}
                      error={receiveErrors[`${line.id}-cost`]}
                      helperText={`Ordered unit cost: ${formatCurrency(line.ordered_unit_cost)}`}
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
