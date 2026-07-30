"use client";

import { DateRangeFilter } from "@/components/report-filters";
import { Card, SkeletonChart, SkeletonStatCard, SkeletonTable, StatCard } from "@/components/ui";
import { useWorkspaceAccess } from "@/components/workspace-shell";
import { api } from "@/lib/api";
import { formatCurrency } from "@/lib/currency";
import {
  getReportDateRange,
  getRevenueGrouping,
  type ReportDatePreset,
  type ReportDateRange,
} from "@/lib/report-date-ranges";
import { getErrorMessage } from "@/lib/types";
import { AlertTriangle, BarChart3, Clock, PackageCheck, ReceiptText, Wallet } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  LabelList,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

type DashboardData = {
  summary: {
    total_products: number;
    low_stock_count: number;
    current_stock: string;
    open_cashier_shifts: number;
    sales_count: number;
    items_sold: string;
    sales_revenue: string;
  };
  charts: {
    revenue_trend: RevenuePoint[];
    best_selling_products: Array<{
      product_id: string;
      sku: string;
      name: string;
      net_units_sold: string;
      sales_revenue: string;
    }>;
  };
};

type RevenuePoint = {
  period_start: string;
  grouping: "hour" | "day" | "month";
  x_label: string;
  period_label: string;
  amount: string;
  amount_minor: number;
};

type LowStockProduct = {
  product_id: string;
  product__sku: string;
  product__name: string;
  quantity_on_hand: string;
  product__reorder_level: string;
};

const initialRange = getReportDateRange("today");

function number(value: string | number) {
  return new Intl.NumberFormat("en-US", { maximumFractionDigits: 2 }).format(Number(value || 0));
}

function formatMinorCurrency(minorValue: number, showCents = false) {
  const minor = Math.round(minorValue);
  const sign = minor < 0 ? "-" : "";
  const absolute = Math.abs(minor);
  const dollars = Math.floor(absolute / 100);
  const cents = absolute % 100;
  const dollarsText = dollars.toLocaleString("en-US");
  if (showCents && cents !== 0) {
    return `${sign}$${dollarsText}.${String(cents).padStart(2, "0")}`;
  }
  return `${sign}$${dollarsText}`;
}

function buildYAxis(values: number[]) {
  const dataMin = Math.min(0, ...values);
  const dataMax = Math.max(0, ...values);
  const span = Math.max(dataMax - dataMin, 100);
  const roughStep = Math.max(1, Math.ceil(span / 4));
  const magnitude = 10 ** Math.floor(Math.log10(roughStep));
  const step = Math.max(1, Math.ceil(roughStep / magnitude) * magnitude);
  const minimum = dataMin < 0 ? Math.floor(dataMin / step) * step : 0;
  let maximum = Math.ceil(dataMax / step) * step;
  if (maximum === minimum) maximum = minimum + step;

  const ticks: number[] = [];
  for (let tick = minimum; tick <= maximum; tick += step) {
    ticks.push(tick);
  }
  return { domain: [minimum, maximum] as [number, number], ticks };
}

