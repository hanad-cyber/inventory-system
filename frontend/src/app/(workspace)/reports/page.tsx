"use client";

import { DateRangeFilter, ProductFilter } from "@/components/report-filters";
import { Button, SkeletonTable } from "@/components/ui";
import { apiBlobRequest, apiRequest, buildApiPath } from "@/lib/api";
import {
  getReportDateRange,
  type ReportDatePreset,
  type ReportDateRange,
} from "@/lib/report-date-ranges";
import { getReportPreviewState, reportPreviewPageLabel } from "@/lib/report-preview-utils";
import { getReportCardState } from "@/lib/report-interactions";
import { loadAllProductOptions } from "@/lib/report-products";
import type { Product } from "@/lib/types";
import { getErrorMessage } from "@/lib/types";
import { Boxes, Download, FileSpreadsheet, FileText, History, ReceiptText, RefreshCw, RotateCcw, TableProperties } from "lucide-react";
import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";

type ReportId = "stock" | "history" | "sales" | "returns";
type ExportType = "csv" | "xlsx" | "pdf";

type ReportDefinition = {
  id: ReportId;
  title: string;
  description: string;
  path: string;
  previewPath: string;
  dated: boolean;
  icon: ReactNode;
};

type PreviewColumn = { key: string; label: string };
type PreviewResponse = {
  title: string;
  subtitle: string;
  count: number;
  page: number;
  page_size: number;
  total_pages: number;
  columns: PreviewColumn[];
  summary: Record<string, string | number>;
  filters: { product_name: string | null; product_sku: string | null; start_date: string | null; end_date: string | null };
  results: Array<Record<string, string | number | null>>;
};

const reports: ReportDefinition[] = [
  { id: "stock", title: "Current Stock", description: "Live quantity, reorder level and average cost.", path: "/reports/stock-on-hand", previewPath: "/reports/stock-on-hand/preview", dated: false, icon: <Boxes size={17} /> },
  { id: "history", title: "Stock History", description: "Stock additions, sales, returns and adjustments.", path: "/reports/movements", previewPath: "/reports/movements/preview", dated: true, icon: <History size={17} /> },
  { id: "sales", title: "Sales", description: "Completed sales after discounts and returns.", path: "/reports/sales", previewPath: "/reports/sales/preview", dated: true, icon: <ReceiptText size={17} /> },
  { id: "returns", title: "Returns", description: "Completed returns, exchange value and actual cash refunds.", path: "/reports/returns", previewPath: "/reports/returns/preview", dated: true, icon: <RotateCcw size={17} /> },
];

const initialRange = getReportDateRange("this_month");
const moneyKeys = new Set(["total_inventory_cost_value", "gross_sales", "discounts", "return_credits", "cash_refunds", "net_sales", "return_credit", "exchange_value", "cash_refunded"]);
const quantityKeys = new Set(["total_quantity_on_hand", "total_stock_in", "total_stock_out", "net_stock_change", "items_sold", "quantity_returned"]);

