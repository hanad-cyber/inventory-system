"use client";

import { Button, Input, Modal } from "@/components/ui";
import { formatCurrency } from "@/lib/currency";
import {
  discountRequestStatusText,
  validateDiscountRequestInput,
  type DiscountRequest,
} from "@/lib/discount-request-utils";
import { sanitizeNumericInput } from "@/lib/form-validation";
import { useEffect, useMemo, useState } from "react";

type FormErrors = { amount?: string; reason?: string };

type DiscountRequestModalProps = {
  open: boolean;
  onClose: () => void;
  subtotal: number;
  discountRequest: DiscountRequest | null;
  isSubmitting: boolean;
  onSend: (amount: string, reason: string) => Promise<void>;
  onCancelRequest: () => Promise<void>;
  onApply: () => Promise<void>;
  onNewRequest: () => void;
};

export function DiscountRequestModal({
  open,
  onClose,
  subtotal,
  discountRequest,
  isSubmitting,
  onSend,
  onCancelRequest,
  onApply,
  onNewRequest,
}: DiscountRequestModalProps) {
  const [amount, setAmount] = useState("");
  const [reason, setReason] = useState("");
  const [errors, setErrors] = useState<FormErrors>({});

  useEffect(() => {
    if (!discountRequest) {
      setAmount("");
      setReason("");
      setErrors({});
    }
  }, [discountRequest]);

  const requestedAmount = Number(amount);
  const finalTotal = useMemo(
    () => Math.max(0, subtotal - (Number.isFinite(requestedAmount) ? requestedAmount : 0)),
    [requestedAmount, subtotal],
  );

  async function submitRequest() {
    const validation = validateDiscountRequestInput({ cartTotal: subtotal, amount, reason });
    if (validation.cart || validation.amount || validation.reason) {
      setErrors({ amount: validation.amount, reason: validation.reason });
      return;
    }
    setErrors({});
    await onSend(amount, reason.trim());
  }

  const isForm = !discountRequest;
  const requestStatus = discountRequest?.status;
  const footer = isForm ? (
    <div className="flex w-full gap-2">
      <Button type="button" variant="ghost" className="flex-1" onClick={onClose} disabled={isSubmitting}>
        Cancel
      </Button>
      <Button type="button" variant="success" className="flex-1" onClick={() => void submitRequest()} loading={isSubmitting}>
        Send Request
      </Button>
    </div>
  ) : requestStatus === "pending" ? (
    <div className="flex w-full gap-2">
      <Button type="button" variant="ghost" className="flex-1" onClick={onClose} disabled={isSubmitting}>
        Close
      </Button>
      <Button type="button" variant="danger" className="flex-1" onClick={() => void onCancelRequest()} loading={isSubmitting}>
        Cancel request
      </Button>
    </div>
  ) : requestStatus === "approved" ? (
    <div className="flex w-full gap-2">
      <Button type="button" variant="ghost" className="flex-1" onClick={onClose} disabled={isSubmitting}>
        Close
      </Button>
      <Button type="button" variant="success" className="flex-1" onClick={() => void onApply()} loading={isSubmitting}>
        Apply Discount
      </Button>
    </div>
  ) : (
    <div className="flex w-full gap-2">
      <Button type="button" variant="ghost" className="flex-1" onClick={onClose}>
        Close
      </Button>
      {requestStatus !== "applied" && (
        <Button type="button" variant="primary" className="flex-1" onClick={onNewRequest}>
          Send new request
        </Button>
      )}
    </div>
  );

  return (
    <Modal open={open} onClose={onClose} title="Request Discount" subtitle="Request approval for this exact cart." size="sm" footer={footer}>
      {isForm ? (
        <div className="space-y-4">
          <p className="rounded-xl border border-[var(--primary-200)] bg-[var(--primary-50)] px-3 py-2.5 text-sm font-semibold text-[var(--primary-800)]">
            Current cart: {formatCurrency(subtotal)}
          </p>
          <Input
            label="Discount amount ($)"
            placeholder="0.00"
            value={amount}
            inputMode="decimal"
            autoFocus
            className="font-mono"
            error={errors.amount}
            onChange={(event) => setAmount(sanitizeNumericInput(event.target.value, { allowDecimal: true }))}
          />
          <Input
            label="Reason"
            placeholder="Why is this discount needed?"
            value={reason}
            error={errors.reason}
            onChange={(event) => setReason(event.target.value)}
          />
          <div className="rounded-xl border border-[var(--border-subtle)] bg-[var(--surface-ground)] px-3 py-2.5 text-sm">
            <div className="flex justify-between"><span>Requested discount</span><span className="font-mono font-bold">{formatCurrency(Number.isFinite(requestedAmount) ? requestedAmount : 0)}</span></div>
            <div className="mt-1 flex justify-between"><span>Final total if approved</span><span className="font-mono font-bold">{formatCurrency(finalTotal)}</span></div>
          </div>
        </div>
      ) : (
        <div className="space-y-3 text-sm">
          <div className="rounded-xl border border-[var(--border-subtle)] bg-[var(--surface-ground)] px-3 py-3">
            <p className="font-semibold text-[var(--text-primary)]">{discountRequestStatusText(discountRequest.status)}</p>
            <p className="mt-2 flex justify-between text-[var(--text-secondary)]"><span>Requested discount</span><span className="font-mono font-bold">{formatCurrency(Number(discountRequest.requested_discount))}</span></p>
            <p className="mt-1 flex justify-between text-[var(--text-secondary)]"><span>Final total</span><span className="font-mono font-bold">{formatCurrency(Number(discountRequest.final_total))}</span></p>
          </div>
          {discountRequest.status === "approved" && discountRequest.reviewed_by_name && (
            <p className="text-[var(--text-secondary)]">Approved by: <span className="font-semibold text-[var(--text-primary)]">{discountRequest.reviewed_by_name}</span></p>
          )}
          {discountRequest.status === "rejected" && discountRequest.rejection_reason && (
            <p className="text-[var(--danger-700)]">Reason: {discountRequest.rejection_reason}</p>
          )}
        </div>
      )}
    </Modal>
  );
}
