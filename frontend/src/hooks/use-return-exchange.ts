"use client";

import { useCallback, useEffect, useMemo, useState } from "react";

import type { CashierProduct, OriginalSale, ReplacementItem, ReturnCondition, ReturnExchangeApprovalRequest, ReturnExchangeErrors } from "@/components/cashier/return-exchange/types";
import { completeReturnExchangeApprovalRequest, getReturnExchangeApprovalRequest, requestReturnExchangeApproval, searchOriginalSales, submitReturnExchange } from "@/lib/return-exchange-api";
import { approvalReasons, exchangeDifference, requiresReturnApproval, returnEligibility, returnableQuantity } from "@/lib/return-exchange-utils";

const POLL_INTERVAL_MS = 3_000;
const emptyErrors: ReturnExchangeErrors = {};

function idempotencyKey() {
  return typeof crypto !== "undefined" && crypto.randomUUID ? crypto.randomUUID() : `exchange-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

export function useReturnExchange({ open, products, onCompleted }: { open: boolean; products: CashierProduct[]; onCompleted: () => void }) {
  const [query, setQuery] = useState("");
  const [suggestions, setSuggestions] = useState<OriginalSale[]>([]);
  const [originalSale, setOriginalSale] = useState<OriginalSale | null>(null);
  const [returnedItemId, setReturnedItemId] = useState("");
  const [quantity, setQuantity] = useState("1");
  const [condition, setCondition] = useState<ReturnCondition>("sellable");
  const [receiptConfirmed, setReceiptConfirmed] = useState(true);
  const [replacementItems, setReplacementItems] = useState<ReplacementItem[]>([]);
  const [replacementQuery, setReplacementQuery] = useState("");
  const [reason, setReason] = useState("");
  const [approvalRequest, setApprovalRequest] = useState<ReturnExchangeApprovalRequest | null>(null);
  const [errors, setErrors] = useState<ReturnExchangeErrors>(emptyErrors);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [requestError, setRequestError] = useState("");

  const reset = useCallback(() => {
    setQuery(""); setSuggestions([]); setOriginalSale(null); setReturnedItemId(""); setQuantity("1");
    setCondition("sellable"); setReceiptConfirmed(true); setReplacementItems([]); setReplacementQuery("");
    setReason(""); setApprovalRequest(null); setErrors(emptyErrors); setRequestError("");
  }, []);

  useEffect(() => { if (!open) reset(); }, [open, reset]);
  useEffect(() => {
    const value = query.trim();
    if (!open || value.length < 2 || originalSale) { setSuggestions([]); return; }
    const timer = window.setTimeout(async () => {
      try { setSuggestions((await searchOriginalSales(value)).results); } catch { setSuggestions([]); }
    }, 300);
    return () => window.clearTimeout(timer);
  }, [open, originalSale, query]);

  const refreshApproval = useCallback(async () => {
    if (!approvalRequest) return null;
    const updated = await getReturnExchangeApprovalRequest(approvalRequest.id);
    setApprovalRequest(updated);
    return updated;
  }, [approvalRequest]);

  useEffect(() => {
    if (approvalRequest?.status !== "pending") return;
    const timer = window.setInterval(() => { void refreshApproval().catch(() => {}); }, POLL_INTERVAL_MS);
    return () => window.clearInterval(timer);
  }, [approvalRequest?.status, refreshApproval]);

  const returnedItem = useMemo(() => originalSale?.items.find((item) => item.id === returnedItemId), [originalSale, returnedItemId]);
  const availableQuantity = returnedItem ? returnableQuantity(returnedItem.qty, returnedItem.returned_quantity ?? 0) : 0;
  const effectiveQuantity = availableQuantity === 1 ? 1 : Number(quantity || 0);
  const selectedReplacements = useMemo(() => replacementItems.map((item) => ({ ...item, product: products.find((product) => product.id === item.productId) })).filter((item): item is ReplacementItem & { product: CashierProduct } => Boolean(item.product)), [products, replacementItems]);
  const replacementTotal = selectedReplacements.reduce((total, item) => total + Number(item.product.selling_price) * Number(item.qty), 0);
  const returnCredit = returnedItem && originalSale?.subtotal && Number(originalSale.subtotal) > 0 ? Number(returnedItem.unit_price) * effectiveQuantity * (Number(originalSale.total) / Number(originalSale.subtotal)) : 0;
  const balance = exchangeDifference(returnCredit, replacementTotal);
  const eligibility = originalSale ? returnEligibility(originalSale.created_at) : null;
  const approvalRequired = eligibility ? requiresReturnApproval({ eligibility: eligibility.status, receiptConfirmed, condition }) : false;
  const approvalReasonsList = eligibility ? approvalReasons({ eligibility: eligibility.status, receiptConfirmed, condition }) : [];
  const availableReplacementProducts = useMemo(() => {
    const needle = replacementQuery.trim().toLowerCase();
    return products.filter((product) => Number(product.quantity_on_hand ?? 0) > 0 && product.is_active !== false && (!needle || product.name.toLowerCase().includes(needle) || product.sku.toLowerCase().includes(needle))).slice(0, 8);
  }, [products, replacementQuery]);

  const selectSale = useCallback((sale: OriginalSale) => {
    const first = sale.items.find((item) => Number(item.returnable_quantity ?? item.qty) > 0);
    setQuery(sale.receipt_no); setSuggestions([]); setOriginalSale(sale); setReturnedItemId(first?.id ?? ""); setQuantity("1");
    setCondition("sellable"); setReceiptConfirmed(true); setReplacementItems([]); setReason(""); setApprovalRequest(null); setErrors(emptyErrors); setRequestError("");
  }, []);
  const selectReturnedItem = useCallback((id: string) => { setReturnedItemId(id); setQuantity("1"); setErrors((current) => ({ ...current, returnedItem: undefined, quantity: undefined })); }, []);
  const addReplacement = useCallback((productId: string) => { setReplacementItems((items) => items.some((item) => item.productId === productId) ? items.map((item) => item.productId === productId ? { ...item, qty: String(Number(item.qty) + 1) } : item) : [...items, { productId, qty: "1" }]); setReplacementQuery(""); }, []);
  const changeReplacementQuantity = useCallback((productId: string, change: number) => setReplacementItems((items) => items.flatMap((item) => item.productId !== productId ? [item] : Number(item.qty) + change <= 0 ? [] : [{ ...item, qty: String(Number(item.qty) + change) }])), []);

  const buildPayload = useCallback(() => originalSale && returnedItem ? ({
    saleId: originalSale.id, reason: reason.trim(), condition, receiptConfirmed, saleItemId: returnedItem.id,
    quantity: String(effectiveQuantity), replacementItems: selectedReplacements.map((item) => ({ id: item.product.id, qty: item.qty, sellingPrice: item.product.selling_price })),
  }) : null, [condition, effectiveQuantity, originalSale, reason, receiptConfirmed, returnedItem, selectedReplacements]);

  const validate = useCallback(() => {
    const next: ReturnExchangeErrors = {};
    if (!originalSale) next.search = "Select the original sale.";
    if (!returnedItem) next.returnedItem = "Select the item being returned.";
    if (effectiveQuantity < 1 || effectiveQuantity > availableQuantity) next.quantity = "Enter an available return quantity.";
    if (!reason.trim()) next.reason = "Return reason is required.";
    setErrors(next); return Object.keys(next).length === 0;
  }, [availableQuantity, effectiveQuantity, originalSale, reason, returnedItem]);

  const submit = useCallback(async (mode: "request" | "complete") => {
    if (!validate()) return null;
    const payload = buildPayload(); if (!payload || !originalSale || !returnedItem) return null;
    setIsSubmitting(true); setRequestError("");
    try {
      if (mode === "request") {
        const request = await requestReturnExchangeApproval(payload);
        setApprovalRequest(request);
        return { kind: "requested" as const, request };
      }
      const response = approvalRequest?.status === "approved"
        ? await completeReturnExchangeApprovalRequest(approvalRequest.id, idempotencyKey())
        : await submitReturnExchange({ ...payload, idempotencyKey: idempotencyKey() });
      onCompleted();
      return { kind: "completed" as const, response, sale: originalSale, returnedItem, returnedQuantity: effectiveQuantity, replacements: selectedReplacements, balance, condition, approved: Boolean(approvalRequest?.reviewed_by_name) };
    } catch (error) { setRequestError(error instanceof Error ? error.message : "Could not complete the return or exchange."); return null; }
    finally { setIsSubmitting(false); }
  }, [approvalRequest, balance, buildPayload, condition, effectiveQuantity, onCompleted, originalSale, returnedItem, selectedReplacements, validate]);

  return { query, suggestions, originalSale, returnedItem, availableQuantity, quantity, condition, receiptConfirmed, replacementItems: selectedReplacements, replacementQuery, availableReplacementProducts, reason, approvalRequest, errors, requestError, isSubmitting, eligibility, returnCredit, replacementTotal, balance, effectiveQuantity, approvalRequired, approvalReasons: approvalReasonsList, reset, setQuery, selectSale, selectReturnedItem, setQuantity, setCondition, setReceiptConfirmed, setReplacementQuery, addReplacement, changeReplacementQuantity, setReason, refreshApproval, submit };
}
