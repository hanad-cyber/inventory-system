"use client";

import { Button, Card, Input, Modal, useToast } from "@/components/ui";
import { ReturnExchangeModal } from "@/components/cashier/return-exchange/ReturnExchangeModal";
import { DiscountRequestModal } from "@/components/cashier/discount/DiscountRequestModal";
import { useWorkspaceAccess } from "@/components/workspace-shell";
import { apiRequest } from "@/lib/api";
import { formatCurrency } from "@/lib/currency";
import { getErrorMessage } from "@/lib/types";
import { discountRequestStatusText, isDiscountRequestCartLocked } from "@/lib/discount-request-utils";
import { useDiscountRequest } from "@/hooks/use-discount-request";
import { useOfflinePOS } from "@/lib/use-offline-pos";
import { useServiceWorker } from "@/lib/use-service-worker";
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
import { FormEvent, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { sanitizeNumericInput } from "@/lib/form-validation";
import { useRouter } from "next/navigation";

type CartItem = {
  product_id: string;
  qty: string;
  unit_price: string;
  serial_numbers?: string[];
};

type ProductOption = {
  id: string;
  sku: string;
  name: string;
  selling_price: string;
  quantity_on_hand?: string;
  is_active?: boolean;
  requires_serial_number?: boolean;
};

type ShiftStatus = "unknown" | "open" | "closed";

type ReceiptSale = {
  id: string;
  receipt_no: string;
  subtotal: string;
  tax: string;
  discount: string;
  total: string;
  paid_total: string;
  customer_phone?: string;
  masked_customer_phone?: string;
  created_at: string;
  return_deadline?: string;
  return_status?: "returnable" | "partially_returned" | "fully_returned";
  items: Array<{
    id: string;
    product_name: string;
    product_sku: string;
    qty: string;
    unit_price: string;
    line_total: string;
    returned_quantity?: string;
    returnable_quantity?: string;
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
    const rawSerialNumbers = (item as CartItem).serial_numbers;
    const serialNumbers = Array.isArray(rawSerialNumbers)
      ? rawSerialNumbers.filter((value): value is string => typeof value === "string")
      : [];

    if (!productId || !Number.isFinite(qty) || qty <= 0 || !Number.isFinite(unitPrice) || unitPrice < 0) {
      continue;
    }

    const existing = groupedItems.get(productId);
    if (existing) {
      groupedItems.set(productId, {
        product_id: productId,
        qty: String(Number(existing.qty) + qty),
        unit_price: String(unitPrice),
        serial_numbers: [...(existing.serial_numbers ?? []), ...serialNumbers],
      });
      continue;
    }

    groupedItems.set(productId, {
      product_id: productId,
      qty: String(qty),
      unit_price: String(unitPrice),
      serial_numbers: serialNumbers,
    });
  }

  return Array.from(groupedItems.values());
}

function isTerminalSessionMessage(message: string): boolean {
  const normalized = message.toLowerCase();
  return (
    normalized.includes("pos is locked") ||
    normalized.includes("pos terminal session") ||
    normalized.includes("only cashier accounts can operate a pos terminal") ||
    normalized.includes("authentication credentials were not provided") ||
    normalized.includes("given token not valid") ||
    normalized.includes("token is invalid or expired") ||
    normalized.includes("invalid refresh token")
  );
}

export default function CashierPage() {
  const { addToast } = useToast();
  const router = useRouter();
  const currentUser = useWorkspaceAccess();
  const searchInputRef = useRef<HTMLInputElement>(null);
  const cartStorageKey = `${CART_STORAGE_KEY}:${currentUser.id}`;

  // Server-authoritative catalog hook. Legacy offline sales remain frozen.
  const {
    connectionStatus,
    pendingCount,
    products: offlineProducts,
    catalogLoading,
    refreshCatalog,
  } = useOfflinePOS();

  // Retire any legacy POS sync worker; this hook never registers a new worker.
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
        requires_serial_number: p.requires_serial_number,
      })),
    [offlineProducts],
  );

  // State
  const [items, setItems] = useState<CartItem[]>([]);
  const [paymentAmount, setPaymentAmount] = useState("");
  const [customerPhone, setCustomerPhone] = useState("");
  const [discountModalOpen, setDiscountModalOpen] = useState(false);
  const { discountRequest, isSubmitting: isDiscountRequestSubmitting, send: sendDiscountRequest, cancel: cancelDiscountRequest, apply: applyDiscountRequest, refresh: refreshDiscountRequest, clear: clearDiscountRequest } = useDiscountRequest();
  const automaticallyApplyingDiscountRequestId = useRef<string | null>(null);
  const [terminalLocked, setTerminalLocked] = useState(false);

  // Shift State
  const [openingFloat, setOpeningFloat] = useState("");
  const [countedTotal, setCountedTotal] = useState("");
  const [shiftStatus, setShiftStatus] = useState<ShiftStatus>("unknown");

  const [loading, setLoading] = useState(false);
  const saleSubmissionRef = useRef(false);
  const [receiptId, setReceiptId] = useState("");
  const [receiptNo, setReceiptNo] = useState("");
  const [printing, setPrinting] = useState(false);
  const [receiptModalOpen, setReceiptModalOpen] = useState(false);
  const [lastSaleTotal, setLastSaleTotal] = useState(0);
  const [lastSaleItems, setLastSaleItems] = useState(0);
  const [lastSaleChange, setLastSaleChange] = useState(0);
  const [exchangeOpen, setExchangeOpen] = useState(false);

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

  const appliedDiscountRequest = discountRequest?.status === "applied" ? discountRequest : null;
  const discountValue = appliedDiscountRequest ? Number(appliedDiscountRequest.requested_discount) : 0;
  const summarySubtotal = appliedDiscountRequest ? Number(appliedDiscountRequest.cart_subtotal) : subtotal;
  const grandTotal = Math.max(
    0,
    Number.isFinite(summarySubtotal) ? summarySubtotal - discountValue : subtotal,
  );
  const cartLockedByApproval = isDiscountRequestCartLocked(discountRequest);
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
    if (cartLockedByApproval) {
      addToast("info", "This cart has a discount request. Open the request before changing the cart.");
      return;
    }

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
        serial_numbers: product.requires_serial_number ? [] : undefined,
      },
    ]);
  }

  function parseSerialNumbers(value: string): string[] {
    return value
      .split(/[\n,]+/)
      .map((entry) => entry.trim())
      .filter(Boolean);
  }

  function updateSerialNumbers(index: number, value: string) {
    if (cartLockedByApproval) {
      addToast("info", "This cart has a discount request. Open the request before changing the cart.");
      return;
    }

    const serialNumbers = parseSerialNumbers(value);
    setItems((prev) =>
      prev.map((entry, itemIndex) =>
        itemIndex === index ? { ...entry, serial_numbers: serialNumbers } : entry,
      ),
    );
  }

  // Cart data is scoped to the signed-in cashier so one person's unfinished
  // order cannot appear when another cashier unlocks the terminal.
  useEffect(() => {
    setCartLoaded(false);
    setItems([]);
    try {
      const saved = localStorage.getItem(cartStorageKey);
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
  }, [cartStorageKey]);

  // ── Query backend for current shift status on mount ──
  useEffect(() => {
    async function fetchShiftStatus() {
      try {
        const data = await apiRequest<{ shift_status: string }>("/pos/shift/status");
        setShiftStatus(data.shift_status === "open" ? "open" : "closed");
      } catch (error) {
        const message = getErrorMessage(error);
        if (isTerminalSessionMessage(message)) {
          setTerminalLocked(true);
          setItems([]);
          try {
            localStorage.removeItem(cartStorageKey);
          } catch {
            // Redirecting to the protected cashier login is still required.
          }
          router.replace("/cashier-login");
          return;
        }
        // If the endpoint fails (for example, a network error), leave as unknown.
        setShiftStatus("unknown");
      }
    }
    void fetchShiftStatus();
  }, [cartStorageKey, router]);

  const shiftBlocked = shiftStatus !== "open";

  // Save cart to localStorage
  useEffect(() => {
    if (!cartLoaded) {
      return;
    }

    try {
      localStorage.setItem(cartStorageKey, JSON.stringify(items));
    } catch (error) {
      console.error("Failed to save cart", error);
    }
  }, [items, cartLoaded, cartStorageKey]);

  // The browser never owns the selling price. Keep an editable cart aligned
  // with the most recently fetched catalog so a normal cash sale does not
  // calculate payment from an old cached price. A manager-approved cart stays
  // frozen; the server will reject it if its approved price later changes.
  useEffect(() => {
    if (cartLockedByApproval || products.length === 0) {
      return;
    }

    setItems((previousItems) => {
      let repriced = false;
      const nextItems = previousItems.map((item) => {
        const product = products.find((entry) => entry.id === item.product_id);
        if (!product || product.is_active === false || item.unit_price === product.selling_price) {
          return item;
        }
        repriced = true;
        return { ...item, unit_price: product.selling_price };
      });
      return repriced ? nextItems : previousItems;
    });
  }, [cartLockedByApproval, products]);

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
    if (cartLockedByApproval) {
      addToast("info", "This cart has a discount request. Open the request before changing the cart.");
      return;
    }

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
    if (cartLockedByApproval) {
      addToast("info", "This cart has a discount request. Open the request before changing the cart.");
      return;
    }
    setItems((prev) => prev.filter((_, idx) => idx !== index));
  }

  function newIdempotencyKey(): string {
    if (typeof crypto !== "undefined" && "randomUUID" in crypto) {
      return `${Date.now()}-${crypto.randomUUID()}`;
    }
    return `${Date.now()}-${Math.random().toString(36).slice(2)}`;
  }

  const saleItemsPayload = useCallback(() => (
    items.map((item) => ({
      product_id: item.product_id,
      qty: item.qty,
      ...(item.serial_numbers?.length ? { serial_numbers: item.serial_numbers } : {}),
    }))
  ), [items]);

  function clearTerminalCartAndReturnToLogin(message: string) {
    setTerminalLocked(true);
    setItems([]);
    setPaymentAmount("");
    clearDiscountRequest();
    try {
      localStorage.removeItem(cartStorageKey);
    } catch {
      // A browser storage failure must not prevent a terminal from locking.
    }
    addToast("info", `${message} Sign in again with your cashier PIN.`);
    router.replace("/cashier-login");
  }

  function handleTerminalSessionError(error: unknown): boolean {
    const message = getErrorMessage(error);
    if (!isTerminalSessionMessage(message)) {
      return false;
    }
    clearTerminalCartAndReturnToLogin(message);
    return true;
  }

  function closeDiscountModal() {
    if (isDiscountRequestSubmitting) {
      return;
    }
    setDiscountModalOpen(false);
  }

  async function requestDiscount(amount: string, reason: string) {
    if (items.length === 0) {
      addToast("error", "Cart is empty.");
      return;
    }
    if (connectionStatus !== "online") {
      addToast("error", "Discount requests need a live connection.");
      return;
    }
    try {
      await sendDiscountRequest({
        items: saleItemsPayload(),
        requestedDiscount: Number(amount).toFixed(2),
        reason,
      });
      addToast("success", "Discount request sent. Waiting for manager approval.");
    } catch (error) {
      if (!handleTerminalSessionError(error)) {
        addToast("error", getErrorMessage(error));
      }
    }
  }

  async function cancelCurrentDiscountRequest() {
    try {
      await cancelDiscountRequest();
      addToast("info", "Discount request cancelled. The cart can be edited again.");
    } catch (error) {
      if (!handleTerminalSessionError(error)) {
        addToast("error", getErrorMessage(error));
      }
    }
  }

  async function applyCurrentDiscountRequest() {
    try {
      await applyDiscountRequest(saleItemsPayload());
      addToast("success", "Discount applied. Complete the sale when payment is ready.");
    } catch (error) {
      if (!handleTerminalSessionError(error)) {
        addToast("error", getErrorMessage(error));
      }
    }
  }

  useEffect(() => {
    if (discountRequest?.status !== "approved") return;
    if (automaticallyApplyingDiscountRequestId.current === discountRequest.id) return;

    automaticallyApplyingDiscountRequestId.current = discountRequest.id;
    void (async () => {
      try {
        await applyDiscountRequest(saleItemsPayload());
        addToast("success", "Discount approved and applied. Complete the sale when payment is ready.");
      } catch (error) {
        addToast("error", getErrorMessage(error));
      }
    })();
  }, [addToast, applyDiscountRequest, discountRequest?.id, discountRequest?.status, saleItemsPayload]);

  async function refreshPosData() {
    void refreshCatalog();
    try {
      await refreshDiscountRequest();
    } catch (error) {
      if (!handleTerminalSessionError(error)) {
        addToast("error", getErrorMessage(error));
      }
    }
  }

  async function lockTerminal() {
    setLoading(true);
    try {
      await apiRequest<{ detail: string }>("/auth/pos/lock", { method: "POST", body: {} });
      clearTerminalCartAndReturnToLogin("POS terminal locked.");
    } catch (error) {
      if (!handleTerminalSessionError(error)) {
        addToast("error", `POS could not be locked. ${getErrorMessage(error)}`);
      }
    } finally {
      setLoading(false);
    }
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
      if (!handleTerminalSessionError(err)) {
        addToast("error", getErrorMessage(err));
      }
      return false;
    } finally {
      setLoading(false);
    }
  }

  // eslint-disable-next-line react-hooks/exhaustive-deps
  async function executeSale() {
    if (terminalLocked) {
      return false;
    }
    if (items.length === 0) {
      addToast("error", "Cannot process an empty cart");
      return false;
    }

    if (connectionStatus !== "online") {
      addToast("error", "Connection unavailable. Sales are paused until the server is reachable.");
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

    for (const item of items) {
      const product = products.find((entry) => entry.id === item.product_id);
      if (!product?.requires_serial_number) {
        continue;
      }

      const qty = Number(item.qty || 0);
      const serialNumbers = item.serial_numbers ?? [];
      if (!Number.isInteger(qty)) {
        addToast("error", `${product.name} requires whole-number quantities.`);
        return false;
      }
      if (serialNumbers.length !== qty) {
        addToast("error", `${product.name} requires exactly ${qty} serial number${qty === 1 ? "" : "s"}.`);
        return false;
      }
      if (new Set(serialNumbers).size !== serialNumbers.length) {
        addToast("error", `${product.name} has duplicate serial numbers.`);
        return false;
      }
    }

    if (discountRequest?.status === "approved") {
      addToast("error", "Apply the approved discount before completing the sale.");
      return false;
    }

    if (discountRequest?.status === "pending") {
      addToast("error", "Wait for manager approval before completing a discounted sale.");
      return false;
    }

    if (discountRequest?.status === "expired") {
      addToast("error", "Approval expired. Send a new discount request.");
      return false;
    }

    if (!Number.isFinite(grandTotal) || grandTotal < 0) {
      addToast("error", "The sale total is invalid.");
      return false;
    }

    const normalizedPaymentAmount = paymentAmount.trim()
      ? Number(paymentAmount)
      : grandTotal;
    const appliedPaymentAmount = Math.min(grandTotal, normalizedPaymentAmount);
    const changeDueAmount = Math.max(0, normalizedPaymentAmount - grandTotal);

    if (!Number.isFinite(normalizedPaymentAmount) || normalizedPaymentAmount < 0) {
      addToast(
        "error",
        "Enter a valid payment amount in dollars.",
      );
      return false;
    }

    const payments = grandTotal === 0 ? [] : [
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
    if (grandTotal - paymentTotal > 0.001) {
      addToast("error", `Cash received must cover the grand total of ${formatCurrency(grandTotal)}.`);
      return false;
    }

    // Save for receipt modal
    const saleItemCount = totalQty;
    const saleChange = changeDueAmount;
    const salePayload = {
      items: saleItemsPayload(),
      payments,
      ...(appliedDiscountRequest ? { discount_request_id: appliedDiscountRequest.id } : {}),
      customer_phone: customerPhone.trim(),
    };

    if (saleSubmissionRef.current) return false;

    // Sales are server-authoritative. Never queue or complete a browser-only sale.
    saleSubmissionRef.current = true;
    setLoading(true);
    try {
      const sale = await apiRequest<ReceiptSale>("/pos/sales", {
        method: "POST",
        headers: {
          "X-Idempotency-Key": newIdempotencyKey(),
        },
        body: salePayload,
      });

      setReceiptId(sale.id);
      setReceiptNo(sale.receipt_no);
      void refreshCatalog();
      addToast("success", `Sale completed. Receipt #${sale.receipt_no}`);
      setLastSaleTotal(Number(sale.total));
      setLastSaleItems(saleItemCount);
      setLastSaleChange(saleChange);
      setReceiptModalOpen(true);
      setItems([]);
      setPaymentAmount("");
      setCustomerPhone("");
      clearDiscountRequest();


      return true;
    } catch (err) {
      const message = getErrorMessage(err);
      if (!handleTerminalSessionError(err)) {
        addToast(
          "error",
          message.includes("Cannot reach API")
            ? "Connection unavailable. The sale was not completed or saved locally. Reconnect and try again."
            : message,
        );
      }
      return false;
    } finally {
      saleSubmissionRef.current = false;
      setLoading(false);
    }
  }

  async function submitSale(event: FormEvent) {
    event.preventDefault();
    await executeSale();
  }

  async function openShift() {
    const success = await runAction("/pos/shift/open", { opening_float: openingFloat || "0" }, "Shift opened - register ready");
    if (success) {
      setShiftStatus("open");
      setOpeningFloat("");
    }
  }

  async function closeShift() {
    const success = await runAction("/pos/shift/close", { counted_total: countedTotal || "0" }, "Shift closed - register locked");
    if (success) {
      setShiftStatus("closed");
      setCountedTotal("");
    }
  }

  // ── Receipt Printing ─────────────────────────────────────────────────
  async function printReceipt() {
    if (!receiptId) {
      addToast("error", "No server receipt is available to print.");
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
    const maskedPhone = sale.customer_phone ? `${sale.customer_phone.slice(0, 3)}***${sale.customer_phone.slice(-4)}` : "";
    const returnDeadline = new Date(receiptDate); returnDeadline.setDate(returnDeadline.getDate() + 7);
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
    .logo { display: block; width: 48mm; max-height: 18mm; object-fit: contain; margin: 0 auto 3px; filter: grayscale(100%); }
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
    <img class="logo" src="${window.location.origin}/branding/al-raxma-logo.png" alt="AL-RAXMA Electronics">
    <div class="header">AL-RAXMA</div>
    <div class="subheader">Electronics & General Trading</div>
    <div class="subheader">Hargeisa, Somaliland</div>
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

  ${maskedPhone ? `<div class="row"><span class="label">Customer Phone</span><span class="value">${maskedPhone}</span></div>` : ""}
  <div class="row"><span class="label">Purchase Date</span><span class="value">${dateStr}</span></div>
  <div class="row"><span class="label">Return Deadline</span><span class="value">${returnDeadline.toLocaleDateString()}</span></div>
  <div class="row"><span class="label">Return Period</span><span class="value">7 days</span></div>
  <div class="dashed"></div>
  <div class="footer"><strong>Return / Exchange Policy</strong><br>Return or exchange allowed within 7 days.<br>Original receipt is preferred. Customer phone can find the sale.<br>Product must be in acceptable condition. Manager approval may be required.<br>Expired returns require manager approval.</div>
  ${itemRows}
  <div class="double"></div>

  <div class="row">
    <span class="label">Subtotal</span>
    <span class="value">${formatCurrency(sale.subtotal)}</span>
  </div>
  ${Number(sale.tax) !== 0 ? `
    <div class="row">
      <span class="label">Tax</span>
      <span class="value">${formatCurrency(sale.tax)}</span>
    </div>
  ` : ""}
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
    <br>
    <div class="barcode">${receiptNo}</div>
    <br>
    <p>Powered by Al-Raxma POS</p>
  </div>
</body>
</html>`;

    const printWindow = window.open("", "_blank", "width=350,height=600");
    if (!printWindow) {
      addToast("error", "Pop-up blocked  -  please allow pop-ups for receipt printing.");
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
      if (!handleTerminalSessionError(err)) {
        addToast("error", getErrorMessage(err));
      }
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
                onClick={() => void refreshPosData()}
                disabled={catalogLoading || connectionStatus === "offline"}
                className="ml-2 p-1.5 rounded-lg text-[var(--text-tertiary)] hover:bg-[var(--gray-100)] hover:text-[var(--text-primary)] disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
                title="Refresh products and discount approval"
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
                  : "bg-[var(--danger-50)] text-[var(--danger-700)] ring-[var(--danger-200)]"
              )}>
                {connectionStatus === "online" ? <Wifi size={10} /> : <WifiOff size={10} />}
                {connectionStatus === "online" ? "Online" : "Offline - sales paused"}
              </div>

              {/* Legacy pending browser records are preserved, never auto-synced. */}
              {pendingCount > 0 && (
                <div
                  className="flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[10px] font-bold uppercase tracking-wider bg-[var(--warning-50)] text-[var(--warning-700)] ring-1 ring-inset ring-[var(--warning-200)]"
                  title="Legacy offline records are frozen and will not be posted automatically. Contact a manager to reconcile them."
                >
                  <CloudOff size={10} />
                  {pendingCount} Frozen
                </div>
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
              <button
                type="button"
                onClick={() => setExchangeOpen(true)}
                disabled={shiftBlocked || loading}
                className="flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[10px] font-bold uppercase tracking-wider bg-[var(--primary-50)] text-[var(--primary-700)] ring-1 ring-inset ring-[var(--primary-200)] hover:bg-[var(--primary-100)] disabled:opacity-50"
              >
                <RefreshCw size={10} /> Return / Exchange
              </button>
              <button
                type="button"
                onClick={() => void lockTerminal()}
                disabled={loading || terminalLocked}
                className="flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[10px] font-bold uppercase tracking-wider bg-[var(--gray-100)] text-[var(--text-secondary)] ring-1 ring-inset ring-[var(--gray-200)] hover:bg-[var(--gray-200)] disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
                title="Lock this POS terminal and require the cashier PIN again"
              >
                <Lock size={10} />
                Lock POS
              </button>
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
              disabled={catalogLoading || products.length === 0 || shiftBlocked || cartLockedByApproval}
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
                          disabled={available <= 0 || p.is_active === false || cartLockedByApproval}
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
                                x{inCart.qty}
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
              {cartLockedByApproval && (
                <span className="rounded-full bg-[var(--success-50)] px-2 py-1 text-[9px] font-bold uppercase tracking-wider text-[var(--success-700)] ring-1 ring-inset ring-[var(--success-200)]">
                  Discount {discountRequest?.status}
                </span>
              )}
              <span className="text-[10px] font-bold text-[var(--text-tertiary)] uppercase tabular-nums">
                {items.length} item{items.length !== 1 ? "s" : ""} - {totalQty} unit{totalQty !== 1 ? "s" : ""}
              </span>
              {cartLockedByApproval && (
                <button
                  type="button"
                  className="text-[10px] font-bold text-[var(--warning-700)] hover:text-[var(--warning-800)] uppercase tracking-wider"
                  onClick={() => setDiscountModalOpen(true)}
                >
                  View request
                </button>
              )}
              {items.length > 0 && (
                <button
                  type="button"
                  disabled={cartLockedByApproval}
                  className="text-[10px] font-bold text-[var(--danger-600)] hover:text-[var(--danger-700)] uppercase tracking-wider disabled:cursor-not-allowed disabled:opacity-40"
                  onClick={() => {
                    if (window.confirm("Clear entire cart?")) setItems([]);
                  }}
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
                const requiresSerialNumber = product?.requires_serial_number === true;

                return (
                  <div
                    key={`${item.product_id}-${index}`}
                    className={clsx(
                      "p-3 rounded-xl border bg-[var(--surface-card)]",
                      qtyNum > available ? "border-[var(--danger-200)]" : "border-[var(--border-subtle)]"
                    )}
                  >
                    <div className="flex items-center justify-between">
                    <div className="flex-1 min-w-0">
                      <p className="font-semibold text-sm text-[var(--text-primary)] truncate">
                        {product?.name || "Unknown Product"}
                      </p>
                      <p className="text-[10px] font-mono text-[var(--text-tertiary)]">
                        {product?.sku || "---"} - {formatCurrency(item.unit_price)}/ea
                        {requiresSerialNumber && (
                          <span className="ml-1 text-[var(--primary-700)]">- serialized</span>
                        )}
                        {qtyNum > available && (
                          <span className="ml-1 text-[var(--danger-600)]">- Only {available} available</span>
                        )}
                      </p>
                    </div>

                    <div className="flex items-center gap-3 flex-shrink-0 ml-3">
                      {/* Qty Controls */}
                      <div className="flex items-center bg-[var(--surface-ground)] border border-[var(--border-default)] rounded-lg p-0.5">
                        <button
                          type="button"
                          onClick={() => adjustQty(index, -1)}
                          disabled={cartLockedByApproval}
                          className="w-7 h-7 flex items-center justify-center rounded-md hover:bg-white hover:shadow-sm transition-all text-[var(--text-secondary)] disabled:cursor-not-allowed disabled:opacity-40"
                        >
                          <Minus size={14} />
                        </button>
                        <span className="w-7 text-center font-bold text-sm font-mono tabular-nums">
                          {item.qty}
                        </span>
                        <button
                          type="button"
                          onClick={() => adjustQty(index, 1)}
                          disabled={cartLockedByApproval}
                          className="w-7 h-7 flex items-center justify-center rounded-md hover:bg-white hover:shadow-sm transition-all text-[var(--text-secondary)] disabled:cursor-not-allowed disabled:opacity-40"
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
                          disabled={cartLockedByApproval}
                          className="p-1.5 text-[var(--text-tertiary)] hover:text-[var(--danger-600)] hover:bg-[var(--danger-50)] rounded-lg transition-colors disabled:cursor-not-allowed disabled:opacity-40"
                      >
                        <Trash2 size={14} />
                      </button>
                    </div>
                    </div>
                    {requiresSerialNumber && (
                      <div className="mt-3">
                        <label className="mb-1 block text-[10px] font-bold uppercase tracking-wider text-[var(--text-tertiary)]">
                          Serial numbers
                        </label>
                        <input
                          type="text"
                          value={(item.serial_numbers ?? []).join(", ")}
                          onChange={(event) => updateSerialNumbers(index, event.target.value)}
                          disabled={cartLockedByApproval}
                          placeholder={`Enter ${Number.isFinite(qtyNum) ? qtyNum : 1} serial number${qtyNum === 1 ? "" : "s"}, separated by commas`}
                          className="w-full rounded-lg border border-[var(--border-default)] bg-[var(--surface-ground)] px-3 py-2 text-xs font-mono text-[var(--text-primary)] outline-none transition-colors focus:border-[var(--primary-500)] focus:ring-2 focus:ring-[var(--primary-100)]"
                        />
                        <p className="mt-1 text-[10px] text-[var(--text-tertiary)]">
                          {(item.serial_numbers ?? []).length}/{Number.isFinite(qtyNum) ? qtyNum : 0} serials entered
                        </p>
                      </div>
                    )}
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
                    Ready for cash payment
                  </p>
                </div>

                <form onSubmit={submitSale} className="p-4 space-y-4">
                  {/* Summary row */}
                  <div className="grid grid-cols-2 gap-2">
                    <div className="rounded-lg bg-[var(--surface-ground)] p-2.5 text-center">
                      <p className="text-[9px] font-bold uppercase tracking-wider text-[var(--text-tertiary)]">Subtotal</p>
                      <p className="font-mono text-sm font-bold text-[var(--text-primary)] tabular-nums">{formatCurrency(summarySubtotal)}</p>
                    </div>
                    <div className="rounded-lg bg-[var(--surface-ground)] p-2.5 text-center">
                      <p className="text-[9px] font-bold uppercase tracking-wider text-[var(--text-tertiary)]">Discount</p>
                      <p className="font-mono text-sm font-bold text-[var(--text-primary)] tabular-nums">{formatCurrency(discountValue)}</p>
                    </div>
                  </div>

                  <div>
                    {discountRequest ? (
                      <div className={clsx(
                        "rounded-xl border px-3 py-2",
                        discountRequest.status === "rejected"
                          ? "border-[var(--danger-200)] bg-[var(--danger-50)]"
                          : "border-[var(--success-200)] bg-[var(--success-50)]",
                      )}>
                        <p className={clsx(
                          "text-[10px] font-bold uppercase tracking-wider",
                          discountRequest.status === "rejected" ? "text-[var(--danger-700)]" : "text-[var(--success-700)]",
                        )}>Discount request</p>
                        <p className={clsx(
                          "font-semibold text-sm",
                          discountRequest.status === "rejected" ? "text-[var(--danger-800)]" : "text-[var(--success-800)]",
                        )}>{discountRequestStatusText(discountRequest.status)}</p>
                        <button
                          type="button"
                          className="mt-1 text-[10px] font-bold uppercase tracking-wider text-[var(--warning-700)] hover:text-[var(--warning-800)]"
                          onClick={() => setDiscountModalOpen(true)}
                        >
                          View request
                        </button>
                      </div>
                    ) : (
                      <Button
                        type="button"
                        variant="ghost"
                        className="h-full min-h-16 border border-dashed border-[var(--primary-300)] bg-[var(--primary-50)] text-[var(--primary-700)] hover:bg-[var(--primary-100)]"
                        disabled={items.length === 0 || connectionStatus !== "online" || loading}
                        onClick={() => setDiscountModalOpen(true)}
                      >
                        Request discount
                      </Button>
                    )}
                  </div>

                  {discountRequest && (
                    <div className={clsx(
                      "rounded-xl border px-3 py-2.5 text-xs",
                      discountRequest.status === "rejected"
                        ? "border-[var(--danger-200)] bg-[var(--danger-50)] text-[var(--danger-800)]"
                        : "border-[var(--success-200)] bg-[var(--success-50)] text-[var(--success-800)]",
                    )}>
                      <p className="font-semibold">{discountRequestStatusText(discountRequest.status)}</p>
                      <p className="mt-0.5">Reason: {discountRequest.reason}</p>
                      {discountRequest.status === "rejected" && discountRequest.rejection_reason && <p className="mt-0.5">Rejection reason: {discountRequest.rejection_reason}</p>}
                      {discountRequest.reviewed_by_name && <p className="mt-0.5">{discountRequest.status === "rejected" ? "Reviewed by" : "Approved by"} {discountRequest.reviewed_by_name}</p>}
                    </div>
                  )}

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
                  <Input label="Customer Phone" placeholder="0633 821 469" value={customerPhone} onChange={(e) => setCustomerPhone(e.target.value.replace(/[^0-9+\s]/g, ""))} helperText="Required for Phones, Laptops, Tablets, or sales of $100+." />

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

                  {connectionStatus !== "online" && (
                    <div className="flex items-start gap-2 rounded-xl border border-[var(--danger-200)] bg-[var(--danger-50)] px-3 py-2.5 text-xs text-[var(--danger-700)]">
                      <WifiOff size={15} className="mt-0.5 flex-shrink-0" />
                      <span>
                        Connection unavailable. Sales are paused and will not be saved on this device. Reconnect before completing this sale.
                      </span>
                    </div>
                  )}

                  {/* Complete Sale Button */}
                  <Button
                    type="submit"
                    variant="success"
                    disabled={loading || terminalLocked || items.length === 0 || connectionStatus !== "online"}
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

      <DiscountRequestModal
        open={discountModalOpen}
        onClose={closeDiscountModal}
        subtotal={subtotal}
        discountRequest={discountRequest}
        isSubmitting={isDiscountRequestSubmitting}
        onSend={requestDiscount}
        onCancelRequest={cancelCurrentDiscountRequest}
        onApply={applyCurrentDiscountRequest}
        onNewRequest={clearDiscountRequest}
      />

      <ReturnExchangeModal
        open={exchangeOpen}
        onClose={() => setExchangeOpen(false)}
        products={products}
        onCompleted={() => void refreshCatalog()}
      />

      {/* ── Receipt Modal ── */}
      <Modal
        open={receiptModalOpen}
        onClose={() => setReceiptModalOpen(false)}
        title="Sale Complete"
        subtitle="Server receipt is ready"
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
              disabled={printing}
              onClick={() => {
                void printReceipt();
              }}
            >
              Print Receipt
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
              {lastSaleItems} item{lastSaleItems !== 1 ? "s" : ""} sold
            </p>
          </div>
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
                #{receiptNo || `SERVER-${receiptId.slice(0, 8).toUpperCase()}`}
              </span>
            </div>
          )}
        </div>
      </Modal>
    </div>
  );
}
