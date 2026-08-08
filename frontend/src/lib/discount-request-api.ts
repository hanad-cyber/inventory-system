import { apiRequest } from "@/lib/api";
import type { DiscountRequest, DiscountRequestCartItem } from "@/lib/discount-request-utils";

export function createDiscountRequest(payload: {
  items: DiscountRequestCartItem[];
  requestedDiscount: string;
  reason: string;
}) {
  return apiRequest<DiscountRequest>("/pos/discount-requests", {
    method: "POST",
    body: {
      items: payload.items,
      requested_discount: payload.requestedDiscount,
      reason: payload.reason,
    },
  });
}

export function getDiscountRequest(requestId: string) {
  return apiRequest<DiscountRequest>(`/pos/discount-requests/${requestId}`);
}

export function cancelDiscountRequest(requestId: string) {
  return apiRequest<DiscountRequest>(`/pos/discount-requests/${requestId}/cancel`, {
    method: "POST",
  });
}

export function applyDiscountRequest(requestId: string, items: DiscountRequestCartItem[]) {
  return apiRequest<DiscountRequest>(`/pos/discount-requests/${requestId}/apply`, {
    method: "POST",
    body: { items },
  });
}
