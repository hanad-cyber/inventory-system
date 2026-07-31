"use client";

import { DateRangeFilter, ProductFilter } from "@/components/report-filters";
import { apiBlobRequest, buildApiPath } from "@/lib/api";
import {
  getReportDateRange,
  type ReportDatePreset,
  type ReportDateRange,
} from "@/lib/report-date-ranges";
import { loadAllProductOptions } from "@/lib/report-products";
import type { Product } from "@/lib/types";
import { getErrorMessage } from "@/lib/types";
import { Boxes, Calendar, FileSpreadsheet, FileText, History, Loader2, ReceiptText, RotateCcw } from "lucide-react";
import { useEffect, useState } from "react";

type ReportDefinition = {
  id: "stock" | "history" | "sales" | "returns";
  title: string;
  description: string;
  path: string;
  icon: React.ReactNode;
  dated: boolean;
  color: string;
  background: string;
  badge: string;
};

const reports: ReportDefinition[] = [
  {
    id: "stock",
    title: "Current Stock",
    description: "Live quantity, reorder level and cost for every product.",
    path: "/reports/stock-on-hand",
    icon: <Boxes size={22} />,
    dated: false,
    color: "var(--primary-600)",
    background: "var(--primary-50)",
    badge: "Current Information",
  },
  {
    id: "history",
    title: "Stock History",
    description: "Stock additions, sales, returns and adjustments in the selected period.",
    path: "/reports/movements",
    icon: <History size={22} />,
    dated: true,
    color: "var(--info-600)",
    background: "var(--info-50)",
    badge: "Date Filtered",
  },
  {
    id: "sales",
    title: "Sales Report",
    description: "Receipt and product-level sales evidence after discounts and returns.",
    path: "/reports/sales",
    icon: <ReceiptText size={22} />,
    dated: true,
    color: "var(--success-600)",
    background: "var(--success-50)",
    badge: "Product & Date Filtered",
  },
  {
    id: "returns",
    title: "Customer Returns",
    description: "Refunds processed during the selected period.",
    path: "/reports/returns",
    icon: <RotateCcw size={22} />,
    dated: true,
    color: "var(--warning-600)",
    background: "var(--warning-50)",
    badge: "Date Filtered",
  },
];

const initialRange = getReportDateRange("this_month");

