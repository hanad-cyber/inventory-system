"use client";

import {
  applyDiscountRequest,
  cancelDiscountRequest,
  createDiscountRequest,
  getDiscountRequest,
} from "@/lib/discount-request-api";
import type { DiscountRequest, DiscountRequestCartItem } from "@/lib/discount-request-utils";
import { useCallback, useEffect, useState } from "react";

export const PENDING_REQUEST_POLL_INTERVAL_MS = 3_000;

export function useDiscountRequest() {
  const [discountRequest, setDiscountRequest] = useState<DiscountRequest | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const discountRequestId = discountRequest?.id;
  const discountRequestStatus = discountRequest?.status;

  const refresh = useCallback(async () => {
    if (!discountRequestId) return null;
    const updatedRequest = await getDiscountRequest(discountRequestId);
    setDiscountRequest(updatedRequest);
    return updatedRequest;
  }, [discountRequestId]);

  useEffect(() => {
    if (discountRequestStatus !== "pending") return;
    const interval = window.setInterval(() => {
      void refresh().catch(() => {
        // The next poll can recover from a brief connection failure. The page
        // owns any user-facing connection message.
      });
    }, PENDING_REQUEST_POLL_INTERVAL_MS);
    return () => window.clearInterval(interval);
  }, [discountRequestStatus, refresh]);

  const send = useCallback(async ({ items, requestedDiscount, reason }: {
    items: DiscountRequestCartItem[];
    requestedDiscount: string;
    reason: string;
  }) => {
    setIsSubmitting(true);
    try {
      const createdRequest = await createDiscountRequest({ items, requestedDiscount, reason });
      setDiscountRequest(createdRequest);
      return createdRequest;
    } finally {
      setIsSubmitting(false);
    }
  }, []);

  const cancel = useCallback(async () => {
    if (!discountRequest) return null;
    setIsSubmitting(true);
    try {
      const cancelledRequest = await cancelDiscountRequest(discountRequest.id);
      setDiscountRequest(cancelledRequest);
      return cancelledRequest;
    } finally {
      setIsSubmitting(false);
    }
  }, [discountRequest]);

  const apply = useCallback(async (items: DiscountRequestCartItem[]) => {
    if (!discountRequest) return null;
    setIsSubmitting(true);
    try {
      const appliedRequest = await applyDiscountRequest(discountRequest.id, items);
      setDiscountRequest(appliedRequest);
      return appliedRequest;
    } finally {
      setIsSubmitting(false);
    }
  }, [discountRequest]);

  return {
    discountRequest,
    isSubmitting,
    send,
    cancel,
    apply,
    refresh,
    clear: () => setDiscountRequest(null),
  };
}
