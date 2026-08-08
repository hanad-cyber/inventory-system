import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";

import {
  discountRequestStatusText,
  isDiscountApplied,
  isDiscountRequestCartLocked,
  validateDiscountRequestInput,
} from "./discount-request-utils.ts";

const request = (status) => ({ status });

test("cashier discount form has no manager credential fields", () => {
  const source = fs.readFileSync(
    path.resolve("src/components/cashier/discount/DiscountRequestModal.tsx"),
    "utf8",
  );
  assert.equal(source.includes("Manager email"), false);
  assert.equal(source.includes("Manager approval PIN"), false);
  assert.equal(source.includes("Approve Discount"), false);
  assert.match(source, /Send Request/);
});

test("discount request validation gives clear cashier messages", () => {
  assert.deepEqual(validateDiscountRequestInput({ cartTotal: 0, amount: "5", reason: "Display item" }), { cart: "Cart is empty." });
  assert.deepEqual(validateDiscountRequestInput({ cartTotal: 20, amount: "", reason: "Display item" }), { amount: "Discount amount is required." });
  assert.deepEqual(validateDiscountRequestInput({ cartTotal: 20, amount: "0", reason: "Display item" }), { amount: "Discount must be greater than zero." });
  assert.deepEqual(validateDiscountRequestInput({ cartTotal: 20, amount: "21", reason: "Display item" }), { amount: "Discount cannot exceed the cart total." });
  assert.deepEqual(validateDiscountRequestInput({ cartTotal: 20, amount: "5", reason: " " }), { reason: "Reason is required." });
});

test("only active pending, approved, and applied requests lock the exact cart", () => {
  for (const status of ["pending", "approved", "applied"]) {
    assert.equal(isDiscountRequestCartLocked(request(status)), true);
  }
  for (const status of ["rejected", "expired", "cancelled"]) {
    assert.equal(isDiscountRequestCartLocked(request(status)), false);
  }
  assert.equal(isDiscountApplied(request("approved")), false);
  assert.equal(isDiscountApplied(request("applied")), true);
});

test("cashier status labels cover every request state", () => {
  assert.equal(discountRequestStatusText("pending"), "Waiting for manager approval");
  assert.equal(discountRequestStatusText("approved"), "Discount approved");
  assert.equal(discountRequestStatusText("rejected"), "Discount rejected");
  assert.match(discountRequestStatusText("expired"), /Send a new discount request/);
  assert.equal(discountRequestStatusText("cancelled"), "Request cancelled");
  assert.equal(discountRequestStatusText("applied"), "Discount approved and applied");
});

test("cashier keeps polling a pending request after its dialog closes", () => {
  const source = fs.readFileSync(path.resolve("src/hooks/use-discount-request.ts"), "utf8");
  assert.match(source, /PENDING_REQUEST_POLL_INTERVAL_MS = 3_000/);
  assert.match(source, /if \(discountRequestStatus !== "pending"\) return/);
  assert.equal(source.includes("modalOpen"), false);
  assert.match(source, /window\.clearInterval\(interval\)/);
});

test("cashier applies an approved request once and manual POS refresh reads its latest state", () => {
  const source = fs.readFileSync(path.resolve("src/app/(workspace)/cashier/page.tsx"), "utf8");
  assert.match(source, /automaticallyApplyingDiscountRequestId/);
  assert.match(source, /discountRequest\?\.status !== "approved"/);
  assert.match(source, /Discount approved and applied/);
  assert.match(source, /async function refreshPosData\(\)/);
  assert.match(source, /await refreshDiscountRequest\(\)/);
  assert.match(source, /Rejection reason:/);
});