export default function ReportsPage() {
  const [preset, setPreset] = useState<ReportDatePreset>("this_month");
  const [range, setRange] = useState<ReportDateRange>(initialRange);
  const [products, setProducts] = useState<Product[]>([]);
  const [productId, setProductId] = useState("");
  const [downloading, setDownloading] = useState("");
  const [message, setMessage] = useState<{ kind: "success" | "error"; text: string } | null>(null);

  useEffect(() => {
    void loadAllProductOptions()
      .then(setProducts)
      .catch((err) => setMessage({ kind: "error", text: getErrorMessage(err) }));
  }, []);

  const changeRange = (nextPreset: ReportDatePreset, nextRange: ReportDateRange) => {
    if (!nextRange.startDate || !nextRange.endDate || nextRange.startDate > nextRange.endDate) return;
    setPreset(nextPreset);
    setRange(nextRange);
  };

  const download = async (report: ReportDefinition, output: "xlsx" | "pdf" | "csv") => {
    const requestId = `${report.id}-${output}`;
    setDownloading(requestId);
    setMessage(null);
    try {
      const path = buildApiPath(report.path, {
        output,
        start_date: report.dated ? range.startDate : undefined,
        end_date: report.dated ? range.endDate : undefined,
        product_id: productId || undefined,
      });
      const { blob, filename } = await apiBlobRequest(path);
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = filename;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
      setMessage({ kind: "success", text: `${report.title} downloaded as ${output === "xlsx" ? "Excel" : output.toUpperCase()}.` });
    } catch (err) {
      setMessage({ kind: "error", text: getErrorMessage(err) });
    } finally {
      setDownloading("");
    }
  };

  return (
    <div className="max-w-6xl space-y-6 pb-10">
      <div
        className="rounded-[var(--radius-lg)] border px-4 py-3"
        style={{ background: "var(--surface-card)", borderColor: "var(--border-default)" }}
      >
        <div className="flex flex-wrap items-end gap-4">
          <div className="mb-2 flex items-center gap-2 text-sm font-semibold text-[var(--text-primary)] sm:mb-0">
            <Calendar size={16} className="text-[var(--primary-500)]" />
            Report filters
          </div>
          <DateRangeFilter preset={preset} {...range} onChange={changeRange} />
          <div className="min-w-0 flex-1 sm:min-w-72">
            <ProductFilter products={products} value={productId} onChange={setProductId} label="Product" />
          </div>
        </div>
      </div>

      {message && (
        <div
          role="status"
          className={`rounded-[var(--radius-lg)] border p-4 text-sm ${
            message.kind === "success"
              ? "border-[var(--success-500)] bg-[var(--success-50)] text-[var(--success-700)]"
              : "border-[var(--danger-500)] bg-[var(--danger-50)] text-[var(--danger-700)]"
          }`}
        >
          {message.text}
        </div>
      )}

      <div className="grid gap-4 sm:grid-cols-2">
        {reports.map((report) => (
          <div
            key={report.id}
            className="group relative overflow-hidden rounded-[var(--radius-lg)] border transition-all duration-200 hover:shadow-[var(--shadow-md)]"
            style={{ background: "var(--surface-card)", borderColor: "var(--border-default)" }}
          >
            <div className="h-1" style={{ background: report.color }} />
            <div className="p-5">
              <div className="mb-3 flex items-center gap-3">
                <div
                  className="flex h-10 w-10 shrink-0 items-center justify-center rounded-[var(--radius-lg)]"
                  style={{ background: report.background, color: report.color }}
                >
                  {report.icon}
                </div>
                <div className="min-w-0 flex-1">
                  <h2 className="text-[15px] font-semibold leading-tight text-[var(--text-primary)]">{report.title}</h2>
                  <span className="text-[10px] font-medium uppercase tracking-wider text-[var(--text-tertiary)]">
                    {report.badge}
                  </span>
                </div>
              </div>
              <p className="mb-5 min-h-10 text-[13px] leading-relaxed text-[var(--text-secondary)]">{report.description}</p>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => void download(report, "xlsx")}
                  disabled={Boolean(downloading)}
                  className="flex flex-1 items-center justify-center gap-2 rounded-[var(--radius-md)] border border-[var(--border-default)] bg-[var(--surface-ground)] py-2.5 text-xs font-semibold text-[var(--text-primary)] transition-colors hover:border-[var(--success-200)] hover:bg-[var(--success-50)] hover:text-[var(--success-700)] disabled:opacity-50"
                >
                  {downloading === `${report.id}-xlsx` ? <Loader2 size={14} className="animate-spin" /> : <FileSpreadsheet size={14} />}
                  {downloading === `${report.id}-xlsx` ? "Downloading..." : "Download Excel"}
                </button>
                <button
                  type="button"
                  onClick={() => void download(report, "pdf")}
                  disabled={Boolean(downloading)}
                  className="flex flex-1 items-center justify-center gap-2 rounded-[var(--radius-md)] border border-[var(--border-default)] bg-[var(--surface-ground)] py-2.5 text-xs font-semibold text-[var(--text-primary)] transition-colors hover:border-[var(--danger-200)] hover:bg-[var(--danger-50)] hover:text-[var(--danger-700)] disabled:opacity-50"
                >
                  {downloading === `${report.id}-pdf` ? <Loader2 size={14} className="animate-spin" /> : <FileText size={14} />}
                  {downloading === `${report.id}-pdf` ? "Downloading..." : "Download PDF"}
                </button>
              </div>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
