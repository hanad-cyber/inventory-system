export type ReturnCondition = "sellable" | "opened_sellable" | "damaged";
export type ReturnExchangeRequestStatus = "pending" | "approved" | "rejected" | "completed";

export type CashierProduct = {
  id: string;
  sku: string;
  name: string;
  selling_price: string;
  quantity_on_hand?: string;
  is_active?: boolean;
};

export type OriginalSaleItem = {
  id: string;
  product_name: string;
  product_sku: string;
  qty: string;
  unit_price: string;
  line_total: string;
  returned_quantity?: string;
  returnable_quantity?: string;
};

export type OriginalSale = {
  id: string;
  receipt_no: string;
  subtotal: string;
  total: string;
  customer_phone?: string;
  masked_customer_phone?: string;
  created_at: string;
  return_deadline?: string;
  return_status?: "returnable" | "partially_returned" | "fully_returned";
  items: OriginalSaleItem[];
};

export type ExchangeResponse = {
  return: {
    id: string;
    customer_difference: string;
    refund_total: string;
    approved_by?: string | null;
  };
  replacement_sale: OriginalSale | null;
};

export type ReplacementItem = { productId: string; qty: string };

export type ReturnExchangeApprovalRequest = {
  id: string;
  receipt_no: string;
  customer_phone: string;
  cashier_name: string;
  reason: string;
  condition: ReturnCondition;
  returned_items: Array<{ sale_item_id: string; qty: string; product_name: string; product_sku: string; line_credit: string }>;
  replacement_items: Array<{ product_id: string; qty: string; product_name: string; product_sku: string; unit_price: string }>;
  return_credit: string;
  replacement_total: string;
  customer_difference: string;
  status: ReturnExchangeRequestStatus;
  reviewed_by_name: string;
  reviewed_at: string | null;
  rejection_reason: string;
  requested_at: string;
};

export type ReturnExchangeErrors = Partial<Record<"search" | "returnedItem" | "quantity" | "reason", string>>;
