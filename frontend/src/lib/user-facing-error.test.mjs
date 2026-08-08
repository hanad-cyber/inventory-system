import assert from "node:assert/strict";
import test from "node:test";

import { normalizeUserFacingError, safeStatusMessage } from "./user-facing-error.ts";

test("technical server errors are replaced with a safe actionable message", () => {
  assert.equal(normalizeUserFacingError("500 Internal Server Error"), "Something went wrong. Please try again.");
  assert.equal(normalizeUserFacingError("Traceback (most recent call last): ..."), "Something went wrong. Please try again.");
  assert.equal(safeStatusMessage(409), "This item has already been processed or changed. Refresh and try again.");
});

test("useful backend validation messages remain visible", () => {
  assert.equal(normalizeUserFacingError("Quantity cannot be greater than the available stock."), "Quantity cannot be greater than the available stock.");
  assert.equal(normalizeUserFacingError("Passwords do not match."), "Passwords do not match.");
});
