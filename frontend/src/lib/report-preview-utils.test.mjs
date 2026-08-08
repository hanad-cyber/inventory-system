import assert from "node:assert/strict";
import test from "node:test";

import { getReportPreviewState, reportPreviewPageLabel } from "./report-preview-utils.ts";

test("report preview states distinguish loading, controlled errors, and empty results", () => {
  assert.equal(getReportPreviewState({ loading: true, error: "", rowCount: 3 }), "loading");
  assert.equal(getReportPreviewState({ loading: false, error: "Could not load report", rowCount: 3 }), "error");
  assert.equal(getReportPreviewState({ loading: false, error: "", rowCount: 0 }), "empty");
  assert.equal(getReportPreviewState({ loading: false, error: "", rowCount: 3 }), "ready");
});

test("report preview page labels are clear for populated and empty reports", () => {
  assert.equal(reportPreviewPageLabel(2, 4, 80), "Page 2 of 4");
  assert.equal(reportPreviewPageLabel(1, 1, 0), "No matching records");
});
