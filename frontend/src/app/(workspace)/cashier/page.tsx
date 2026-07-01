"use client";

import { Button, Card, Input, Modal, useToast } from "@/components/ui";
import { apiRequest } from "@/lib/api";
import { formatCurrency } from "@/lib/currency";
import { getErrorMessage } from "@/lib/types";
import { useOfflinePOS } from "@/lib/use-offline-pos";
import { useServiceWorker, requestBackgroundSync } from "@/lib/use-service-worker";
import clsx from "clsx";
import {
  CheckCircle2,
  Clock,
  CloudOff,
  DollarSign,
  Lock,
  Loader2,
  Minus,
  Package,
  Plus,
  Printer,
  Receipt,
  RefreshCw,
  ShoppingCart,
  Trash2,
  Unlock,
  Search,
  Wifi,
  WifiOff,
} from "lucide-react";
import { FormEvent, useEffect, useMemo, useRef, useState } from "react";
import { sanitizeNumericInput } from "@/lib/form-validation";

type CartItem = {
  product_id: string;
  qty: string;
  unit_price: string;
};

type ProductOption = {
  id: string;
  sku: string;
  name: string;
  selling_price: string;
  quantity_on_hand?: string;
  is_active?: boolean;
};

type ShiftStatus = "unknown" | "open" | "closed";
type ReceiptMode = "server" | "queued";

type ReceiptSale = {
  id: string;
  receipt_no: string;
  subtotal: string;
  tax: string;
  discount: string;
  total: string;
  paid_total: string;
  created_at: string;
  items: Array<{
    product_name: string;
    product_sku: string;
    qty: string;
    unit_price: string;
    line_total: string;
  }>;
};

const CART_STORAGE_KEY = "al-raxma-pos-cart";

// Currency formatting now centralized in @/lib/currency

function sanitizeCartItems(rawValue: unknown): CartItem[] {
  if (!Array.isArray(rawValue)) {
    return [];
  }

  const groupedItems = new Map<string, CartItem>();

  for (const item of rawValue) {
    if (!item || typeof item !== "object") {
      continue;
    }

    const productId = typeof (item as CartItem).product_id === "string" ? (item as CartItem).product_id : "";
    const qty = typeof (item as CartItem).qty === "string" ? Number((item as CartItem).qty) : Number.NaN;
    const unitPrice =
      typeof (item as CartItem).unit_price === "string" ? Number((item as CartItem).unit_price) : Number.NaN;

    if (!productId || !Number.isFinite(qty) || qty <= 0 || !Number.isFinite(unitPrice) || unitPrice < 0) {
      continue;
    }

    const existing = groupedItems.get(productId);
    if (existing) {
      groupedItems.set(productId, {
        product_id: productId,
        qty: String(Number(existing.qty) + qty),
        unit_price: String(unitPrice),
      });
      continue;
    }

    groupedItems.set(productId, {
      product_id: productId,
      qty: String(qty),
      unit_price: String(unitPrice),
    });
  }

  return Array.from(groupedItems.values());
}

