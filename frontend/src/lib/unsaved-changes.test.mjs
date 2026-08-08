import assert from "node:assert/strict";
import test from "node:test";

import { hasUnsavedChanges, UNSAVED_CHANGES_MESSAGE } from "./unsaved-changes.ts";

test("unsaved-change detection ignores forms returned to their original values", () => {
  const initial = { name: "iPhone", sku: "IP16", price: "900" };
  assert.equal(hasUnsavedChanges({ ...initial }, initial), false);
  assert.equal(hasUnsavedChanges({ ...initial, price: "950" }, initial), true);
  assert.equal(UNSAVED_CHANGES_MESSAGE, "You have unsaved changes. Leave without saving?");
});
