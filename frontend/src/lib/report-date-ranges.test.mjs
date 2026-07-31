import assert from "node:assert/strict";
import test from "node:test";

import { getReportDateRange, getRevenueGrouping, mogadishuToday } from "./report-date-ranges.ts";

test("Mogadishu today follows local time instead of UTC", () => {
  assert.equal(mogadishuToday(new Date("2026-07-29T22:30:00Z")), "2026-07-30");
});

test("last week is the previous Monday through Sunday", () => {
  assert.deepEqual(getReportDateRange("last_week", "2026-07-30"), {
    startDate: "2026-07-20",
    endDate: "2026-07-26",
  });
});

test("month presets handle leap years and year boundaries", () => {
  assert.deepEqual(getReportDateRange("last_month", "2024-03-15"), {
    startDate: "2024-02-01",
    endDate: "2024-02-29",
  });
  assert.deepEqual(getReportDateRange("last_month", "2026-01-05"), {
    startDate: "2025-12-01",
    endDate: "2025-12-31",
  });
});

test("year presets use complete previous year and current year to date", () => {
  assert.deepEqual(getReportDateRange("this_year", "2026-07-30"), {
    startDate: "2026-01-01",
    endDate: "2026-07-30",
  });
  assert.deepEqual(getReportDateRange("last_year", "2026-07-30"), {
    startDate: "2025-01-01",
    endDate: "2025-12-31",
  });
});

test("revenue grouping follows preset and custom-range boundaries", () => {
  assert.equal(
    getRevenueGrouping("today", { startDate: "2026-07-30", endDate: "2026-07-30" }),
    "hour",
  );
  assert.equal(
    getRevenueGrouping("this_month", { startDate: "2026-07-01", endDate: "2026-07-30" }),
    "day",
  );
  assert.equal(
    getRevenueGrouping("this_year", { startDate: "2026-01-01", endDate: "2026-07-30" }),
    "month",
  );
  assert.equal(
    getRevenueGrouping("custom", { startDate: "2026-07-30", endDate: "2026-07-30" }),
    "hour",
  );
  assert.equal(
    getRevenueGrouping("custom", { startDate: "2026-01-01", endDate: "2026-03-31" }),
    "day",
  );
  assert.equal(
    getRevenueGrouping("custom", { startDate: "2026-01-01", endDate: "2026-04-01" }),
    "month",
  );
});
