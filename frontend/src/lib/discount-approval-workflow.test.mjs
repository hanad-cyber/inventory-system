import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";

const read = (relativePath) => fs.readFileSync(path.resolve(relativePath), "utf8");

test("shared header keeps one combined approval bell for manager and admin discount requests", () => {
  const source = read("src/components/workspace-shell.tsx");
  assert.match(source, /getPendingDiscountApprovals/);
  assert.match(source, /pendingApprovalCount/);
  assert.match(source, /Discount Requests/);
  assert.match(source, /userRole === "manager" \|\| userRole === "admin"/);
  assert.match(source, /approve_discount/);
});

test("discount review modal approves or rejects without manager credentials", () => {
  const source = read("src/components/discount-approvals/DiscountApprovalReviewModal.tsx");
  assert.match(source, />Approve</);
  assert.match(source, />Reject</);
  assert.match(source, /Rejection reason \(optional\)/);
  assert.equal(source.includes("Manager email"), false);
  assert.equal(source.includes("Manager approval PIN"), false);
  assert.equal(source.includes("password"), false);
});

test("discount approval API uses the pending queue and one-time review endpoints", () => {
  const source = read("src/lib/discount-approval-api.ts");
  assert.match(source, /discount-requests\/pending-approvals/);
  assert.match(source, /discount-requests\/\$\{requestId\}\/approve/);
  assert.match(source, /discount-requests\/\$\{requestId\}\/reject/);
});
