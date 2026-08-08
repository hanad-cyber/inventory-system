import { apiRequest } from "@/lib/api";
import type { DiscountRequest } from "@/lib/discount-request-utils";

export type DiscountApprovalRequest = DiscountRequest & {
  cashier_name: string;
  cashier_email: string;
};

export type DiscountApprovalQueue = {
  count: number;
  results: DiscountApprovalRequest[];
};

export function getPendingDiscountApprovals() {
  return apiRequest<DiscountApprovalQueue>("/pos/discount-requests/pending-approvals");
}

export function approveDiscountRequest(requestId: string) {
  return discountApprovalRequest(`/pos/discount-requests/${requestId}/approve`, { method: "POST" });
}

export function rejectDiscountRequest(requestId: string, rejectionReason: string) {
  return discountApprovalRequest(`/pos/discount-requests/${requestId}/reject`, {
    method: "POST",
    body: { rejection_reason: rejectionReason },
  });
}

async function discountApprovalRequest(path: string, options: { method: "POST"; body?: unknown }) {
  try {
    return await apiRequest<DiscountApprovalRequest>(path, options);
  } catch (error) {
    const message = error instanceof Error ? error.message : "";
    if (/^request failed \(5\d\d\)$/i.test(message)) {
      throw new Error("Discount approval failed. Please try again.");
    }
    throw error;
  }
}
