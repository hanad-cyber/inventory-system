import type { Movement } from "./types.ts";

export const STOCK_IN_REASONS = [
  "Opening Stock",
  "Stock Count Correction",
  "Recovered Stock",
  "Previous Error Correction",
  "Other",
] as const;

export const STOCK_OUT_REASONS = [
  "Damaged",
  "Expired",
  "Lost",
  "Internal Use",
  "Stock Count Correction",
  "Previous Error Correction",
  "Other",
] as const;

export function cleanNumber(value: string | number | null | undefined) {
  const number = Number(value ?? 0);
  return !Number.isFinite(number) || Object.is(number, -0) ? 0 : number;
}

export function formatQuantity(value: string | number | null | undefined) {
  return cleanNumber(value).toLocaleString(undefined, { maximumFractionDigits: 2 });
}

export function stockPreview(current: string | number | undefined, quantity: string, direction: "in" | "out") {
  const currentStock = cleanNumber(current);
  const entered = Math.max(0, cleanNumber(quantity));
  const change = direction === "in" ? entered : -entered;
  return { currentStock, change, newStock: cleanNumber(currentStock + change) };
}

export function movementLabel(movement: Pick<Movement, "movement_label" | "type" | "reference_type" | "qty_delta">) {
  if (movement.movement_label) return movement.movement_label;
  if (movement.reference_type === "purchase_order") return "Purchase";
  if (movement.reference_type === "exchange_sale") return "Exchange Sale";
  if (movement.reference_type === "return") return "Customer Return";
  if (movement.type === "sale") return "Sale";
  if (movement.type === "return") return "Customer Return";
  if (movement.reference_type === "stock_take") return "Stock Take";
  return cleanNumber(movement.qty_delta) < 0 ? "Manual Adjustment Out" : "Manual Adjustment In";
}

export function movementReference(movement: Pick<Movement, "reference_note" | "business_reference">) {
  return movement.reference_note?.trim() || movement.business_reference?.trim() || "";
}

export function validateManualMovement(input: {
  direction: "in" | "out";
  productId: string;
  quantity: string;
  available: string | number | undefined;
  reason: string;
  otherExplanation: string;
  unitCost?: string;
}) {
  if (!input.productId) return "Please select a product first.";
  const quantity = cleanNumber(input.quantity);
  if (quantity <= 0) return "Quantity must be greater than 0.";
  if (!input.reason) return "Reason is required.";
  if (input.reason === "Other" && !input.otherExplanation.trim()) return "Explain the Other reason.";
  if (input.direction === "out" && quantity > cleanNumber(input.available)) return "Quantity cannot exceed available stock.";
  if (input.direction === "in" && cleanNumber(input.unitCost) <= 0) return "Unit cost must be greater than 0.";
  return null;
}

export function submittedReason(reason: string, explanation: string) {
  return reason === "Other" ? `Other: ${explanation.trim()}` : reason;
}

export function showsUnitCost(direction: "in" | "out") {
  return direction === "in";
}
