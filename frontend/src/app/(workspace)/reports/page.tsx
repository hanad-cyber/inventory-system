"use client";

import { Button, Input, useToast } from "@/components/ui";
import { apiRequest, buildApiUrl } from "@/lib/api";
import { useDateRange } from "@/contexts/date-context";
import { getErrorMessage } from "@/lib/types";
import {
  ArrowDownToLine,
  BarChart2,
  Calendar,
  CheckCircle2,
  ClipboardList,
  FileSpreadsheet,
  FileText,
  Loader2,
  Package,
  RefreshCw,
  Search,
  ShoppingCart,
  Sparkles,
} from "lucide-react";
import { FormEvent, useCallback, useState } from "react";

const reportDefs = [
  {
    key: "stock-on-hand",
    label: "Stock on Hand",
    desc: "Current inventory levels, reorder status, and average cost per SKU.",
    icon: Package,
    color: "var(--primary-600)",
    bg: "var(--primary-50)",
    badge: "Snapshot",
  },
  {
    key: "movements",
    label: "Movement History",
    desc: "All stock-in, stock-out, adjustments, and transfers with timestamps.",
    icon: RefreshCw,
    color: "var(--info-600)",
    bg: "var(--info-50)",
    badge: "Date Filtered",
  },
  {
    key: "sales",
    label: "Sales Revenue",
    desc: "Every transaction with receipt, cashier, tax, discount, and payment totals.",
    icon: ShoppingCart,
    color: "var(--success-600)",
    bg: "var(--success-50)",
    badge: "Date Filtered",
  },
  {
    key: "returns",
    label: "Returns & Refunds",
    desc: "Customer returns linked to original sale receipt with refund amounts.",
    icon: BarChart2,
    color: "var(--warning-600)",
    bg: "var(--warning-50)",
    badge: "Date Filtered",
  },
];

