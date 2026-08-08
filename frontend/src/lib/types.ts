// Shared type definitions for the workspace

// Catalog
export type Product = {
  id: string;
  sku: string;
  name: string;
  category: string;
  unit: string;
  selling_price: string;
  avg_cost?: string;
  reorder_level: string;
  is_active: boolean;
  requires_serial_number: boolean;
  quantity_on_hand?: string;
};

export type Supplier = {
  id: string;
  name: string;
  phone: string;
  email: string;
  address: string;
  is_active?: boolean;
};

// Accounts
export type UserRole = "admin" | "manager" | "clerk" | "cashier";

export type User = {
  id: string;
  email: string;
  username: string;
  first_name: string;
  last_name: string;
  role: UserRole;
  is_active: boolean;
  profile_image?: string | null;
};

// Inventory
export type MovementType = "purchase" | "issue" | "sale" | "return" | "adjustment";

export type Movement = {
  id: string;
  type: MovementType;
  qty_delta: string;
  reason: string;
  created_at: string;
  product_name?: string;
  product_sku?: string;
  unit_cost?: string | null;
  reference_type?: string;
  reference_id?: string | null;
  reference_note?: string;
  performed_by?: string;
  performed_by_name?: string | null;
  approved_by?: string | null;
  approved_by_name?: string | null;
  movement_label?: string;
  source?: string;
  business_reference?: string | null;
  previous_stock?: string | null;
  new_stock?: string | null;
};

export type AdjustmentStatus = "pending" | "approved" | "rejected";

export type Adjustment = {
  id: string;
  product_sku?: string;
  product_name?: string;
  delta_qty: string;
  reason: string;
  note?: string;
  status: AdjustmentStatus;
  requested_by?: string;
  requested_by_email?: string;
  requester_name?: string;
  reviewed_by?: string;
  reviewed_by_email?: string;
  review_note?: string;
  created_at: string;
};

export type StockTakeStatus = "draft" | "in_progress" | "pending_review" | "completed" | "cancelled";

export type StockTakeLine = {
  id: string;
  product: string;
  product_name?: string;
  product_sku?: string;
  system_qty_snapshot: string;
  counted_qty?: string | null;
  variance_qty: string;
  notes: string;
  counted_by?: string | null;
  counted_by_email?: string | null;
  counted_at?: string | null;
  created_at: string;
  updated_at: string;
};

export type StockTakeSession = {
  id: string;
  title: string;
  notes: string;
  status: StockTakeStatus;
  created_by?: string;
  created_by_email?: string | null;
  completed_by?: string | null;
  completed_by_email?: string | null;
  reviewed_by?: string | null;
  reviewed_by_email?: string | null;
  reviewed_at?: string | null;
  review_note?: string;
  line_count: number;
  counted_line_count: number;
  remaining_line_count: number;
  total_expected_qty: string;
  total_counted_qty: string;
  total_variance_qty: string;
  started_at: string;
  completed_at?: string | null;
  updated_at: string;
  lines?: StockTakeLine[];
};

export type PurchaseOrderStatus = "draft" | "pending_approval" | "rejected" | "ordered" | "partially_received" | "received" | "cancelled";

export type PurchaseOrderLine = {
  id: string;
  product: string;
  product_name?: string;
  product_sku?: string;
  qty_ordered: string;
  qty_received: string;
  remaining_qty: string;
  unit_cost: string;
  item_total: string;
  ordered_unit_cost: string;
  ordered_total: string;
};

export type PurchaseOrderReceiptHistory = {
  id: string;
  product: string;
  product_name: string;
  product_sku: string;
  quantity_received: string;
  actual_unit_cost: string | null;
  actual_total: string | null;
  received_at: string;
  received_by: string;
  received_by_email: string;
  purchase_order_id: string;
  purchase_order_reference: string;
};

export type PurchaseOrder = {
  id: string;
  order_no: string;
  supplier: string;
  supplier_name?: string;
  status: PurchaseOrderStatus;
  expected_at?: string | null;
  notes: string;
  created_by?: string;
  created_by_email?: string | null;
  submitted_at?: string | null;
  approved_by?: string | null;
  approved_by_email?: string | null;
  approved_at?: string | null;
  rejected_by?: string | null;
  rejected_by_email?: string | null;
  rejected_at?: string | null;
  rejection_reason?: string;
  received_at?: string | null;
  cancelled_at?: string | null;
  cancelled_by?: string | null;
  cancelled_by_email?: string | null;
  cancellation_reason?: string;
  created_at: string;
  updated_at: string;
  lines: PurchaseOrderLine[];
  item_count: number;
  total_quantity_ordered: string;
  total_quantity_received: string;
  order_total: string;
  ordered_total: string;
  actual_received_total: string;
  receipt_history: PurchaseOrderReceiptHistory[];
};

export type PaginatedResponse<T> = {
  count: number;
  next: string | null;
  previous: string | null;
  results: T[];
};

// POS
export type CartItem = {
  product_id: string;
  qty: string;
  unit_price: string;
};

export type ProductOption = {
  id: string;
  sku: string;
  name: string;
  selling_price: string;
  avg_cost?: string;
  quantity_on_hand?: string;
  is_active?: boolean;
  requires_serial_number?: boolean;
};

export type SaleStatus = "draft" | "pending_payment" | "paid" | "voided" | "refunded";

export type PaymentMethod = "cash" | "card" | "mobile_money";

// AI
export type AISignalType = "low_stock" | "dead_stock" | "reorder" | "demand_spike" | "stockout_risk";

export type AISignal = {
  product_id: string;
  product__sku: string;
  product__name: string;
  quantity_on_hand: string;
  product__reorder_level?: string;
  signal_type?: AISignalType;
  confidence?: string;
  suggested_qty?: string;
};

// Utility
export function getErrorMessage(err: unknown): string {
  if (err instanceof Error) {
    const message = err.message.trim();
    if (message && !/\b(traceback|exception|stack trace|sql|database error|internal server error|request failed|http \d{3}|at \/|file \/)\b/i.test(message) && message.length <= 300) return message;
  }
  return "Something went wrong. Please try again.";
}
