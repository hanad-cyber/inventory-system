import { apiRequest } from "@/lib/api";
import type { ReturnExchangeApprovalRequest } from "@/components/cashier/return-exchange/types";

export function getPendingReturnExchangeApprovals() {
  return apiRequest<{ count: number; results: ReturnExchangeApprovalRequest[] }>("/pos/return-exchange-requests/pending-approvals");
}

export function approveReturnExchangeRequest(requestId: string) {
  return apiRequest<ReturnExchangeApprovalRequest>(`/pos/return-exchange-requests/${requestId}/approve`, { method: "POST" });
}

export function rejectReturnExchangeRequest(requestId: string, rejectionReason: string) {
  return apiRequest<ReturnExchangeApprovalRequest>(`/pos/return-exchange-requests/${requestId}/reject`, { method: "POST", body: { rejection_reason: rejectionReason } });
}
