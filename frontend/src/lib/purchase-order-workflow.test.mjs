import assert from "node:assert/strict";
import test from "node:test";

import { approvalBadgeCount, canEditPurchaseOrderDraft, purchaseOrderActionVisibility, purchaseOrderReviewPath, purchaseOrderSubmitLabel } from "./purchase-order-workflow.ts";

test("Clerk draft actions use approval wording and remain owner-only", () => {
  assert.equal(purchaseOrderSubmitLabel("clerk"), "Submit for Approval");
  assert.equal(canEditPurchaseOrderDraft({ role: "clerk", currentUserId: "a", createdBy: "a", canCreate: true }), true);
  assert.equal(canEditPurchaseOrderDraft({ role: "clerk", currentUserId: "a", createdBy: "b", canCreate: true }), false);
});

test("purchase-order buttons match approval and receiving status", () => {
  assert.deepEqual(purchaseOrderActionVisibility({ status: "pending_approval", canApprove: true, canReceive: true, canCancel: true }), { review: true, receive: false, cancel: false });
  assert.deepEqual(purchaseOrderActionVisibility({ status: "ordered", canApprove: true, canReceive: true, canCancel: false }), { review: false, receive: true, cancel: false });
});

test("approval review links to the exact purchase order and hides an empty badge", () => {
  assert.equal(purchaseOrderReviewPath("po/2026?45"), "/inventory/purchase-orders?order=po%2F2026%3F45");
  assert.equal(approvalBadgeCount(3), 3);
  assert.equal(approvalBadgeCount(0), 0);
});
