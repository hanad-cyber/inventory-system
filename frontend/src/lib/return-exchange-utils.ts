export type ReturnEligibility = "open" | "last_day" | "closed";
export type CashierReturnCondition = "sellable" | "opened_sellable" | "damaged";

export const CASHIER_RETURN_CONDITIONS: Array<{ value: CashierReturnCondition; label: string; description: string }> = [
  { value: "sellable", label: "Unopened / resellable as new", description: "Returns to normal sellable inventory. Normally no manager review is needed." },
  { value: "opened_sellable", label: "Opened / resellable", description: "Opened or tested, working, and suitable for resale. It returns to sellable inventory." },
  { value: "damaged", label: "Faulty / damaged / not resellable", description: "Does not return to sellable inventory and always requires manager approval." },
];

const DAY_MS = 24 * 60 * 60 * 1000;

export function returnDeadline(saleDate: string | Date): Date {
  const deadline = new Date(saleDate);
  deadline.setDate(deadline.getDate() + 7);
  return deadline;
}

export function returnEligibility(saleDate: string | Date, now = new Date()): { status: ReturnEligibility; daysRemaining: number; deadline: Date } {
  const deadline = returnDeadline(saleDate);
  // The policy is seven calendar days, not seven 24-hour periods. A customer
  // may return an item for the whole deadline date, until the next local day.
  const deadlineDay = new Date(deadline.getFullYear(), deadline.getMonth(), deadline.getDate());
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const daysRemaining = Math.round((deadlineDay.getTime() - today.getTime()) / DAY_MS);
  return {
    deadline,
    daysRemaining,
    status: daysRemaining < 0 ? "closed" : daysRemaining === 0 ? "last_day" : "open",
  };
}

export function returnableQuantity(sold: string | number, alreadyReturned: string | number): number {
  return Math.max(0, Number(sold || 0) - Number(alreadyReturned || 0));
}

export function exchangeDifference(returnCredit: string | number, replacementTotal: string | number): number {
  return Number(replacementTotal || 0) - Number(returnCredit || 0);
}

export function requiresReturnApproval(input: {
  eligibility: ReturnEligibility;
  receiptConfirmed: boolean;
  condition: string;
}): boolean {
  return input.eligibility === "closed"
    || !input.receiptConfirmed
    || input.condition === "damaged";
}

export function approvalReasons(input: { eligibility: ReturnEligibility; receiptConfirmed: boolean; condition: CashierReturnCondition }): string[] {
  const reasons: string[] = [];
  if (input.eligibility === "closed") reasons.push("Return period has expired");
  if (!input.receiptConfirmed) reasons.push("Original receipt was not presented");
  if (input.condition === "damaged") reasons.push("Product is faulty, damaged, or not resellable");
  return reasons;
}

export function approvalNoteRequired(input: { eligibility: ReturnEligibility; receiptConfirmed: boolean }): boolean {
  return input.eligibility === "closed" || !input.receiptConfirmed;
}

export function conditionLabel(condition: CashierReturnCondition): string {
  return CASHIER_RETURN_CONDITIONS.find((option) => option.value === condition)?.label ?? "Good condition";
}