export default function ReportsPage() {
  const { addToast } = useToast();
  const { dateRange } = useDateRange();
  const [query, setQuery] = useState("");
  const [aiResult, setAiResult] = useState<{
    intent: string;
    endpoint: string;
    hint: string;
  } | null>(null);
  const [asking, setAsking] = useState(false);
  const [downloading, setDownloading] = useState<string | null>(null);
  const [recentDownloads, setRecentDownloads] = useState<string[]>([]);

  const formattedStart = new Date(dateRange.startDate + "T00:00:00").toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
  });
  const formattedEnd = new Date(dateRange.endDate + "T00:00:00").toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
  });

  const downloadReport = useCallback(
    async (reportKey: string, format: "csv" | "pdf") => {
      const dlKey = `${reportKey}-${format}`;
      setDownloading(dlKey);
      try {
        const url = buildApiUrl(`/reports/${reportKey}`, {
          output: format,
          start_date: dateRange.startDate,
          end_date: dateRange.endDate,
        });
        const res = await fetch(url, { credentials: "include" });
        if (!res.ok) {
          const errPayload = await res.json().catch(() => null);
          throw new Error(
            errPayload && typeof errPayload === "object" && "detail" in errPayload
              ? String((errPayload as Record<string, unknown>).detail)
              : `Download failed (${res.status})`,
          );
        }
        const blob = await res.blob();
        const link = document.createElement("a");
        link.href = URL.createObjectURL(blob);
        link.download = `${reportKey}-${dateRange.startDate}-to-${dateRange.endDate}.${format}`;
        document.body.appendChild(link);
        link.click();
        link.remove();
        URL.revokeObjectURL(link.href);
        addToast("success", `${reportKey.replace(/-/g, " ")} ${format.toUpperCase()} downloaded`);
        setRecentDownloads((prev) =>
          [dlKey, ...prev.filter((d) => d !== dlKey)].slice(0, 8),
        );
      } catch (err) {
        addToast("error", getErrorMessage(err));
      } finally {
        setDownloading(null);
      }
    },
    [addToast, dateRange],
  );

  async function askAssistant(event: FormEvent) {
    event.preventDefault();
    if (!query.trim()) return;

    setAsking(true);
    setAiResult(null);
    try {
      const data = await apiRequest<{
        intent: string;
        endpoint: string;
        hint: string;
      }>("/ai/report-query", {
        method: "POST",
        body: { query },
      });
      setAiResult(data);
    } catch (err) {
      addToast("error", getErrorMessage(err));
    } finally {
      setAsking(false);
    }
  }

  return (
    <div className="space-y-8 pb-10 max-w-6xl">
      {/* ── Date Range Banner ── */}
      <div
        className="flex items-center gap-3 px-4 py-3 rounded-[var(--radius-lg)] border"
        style={{
          background: "var(--surface-card)",
          borderColor: "var(--border-default)",
        }}
      >
        <Calendar size={16} style={{ color: "var(--primary-500)" }} />
        <p className="text-sm" style={{ color: "var(--text-secondary)" }}>
          Date-filtered reports will use:{" "}
          <span className="font-semibold" style={{ color: "var(--text-primary)" }}>
            {formattedStart} - {formattedEnd}
          </span>
        </p>
        <span
          className="ml-auto text-[11px] font-medium px-2 py-0.5 rounded-full"
          style={{
            background: "var(--primary-50)",
            color: "var(--primary-600)",
            border: "1px solid var(--primary-100)",
          }}
        >
          Change in header
        </span>
      </div>

      {/* ── Report Cards ── */}
      <section>
        <h2
          className="text-base font-bold tracking-tight mb-1"
          style={{ color: "var(--text-primary)", fontFamily: "var(--font-display)" }}
        >
          Export Center
        </h2>
        <p className="text-sm mb-5" style={{ color: "var(--text-tertiary)" }}>
          Download traceable operations reports as CSV or PDF.
        </p>

        <div className="grid gap-4 sm:grid-cols-2">
          {reportDefs.map((report) => {
            const Icon = report.icon;
            const csvKey = `${report.key}-csv`;
            const pdfKey = `${report.key}-pdf`;
            const csvDone = recentDownloads.includes(csvKey);
            const pdfDone = recentDownloads.includes(pdfKey);

            return (
              <div
                key={report.key}
                className="group relative rounded-[var(--radius-lg)] border overflow-hidden transition-all duration-200 hover:shadow-[var(--shadow-md)]"
                style={{
                  background: "var(--surface-card)",
                  borderColor: "var(--border-default)",
                }}
              >
                {/* Top accent bar */}
                <div className="h-1" style={{ background: report.color }} />

                <div className="p-5">
                  {/* Header row */}
                  <div className="flex items-center gap-3 mb-3">
                    <div
                      className="flex items-center justify-center w-10 h-10 rounded-[var(--radius-lg)] flex-shrink-0"
                      style={{ background: report.bg, color: report.color }}
                    >
                      <Icon size={20} />
                    </div>
                    <div className="flex-1 min-w-0">
                      <h4
                        className="font-semibold text-[15px] leading-tight"
                        style={{ color: "var(--text-primary)" }}
                      >
                        {report.label}
                      </h4>
                      <span
                        className="text-[10px] font-medium uppercase tracking-wider"
                        style={{ color: "var(--text-tertiary)" }}
                      >
                        {report.badge}
                      </span>
                    </div>
                  </div>

                  {/* Description */}
                  <p className="text-[13px] leading-relaxed mb-5" style={{ color: "var(--text-secondary)" }}>
                    {report.desc}
                  </p>

                  {/* Download buttons */}
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={() => void downloadReport(report.key, "csv")}
                      disabled={downloading === csvKey}
                      className="flex-1 flex items-center justify-center gap-2 py-2.5 text-xs font-semibold rounded-[var(--radius-md)] transition-all border disabled:opacity-50"
                      style={{
                        background: csvDone ? "var(--success-50)" : "var(--surface-ground)",
                        borderColor: csvDone ? "var(--success-200)" : "var(--border-default)",
                        color: csvDone ? "var(--success-700)" : "var(--text-primary)",
                      }}
                      onMouseEnter={(e) => {
                        if (!csvDone) {
                          e.currentTarget.style.background = "var(--success-50)";
                          e.currentTarget.style.borderColor = "var(--success-200)";
                          e.currentTarget.style.color = "var(--success-700)";
                        }
                      }}
                      onMouseLeave={(e) => {
                        if (!csvDone) {
                          e.currentTarget.style.background = "var(--surface-ground)";
                          e.currentTarget.style.borderColor = "var(--border-default)";
                          e.currentTarget.style.color = "var(--text-primary)";
                        }
                      }}
                    >
                      {downloading === csvKey ? (
                        <Loader2 size={14} className="animate-spin" />
                      ) : csvDone ? (
                        <CheckCircle2 size={14} />
                      ) : (
                        <FileSpreadsheet size={14} />
                      )}
                      {downloading === csvKey ? "Exporting..." : csvDone ? "CSV Ready" : "Export CSV"}
                    </button>
                    <button
                      type="button"
                      onClick={() => void downloadReport(report.key, "pdf")}
                      disabled={downloading === pdfKey}
                      className="flex-1 flex items-center justify-center gap-2 py-2.5 text-xs font-semibold rounded-[var(--radius-md)] transition-all border disabled:opacity-50"
                      style={{
                        background: pdfDone ? "var(--danger-50)" : "var(--surface-ground)",
                        borderColor: pdfDone ? "var(--danger-200)" : "var(--border-default)",
                        color: pdfDone ? "var(--danger-700)" : "var(--text-primary)",
                      }}
                      onMouseEnter={(e) => {
                        if (!pdfDone) {
                          e.currentTarget.style.background = "var(--danger-50)";
                          e.currentTarget.style.borderColor = "var(--danger-200)";
                          e.currentTarget.style.color = "var(--danger-700)";
                        }
                      }}
                      onMouseLeave={(e) => {
                        if (!pdfDone) {
                          e.currentTarget.style.background = "var(--surface-ground)";
                          e.currentTarget.style.borderColor = "var(--border-default)";
                          e.currentTarget.style.color = "var(--text-primary)";
                        }
                      }}
                    >
                      {downloading === pdfKey ? (
                        <Loader2 size={14} className="animate-spin" />
                      ) : pdfDone ? (
                        <CheckCircle2 size={14} />
                      ) : (
                        <FileText size={14} />
                      )}
                      {downloading === pdfKey ? "Exporting..." : pdfDone ? "PDF Ready" : "Export PDF"}
                    </button>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      </section>

      <section className="grid gap-4 lg:grid-cols-3">
        <div
          className="rounded-[var(--radius-lg)] border p-4"
          style={{ background: "var(--surface-card)", borderColor: "var(--border-default)" }}
        >
          <div className="flex items-center gap-2 mb-2">
            <ClipboardList size={16} style={{ color: "var(--primary-600)" }} />
            <h3 className="text-sm font-bold" style={{ color: "var(--text-primary)" }}>
              Export Safety
            </h3>
          </div>
          <p className="text-xs leading-5" style={{ color: "var(--text-secondary)" }}>
            CSV exports escape spreadsheet formulas. PDF exports include generation time and page numbering for audit review.
          </p>
        </div>
        <div
          className="rounded-[var(--radius-lg)] border p-4"
          style={{ background: "var(--surface-card)", borderColor: "var(--border-default)" }}
        >
          <h3 className="text-sm font-bold mb-2" style={{ color: "var(--text-primary)" }}>
            Date Behavior
          </h3>
          <p className="text-xs leading-5" style={{ color: "var(--text-secondary)" }}>
            Sales, returns, and movements follow the selected date range. Stock on hand is always a live snapshot.
          </p>
        </div>
        <div
          className="rounded-[var(--radius-lg)] border p-4"
          style={{ background: "var(--surface-card)", borderColor: "var(--border-default)" }}
        >
          <h3 className="text-sm font-bold mb-2" style={{ color: "var(--text-primary)" }}>
            Recent Downloads
          </h3>
          <p className="text-xs leading-5" style={{ color: "var(--text-secondary)" }}>
            {recentDownloads.length
              ? `${recentDownloads.length} export${recentDownloads.length === 1 ? "" : "s"} prepared in this session.`
              : "Exports prepared in this browser session will appear here."}
          </p>
        </div>
      </section>

      {/* ── Divider ── */}
      <div className="flex items-center gap-4">
        <div className="flex-1 h-px" style={{ background: "var(--border-subtle)" }} />
        <span className="text-[10px] font-bold uppercase tracking-widest" style={{ color: "var(--text-tertiary)" }}>
          guided search
        </span>
        <div className="flex-1 h-px" style={{ background: "var(--border-subtle)" }} />
      </div>

      {/* ── Report Assistant ── */}
      <section>
        <div
          className="rounded-[var(--radius-lg)] border overflow-hidden"
          style={{ borderColor: "var(--border-default)", background: "var(--surface-card)" }}
        >
          {/* Compact header */}
          <div className="flex items-center gap-3 px-5 py-4 border-b" style={{ borderColor: "var(--border-subtle)" }}>
            <div
              className="flex items-center justify-center w-8 h-8 rounded-[var(--radius-md)] flex-shrink-0"
              style={{ background: "var(--primary-50)", color: "var(--primary-600)" }}
            >
              <Sparkles size={16} />
            </div>
            <div>
              <h3
                className="text-sm font-bold leading-tight"
                style={{ color: "var(--text-primary)" }}
              >
                Report Finder
              </h3>
              <p className="text-xs" style={{ color: "var(--text-tertiary)" }}>
                Describe the report you need in plain English
              </p>
            </div>
          </div>

          {/* Input area */}
          <div className="p-5">
            <form onSubmit={askAssistant} className="flex gap-2">
              <Input
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="e.g., Which products moved the most this month?"
                leadingIcon={<Search size={16} />}
                className="flex-1"
              />
              <Button type="submit" variant="primary" loading={asking} className="!px-6 h-[42px]">
                {asking ? "Thinking..." : "Ask"}
              </Button>
            </form>

            {/* AI Result */}
            {aiResult && (
              <div
                className="mt-4 flex items-start gap-3 p-4 rounded-[var(--radius-lg)] border animate-in slide-in-from-top-2 fade-in duration-300"
                style={{
                  background: "var(--success-50)",
                  borderColor: "var(--success-200)",
                }}
              >
                <CheckCircle2 size={18} className="mt-0.5 flex-shrink-0" style={{ color: "var(--success-600)" }} />
                <div className="flex-1 min-w-0">
                  <p className="text-sm font-semibold mb-0.5" style={{ color: "var(--success-900)" }}>
                    {aiResult.intent}
                  </p>
                  <p className="text-xs mb-3" style={{ color: "var(--success-700)" }}>
                    {aiResult.hint}
                  </p>
                  <button
                    type="button"
                    onClick={() => {
                      const endpoint = aiResult.endpoint.replace(/^\/api\/v1/, "");
                      void downloadReport(endpoint.replace("/reports/", "").split("?")[0], "csv");
                    }}
                    disabled={downloading !== null}
                    className="inline-flex items-center gap-2 px-3.5 py-2 text-xs font-semibold text-white rounded-[var(--radius-md)] transition-colors shadow-sm disabled:opacity-50"
                    style={{ background: "var(--success-600)" }}
                    onMouseEnter={(e) => {
                      e.currentTarget.style.background = "var(--success-700)";
                    }}
                    onMouseLeave={(e) => {
                      e.currentTarget.style.background = "var(--success-600)";
                    }}
                  >
                    <ArrowDownToLine size={14} />
                    {downloading ? "Downloading..." : "Download CSV"}
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>
      </section>
    </div>
  );
}
