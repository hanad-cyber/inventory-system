"use client";

import {
  Badge,
  Button,
  Card,
  Column,
  DataTable,
  Input,
  SkeletonTable,
  StatCard,
  useToast,
} from "@/components/ui";
import { useWorkspaceAccess } from "@/components/workspace-shell";
import { apiRequest } from "@/lib/api";
import { sanitizeNumericInput } from "@/lib/form-validation";
import {
  getErrorMessage,
  type Movement,
  type ProductOption,
  type PurchaseOrder,
} from "@/lib/types";
import clsx from "clsx";
import {
  AlertTriangle,
  ArrowDownRight,
  ArrowUpRight,
  Box,
  History,
  Package,
  RefreshCw,
  Search,
  TrendingDown,
  TrendingUp,
} from "lucide-react";
import { FormEvent, useCallback, useEffect, useMemo, useRef, useState } from "react";

const PAGE_SIZE = 20;

export default function MovementsPage() {
  const { addToast } = useToast();
  const { hasPermission } = useWorkspaceAccess();
  const canManageInventory = hasPermission("manage_inventory");
  const [movements, setMovements] = useState<Movement[]>([]);
  const [products, setProducts] = useState<ProductOption[]>([]);
  const [purchaseOrders, setPurchaseOrders] = useState<PurchaseOrder[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);

  // Tab state
  const [activeTab, setActiveTab] = useState<"in" | "out">("in");

  // History pagination (server-side)
  const [historyPage, setHistoryPage] = useState(1);
  const [totalCount, setTotalCount] = useState(0);
  const [totalPages, setTotalPages] = useState(1);

  // Form states
  const [purchase, setPurchase] = useState({
    product_id: "",
    qty: "1",
    unit_cost: "0",
    reason: "",
  });
  const [issue, setIssue] = useState({
    product_id: "",
    qty: "1",
    reason: "",
  });
  const [submitting, setSubmitting] = useState(false);

  // Search state for product selection
  const [inSearchQuery, setInSearchQuery] = useState("");
  const [inDropdownOpen, setInDropdownOpen] = useState(false);
  const [outSearchQuery, setOutSearchQuery] = useState("");
  const [outDropdownOpen, setOutDropdownOpen] = useState(false);

  // Refs for dropdown positioning
  const inDropdownRef = useRef<HTMLDivElement>(null);
  const outDropdownRef = useRef<HTMLDivElement>(null);

  const loadData = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    else setRefreshing(true);
    try {
      const [movData, prodData, orderData] = await Promise.all([
        apiRequest<{ count: number; page: number; total_pages: number; results: Movement[] } | Movement[]>(
          `/transactions?page=${historyPage}&page_size=${PAGE_SIZE}`
        ),
        apiRequest<ProductOption[] | { results: ProductOption[] }>("/products"),
        apiRequest<PurchaseOrder[] | { results: PurchaseOrder[] }>("/purchase-orders?page_size=200"),
      ]);

      if (Array.isArray(movData)) {
        // Legacy fallback: plain array response
        setMovements(movData);
        setTotalCount(movData.length);
        setTotalPages(Math.max(1, Math.ceil(movData.length / PAGE_SIZE)));
      } else {
        setMovements(movData.results ?? []);
        setTotalCount(movData.count ?? 0);
        setTotalPages(movData.total_pages ?? 1);
      }

      const prodList = Array.isArray(prodData)
        ? prodData
        : (prodData.results ?? []).filter(p => p.is_active !== false);
      const orderList = Array.isArray(orderData) ? orderData : orderData.results ?? [];

      setProducts(prodList);
      setPurchaseOrders(orderList);

      if (prodList.length > 0) {
        setPurchase((prev) => ({
          ...prev,
          product_id: prev.product_id || prodList[0].id,
        }));
        setIssue((prev) => ({
          ...prev,
          product_id: prev.product_id || prodList[0].id,
        }));
      }
    } catch (err) {
      addToast("error", getErrorMessage(err));
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, [addToast, historyPage]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  async function handlePurchase(event: FormEvent) {
    event.preventDefault();
    if (!purchase.product_id) {
      addToast("error", "Please select a product first");
      return;
    }
    if (!purchase.reason.trim()) {
      addToast("error", "Reference / reason is required for manual stock in.");
      return;
    }
    if (Number(purchase.unit_cost) <= 0) {
      addToast("error", "Unit cost must be greater than 0 so inventory value and profit stay correct.");
      return;
    }
    setSubmitting(true);
    try {
      await apiRequest("/transactions/purchase", {
        method: "POST",
        body: purchase,
      });
      addToast("success", "Stock-in posted successfully");
      setPurchase({ ...purchase, qty: "1", unit_cost: "0", reason: "" });
      setHistoryPage(1);
      await loadData(true);
    } catch (err) {
      addToast("error", getErrorMessage(err));
    } finally {
      setSubmitting(false);
    }
  }

  async function handleIssue(event: FormEvent) {
    event.preventDefault();
    if (!issue.product_id) {
      addToast("error", "Please select a product first");
      return;
    }
    if (!issue.reason.trim()) {
      addToast("error", "Reason is required for manual stock out.");
      return;
    }
    setSubmitting(true);
    try {
      await apiRequest("/transactions/issue", {
        method: "POST",
        body: issue,
      });
      addToast("success", "Stock-out posted successfully");
      setIssue({ ...issue, qty: "1", reason: "" });
      setHistoryPage(1);
      await loadData(true);
    } catch (err) {
      addToast("error", getErrorMessage(err));
    } finally {
      setSubmitting(false);
    }
  }

  // Stats derived from movements
  const stats = useMemo(() => {
    const today = new Date();
    today.setHours(0, 0, 0, 0);
    const todayMoves = movements.filter(m => new Date(m.created_at) >= today);
    const stockIn = todayMoves.filter(m => Number(m.qty_delta) > 0).reduce((s, m) => s + Number(m.qty_delta), 0);
    const stockOut = todayMoves.filter(m => Number(m.qty_delta) < 0).reduce((s, m) => s + Math.abs(Number(m.qty_delta)), 0);
    return { total: movements.length, todayCount: todayMoves.length, stockIn, stockOut };
  }, [movements]);

  // paginatedMovements is now the server-returned page  -  no local slicing
  const paginatedMovements = movements;

  const columns: Column<Movement>[] = [
    {
      key: "created_at",
      header: "Date",
      sortable: true,
      render: (m) => (
        <div className="flex flex-col">
          <span className="text-sm font-medium text-[var(--text-primary)]">
            {new Date(m.created_at).toLocaleDateString(undefined, {
              month: "short",
              day: "numeric",
              year: "numeric",
            })}
          </span>
          <span className="text-[10px] uppercase tracking-wider text-[var(--text-tertiary)]">
            {new Date(m.created_at).toLocaleTimeString(undefined, {
              hour: "2-digit",
              minute: "2-digit",
            })}
          </span>
        </div>
      ),
    },
    {
      key: "type",
      header: "Type",
      sortable: true,
      render: (m) => {
        if (m.type === "purchase")
          return (
            <span className="inline-flex items-center gap-1.5 rounded-full bg-[var(--success-50)] px-2.5 py-1 text-xs font-bold text-[var(--success-700)] ring-1 ring-inset ring-[var(--success-200)]">
              <ArrowDownRight size={12} /> Stock In
            </span>
          );
        if (m.type === "issue")
          return (
            <span className="inline-flex items-center gap-1.5 rounded-full bg-[var(--danger-50)] px-2.5 py-1 text-xs font-bold text-[var(--danger-700)] ring-1 ring-inset ring-[var(--danger-200)]">
              <ArrowUpRight size={12} /> Stock Out
            </span>
          );
        if (m.type === "sale")
          return (
            <span className="inline-flex items-center gap-1.5 rounded-full bg-[var(--info-50)] px-2.5 py-1 text-xs font-bold text-[var(--info-700)] ring-1 ring-inset ring-[var(--info-200)]">
              <Box size={12} /> Sale
            </span>
          );
        if (m.type === "adjustment")
          return (
            <span className="inline-flex items-center gap-1.5 rounded-full bg-[var(--primary-50)] px-2.5 py-1 text-xs font-bold text-[var(--primary-700)] ring-1 ring-inset ring-[var(--primary-200)]">
              <Package size={12} /> Adjustment
            </span>
          );
        return <Badge variant="default" className="capitalize">{m.type}</Badge>;
      },
    },
    {
      key: "product_name",
      header: "Product",
      sortable: false,
      render: (m) => (
        <div>
          <p className="font-semibold text-[var(--text-primary)]">
            {m.product_name ?? " - "}
          </p>
          <p className="text-[10px] font-mono uppercase tracking-wider mt-0.5 text-[var(--text-tertiary)]">
            {m.product_sku ?? " - "}
          </p>
        </div>
      ),
    },
    {
      key: "qty_delta",
      header: "Qty Delta",
      sortable: true,
      align: "right",
      render: (m) => {
        const delta = Number(m.qty_delta);
        const isPositive = delta > 0;
        return (
          <span
            className="text-sm font-bold font-mono"
            style={{
              color: isPositive ? "var(--success-600)" : "var(--danger-600)",
            }}
          >
            {isPositive ? "+" : ""}
            {delta}
          </span>
        );
      },
    },
    {
      key: "reason",
      header: "Reason",
      sortable: false,
      render: (m) => (
        <span className="max-w-[200px] inline-block truncate text-sm text-[var(--text-secondary)]" title={m.reason}>
          {m.reason || " - "}
        </span>
      ),
    },
  ];

  const filteredInProducts = useMemo(() => {
    if (!inSearchQuery) return products;
    const lower = inSearchQuery.toLowerCase();
    return products.filter(p => p.name.toLowerCase().includes(lower) || p.sku.toLowerCase().includes(lower));
  }, [products, inSearchQuery]);

  const filteredOutProducts = useMemo(() => {
    if (!outSearchQuery) return products;
    const lower = outSearchQuery.toLowerCase();
    return products.filter(p => p.name.toLowerCase().includes(lower) || p.sku.toLowerCase().includes(lower));
  }, [products, outSearchQuery]);

  const stockInSuggestions = useMemo(() => {
    const suggestions = new Map<
      string,
      { qty: string; unitCost: string; orderNo: string }
    >();

    const openOrders = [...purchaseOrders]
      .filter((order) => ["draft", "ordered", "partially_received"].includes(order.status))
      .sort((a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime());

    for (const order of openOrders) {
      for (const line of order.lines) {
        const remaining = Number(line.remaining_qty ?? 0);
        if (remaining <= 0 || suggestions.has(line.product)) {
          continue;
        }

        suggestions.set(line.product, {
          qty: String(remaining),
          unitCost: String(Number(line.unit_cost ?? 0)),
          orderNo: order.order_no,
        });
      }
    }

    return suggestions;
  }, [purchaseOrders]);

  const selectedInProduct = products.find(p => p.id === purchase.product_id);
  const selectedOutProduct = products.find(p => p.id === issue.product_id);
  const selectedInSuggestion = selectedInProduct
    ? stockInSuggestions.get(selectedInProduct.id)
    : undefined;

  function applyStockInProduct(productId: string) {
    const suggestion = stockInSuggestions.get(productId);

    setPurchase((prev) => ({
      ...prev,
      product_id: productId,
      qty: suggestion?.qty || prev.qty || "1",
      unit_cost: suggestion?.unitCost || prev.unit_cost || "0",
      reason:
        suggestion && !prev.reason.trim()
          ? `Received from ${suggestion.orderNo}`
          : prev.reason,
    }));
  }

  function renderProductDropdownItem(p: ProductOption, isSelected: boolean) {
    const qty = Number(p.quantity_on_hand ?? 0);
    return (
      <div className="flex items-center justify-between w-full">
        <div className="flex flex-col min-w-0">
          <span className={clsx("font-semibold text-sm truncate", isSelected && "text-[var(--primary-700)]")}>
            {p.name}
          </span>
          <span className="text-[10px] font-mono text-[var(--text-tertiary)] uppercase tracking-wider">{p.sku}</span>
        </div>
        <div className="flex flex-col items-end ml-3 flex-shrink-0">
          <span className="text-[10px] font-bold uppercase text-[var(--text-tertiary)]">On Hand</span>
          <span className={clsx(
            "font-mono text-xs font-bold",
            qty <= 0 ? "text-[var(--danger-600)]" : qty < 10 ? "text-[var(--warning-600)]" : "text-[var(--success-600)]"
          )}>
            {qty}
          </span>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-6 pb-10">
      {/* ── Stats Row ── */}
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
        <StatCard
          label="Total Movements"
          value={stats.total}
          icon={<History size={20} />}
          variant="primary"
          trend="All time"
        />
        <StatCard
          label="Today"
          value={stats.todayCount}
          icon={<Package size={20} />}
          variant="default"
          trend="Movements today"
        />
        <StatCard
          label="Stock In Today"
          value={`+${stats.stockIn}`}
          icon={<TrendingUp size={20} />}
          variant="success"
          trend="Units received"
          trendDirection="up"
        />
        <StatCard
          label="Stock Out Today"
          value={`-${stats.stockOut}`}
          icon={<TrendingDown size={20} />}
          variant="danger"
          trend="Units issued"
          trendDirection="down"
        />
      </div>

      <div className="grid gap-6 xl:grid-cols-12">
        {/* ── Left Column: Action Panel ── */}
        <Card className="xl:col-span-5 !p-0 overflow-hidden flex flex-col self-start">
          {/* Tabs */}
          <div className="flex items-center border-b border-[var(--border-subtle)]">
            <button
              type="button"
              className={clsx(
                "flex-1 flex items-center justify-center gap-2 py-3.5 text-sm font-semibold transition-all relative",
                activeTab === "in"
                  ? "text-[var(--success-700)]"
                  : "text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:bg-[var(--gray-50)]",
              )}
              onClick={() => setActiveTab("in")}
            >
              <ArrowDownRight size={16} />
              Stock In
              {activeTab === "in" && (
                <span className="absolute bottom-0 left-4 right-4 h-[2px] rounded-full bg-[var(--success-500)]" />
              )}
            </button>
            <div className="w-px h-7 bg-[var(--border-subtle)]" />
            <button
              type="button"
              className={clsx(
                "flex-1 flex items-center justify-center gap-2 py-3.5 text-sm font-semibold transition-all relative",
                activeTab === "out"
                  ? "text-[var(--danger-700)]"
                  : "text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:bg-[var(--gray-50)]",
              )}
              onClick={() => setActiveTab("out")}
            >
              <ArrowUpRight size={16} />
              Stock Out
              {activeTab === "out" && (
                <span className="absolute bottom-0 left-4 right-4 h-[2px] rounded-full bg-[var(--danger-500)]" />
              )}
            </button>
          </div>

          <div className="p-6">
            {activeTab === "in" ? (
              <form onSubmit={handlePurchase} className="space-y-5">
                <p className="text-sm text-[var(--text-secondary)]">
                  Use this for opening stock or approved corrections. For normal supplier deliveries, use Purchase Orders so stock is not counted twice.
                </p>
                <div className="flex gap-2 rounded-xl border border-[var(--warning-200)] bg-[var(--warning-50)] p-3 text-xs text-[var(--warning-800)]">
                  <AlertTriangle size={16} className="mt-0.5 flex-shrink-0" />
                  <p>
                    Manual stock in changes inventory immediately. Add a clear reference and real unit cost.
                  </p>
                </div>

                {/* Product Selector */}
                <div className="space-y-1.5 relative" ref={inDropdownRef}>
                  <Input
                    label="Select Product"
                    placeholder="Search by name or SKU..."
                    value={inSearchQuery}
                    onFocus={() => setInDropdownOpen(true)}
                    onChange={(e) => {
                      setInSearchQuery(e.target.value);
                      setInDropdownOpen(true);
                    }}
                    leadingIcon={<Search size={16} />}
                    disabled={loading || !products.length}
                  />
                  {/* Selected product info chip */}
                  {selectedInProduct && !inDropdownOpen && (
                    <div className="flex items-center gap-2 p-2.5 rounded-lg bg-[var(--success-50)] border border-[var(--success-100)]">
                      <Package size={14} className="text-[var(--success-600)] flex-shrink-0" />
                      <div className="flex-1 min-w-0">
                        <span className="text-xs font-bold text-[var(--success-800)] truncate block">
                          {selectedInProduct.name}
                        </span>
                        <span className="text-[10px] font-mono text-[var(--success-600)]">
                          {selectedInProduct.sku} - {selectedInProduct.quantity_on_hand ?? 0} on hand
                        </span>
                      </div>
                      {selectedInSuggestion && (
                        <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-[var(--primary-50)] text-[var(--primary-700)] border border-[var(--primary-100)]">
                          PO: {selectedInSuggestion.qty} units
                        </span>
                      )}
                    </div>
                  )}
                  {inDropdownOpen && (
                    <>
                      <div className="fixed inset-0 z-40" onClick={() => setInDropdownOpen(false)} />
                      <div className="absolute top-[68px] left-0 right-0 z-50 bg-[var(--surface-card)] border border-[var(--border-default)] rounded-xl shadow-xl max-h-[240px] overflow-y-auto p-1">
                        {filteredInProducts.length > 0 ? filteredInProducts.map(p => (
                          <button
                            key={p.id}
                            type="button"
                            className={clsx(
                              "w-full text-left px-3 py-2.5 rounded-lg transition-colors",
                              purchase.product_id === p.id
                                ? "bg-[var(--primary-50)] ring-1 ring-[var(--primary-200)]"
                                : "hover:bg-[var(--gray-50)]"
                            )}
                            onClick={() => {
                              applyStockInProduct(p.id);
                              setInSearchQuery("");
                              setInDropdownOpen(false);
                            }}
                          >
                            {renderProductDropdownItem(p, purchase.product_id === p.id)}
                          </button>
                        )) : (
                          <div className="p-6 text-center">
                            <Search size={20} className="mx-auto text-[var(--text-tertiary)] opacity-30 mb-1.5" />
                            <p className="text-xs text-[var(--text-secondary)]">No products found</p>
                          </div>
                        )}
                      </div>
                    </>
                  )}
                </div>

                <div className="grid grid-cols-2 gap-4">
                  <Input
                    label="Quantity"
                    type="text"
                    min="1"
                    value={purchase.qty}
                    inputMode="decimal"
                    onChange={(e) =>
                      setPurchase({
                        ...purchase,
                        qty: sanitizeNumericInput(e.target.value, { allowDecimal: true }),
                      })
                    }
                    required
                  />
                  <Input
                    label="Unit Cost ($)"
                    type="text"
                    step="0.01"
                    min="0"
                    value={purchase.unit_cost}
                    inputMode="decimal"
                    onChange={(e) =>
                      setPurchase({
                        ...purchase,
                        unit_cost: sanitizeNumericInput(e.target.value, { allowDecimal: true }),
                      })
                    }
                    required
                  />
                </div>

                <Input
                  label="Reference / Reason"
                  placeholder="e.g. Opening stock, correction approved by manager"
                  value={purchase.reason}
                  onChange={(e) => setPurchase({ ...purchase, reason: e.target.value })}
                  required
                />

                <Button
                  type="submit"
                  variant="success"
                  loading={submitting}
                  disabled={loading || !products.length || !purchase.product_id || !canManageInventory}
                  className="!w-full !mt-2"
                >
                  Post Stock In
                </Button>
              </form>
            ) : (
              <form onSubmit={handleIssue} className="space-y-5">
                <p className="text-sm text-[var(--text-secondary)]">
                  Manually deduct inventory for internal use or write-offs.
                </p>
                <div className="flex gap-2 rounded-xl border border-[var(--danger-200)] bg-[var(--danger-50)] p-3 text-xs text-[var(--danger-800)]">
                  <AlertTriangle size={16} className="mt-0.5 flex-shrink-0" />
                  <p>
                    Manual stock out reduces inventory without a sale. Use a strong reason like damaged, expired, lost, or internal use.
                  </p>
                </div>

                {/* Product Selector */}
                <div className="space-y-1.5 relative" ref={outDropdownRef}>
                  <Input
                    label="Select Product"
                    placeholder="Search by name or SKU..."
                    value={outSearchQuery}
                    onFocus={() => setOutDropdownOpen(true)}
                    onChange={(e) => {
                      setOutSearchQuery(e.target.value);
                      setOutDropdownOpen(true);
                    }}
                    leadingIcon={<Search size={16} />}
                    disabled={loading || !products.length}
                  />
                  {/* Selected product info chip */}
                  {selectedOutProduct && !outDropdownOpen && (
                    <div className="flex items-center gap-2 p-2.5 rounded-lg bg-[var(--danger-50)] border border-[var(--danger-100)]">
                      <Package size={14} className="text-[var(--danger-600)] flex-shrink-0" />
                      <div className="flex-1 min-w-0">
                        <span className="text-xs font-bold text-[var(--danger-800)] truncate block">
                          {selectedOutProduct.name}
                        </span>
                        <span className="text-[10px] font-mono text-[var(--danger-600)]">
                          {selectedOutProduct.sku} - {selectedOutProduct.quantity_on_hand ?? 0} on hand
                        </span>
                      </div>
                      {Number(issue.qty) > Number(selectedOutProduct.quantity_on_hand ?? 0) && (
                        <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-[var(--warning-50)] text-[var(--warning-700)] border border-[var(--warning-200)]">
                          Over-issue!
                        </span>
                      )}
                    </div>
                  )}
                  {outDropdownOpen && (
                    <>
                      <div className="fixed inset-0 z-40" onClick={() => setOutDropdownOpen(false)} />
                      <div className="absolute top-[68px] left-0 right-0 z-50 bg-[var(--surface-card)] border border-[var(--border-default)] rounded-xl shadow-xl max-h-[240px] overflow-y-auto p-1">
                        {filteredOutProducts.length > 0 ? filteredOutProducts.map(p => (
                          <button
                            key={p.id}
                            type="button"
                            className={clsx(
                              "w-full text-left px-3 py-2.5 rounded-lg transition-colors",
                              issue.product_id === p.id
                                ? "bg-[var(--primary-50)] ring-1 ring-[var(--primary-200)]"
                                : "hover:bg-[var(--gray-50)]"
                            )}
                            onClick={() => {
                              setIssue({ ...issue, product_id: p.id });
                              setOutSearchQuery("");
                              setOutDropdownOpen(false);
                            }}
                          >
                            {renderProductDropdownItem(p, issue.product_id === p.id)}
                          </button>
                        )) : (
                          <div className="p-6 text-center">
                            <Search size={20} className="mx-auto text-[var(--text-tertiary)] opacity-30 mb-1.5" />
                            <p className="text-xs text-[var(--text-secondary)]">No products found</p>
                          </div>
                        )}
                      </div>
                    </>
                  )}
                </div>

                <Input
                  label="Quantity to Remove"
                  type="text"
                  min="1"
                  value={issue.qty}
                  inputMode="decimal"
                  onChange={(e) =>
                    setIssue({
                      ...issue,
                      qty: sanitizeNumericInput(e.target.value, { allowDecimal: true }),
                    })
                  }
                  required
                />

                <Input
                  label="Reference / Reason"
                  placeholder="e.g. Damaged in transit, Internal project"
                  value={issue.reason}
                  onChange={(e) => setIssue({ ...issue, reason: e.target.value })}
                  required
                />

                <Button
                  type="submit"
                  variant="danger"
                  loading={submitting}
                  disabled={loading || !products.length || !issue.product_id || !canManageInventory}
                  className="!w-full !mt-2"
                >
                  Post Stock Out
                </Button>
              </form>
            )}
          </div>
        </Card>

        {/* ── Right Column: History ── */}
        <Card className="xl:col-span-7 !p-0 overflow-hidden flex flex-col">
          <div className="flex items-center justify-between gap-4 p-5 border-b border-[var(--border-subtle)]">
            <div className="flex items-center gap-3">
              <div className="w-9 h-9 rounded-lg bg-[var(--primary-50)] flex items-center justify-center text-[var(--primary-600)]">
                <History size={18} />
              </div>
              <div>
                <h3 className="font-bold text-[var(--text-primary)]">Movement History</h3>
                <p className="text-xs text-[var(--text-tertiary)]">
                  {totalCount} total record{totalCount !== 1 ? "s" : ""}
                </p>
              </div>
            </div>
            <Button
              variant="ghost"
              size="sm"
              icon={<RefreshCw size={14} className={refreshing ? "animate-spin" : ""} />}
              onClick={() => void loadData(true)}
              disabled={refreshing}
            >
              Refresh
            </Button>
          </div>
          <div className="flex-1">
            {loading ? (
              <div className="p-5">
                <SkeletonTable rows={8} />
              </div>
            ) : (
              <DataTable
                columns={columns}
                data={paginatedMovements}
                rowKey={(m) => m.id}
                emptyIcon={<History size={32} />}
                emptyTitle="No movements recorded"
                emptyMessage="Stock in and out transactions will appear here."
              />
            )}
          </div>
          {/* Pagination */}
          {totalPages > 1 && (
            <div className="flex items-center justify-between px-5 py-3 border-t border-[var(--border-subtle)] bg-[var(--gray-25)]">
              <p className="text-xs text-[var(--text-tertiary)]">
                Page {historyPage} of {totalPages} - Showing {((historyPage - 1) * PAGE_SIZE) + 1}-{Math.min(historyPage * PAGE_SIZE, totalCount)} of {totalCount}
              </p>
              <div className="flex gap-1.5">
                <Button
                  variant="ghost"
                  size="sm"
                  disabled={historyPage <= 1}
                  onClick={() => setHistoryPage(p => Math.max(1, p - 1))}
                >
                  Previous
                </Button>
                <Button
                  variant="ghost"
                  size="sm"
                  disabled={historyPage >= totalPages}
                  onClick={() => setHistoryPage(p => Math.min(totalPages, p + 1))}
                >
                  Next
                </Button>
              </div>
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}
