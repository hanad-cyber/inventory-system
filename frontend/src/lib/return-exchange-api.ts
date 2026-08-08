import { apiRequest } from "@/lib/api";
import type { ExchangeResponse, OriginalSale, ReturnCondition, ReturnExchangeApprovalRequest } from "@/components/cashier/return-exchange/types";

export function searchOriginalSales(query: string) {
  return apiRequest<{ results: OriginalSale[] }>(`/pos/sales/search?q=${encodeURIComponent(query)}`);
}

export function submitReturnExchange(input: {
  saleId: string;
  reason: string;
  condition: ReturnCondition;
  receiptConfirmed: boolean;
  saleItemId: string;
  quantity: string;
  replacementItems: Array<{ id: string; qty: string; sellingPrice: string }>;
  idempotencyKey: string;
}) {
  return apiRequest<ExchangeResponse>("/pos/exchanges", {
    method: "POST",
    headers: { "X-Idempotency-Key": input.idempotencyKey },
    body: {
      sale_id: input.saleId,
      reason: input.reason,
      condition: input.condition,
      receipt_confirmed: input.receiptConfirmed,
      items: [{ sale_item_id: input.saleItemId, qty: input.quantity }],
      replacement_items: input.replacementItems.map((item) => ({ product_id: item.id, qty: item.qty, unit_price: item.sellingPrice })),
    },
  });
}

export function requestReturnExchangeApproval(input: Omit<Parameters<typeof submitReturnExchange>[0], "idempotencyKey">) {
  return apiRequest<ReturnExchangeApprovalRequest>("/pos/return-exchange-requests", {
    method: "POST",
    body: {
      sale_id: input.saleId,
      reason: input.reason,
      condition: input.condition,
      receipt_confirmed: input.receiptConfirmed,
      items: [{ sale_item_id: input.saleItemId, qty: input.quantity }],
      replacement_items: input.replacementItems.map((item) => ({ product_id: item.id, qty: item.qty, unit_price: item.sellingPrice })),
    },
  });
}

export function getReturnExchangeApprovalRequest(requestId: string) {
  return apiRequest<ReturnExchangeApprovalRequest>(`/pos/return-exchange-requests/${requestId}`);
}

export function completeReturnExchangeApprovalRequest(requestId: string, idempotencyKey: string) {
  return apiRequest<ExchangeResponse>(`/pos/return-exchange-requests/${requestId}/complete`, {
    method: "POST",
    headers: { "X-Idempotency-Key": idempotencyKey },
  });
}
