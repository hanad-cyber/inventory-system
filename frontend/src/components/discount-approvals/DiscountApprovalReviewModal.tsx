"use client";

import { Button, Input, Modal } from "@/components/ui";
import { formatCurrency } from "@/lib/currency";
import type { DiscountApprovalRequest } from "@/lib/discount-approval-api";
import { useState } from "react";

type DiscountApprovalReviewModalProps = {
  discountRequest: DiscountApprovalRequest | null;
  onClose: () => void;
  onApprove: () => Promise<void>;
  onReject: (reason: string) => Promise<void>;
  isReviewing: boolean;
};

export function DiscountApprovalReviewModal({
  discountRequest,
  onClose,
  onApprove,
  onReject,
  isReviewing,
}: DiscountApprovalReviewModalProps) {
  const [rejectionReason, setRejectionReason] = useState("");

  return (
    <Modal
      open={Boolean(discountRequest)}
      onClose={onClose}
      title="Review Discount Request"
      subtitle="Approve or reject this cashier request."
      size="sm"
      footer={
        <div className="flex w-full gap-2">
          <Button type="button" variant="ghost" className="flex-1" onClick={onClose} disabled={isReviewing}>Cancel</Button>
          <Button type="button" variant="danger" className="flex-1" onClick={() => void onReject(rejectionReason)} loading={isReviewing}>Reject</Button>
          <Button type="button" variant="success" className="flex-1" onClick={() => void onApprove()} loading={isReviewing}>Approve</Button>
        </div>
      }
    >
      {discountRequest && (
        <div className="space-y-4 text-sm">
          <div className="rounded-xl border border-[var(--border-subtle)] bg-[var(--surface-ground)] px-3 py-3">
            <div className="flex justify-between gap-3"><span className="text-[var(--text-secondary)]">Cashier</span><span className="font-semibold text-right text-[var(--text-primary)]">{discountRequest.cashier_name}</span></div>
            <div className="mt-2 flex justify-between gap-3"><span className="text-[var(--text-secondary)]">Cart total</span><span className="font-mono font-bold text-[var(--text-primary)]">{formatCurrency(Number(discountRequest.cart_subtotal))}</span></div>
            <div className="mt-1 flex justify-between gap-3"><span className="text-[var(--text-secondary)]">Requested discount</span><span className="font-mono font-bold text-[var(--text-primary)]">{formatCurrency(Number(discountRequest.requested_discount))}</span></div>
            <div className="mt-1 flex justify-between gap-3"><span className="text-[var(--text-secondary)]">Final total</span><span className="font-mono font-bold text-[var(--text-primary)]">{formatCurrency(Number(discountRequest.final_total))}</span></div>
          </div>
          <div><p className="text-xs font-bold uppercase tracking-wider text-[var(--text-tertiary)]">Reason</p><p className="mt-1 text-[var(--text-primary)]">{discountRequest.reason}</p></div>
          <p className="text-xs text-[var(--text-tertiary)]">Requested: {new Date(discountRequest.requested_at).toLocaleString()}</p>
          <Input label="Rejection reason (optional)" placeholder="Explain why this cannot be approved" value={rejectionReason} onChange={(event) => setRejectionReason(event.target.value)} />
        </div>
      )}
    </Modal>
  );
}