export default function DashboardPage() {
  const { hasPermission } = useWorkspaceAccess();
  const canViewSales = hasPermission("view_sales");
  const [preset, setPreset] = useState<ReportDatePreset>("today");
  const [range, setRange] = useState<ReportDateRange>(initialRange);
  const [data, setData] = useState<DashboardData | null>(null);
  const [lowStock, setLowStock] = useState<LowStockProduct[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [lastUpdated, setLastUpdated] = useState<Date | null>(null);
  const revenueGrouping = useMemo(
    () => getRevenueGrouping(preset, range),
    [preset, range],
  );

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const [dashboard, insights] = await Promise.all([
        api.dashboardAnalytics({
          ...range,
          revenueGrouping,
        }) as Promise<DashboardData>,
        api.aiInsights(),
      ]);
      setData(dashboard);
      setLowStock(insights.low_stock);
      setLastUpdated(new Date());
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [range, revenueGrouping]);

  useEffect(() => {
    void load();
  }, [load]);

  const changeRange = (nextPreset: ReportDatePreset, nextRange: ReportDateRange) => {
    if (!nextRange.startDate || !nextRange.endDate || nextRange.startDate > nextRange.endDate) return;
    setPreset(nextPreset);
    setRange(nextRange);
  };

  const revenueTrend = useMemo(
    () => data?.charts.revenue_trend ?? [],
    [data],
  );
  const yAxis = useMemo(
    () => buildYAxis(revenueTrend.map((point) => point.amount_minor)),
    [revenueTrend],
  );
  const bestSelling = data?.charts.best_selling_products ?? [];
  const maxSold = Math.max(...bestSelling.map((product) => Number(product.net_units_sold)), 1);

  return (
    <div className="space-y-4 pb-10">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="flex min-h-10 items-center gap-1.5 text-xs text-[var(--text-tertiary)]">
          <Clock size={12} />
          <span>
            {lastUpdated ? `Last updated: ${lastUpdated.toLocaleTimeString()}` : "Loading current information..."}
          </span>
        </div>
        <DateRangeFilter preset={preset} {...range} onChange={changeRange} />
      </div>

      {error && (
        <div role="alert" className="rounded-[var(--radius-lg)] border border-[var(--danger-500)] bg-[var(--danger-50)] p-4 text-sm text-[var(--danger-700)]">
          {error}
        </div>
      )}

      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
        {loading || !data ? (
          Array.from({ length: 4 }, (_, index) => <SkeletonStatCard key={index} />)
        ) : (
          <>
            {canViewSales && (
              <>
                <StatCard label="Revenue" value={formatCurrency(data.summary.sales_revenue)} icon={<Wallet size={20} />} variant="success" trend="Selected range" />
                <StatCard label="Number of Sales" value={data.summary.sales_count} icon={<ReceiptText size={20} />} variant="primary" trend="Completed sales" />
                <StatCard label="Items Sold" value={number(data.summary.items_sold)} icon={<PackageCheck size={20} />} variant="default" trend="Before returns" />
              </>
            )}
            <StatCard label="Low-Stock Products" value={data.summary.low_stock_count} icon={<AlertTriangle size={20} />} variant="warning" trend="Need attention" />
          </>
        )}
      </div>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-6 xl:grid-cols-12">
        {canViewSales && (
          <Card
            className="flex min-h-[360px] flex-col md:col-span-6 xl:col-span-8 xl:row-span-2 !p-5"
            title="Sales Revenue Over Time"
            subtitle={`After discounts and refunds · Grouped by ${revenueGrouping}`}
          >
            <div className="mt-4 h-[280px]">
              {loading ? (
                <SkeletonChart height={280} />
              ) : revenueTrend.length === 0 ? (
                <div className="flex h-full flex-col items-center justify-center text-center">
                  <BarChart3 size={44} className="mb-3 text-[var(--gray-300)]" />
                  <p className="text-sm font-medium text-[var(--text-secondary)]">No sales found for this period</p>
                </div>
              ) : (
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={revenueTrend} margin={{ top: 24, right: 10, left: -8, bottom: 0 }}>
                    <CartesianGrid strokeDasharray="4 4" stroke="var(--border-subtle)" vertical={false} />
                    <XAxis
                      dataKey="x_label"
                      stroke="var(--text-tertiary)"
                      fontSize={12}
                      tickLine={false}
                      axisLine={false}
                      dy={10}
                      interval="preserveStartEnd"
                      minTickGap={24}
                    />
                    <YAxis
                      domain={yAxis.domain}
                      ticks={yAxis.ticks}
                      stroke="var(--text-tertiary)"
                      fontSize={12}
                      tickLine={false}
                      axisLine={false}
                      tickFormatter={(value) => formatMinorCurrency(Number(value), Number(value) % 100 !== 0)}
                    />
                    <Tooltip
                      cursor={{ fill: "var(--gray-50)" }}
                      content={({ active, payload }) => {
                        if (!active || !payload?.length) return null;
                        const point = payload[0].payload as RevenuePoint;
                        return (
                          <div className="rounded-[var(--radius-lg)] border border-[var(--border-default)] bg-[var(--surface-card)] p-3 text-xs shadow-[var(--shadow-md)]">
                            <p className="font-semibold text-[var(--text-primary)]">{point.period_label}</p>
                            <p className="mt-1 font-bold text-[var(--primary-600)]">
                              {formatMinorCurrency(point.amount_minor, true)}
                            </p>
                          </div>
                        );
                      }}
                    />
                    <Bar
                      dataKey="amount_minor"
                      name="Revenue"
                      fill="var(--primary-500)"
                      radius={[6, 6, 0, 0]}
                      maxBarSize={56}
                    >
                      {revenueTrend.length === 1 && (
                        <LabelList
                          dataKey="amount_minor"
                          position="top"
                          fill="var(--text-primary)"
                          fontSize={12}
                          fontWeight={700}
                          formatter={(value: unknown) => formatMinorCurrency(Number(value), true)}
                        />
                      )}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              )}
            </div>
          </Card>
        )}

        {canViewSales && (
          <Card title="Best-Selling Products" className="flex flex-col md:col-span-3 xl:col-span-4 !p-5">
            {loading ? (
              <SkeletonTable rows={3} />
            ) : bestSelling.length === 0 ? (
              <p className="py-10 text-center text-sm text-[var(--text-secondary)]">No sales in this period.</p>
            ) : (
              <div className="mt-2 flex-1 space-y-4">
                {bestSelling.slice(0, 5).map((product) => (
                  <div key={product.product_id}>
                    <div className="mb-1.5 flex items-baseline justify-between gap-3">
                      <div className="min-w-0">
                        <p className="truncate text-sm font-semibold text-[var(--text-primary)]">{product.name}</p>
                        <p className="text-[11px] text-[var(--text-tertiary)]">{product.sku}</p>
                      </div>
                      <span className="shrink-0 text-xs font-medium text-[var(--text-tertiary)]">
                        {number(product.net_units_sold)} sold
                      </span>
                    </div>
                    <div className="h-2 overflow-hidden rounded-full bg-[var(--gray-100)]">
                      <div
                        className="h-full rounded-full bg-[linear-gradient(90deg,var(--primary-500),var(--info-500))]"
                        style={{ width: `${Math.max(4, (Number(product.net_units_sold) / maxSold) * 100)}%` }}
                      />
                    </div>
                  </div>
                ))}
              </div>
            )}
          </Card>
        )}

        <Card title="Low-Stock Products" className="flex flex-col md:col-span-3 xl:col-span-4 !p-5">
          {loading ? (
            <SkeletonTable rows={3} />
          ) : lowStock.length === 0 ? (
            <p className="py-10 text-center text-sm text-[var(--text-secondary)]">No low-stock products.</p>
          ) : (
            <div className="mt-2 flex-1 space-y-2">
              {lowStock.slice(0, 5).map((product) => (
                <div key={product.product_id} className="rounded-[var(--radius-lg)] border border-transparent p-3 transition-colors hover:border-[var(--border-subtle)] hover:bg-[var(--gray-50)]">
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <p className="truncate text-sm font-semibold text-[var(--text-primary)]">{product.product__name}</p>
                      <p className="text-[11px] text-[var(--text-tertiary)]">{product.product__sku}</p>
                    </div>
                    <span className="shrink-0 rounded-full bg-[var(--warning-50)] px-2 py-0.5 text-xs font-semibold text-[var(--warning-700)]">
                      {number(product.quantity_on_hand)} / {number(product.product__reorder_level)}
                    </span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}
