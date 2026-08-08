import assert from "node:assert/strict";
import test from "node:test";

import { getNextSortState, isTableKeyboardActivation } from "./table-interactions.ts";

test("keyboard activation accepts Enter and Space only", () => {
  assert.equal(isTableKeyboardActivation("Enter"), true);
  assert.equal(isTableKeyboardActivation(" "), true);
  assert.equal(isTableKeyboardActivation("Escape"), false);
});

test("keyboard sorting starts ascending, then toggles the same column", () => {
  assert.deepEqual(getNextSortState(null, "desc", "product"), { column: "product", direction: "asc" });
  assert.deepEqual(getNextSortState("product", "asc", "product"), { column: "product", direction: "desc" });
  assert.deepEqual(getNextSortState("product", "desc", "product"), { column: "product", direction: "asc" });
});
