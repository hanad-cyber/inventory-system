import test from "node:test";
import assert from "node:assert/strict";
import {
  cleanNumber,
  formatQuantity,
  movementLabel,
  movementReference,
  stockPreview,
  submittedReason,
  showsUnitCost,
  validateManualMovement,
} from "./movement-utils.ts";

test("negative zero displays as zero and units out magnitude stays positive", () => {
  assert.equal(formatQuantity(-0), "0");
  assert.equal(cleanNumber(Math.abs(-3)), 3);
});

test("stock previews calculate inbound and outbound quantities", () => {
  assert.deepEqual(stockPreview("14", "2", "in"), { currentStock: 14, change: 2, newStock: 16 });
  assert.deepEqual(stockPreview("14", "2", "out"), { currentStock: 14, change: -2, newStock: 12 });
});

test("unit cost is shown only for manual stock in", () => {
  assert.equal(showsUnitCost("in"), true);
  assert.equal(showsUnitCost("out"), false);
});

test("manual stock out cannot exceed available stock", () => {
  assert.equal(validateManualMovement({ direction: "out", productId: "p", quantity: "15", available: "14", reason: "Damaged", otherExplanation: "" }), "Quantity cannot exceed available stock.");
});

test("reason is required and Other requires an explanation", () => {
  assert.equal(validateManualMovement({ direction: "out", productId: "p", quantity: "1", available: "14", reason: "", otherExplanation: "" }), "Reason is required.");
  assert.equal(validateManualMovement({ direction: "out", productId: "p", quantity: "1", available: "14", reason: "Other", otherExplanation: "" }), "Explain the Other reason.");
  assert.equal(submittedReason("Other", "Packaging failure"), "Other: Packaging failure");
});

test("movement labels preserve business events", () => {
  assert.equal(movementLabel({ type: "purchase", reference_type: "purchase_order", qty_delta: "10" }), "Purchase");
  assert.equal(movementLabel({ type: "sale", reference_type: "sale", qty_delta: "-3" }), "Sale");
  assert.equal(movementLabel({ type: "return", reference_type: "return", qty_delta: "1" }), "Customer Return");
  assert.equal(movementLabel({ type: "sale", reference_type: "exchange_sale", qty_delta: "-1" }), "Exchange Sale");
  assert.equal(movementLabel({ type: "purchase", reference_type: "purchase", qty_delta: "1" }), "Manual Adjustment In");
  assert.equal(movementLabel({ type: "issue", reference_type: "issue", qty_delta: "-1" }), "Manual Adjustment Out");
});

test("manual reference is preferred over a linked business reference", () => {
  assert.equal(movementReference({ reference_note: "Count sheet 7", business_reference: "PO-1" }), "Count sheet 7");
});