function labelFor(key: string): string {
  return key.replace(/_/g, " ").replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function formatNumber(value: string | number): string {
  return new Intl.NumberFormat("en-US", { maximumFractionDigits: 2 }).format(Number(value || 0));
}

function formatMoney(value: string | number): string {
  return new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" }).format(Number(value || 0));
}

function formatCell(key: string, value: string | number | null): string {
  if (value === null || value === "") return "–";
  if (key === "date") {
    const date = new Date(String(value));
    return Number.isNaN(date.getTime()) ? String(value) : date.toLocaleString("en-US", { timeZone: "Africa/Mogadishu", dateStyle: "medium", timeStyle: "short" });
  }
  if (moneyKeys.has(key) || /price|amount|refund|cost|discount/.test(key)) return formatMoney(value);
  if (quantityKeys.has(key) || /quantity|on_hand|reorder/.test(key)) return formatNumber(value);
  return String(value);
}

export default function ReportsPage() {
  const [activeReportId, setActiveReportId] = useState<ReportId>("sales");
  const [preset, setPreset] = useState<ReportDatePreset>("this_month");
  const [range, setRange] = useState<ReportDateRange>(initialRange);
  const [products, setProducts] = useState<Product[]>([]);
  const [productId, setProductId] = useState("");
  const [page, setPage] = useState(1);
  const [preview, setPreview] = useState<PreviewResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [downloading, setDownloading] = useState<ExportType | null>(null);

  const activeReport = useMemo(
    () => reports.find((report) => report.id === activeReportId) ?? reports[0],
    [activeReportId],
  );
  const selectedProduct = products.find((product) => product.id === productId);

  useEffect(() => {
    void loadAllProductOptions().then(setProducts).catch((err) => setError(getErrorMessage(err)));
  }, []);

  const loadPreview = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const response = await apiRequest<PreviewResponse>(buildApiPath(activeReport.previewPath, {
        start_date: activeReport.dated ? range.startDate : undefined,
        end_date: activeReport.dated ? range.endDate : undefined,
        product_id: productId || undefined,
        page,
        page_size: 25,
      }));
      setPreview(response);
    } catch (err) {
      setPreview(null);
      setError(getErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [activeReport, page, productId, range]);

  useEffect(() => { void loadPreview(); }, [loadPreview]);

  const changeRange = (nextPreset: ReportDatePreset, nextRange: ReportDateRange) => {
    if (!nextRange.startDate || !nextRange.endDate || nextRange.startDate > nextRange.endDate) return;
    setPreset(nextPreset);
    setRange(nextRange);
    setPage(1);
  };

  const resetFilters = () => {
    setPreset("this_month");
    setRange(getReportDateRange("this_month"));
    setProductId("");
    setPage(1);
  };

  const download = async (output: ExportType) => {
    setDownloading(output);
    try {
      const { blob, filename } = await apiBlobRequest(buildApiPath(activeReport.path, {
        output,
        start_date: activeReport.dated ? range.startDate : undefined,
        end_date: activeReport.dated ? range.endDate : undefined,
        product_id: productId || undefined,
      }));
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = filename;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 0);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setDownloading(null);
    }
  };

  const previewState = getReportPreviewState({ loading, error, rowCount: preview?.count });
  const activeFilterLabels = [
    activeReport.dated ? `${range.startDate} to ${range.endDate}` : "Current inventory snapshot",
    selectedProduct ? `${selectedProduct.name} (${selectedProduct.sku})` : "All products",
  ];

  return (
    <div className="max-w-7xl space-y-5 pb-10">
      <section className="nx-report-panel p-5">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <p className="text-xs font-semibold uppercase tracking-wide text-[var(--primary-600)]">Reports workspace</p>
            <h1 className="mt-1 text-xl font-bold text-[var(--text-primary)]">Preview before you export</h1>
            <p className="mt-1 text-sm text-[var(--text-secondary)]">The preview and exports use the same selected filters.</p>
          </div>
          <Button variant="secondary" size="sm" onClick={() => void loadPreview()} loading={loading} icon={<RefreshCw size={15} />}>Refresh</Button>
        </div>
        <div className="mt-5 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          {reports.map((report) => (
            <button key={report.id} type="button" aria-pressed={getReportCardState(report.id, activeReport.id).ariaPressed} onClick={() => { setActiveReportId(report.id); setPage(1); }} className={`nx-report-card flex items-start gap-3 rounded-[var(--radius-lg)] border p-4 text-left transition-colors focus-visible:outline-none ${getReportCardState(report.id, activeReport.id).isSelected ? "nx-report-card--selected" : ""}`}>
              <span className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-[var(--radius-md)] bg-[var(--surface-muted)] ${report.id === activeReport.id ? "text-[var(--primary-600)]" : "text-[var(--text-tertiary)]"}`}>{report.icon}</span>
              <span><span className="block text-sm font-semibold text-[var(--text-primary)]">{report.title}</span><span className="mt-1 block text-xs leading-relaxed text-[var(--text-secondary)]">{report.description}</span></span>
            </button>
          ))}
        </div>
      </section>

      <section className="nx-report-filter-panel p-4">
        <div className="flex flex-wrap items-end gap-4">
          {activeReport.dated && <DateRangeFilter preset={preset} {...range} onChange={changeRange} />}
          <div className="min-w-0 flex-1 sm:min-w-72"><ProductFilter products={products} value={productId} onChange={(next) => { setProductId(next); setPage(1); }} label="Product" /></div>
          <Button variant="ghost" size="sm" onClick={resetFilters}>Reset filters</Button>
        </div>
        <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-[var(--border-subtle)] pt-3 text-xs text-[var(--text-secondary)]">
          <span className="font-semibold text-[var(--text-primary)]">Active filters</span>
          {activeFilterLabels.map((label) => <span key={label} className="nx-filter-chip rounded-full px-2.5 py-1">{label}</span>)}
        </div>
      </section>

      <section className="nx-report-panel overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--border-subtle)] px-4 py-3">
          <div className="flex items-center gap-2"><TableProperties size={18} className="text-[var(--primary-600)]" /><div><h2 className="font-semibold text-[var(--text-primary)]">{activeReport.title} preview</h2><p className="text-xs text-[var(--text-secondary)]">{preview?.subtitle ?? "Loading selected report…"}</p></div></div>
          <div className="text-sm text-[var(--text-secondary)]">{preview ? `${formatNumber(preview.count)} matching row${preview.count === 1 ? "" : "s"}` : ""}</div>
        </div>

        {preview && <div className="grid gap-2 border-b border-[var(--border-subtle)] px-4 py-3 sm:grid-cols-2 xl:grid-cols-4">
          {Object.entries(preview.summary).map(([key, value]) => <div key={key} className="nx-report-metric px-4 py-3"><p className="text-[11px] font-semibold uppercase tracking-wide text-[var(--text-tertiary)]">{labelFor(key)}</p><p className="mt-1 text-lg font-bold text-[var(--text-primary)]">{moneyKeys.has(key) ? formatMoney(value) : quantityKeys.has(key) || /count$/.test(key) ? formatNumber(value) : String(value)}</p></div>)}
        </div>}

        {previewState === "loading" && <div className="p-4"><SkeletonTable rows={7} /></div>}
        {previewState === "error" && <div role="alert" className="m-4 rounded-[var(--radius-md)] border border-[var(--danger-500)] bg-[var(--danger-50)] p-4 text-sm text-[var(--danger-700)]">{error}</div>}
        {previewState === "empty" && <div className="p-8 text-center"><TableProperties size={24} className="mx-auto mb-2 text-[var(--text-tertiary)]" /><p className="font-semibold text-[var(--text-primary)]">No matching records</p><p className="mt-1 text-sm text-[var(--text-secondary)]">Try changing the report filters or date range.</p>{(productId || preset !== "this_month") && <Button variant="ghost" size="sm" className="mt-3" onClick={resetFilters}>Reset filters</Button>}</div>}
        {previewState === "ready" && preview && <>
          <div className="nx-table-shell nx-report-table-shell mx-4 mb-3 overflow-x-auto"><table className="w-full text-sm"><thead className="text-left text-xs uppercase tracking-wide"><tr>{preview.columns.map((column) => <th key={column.key} className="nx-table-header-cell whitespace-nowrap px-4 py-3 font-semibold">{column.label}</th>)}</tr></thead><tbody>{preview.results.map((row, index) => <tr key={`${row.receipt_no ?? row.return_ref ?? row.sku ?? "row"}-${index}`} className="nx-table-row nx-table-row--hoverable">{preview.columns.map((column) => <td key={column.key} className="nx-table-cell px-4 py-3 text-[var(--text-secondary)]">{formatCell(column.key, row[column.key])}</td>)}</tr>)}</tbody></table></div>
          <div className="flex items-center justify-between gap-3 border-t border-[var(--border-subtle)] px-4 py-3"><span aria-current="page" className="nx-pagination-current px-2 py-1 text-xs font-semibold">{reportPreviewPageLabel(preview.page, preview.total_pages, preview.count)}</span><div className="flex gap-2"><Button variant="secondary" size="sm" disabled={preview.page <= 1} onClick={() => setPage((current) => current - 1)}>Previous</Button><Button variant="secondary" size="sm" disabled={preview.page >= preview.total_pages} onClick={() => setPage((current) => current + 1)}>Next</Button></div></div>
        </>}
      </section>

      <section className="nx-report-export-panel flex flex-wrap items-center justify-between gap-3 p-4">
        <div><p className="flex items-center gap-2 font-semibold text-[var(--text-primary)]"><Download size={17} className="text-[var(--primary-600)]" />Export complete filtered data</p><p className="mt-1 text-xs text-[var(--text-secondary)]">Pagination affects only this preview. PDF detail exports disclose their row limit.</p></div>
        <div className="flex flex-wrap gap-2"><Button variant="secondary" size="sm" loading={downloading === "csv"} onClick={() => void download("csv")}>CSV</Button><Button variant="secondary" size="sm" loading={downloading === "xlsx"} icon={<FileSpreadsheet size={15} />} onClick={() => void download("xlsx")}>Excel</Button><Button variant="secondary" size="sm" loading={downloading === "pdf"} icon={<FileText size={15} />} onClick={() => void download("pdf")}>PDF</Button></div>
      </section>
    </div>
  );
}
