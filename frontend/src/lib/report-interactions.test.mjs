import assert from "node:assert/strict";
import test from "node:test";

import { getReportCardState } from "./report-interactions.ts";

test("only the active report card is selected and announced as pressed", () => {
  assert.deepEqual(getReportCardState("sales", "sales"), {
    isSelected: true,
    ariaPressed: true,
  });
  assert.deepEqual(getReportCardState("returns", "sales"), {
    isSelected: false,
    ariaPressed: false,
  });
});
