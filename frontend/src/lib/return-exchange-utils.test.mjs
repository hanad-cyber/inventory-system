import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";

import { approvalReasons, CASHIER_RETURN_CONDITIONS, exchangeDifference, requiresReturnApproval, returnEligibility, returnableQuantity } from "./return-exchange-utils.ts";

test("return eligibility distinguishes open, final, and closed calendar days", () => {
  assert.equal(returnEligibility("2026-08-01T10:00:00Z", new Date("2026-08-05T10:00:00Z")).status, "open");
  assert.equal(returnEligibility("2026-08-01T10:00:00Z", new Date("2026-08-08T16:00:00Z")).status, "last_day");
  assert.equal(returnEligibility("2026-08-01T10:00:00Z", new Date("2026-08-09T00:01:00Z")).status, "closed");
});

test("returnable quantity never permits a second return above the sold quantity", () => {
  assert.equal(returnableQuantity(2, 1), 1);
  assert.equal(returnableQuantity(2, 2), 0);
  assert.equal(returnableQuantity(2, 3), 0);
});

test("exchange difference represents payment due or a refund", () => {
  assert.equal(exchangeDifference(900, 1300), 400);
  assert.equal(exchangeDifference(900, 700), -200);
});

test("only policy exceptions require manager approval, not high values", () => {
  assert.equal(requiresReturnApproval({ eligibility: "open", receiptConfirmed: true, condition: "sellable" }), false);
  assert.equal(requiresReturnApproval({ eligibility: "closed", receiptConfirmed: true, condition: "sellable" }), true);
  assert.equal(requiresReturnApproval({ eligibility: "open", receiptConfirmed: false, condition: "sellable" }), true);
  assert.equal(requiresReturnApproval({ eligibility: "open", receiptConfirmed: true, condition: "damaged" }), true);
});

test("cashier condition labels remain simple while preserving safe internal values", () => {
  assert.deepEqual(CASHIER_RETURN_CONDITIONS.map((option) => option.label), ["Unopened / resellable as new", "Opened / resellable", "Faulty / damaged / not resellable"]);
  assert.deepEqual(approvalReasons({ eligibility: "open", receiptConfirmed: true, condition: "opened_sellable" }), []);
  assert.deepEqual(approvalReasons({ eligibility: "closed", receiptConfirmed: false, condition: "damaged" }), ["Return period has expired", "Original receipt was not presented", "Product is faulty, damaged, or not resellable"]);
});

test("return exchange supports searchable multiple replacements without a manager PIN", () => {
  const modal = fs.readFileSync(path.resolve("src/components/cashier/return-exchange/ReturnExchangeModal.tsx"), "utf8");
  const hook = fs.readFileSync(path.resolve("src/hooks/use-return-exchange.ts"), "utf8");
  assert.match(modal, /Search product name or SKU/);
  assert.match(modal, /Replacement items total/);
  assert.match(modal, /changeReplacementQuantity/);
  assert.equal(modal.includes("Manager PIN"), false);
  assert.match(hook, /POLL_INTERVAL_MS = 3_000/);
  assert.match(hook, /replacementItems/);
  assert.match(hook, /getReturnExchangeApprovalRequest/);
});
