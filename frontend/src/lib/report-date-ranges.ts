export type ReportDatePreset =
  | "today"
  | "yesterday"
  | "this_week"
  | "last_week"
  | "this_month"
  | "last_month"
  | "this_year"
  | "last_year"
  | "custom";

export type ReportDateRange = {
  startDate: string;
  endDate: string;
};

export type RevenueGrouping = "hour" | "day" | "month";

export const REPORT_DATE_OPTIONS: Array<{ value: ReportDatePreset; label: string }> = [
  { value: "today", label: "Today" },
  { value: "yesterday", label: "Yesterday" },
  { value: "this_week", label: "This Week" },
  { value: "last_week", label: "Last Week" },
  { value: "this_month", label: "This Month" },
  { value: "last_month", label: "Last Month" },
  { value: "this_year", label: "This Year" },
  { value: "last_year", label: "Last Year" },
  { value: "custom", label: "Custom Dates" },
];

const MOGADISHU_TIME_ZONE = "Africa/Mogadishu";

function formatParts(date: Date): string {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: MOGADISHU_TIME_ZONE,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(date);
  const values = Object.fromEntries(parts.map((part) => [part.type, part.value]));
  return `${values.year}-${values.month}-${values.day}`;
}

export function mogadishuToday(now = new Date()): string {
  return formatParts(now);
}

function asUtcDate(value: string): Date {
  const [year, month, day] = value.split("-").map(Number);
  return new Date(Date.UTC(year, month - 1, day));
}

function formatUtcDate(date: Date): string {
  return date.toISOString().slice(0, 10);
}

function addDays(value: string, amount: number): string {
  const date = asUtcDate(value);
  date.setUTCDate(date.getUTCDate() + amount);
  return formatUtcDate(date);
}

function monthStart(value: string, monthOffset = 0): string {
  const date = asUtcDate(value);
  return formatUtcDate(new Date(Date.UTC(date.getUTCFullYear(), date.getUTCMonth() + monthOffset, 1)));
}

export function getReportDateRange(
  preset: Exclude<ReportDatePreset, "custom">,
  today = mogadishuToday(),
): ReportDateRange {
  const date = asUtcDate(today);
  const weekday = date.getUTCDay();
  const daysSinceMonday = (weekday + 6) % 7;

  switch (preset) {
    case "today":
      return { startDate: today, endDate: today };
    case "yesterday": {
      const yesterday = addDays(today, -1);
      return { startDate: yesterday, endDate: yesterday };
    }
    case "this_week":
      return { startDate: addDays(today, -daysSinceMonday), endDate: today };
    case "last_week": {
      const currentMonday = addDays(today, -daysSinceMonday);
      return { startDate: addDays(currentMonday, -7), endDate: addDays(currentMonday, -1) };
    }
    case "this_month":
      return { startDate: monthStart(today), endDate: today };
    case "last_month": {
      const startDate = monthStart(today, -1);
      return { startDate, endDate: addDays(monthStart(today), -1) };
    }
    case "this_year": {
      const year = date.getUTCFullYear();
      return { startDate: `${year}-01-01`, endDate: today };
    }
    case "last_year": {
      const year = date.getUTCFullYear() - 1;
      return { startDate: `${year}-01-01`, endDate: `${year}-12-31` };
    }
  }
}

export function getRevenueGrouping(
  preset: ReportDatePreset,
  range: ReportDateRange,
): RevenueGrouping {
  if (preset === "today" || preset === "yesterday") {
    return "hour";
  }
  if (preset === "this_year" || preset === "last_year") {
    return "month";
  }
  if (preset !== "custom") {
    return "day";
  }

  const start = asUtcDate(range.startDate);
  const end = asUtcDate(range.endDate);
  const days = Math.floor((end.getTime() - start.getTime()) / 86_400_000) + 1;
  if (days === 1) {
    return "hour";
  }
  return days <= 90 ? "day" : "month";
}