export default function CashierPage() {
  const { addToast } = useToast();
  const searchInputRef = useRef<HTMLInputElement>(null);

  // Offline-first hook
  const {
    connectionStatus,
    pendingCount,
    products: offlineProducts,
    catalogLoading,
    queueSale,
    refreshCatalog,
    forceSync,
    lastSyncEvent,
  } = useOfflinePOS();

  // Register service worker for background sync
  useServiceWorker();

  // Map offline products to the ProductOption shape used by the rest of the page
  const products: ProductOption[] = useMemo(
    () =>
      offlineProducts.map((p) => ({
        id: p.id,
        sku: p.sku,
        name: p.name,
        selling_price: p.selling_price,
        quantity_on_hand: p.quantity_on_hand,
        is_active: p.is_active,
      })),
    [offlineProducts],
  );

  // State
  const [items, setItems] = useState<CartItem[]>([]);
  const [paymentAmount, setPaymentAmount] = useState("");
  const [taxAmount, setTaxAmount] = useState("");
  const [discountAmount, setDiscountAmount] = useState("");

  // Shift State
  const [openingFloat, setOpeningFloat] = useState("");
  const [countedTotal, setCountedTotal] = useState("");
  const [shiftStatus, setShiftStatus] = useState<ShiftStatus>("unknown");

  const [loading, setLoading] = useState(false);
  const [receiptId, setReceiptId] = useState("");
  const [receiptNo, setReceiptNo] = useState("");
  const [receiptMode, setReceiptMode] = useState<ReceiptMode | null>(null);
  const [printing, setPrinting] = useState(false);
  const [receiptModalOpen, setReceiptModalOpen] = useState(false);
  const [lastSaleTotal, setLastSaleTotal] = useState(0);
  const [lastSaleItems, setLastSaleItems] = useState(0);
  const [lastSaleChange, setLastSaleChange] = useState(0);

  // Searchable Dropdown State
  const [searchQuery, setSearchQuery] = useState("");
  const [isDropdownOpen, setIsDropdownOpen] = useState(false);
  const [cartLoaded, setCartLoaded] = useState(false);

  const subtotal = useMemo(() => {
    return items.reduce(
      (acc, item) => acc + Number(item.qty || 0) * Number(item.unit_price || 0),
      0,
    );
  }, [items]);

  const totalQty = useMemo(() => items.reduce((acc, item) => acc + Number(item.qty || 0), 0), [items]);

  const parsedTaxAmount = Number(taxAmount || 0);
  const parsedDiscountAmount = Number(discountAmount || 0);
  const taxValue = Number.isFinite(parsedTaxAmount) ? (subtotal * parsedTaxAmount) / 100 : 0;
  const discountValue = Number.isFinite(parsedDiscountAmount) ? parsedDiscountAmount : 0;
  const grandTotal = Math.max(0, subtotal + taxValue - discountValue);
  const tenderedPaymentUsd = useMemo(() => {
    if (!paymentAmount.trim()) {
      return grandTotal;
    }

    const enteredAmount = Number(paymentAmount);
    if (!Number.isFinite(enteredAmount)) {
      return 0;
    }

    return enteredAmount;
  }, [grandTotal, paymentAmount]);
  const appliedPaymentUsd = Math.min(grandTotal, tenderedPaymentUsd);
  const remainingBalanceUsd = Math.max(0, grandTotal - appliedPaymentUsd);
  const changeDueUsd = Math.max(0, tenderedPaymentUsd - grandTotal);

  const filteredProducts = useMemo(() => {
    const visibleProducts = products.filter(
      (product) => product.is_active !== false && Number(product.quantity_on_hand ?? 0) > 0,
    );
    if (!searchQuery) return visibleProducts;
    const lower = searchQuery.toLowerCase();
    return visibleProducts.filter((product) =>
      product.name.toLowerCase().includes(lower) || product.sku.toLowerCase().includes(lower),
    );
  }, [products, searchQuery]);

  function getAvailableQuantity(productId: string): number {
    const product = products.find((entry) => entry.id === productId);
    return Number(product?.quantity_on_hand ?? 0);
  }

  function isProductSelectable(productId: string): boolean {
    const product = products.find((entry) => entry.id === productId);
    return Boolean(product && product.is_active !== false && getAvailableQuantity(productId) > 0);
  }

  function isCartItemFulfillable(productId: string, qty: number): boolean {
    const product = products.find((entry) => entry.id === productId);
    if (!product || product.is_active === false) {
      return false;
    }
    return qty <= getAvailableQuantity(productId);
  }

  function addProductToCart(product: ProductOption) {
    const available = getAvailableQuantity(product.id);
    if (!isProductSelectable(product.id)) {
      addToast("error", "This product is out of stock or inactive.");
      return;
    }

    const existing = items.find((item) => item.product_id === product.id);
    const desiredQty = Number(existing?.qty ?? 0) + 1;
    if (desiredQty > available) {
      addToast("error", `Only ${available} units are available for ${product.name}.`);
      return;
    }

    if (existing) {
      setItems((prev) =>
        prev.map((item) =>
          item.product_id === product.id
            ? { ...item, qty: String(Number(item.qty) + 1) }
            : item,
        ),
      );
      return;
    }

    setItems((prev) => [
      ...prev,
      {
        product_id: product.id,
        qty: "1",
        unit_price: product.selling_price,
      },
    ]);
  }

  // Notify cashier about sync events
  useEffect(() => {
    if (lastSyncEvent.type === "sale_synced") {
      const data = lastSyncEvent.data as { localId?: number; serverId?: string; receiptNo?: string } | undefined;
      if (data?.receiptNo && data.receiptNo !== "duplicate") {
        addToast("success", `Offline sale synced → Receipt #${data.receiptNo.slice(0, 8)}`);
        if (receiptMode === "queued" && receiptId === String(data.localId) && data.serverId) {
          setReceiptId(data.serverId);
          setReceiptNo(data.receiptNo);
          setReceiptMode("server");
        }
      }
    } else if (lastSyncEvent.type === "sale_failed") {
      const data = lastSyncEvent.data as { error?: string } | undefined;
      addToast("error", `Sync failed: ${data?.error ?? "Unknown error"}`);
    } else if (lastSyncEvent.type === "sale_abandoned") {
      const data = lastSyncEvent.data as { total?: string; error?: string; retries?: number } | undefined;
      addToast(
        "error",
        `⚠ CRITICAL: Offline sale of ${formatCurrency(data?.total)} permanently failed after ${data?.retries ?? 10} attempts. Please record this sale manually and inform a manager. Reason: ${data?.error ?? "Unknown"}`,
      );
    }
  }, [lastSyncEvent, addToast, receiptId, receiptMode]);

  // loadProducts is now handled by the offline hook — this is kept for backward compat
  useEffect(() => {
    try {
      const saved = localStorage.getItem(CART_STORAGE_KEY);
      if (!saved) {
        setCartLoaded(true);
        return;
      }

      const parsed = JSON.parse(saved);
      setItems(sanitizeCartItems(parsed));
    } catch (error) {
      console.error("Failed to load cart", error);
    }
    setCartLoaded(true);
  }, []);

  // ── Query backend for current shift status on mount ──
  useEffect(() => {
    async function fetchShiftStatus() {
      try {
        const data = await apiRequest<{ shift_status: string }>("/pos/shift/status");
        setShiftStatus(data.shift_status === "open" ? "open" : "closed");
      } catch {
        // If the endpoint fails (e.g. network error), leave as unknown
        setShiftStatus("unknown");
      }
    }
    void fetchShiftStatus();
  }, []);

  const shiftBlocked = shiftStatus !== "open";

  // Save cart to localStorage
  useEffect(() => {
    if (!cartLoaded) {
      return;
    }

    try {
      localStorage.setItem(CART_STORAGE_KEY, JSON.stringify(items));
    } catch (error) {
      console.error("Failed to save cart", error);
    }
  }, [items, cartLoaded]);

  // Warn before closing/navigating when cart has items
  useEffect(() => {
    if (items.length === 0) return;
    const handler = (e: BeforeUnloadEvent) => {
      e.preventDefault();
    };
    window.addEventListener("beforeunload", handler);
    return () => window.removeEventListener("beforeunload", handler);
  }, [items.length]);

  function adjustQty(index: number, delta: number) {
    const item = items[index];
    if (!item) {
      return;
    }

    const currentQty = Number(item.qty || 0);
    const newQty = Math.max(0, currentQty + delta);
    const available = getAvailableQuantity(item.product_id);

    if (newQty === 0) {
      setItems((prev) => prev.filter((_, itemIndex) => itemIndex !== index));
      return;
    }

    if (newQty > available) {
      addToast("error", `Only ${available} units are available for this item.`);
      return;
    }

    setItems((prev) =>
      prev.map((entry, itemIndex) =>
        itemIndex === index ? { ...entry, qty: String(newQty) } : entry,
      ),
    );
  }

  function removeItem(index: number) {
    setItems((prev) => prev.filter((_, idx) => idx !== index));
  }

  function newIdempotencyKey(): string {
    if (typeof crypto !== "undefined" && "randomUUID" in crypto) {
      return `${Date.now()}-${crypto.randomUUID()}`;
    }
    return `${Date.now()}-${Math.random().toString(36).slice(2)}`;
  }

  // API actions
  async function runAction(path: string, body: object, successText: string) {
    setLoading(true);
    try {
      const data = await apiRequest<{ id?: string }>(path, {
        method: "POST",
        headers: {
          "X-Idempotency-Key": newIdempotencyKey(),
        },
        body,
      });
      if (data.id) {
        setReceiptId(data.id);
      }
      addToast("success", successText);
      return true;
    } catch (err) {
      addToast("error", getErrorMessage(err));
      return false;
    } finally {
      setLoading(false);
    }
  }

  // eslint-disable-next-line react-hooks/exhaustive-deps
  async function executeSale() {
    if (items.length === 0) {
      addToast("error", "Cannot process an empty cart");
      return false;
    }

    const invalidItem = items.find((item) => !isCartItemFulfillable(item.product_id, Number(item.qty || 0)));
    if (invalidItem) {
      const product = products.find((entry) => entry.id === invalidItem.product_id);
      addToast(
        "error",
        product
          ? `${product.name} only has ${getAvailableQuantity(product.id)} units available right now.`
          : "One or more items in the cart are no longer available.",
      );
      return false;
    }

    if (!Number.isFinite(parsedTaxAmount) || !Number.isFinite(parsedDiscountAmount)) {
      addToast("error", "Tax and discount must be valid numbers.");
      return false;
    }

    if (taxValue < 0 || discountValue < 0) {
      addToast("error", "Tax and discount cannot be negative.");
      return false;
    }

    if (discountValue > subtotal + taxValue) {
      addToast("error", "Discount cannot exceed the order total.");
      return false;
    }

    const formattedTax = taxValue.toFixed(2);
    const formattedDiscount = discountValue.toFixed(2);
    const normalizedPaymentAmount = paymentAmount.trim()
      ? Number(paymentAmount)
      : grandTotal;
    const appliedPaymentAmount = Math.min(grandTotal, normalizedPaymentAmount);
    const changeDueAmount = Math.max(0, normalizedPaymentAmount - grandTotal);

    if (grandTotal > 0) {
      if (!Number.isFinite(normalizedPaymentAmount) || normalizedPaymentAmount <= 0) {
        addToast(
          "error",
          "Enter a valid payment amount in dollars.",
        );
        return false;
      }
    }

    const payments =
      grandTotal === 0
        ? []
        : [
          {
            method: "cash",
            amount: appliedPaymentAmount.toFixed(2),
            provider_ref: "",
            metadata: {
              tender_currency: "usd",
              tendered_amount: normalizedPaymentAmount.toFixed(2),
              applied_amount: appliedPaymentAmount.toFixed(2),
              change_due: changeDueAmount.toFixed(2),
              exchange_rate: "1.00",
            },
          },
        ];

    if (payments.some((payment) => !Number.isFinite(Number(payment.amount)) || Number(payment.amount) <= 0)) {
      addToast("error", "Payment amount must be greater than zero.");
      return false;
    }

    const paymentTotal = payments.reduce((total, payment) => total + Number(payment.amount), 0);
    if (grandTotal > 0 && grandTotal - paymentTotal > 0.001) {
      addToast("error", `Cash received must cover the grand total of ${formatCurrency(grandTotal)}.`);
      return false;
    }

    // Save for receipt modal
    const saleTotal = grandTotal;
    const saleItemCount = totalQty;
    const saleChange = changeDueAmount;
    const salePayload = {
      items,
      payments,
      tax: formattedTax,
      discount: formattedDiscount,
    };

    // ── OFFLINE-FIRST: Queue the sale instead of sending directly ──
    setLoading(true);
    try {
      if (connectionStatus === "offline") {
        const { localId } = await queueSale({
          ...salePayload,
          total: grandTotal.toFixed(2),
        });

        void requestBackgroundSync();
        setReceiptId(String(localId));
        setReceiptNo("");
        setReceiptMode("queued");
        addToast("info", "Sale saved offline. It must sync before a receipt can be printed.");
      } else {
        const sale = await apiRequest<ReceiptSale>("/pos/sales", {
          method: "POST",
          headers: {
            "X-Idempotency-Key": newIdempotencyKey(),
          },
          body: salePayload,
        });

        setReceiptId(sale.id);
        setReceiptNo(sale.receipt_no);
        setReceiptMode("server");
        void refreshCatalog();
        addToast("success", `Sale completed. Receipt #${sale.receipt_no}`);
      }
      setLastSaleTotal(saleTotal);
      setLastSaleItems(saleItemCount);
      setLastSaleChange(saleChange);
      setReceiptModalOpen(true);
      setItems([]);
      setPaymentAmount("");
      setTaxAmount("");
      setDiscountAmount("");


      return true;
    } catch (err) {
      addToast("error", getErrorMessage(err));
      return false;
    } finally {
      setLoading(false);
    }
  }

  async function submitSale(event: FormEvent) {
    event.preventDefault();
    await executeSale();
  }

  async function openShift() {
    const success = await runAction("/pos/shift/open", { opening_float: openingFloat || "0" }, "Shift opened — register is ready");
    if (success) {
      setShiftStatus("open");
      setOpeningFloat("");
    }
  }

  async function closeShift() {
    const success = await runAction("/pos/shift/close", { counted_total: countedTotal || "0" }, "Shift closed — register locked");
    if (success) {
      setShiftStatus("closed");
      setCountedTotal("");
    }
  }

  // ── Receipt Printing ─────────────────────────────────────────────────
  async function printReceipt() {
    if (receiptMode !== "server" || !receiptId) {
      addToast("error", "This sale has not synced to the server yet. Receipt printing is disabled.");
      return;
    }

    setPrinting(true);
    try {
      const sale = await apiRequest<ReceiptSale>(`/pos/receipts/${receiptId}`);
    // Build an array of sold item rows from the last completed sale
    // Since cart is cleared after sale, we capture lastSaleItems count + total
    // For a full line-item receipt we reconstruct from the items that were in the cart
    const receiptDate = new Date(sale.created_at);
    const dateStr = receiptDate.toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
    const timeStr = receiptDate.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit", second: "2-digit" });
    const receiptNo = sale.receipt_no;
    const totalFormatted = formatCurrency(sale.total);
    const paidFormatted = formatCurrency(sale.paid_total);
    const itemCount = sale.items.reduce((total, item) => total + Number(item.qty || 0), 0);
    const itemRows = sale.items.map((item) => `
  <div class="item">
    <div class="row">
      <span class="label item-name">${item.product_name}</span>
      <span class="value">${formatCurrency(item.line_total)}</span>
    </div>
    <div class="item-detail">${item.product_sku} x ${item.qty} @ ${formatCurrency(item.unit_price)}</div>
  </div>`).join("");

    // Build HTML document for the receipt
    const html = `<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <title>Receipt #${receiptNo}</title>
  <style>
    @media print {
      @page { margin: 4mm; size: 80mm auto; }
      body { margin: 0; }
    }
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      font-family: 'Courier New', Courier, monospace;
      font-size: 12px;
      line-height: 1.4;
      color: #000;
      width: 72mm;
      max-width: 72mm;
      margin: 0 auto;
      padding: 6mm 2mm;
    }
    .center { text-align: center; }
    .right { text-align: right; }
    .bold { font-weight: bold; }
    .dashed {
      border-top: 1px dashed #000;
      margin: 6px 0;
    }
    .double {
      border-top: 2px double #000;
      margin: 6px 0;
    }
    .header { font-size: 16px; font-weight: bold; letter-spacing: 1px; }
    .subheader { font-size: 10px; color: #555; margin-top: 2px; }
    .row { display: flex; justify-content: space-between; gap: 4px; }
    .row .label { flex: 1; }
    .row .value { flex-shrink: 0; text-align: right; }
    .item-name { font-size: 12px; }
    .item-detail { font-size: 10px; color: #444; }
    .item { margin: 5px 0; }
    .total-row { font-size: 14px; font-weight: bold; }
    .change-row { font-size: 13px; font-weight: bold; }
    .footer { font-size: 10px; color: #666; margin-top: 8px; }
    .barcode { font-size: 10px; letter-spacing: 2px; font-family: monospace; }
  </style>
</head>
<body>
  <div class="center">
    <div class="header">AL-RAXMA</div>
    <div class="subheader">Electronics & General Trading</div>
    <div class="subheader">Mogadishu, Somalia</div>
    <div class="subheader">Tel: +252 61 XXX XXXX</div>
  </div>

  <div class="dashed"></div>

  <div class="row">
    <span class="label">Date: ${dateStr}</span>
  </div>
  <div class="row">
    <span class="label">Time: ${timeStr}</span>
  </div>
  <div class="row">
    <span class="label">Receipt: #${receiptNo}</span>
  </div>
  <div class="row">
    <span class="label">Items: ${itemCount}</span>
  </div>

  <div class="double"></div>
  ${itemRows}
  <div class="double"></div>

  <div class="row">
    <span class="label">Subtotal</span>
    <span class="value">${formatCurrency(sale.subtotal)}</span>
  </div>
  <div class="row">
    <span class="label">Tax</span>
    <span class="value">${formatCurrency(sale.tax)}</span>
  </div>
  <div class="row">
    <span class="label">Discount</span>
    <span class="value">${formatCurrency(sale.discount)}</span>
  </div>

  <div class="row total-row">
    <span class="label">TOTAL</span>
    <span class="value">${totalFormatted}</span>
  </div>

  <div class="row">
    <span class="label">Paid</span>
    <span class="value">${paidFormatted}</span>
  </div>

  <div class="double"></div>

  <div class="center footer">
    <p>Thank you for shopping with us!</p>
    <p>Goods sold are not returnable</p>
    <p>without original receipt.</p>
    <br>
    <div class="barcode">${receiptNo}</div>
    <br>
    <p>Powered by Al-Raxma POS</p>
  </div>
</body>
</html>`;

    const printWindow = window.open("", "_blank", "width=350,height=600");
    if (!printWindow) {
      addToast("error", "Pop-up blocked — please allow pop-ups for receipt printing.");
      return;
    }
    printWindow.document.write(html);
    printWindow.document.close();
    // Wait for content to render, then trigger print
    printWindow.onload = () => {
      printWindow.focus();
      printWindow.print();
    };
    } catch (err) {
      addToast("error", getErrorMessage(err));
    } finally {
      setPrinting(false);
    }
  }

  useEffect(() => {
    function handleKeyboardShortcuts(event: KeyboardEvent) {
      if (event.key === "F2") {
        event.preventDefault();
        searchInputRef.current?.focus();
        setIsDropdownOpen(true);
      }

      if (event.key === "F10" || ((event.ctrlKey || event.metaKey) && event.key === "Enter")) {
        event.preventDefault();
        if (!loading) {
          void executeSale();
        }
      }
    }

    window.addEventListener("keydown", handleKeyboardShortcuts);
    return () => window.removeEventListener("keydown", handleKeyboardShortcuts);
  }, [executeSale, loading]);

  return (
    <div className="flex flex-col xl:flex-row gap-6 min-h-[calc(100vh-8rem)] pb-10">

      {/* ── LEFT COLUMN: Product Entry & Cart ── */}
      <div className="flex-1 space-y-4 flex flex-col min-w-0">

        {/* Shift indicator + search */}
        <Card className="!p-4">
          <div className="flex items-center justify-between gap-3 mb-3">
            <div className="flex items-center gap-2">
              <ShoppingCart size={18} className="text-[var(--primary-600)]" />
              <h2 className="text-base font-bold tracking-tight text-[var(--text-primary)]">Point of Sale</h2>
              <button
                type="button"
                onClick={() => void refreshCatalog()}
                disabled={catalogLoading || connectionStatus === "offline"}
                className="ml-2 p-1.5 rounded-lg text-[var(--text-tertiary)] hover:bg-[var(--gray-100)] hover:text-[var(--text-primary)] disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
                title="Refresh product catalog"
              >
                <RefreshCw size={14} className={clsx(catalogLoading && "animate-spin")} />
              </button>
            </div>
            <div className="flex items-center gap-2">
              {/* Connection Status */}
              <div className={clsx(
                "flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[10px] font-bold uppercase tracking-wider ring-1 ring-inset transition-colors",
                connectionStatus === "online"
                  ? "bg-[var(--success-50)] text-[var(--success-700)] ring-[var(--success-200)]"
                  : connectionStatus === "syncing"
                    ? "bg-[var(--warning-50)] text-[var(--warning-700)] ring-[var(--warning-200)]"
                    : "bg-[var(--danger-50)] text-[var(--danger-700)] ring-[var(--danger-200)]"
              )}>
                {connectionStatus === "online" ? <Wifi size={10} /> : connectionStatus === "syncing" ? <RefreshCw size={10} className="animate-spin" /> : <WifiOff size={10} />}
                {connectionStatus === "online" ? "Online" : connectionStatus === "syncing" ? "Syncing..." : "Offline"}
              </div>

              {/* Pending Sales Badge */}
              {pendingCount > 0 && (
                <button
                  type="button"
                  onClick={() => void forceSync()}
                  disabled={connectionStatus === "offline" || connectionStatus === "syncing"}
                  className="flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[10px] font-bold uppercase tracking-wider bg-[var(--primary-50)] text-[var(--primary-700)] ring-1 ring-inset ring-[var(--primary-200)] hover:bg-[var(--primary-100)] disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
                  title={connectionStatus === "offline" ? "Will sync when online" : "Click to force sync"}
                >
                  <CloudOff size={10} />
                  {pendingCount} Pending
                </button>
              )}

              {/* Shift status */}
              <div className={clsx(
                "flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[10px] font-bold uppercase tracking-wider ring-1 ring-inset",
                shiftStatus === "open"
                  ? "bg-[var(--success-50)] text-[var(--success-700)] ring-[var(--success-200)]"
                  : shiftStatus === "closed"
                    ? "bg-[var(--danger-50)] text-[var(--danger-700)] ring-[var(--danger-200)]"
                    : "bg-[var(--gray-100)] text-[var(--text-tertiary)] ring-[var(--gray-200)]"
              )}>
                {shiftStatus === "open" ? <Unlock size={10} /> : shiftStatus === "closed" ? <Lock size={10} /> : <Clock size={10} />}
                {shiftStatus === "open" ? "Shift Open" : shiftStatus === "closed" ? "Shift Closed" : "Unknown"}
              </div>
            </div>
          </div>
          <div className="relative">
            <Input
              ref={searchInputRef}
              placeholder={
                catalogLoading
                  ? "Loading products..."
                  : shiftBlocked
                    ? "Please open a shift to start adding items..."
                    : "Search products by name or SKU... (F2)"
              }
              value={searchQuery}
              onFocus={() => {
                if (!shiftBlocked) {
                  setIsDropdownOpen(true);
                }
              }}
              onChange={(e) => {
                setSearchQuery(e.target.value);
                setIsDropdownOpen(true);
              }}
              leadingIcon={<Search size={16} />}
              trailingIcon={catalogLoading ? <Loader2 size={16} className="animate-spin text-[var(--text-tertiary)]" /> : undefined}
              disabled={catalogLoading || products.length === 0 || shiftBlocked}
            />

            {isDropdownOpen && (
              <>
                <div
                  className="fixed inset-0 z-40"
                  onClick={() => setIsDropdownOpen(false)}
                />
                <div className="absolute top-[52px] left-0 right-0 z-50 bg-[var(--surface-card)] border border-[var(--border-default)] rounded-xl shadow-xl max-h-[300px] overflow-y-auto p-1">
                  {filteredProducts.length === 0 ? (
                    <div className="p-6 text-center">
                      <Package size={20} className="mx-auto text-[var(--text-tertiary)] opacity-30 mb-1.5" />
                      <p className="text-xs text-[var(--text-secondary)]">No products match</p>
                    </div>
                  ) : (
                    filteredProducts.map((p) => {
                      const inCart = items.find(i => i.product_id === p.id);
                      const available = Number(p.quantity_on_hand ?? 0);
                      return (
                        <button
                          key={p.id}
                          type="button"
                          disabled={available <= 0 || p.is_active === false}
                          onClick={() => {
                            setSearchQuery("");
                            setIsDropdownOpen(false);
                            addProductToCart(p);
                          }}
                          className="w-full flex items-center justify-between p-2.5 rounded-lg hover:bg-[var(--gray-50)] transition-colors text-left disabled:cursor-not-allowed disabled:opacity-40"
                        >
                          <div className="min-w-0 flex-1">
                            <div className="font-semibold text-sm text-[var(--text-primary)] truncate">{p.name}</div>
                            <div className="text-[10px] font-mono text-[var(--text-tertiary)] uppercase tracking-wider">{p.sku}</div>
                          </div>
                          <div className="flex items-center gap-2 flex-shrink-0 ml-3">
                            {inCart && (
                              <span className="text-[9px] font-bold px-1.5 py-0.5 rounded bg-[var(--primary-50)] text-[var(--primary-700)]">
                                ×{inCart.qty}
                              </span>
                            )}
                            <div className="text-right">
                              <div className="font-mono text-xs font-bold text-[var(--text-primary)] tabular-nums">{formatCurrency(p.selling_price)}</div>
                              <div className="text-[10px] text-[var(--text-tertiary)] tabular-nums">{available} avail</div>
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
        </Card>

        {/* Cart Items List */}
        <Card className="!p-0 flex-1 flex flex-col overflow-hidden">
          <div className="p-3.5 border-b border-[var(--border-subtle)] flex items-center justify-between">
            <div className="flex items-center gap-2">
              <ShoppingCart size={15} className="text-[var(--text-tertiary)]" />
              <h3 className="text-sm font-bold text-[var(--text-primary)]">Current Order</h3>
            </div>
            <div className="flex items-center gap-2">
              <span className="text-[10px] font-bold text-[var(--text-tertiary)] uppercase tabular-nums">
                {items.length} item{items.length !== 1 ? "s" : ""} · {totalQty} unit{totalQty !== 1 ? "s" : ""}
              </span>
              {items.length > 0 && (
                <button
                  type="button"
                  className="text-[10px] font-bold text-[var(--danger-600)] hover:text-[var(--danger-700)] uppercase tracking-wider"
                  onClick={() => { if (window.confirm("Clear entire cart?")) setItems([]); }}
                >
                  Clear All
                </button>
              )}
            </div>
          </div>

          <div className="flex-1 overflow-y-auto p-3 space-y-2 min-h-[250px]">
            {items.length === 0 ? (
              <div className="h-full flex flex-col items-center justify-center py-10">
                <div className="w-16 h-16 rounded-2xl bg-[var(--gray-100)] flex items-center justify-center mb-4">
                  {shiftBlocked ? (
                    <Lock size={28} className="text-[var(--text-tertiary)] opacity-40" />
                  ) : (
                    <ShoppingCart size={28} className="text-[var(--text-tertiary)] opacity-40" />
                  )}
                </div>
                <p className="text-sm font-semibold text-[var(--text-secondary)]">
                  {shiftBlocked ? "Cart is locked" : "Cart is empty"}
                </p>
                <p className="text-xs text-[var(--text-tertiary)] mt-1">
                  {shiftBlocked
                    ? "Open a shift to start processing sales"
                    : "Search or scan a product to begin"}
                </p>
              </div>
            ) : (
              items.map((item, index) => {
                const product = products.find((p) => p.id === item.product_id);
                const lineTotal = Number(item.qty) * Number(item.unit_price);
                const available = getAvailableQuantity(item.product_id);
                const qtyNum = Number(item.qty);

                return (
                  <div
                    key={`${item.product_id}-${index}`}
                    className={clsx(
                      "flex items-center justify-between p-3 rounded-xl border bg-[var(--surface-card)]",
                      qtyNum > available ? "border-[var(--danger-200)]" : "border-[var(--border-subtle)]"
                    )}
                  >
                    <div className="flex-1 min-w-0">
                      <p className="font-semibold text-sm text-[var(--text-primary)] truncate">
                        {product?.name || "Unknown Product"}
                      </p>
                      <p className="text-[10px] font-mono text-[var(--text-tertiary)]">
                        {product?.sku || "---"} · {formatCurrency(item.unit_price)}/ea
                        {qtyNum > available && (
                          <span className="ml-1 text-[var(--danger-600)]">· Only {available} available</span>
                        )}
                      </p>
                    </div>

                    <div className="flex items-center gap-3 flex-shrink-0 ml-3">
                      {/* Qty Controls */}
                      <div className="flex items-center bg-[var(--surface-ground)] border border-[var(--border-default)] rounded-lg p-0.5">
                        <button
                          type="button"
                          onClick={() => adjustQty(index, -1)}
                          className="w-7 h-7 flex items-center justify-center rounded-md hover:bg-white hover:shadow-sm transition-all text-[var(--text-secondary)]"
                        >
                          <Minus size={14} />
                        </button>
                        <span className="w-7 text-center font-bold text-sm font-mono tabular-nums">
                          {item.qty}
                        </span>
                        <button
                          type="button"
                          onClick={() => adjustQty(index, 1)}
                          className="w-7 h-7 flex items-center justify-center rounded-md hover:bg-white hover:shadow-sm transition-all text-[var(--text-secondary)]"
                        >
                          <Plus size={14} />
                        </button>
                      </div>

                      {/* Line Total */}
                      <div className="w-16 text-right font-bold text-sm text-[var(--text-primary)] font-mono tabular-nums">
                        {formatCurrency(lineTotal)}
                      </div>

                      {/* Remove */}
                      <button
                        type="button"
                        onClick={() => removeItem(index)}
                        className="p-1.5 text-[var(--text-tertiary)] hover:text-[var(--danger-600)] hover:bg-[var(--danger-50)] rounded-lg transition-colors"
                      >
                        <Trash2 size={14} />
                      </button>
                    </div>
                  </div>
                );
              })
            )}
          </div>
        </Card>

        {/* Shift Management */}
        {!shiftBlocked && (
          <div className="rounded-xl border border-[var(--border-subtle)] p-3">
            <h4 className="text-[10px] font-bold uppercase tracking-wider text-[var(--text-tertiary)] flex items-center gap-1.5 mb-2">
              <Lock size={11} className="text-[var(--warning-600)]" /> Close Shift
            </h4>
            <div className="flex gap-2">
              <Input
                placeholder="Counted Cash ($) to close shift"
                value={countedTotal}
                onChange={(e) => setCountedTotal(sanitizeNumericInput(e.target.value, { allowDecimal: true }))}
                className="flex-1"
              />
              <Button
                variant="ghost"
                size="sm"
                className="bg-[var(--warning-50)] text-[var(--warning-700)] hover:bg-[var(--warning-100)] whitespace-nowrap px-4"
                onClick={() => void closeShift()}
                loading={loading}
              >
                Close Shift
              </Button>
            </div>
          </div>
        )}
      </div>

      {/* ── RIGHT COLUMN: Checkout & Payment ── */}
      <div className="xl:w-[400px] flex-shrink-0">
        <div className="sticky top-4 space-y-4 max-h-[calc(100vh-5rem)] overflow-y-auto">
          {/* Total Display / Shift Lock Card */}
          <Card className="!p-0 overflow-hidden">
            {shiftBlocked ? (
              <div className="p-6 space-y-5">
                <div className="text-center pb-4 border-b border-[var(--border-subtle)]">
                  <div className="w-14 h-14 rounded-2xl bg-[var(--warning-50)] text-[var(--warning-600)] flex items-center justify-center mx-auto mb-3 shadow-inner">
                    <Lock size={28} />
                  </div>
                  <h3 className="text-lg font-bold text-[var(--text-primary)]">Shift is Closed</h3>
                  <p className="text-xs text-[var(--text-tertiary)] mt-1.5 leading-relaxed">
                    Enter the opening float in USD to unlock the register and start processing sales.
                  </p>
                </div>
                <div className="space-y-4">
                  <Input
                    label="Opening Float ($)"
                    placeholder="0.00"
                    value={openingFloat}
                    onChange={(e) => setOpeningFloat(sanitizeNumericInput(e.target.value, { allowDecimal: true }))}
                    className="text-lg font-mono text-center"
                  />
                  <Button
                    variant="success"
                    className="w-full h-14 text-base rounded-xl"
                    onClick={() => void openShift()}
                    loading={loading}
                    icon={<Unlock size={18} />}
                  >
                    Open Shift & Start Sales
                  </Button>
                </div>
              </div>
            ) : (
              <>
                <div className="p-5 text-center bg-[var(--surface-ground)] border-b border-[var(--border-subtle)]">
                  <p className="text-[10px] font-bold uppercase tracking-widest text-[var(--text-tertiary)] mb-1">Total Due</p>
                  <div className="text-4xl font-black font-mono tracking-tight text-[var(--text-primary)] tabular-nums">
                    {formatCurrency(grandTotal)}
                  </div>
                  <p className="text-xs font-semibold text-[var(--text-tertiary)] mt-1">
                    Total Due
                  </p>
                </div>

                <form onSubmit={submitSale} className="p-4 space-y-4">
                  {/* Summary row */}
                  <div className="grid grid-cols-3 gap-2">
                    <div className="rounded-lg bg-[var(--surface-ground)] p-2.5 text-center">
                      <p className="text-[9px] font-bold uppercase tracking-wider text-[var(--text-tertiary)]">Subtotal</p>
                      <p className="font-mono text-sm font-bold text-[var(--text-primary)] tabular-nums">{formatCurrency(subtotal)}</p>
                    </div>
                    <div className="rounded-lg bg-[var(--surface-ground)] p-2.5 text-center">
                      <p className="text-[9px] font-bold uppercase tracking-wider text-[var(--text-tertiary)]">Tax</p>
                      <p className="font-mono text-sm font-bold text-[var(--text-primary)] tabular-nums">{formatCurrency(taxValue)}</p>
                    </div>
                    <div className="rounded-lg bg-[var(--surface-ground)] p-2.5 text-center">
                      <p className="text-[9px] font-bold uppercase tracking-wider text-[var(--text-tertiary)]">Discount</p>
                      <p className="font-mono text-sm font-bold text-[var(--text-primary)] tabular-nums">{formatCurrency(discountValue)}</p>
                    </div>
                  </div>

                  {/* Tax / Discount inputs */}
                  <div className="grid gap-2 grid-cols-2">
                    <Input
                      label="Tax (%)"
                      placeholder="0.00"
                      value={taxAmount}
                      onChange={(e) => setTaxAmount(sanitizeNumericInput(e.target.value, { allowDecimal: true }))}
                      className="font-mono"
                    />
                    <Input
                      label="Discount ($)"
                      placeholder="0.00"
                      value={discountAmount}
                      onChange={(e) => setDiscountAmount(sanitizeNumericInput(e.target.value, { allowDecimal: true }))}
                      className="font-mono"
                    />
                  </div>

                  {/* Currency indicator */}
                  <div className="flex items-center gap-2 px-3 py-2 rounded-xl border border-[var(--primary-200)] bg-[var(--primary-50)]">
                    <DollarSign size={16} className="text-[var(--primary-700)]" />
                    <span className="text-sm font-bold text-[var(--primary-700)]">USD</span>
                  </div>

                  {/* Payment amount */}
                  <Input
                    label="Cash Received"
                    placeholder={formatCurrency(grandTotal)}
                    value={paymentAmount}
                    onChange={(e) => setPaymentAmount(sanitizeNumericInput(e.target.value, { allowDecimal: true }))}
                    className="text-lg font-mono"
                    helperText="Leave blank to auto-fill exact total."
                  />

                  {/* Payment breakdown */}
                  <div className="rounded-xl border border-[var(--border-subtle)] bg-[var(--surface-ground)] p-3 space-y-1.5 text-xs">
                    <div className="flex justify-between">
                      <span className="text-[var(--text-secondary)]">Received</span>
                      <span className="font-mono font-bold text-[var(--text-primary)] tabular-nums">{formatCurrency(tenderedPaymentUsd)}</span>
                    </div>
                    {changeDueUsd > 0 && (
                      <div className="flex justify-between pt-1 border-t border-[var(--border-subtle)]">
                        <span className="font-bold text-[var(--success-700)]">Change Due</span>
                        <span className="font-mono font-bold text-[var(--success-700)] tabular-nums">{formatCurrency(changeDueUsd)}</span>
                      </div>
                    )}
                    {remainingBalanceUsd > 0 && changeDueUsd === 0 && (
                      <div className="flex justify-between pt-1 border-t border-[var(--border-subtle)]">
                        <span className="font-bold text-[var(--danger-600)]">Remaining</span>
                        <span className="font-mono font-bold text-[var(--danger-600)] tabular-nums">{formatCurrency(remainingBalanceUsd)}</span>
                      </div>
                    )}
                  </div>

                  {/* Complete Sale Button */}
                  <Button
                    type="submit"
                    variant="success"
                    disabled={loading || items.length === 0}
                    loading={loading}
                    className="w-full h-14 text-lg rounded-xl"
                    icon={<CheckCircle2 size={22} />}
                  >
                    Complete Sale
                  </Button>
                  <p className="text-center text-[10px] text-[var(--text-tertiary)]">
                    F10 or Ctrl+Enter
                  </p>
                </form>
              </>
            )}
          </Card>
        </div>
      </div>

      {/* ── Receipt Modal ── */}
      <Modal
        open={receiptModalOpen}
        onClose={() => setReceiptModalOpen(false)}
        title={receiptMode === "server" ? "Sale Complete" : "Sale Queued"}
        subtitle={receiptMode === "server" ? "Server receipt is ready" : "Waiting for server sync before printing"}
        size="sm"
        footer={
          <div className="flex gap-2 w-full">
            <Button
              variant="ghost"
              className="flex-1"
              onClick={() => setReceiptModalOpen(false)}
            >
              Close
            </Button>
            <Button
              variant="primary"
              className="flex-1"
              icon={<Printer size={14} />}
              loading={printing}
              disabled={receiptMode !== "server" || printing}
              onClick={() => {
                void printReceipt();
              }}
            >
              {receiptMode === "server" ? "Print Receipt" : "Sync Required"}
            </Button>
          </div>
        }
      >
        <div className="text-center space-y-4 py-2">
          <div className="w-16 h-16 rounded-2xl bg-[var(--success-50)] flex items-center justify-center mx-auto">
            <CheckCircle2 size={32} className="text-[var(--success-600)]" />
          </div>
          <div>
            <p className="text-3xl font-black font-mono text-[var(--text-primary)] tabular-nums">{formatCurrency(lastSaleTotal)}</p>
            <p className="text-sm text-[var(--text-secondary)] mt-1">
              {receiptMode === "server"
                ? `${lastSaleItems} item${lastSaleItems !== 1 ? "s" : ""} sold`
                : `${lastSaleItems} item${lastSaleItems !== 1 ? "s" : ""} queued for sync`}
            </p>
          </div>
          {receiptMode === "queued" && (
            <div className="rounded-xl border border-[var(--warning-200)] bg-[var(--warning-50)] p-3">
              <p className="text-xs font-semibold text-[var(--warning-700)]">
                This is not a server receipt yet. Do not print until the sale syncs successfully.
              </p>
            </div>
          )}
          {lastSaleChange > 0 && (
            <div className="rounded-xl bg-[var(--success-50)] border border-[var(--success-200)] p-3">
              <p className="text-[10px] font-bold uppercase tracking-wider text-[var(--success-700)]">Change Due</p>
              <p className="text-xl font-black font-mono text-[var(--success-800)] tabular-nums">{formatCurrency(lastSaleChange)}</p>
            </div>
          )}
          {receiptId && (
            <div className="flex items-center justify-center gap-1.5 text-xs text-[var(--text-tertiary)]">
              <Receipt size={12} />
              <span className="font-mono">
                #{receiptMode === "server" && receiptNo ? receiptNo : `LOCAL-${receiptId.slice(0, 8).toUpperCase()}`}
              </span>
            </div>
          )}
        </div>
      </Modal>
    </div>
  );
}
