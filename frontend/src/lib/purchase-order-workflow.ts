import type { PurchaseOrderStatus } from "./types.ts";

export function purchaseOrderSubmitLabel(role: string) {
  return role === "clerk" ? "Submit for Approval" : "Submit & Approve";
}

export function canEditPurchaseOrderDraft({
  role,
  currentUserId,
  createdBy,
  canCreate,
}: {
  role: string;
  currentUserId: string;
  createdBy?: string;
  canCreate: boolean;
}) {
  return canCreate && (role !== "clerk" || currentUserId === createdBy);
}

export function purchaseOrderActionVisibility({
  status,
  canApprove,
  canReceive,
  canCancel,
}: {
  status: PurchaseOrderStatus;
  canApprove: boolean;
  canReceive: boolean;
  canCancel: boolean;
}) {
  return {
    review: status === "pending_approval" && canApprove,
    receive: ["ordered", "partially_received"].includes(status) && canReceive,
    cancel: status === "ordered" && canCancel,
  };
}

export function purchaseOrderReviewPath(orderId: string) {
  return `/inventory/purchase-orders?order=${encodeURIComponent(orderId)}`;
}

export function approvalBadgeCount(orderCount: number) {
  return Math.max(0, orderCount);
}
