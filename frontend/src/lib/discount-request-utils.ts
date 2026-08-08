export type DiscountRequestStatus = "pending" | "approved" | "rejected" | "expired" | "cancelled" | "applied";

export type DiscountRequest = {
  id: string;
  cart_subtotal: string;
  requested_discount: string;
  final_total: string;
  reason: string;
  status: DiscountRequestStatus;
  requested_at: string;
  expires_at: string;
  reviewed_by_name: string;
  reviewed_at: string | null;
  rejection_reason: string;
  applied_at: string | null;
};

export type DiscountRequestCartItem = {
  product_id: string;
  qty: string;
  serial_numbers?: string[];
};

export function isDiscountRequestCartLocked(discountRequest: DiscountRequest | null): boolean {
  return Boolean(discountRequest && ["pending", "approved", "applied"].includes(discountRequest.status));
}

export function isDiscountApplied(discountRequest: DiscountRequest | null): boolean {
  return discountRequest?.status === "applied";
}

export function discountRequestStatusText(status: DiscountRequestStatus): string {
  switch (status) {
    case "pending":
      return "Waiting for manager approval";
    case "approved":
      return "Discount approved";
    case "rejected":
      return "Discount rejected";
    case "expired":
      return "Approval expired. Send a new discount request.";
    case "cancelled":
      return "Request cancelled";
    case "applied":
      return "Discount approved and applied";
  }
}

export function validateDiscountRequestInput({
  cartTotal,
  amount,
  reason,
}: {
  cartTotal: number;
  amount: string;
  reason: string;
}): { amount?: string; reason?: string; cart?: string } {
  if (!Number.isFinite(cartTotal) || cartTotal <= 0) {
    return { cart: "Cart is empty." };
  }
  if (!amount.trim()) {
    return { amount: "Discount amount is required." };
  }
  const parsedAmount = Number(amount);
  if (!Number.isFinite(parsedAmount) || parsedAmount <= 0) {
    return { amount: "Discount must be greater than zero." };
  }
  if (parsedAmount > cartTotal) {
    return { amount: "Discount cannot exceed the cart total." };
  }
  if (!reason.trim()) {
    return { reason: "Reason is required." };
  }
  return {};
}
