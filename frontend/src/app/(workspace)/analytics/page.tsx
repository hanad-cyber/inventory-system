"use client";

import { DateRangeFilter, ProductFilter } from "@/components/report-filters";
import { Button, Card, SkeletonChart, SkeletonStatCard, StatCard } from "@/components/ui";
import { api } from "@/lib/api";
import {
  getReportDateRange,
  getRevenueGrouping,
  type ReportDatePreset,
  type ReportDateRange,
} from "@/lib/report-date-ranges";
import { loadAllProductOptions } from "@/lib/report-products";
import type { Product } from "@/lib/types";
import { getErrorMessage } from "@/lib/types";
import { BarChart3, Boxes, LineChart as LineChartIcon, PackageCheck, RefreshCw, RotateCcw, ShoppingCart, Wallet } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

type AnalyticsData = {
  summary: {
    current_stock: string;
    units_sold: string;
    units_returned: string;
    net_units_sold: string;
    sales_revenue: string;
  };
  charts: {
    sales_over_time: Array<{
      day: string;
      x_label: string;
      units_sold: string;
      units_returned: string;
      net_units_sold: string;
      sales_revenue: string;
    }>;
    best_selling_products: Array<{
      product_id: string;
      sku: string;
      name: string;
      net_units_sold: string;
      sales_revenue: string;
    }>;
    sales_by_cashier: Array<{
      cashier: string;
      sales_count: number;
      sales_revenue: string;
    }>;
  };
};

const initialRange = getReportDateRange("this_month");

function money(value: string | number) {
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
  }).format(Number(value || 0));
}

function moneyAxis(value: string | number) {
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    maximumFractionDigits: 0,
  }).format(Number(value || 0));
}

function number(value: string | number) {
  return new Intl.NumberFormat("en-US", { maximumFractionDigits: 2 }).format(Number(value || 0));
}

export default function AnalyticsPage() {
  const [preset, setPreset] = useState<ReportDatePreset>("this_month");
  const [range, setRange] = useState<ReportDateRange>(initialRange);
  const [productId, setProductId] = useState("");
  const [products, setProducts] = useState<Product[]>([]);
  const [data, setData] = useState<AnalyticsData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const revenueGrouping = useMemo(
    () => getRevenueGrouping(preset, range),
    [preset, range],
  );

  useEffect(() => {
    void loadAllProductOptions(false)
      .then(setProducts)
      .catch((err) => setError(getErrorMessage(err)));
  }, []);

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const result = await api.dashboardAnalytics({
        ...range,
        productId: productId || undefined,
        revenueGrouping,
      }) as AnalyticsData;
      setData(result);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [productId, range, revenueGrouping]);

  useEffect(() => {
    void load();
  }, [load]);

  const changeRange = (nextPreset: ReportDatePreset, nextRange: ReportDateRange) => {
    if (!nextRange.startDate || !nextRange.endDate || nextRange.startDate > nextRange.endDate) return;
    setPreset(nextPreset);
    setRange(nextRange);
  };

  const hasSales = Number(data?.summary.units_sold || 0) > 0 || Number(data?.summary.units_returned || 0) > 0;
  const tooltipStyle = {
    background: "var(--surface-card)",
    border: "1px solid var(--border-default)",
    borderRadius: "var(--radius-md)",
    color: "var(--text-primary)",
  };

  const unitsValues = data
    ? data.charts.sales_over_time.map((d) => Number(d.net_units_sold || 0))
    : [];
  const minUnits = unitsValues.length ? Math.min(...unitsValues, 0) : 0;
  const maxUnits = unitsValues.length ? Math.max(...unitsValues, 0) : 1;
  const adjustedMin = minUnits;
  const adjustedMax = maxUnits === minUnits ? minUnits + 1 : maxUnits;
  const rangeUnits = adjustedMax - adjustedMin;
  const unitsTickCount = rangeUnits < 5 ? rangeUnits + 1 : undefined;

  const maxBestSellingUnits = data
    ? Math.max(...data.charts.best_selling_products.map((p) => Number(p.net_units_sold || 0)), 1)
    : 1;

  return (
    <div className="space-y-6 pb-10">
      <div
        className="flex flex-wrap items-end justify-between gap-4 rounded-[var(--radius-lg)] border p-4"
        style={{ background: "var(--surface-card)", borderColor: "var(--border-default)" }}
      >
        <div className="flex flex-1 flex-wrap items-end gap-4">
          <DateRangeFilter preset={preset} {...range} onChange={changeRange} />
          <ProductFilter products={products} value={productId} onChange={setProductId} />
        </div>
        <Button variant="ghost" size="sm" onClick={() => void load()} loading={loading} icon={<RefreshCw size={16} />}>
          Refresh Data
        </Button>
      </div>

      {error && (
        <div role="alert" className="rounded-[var(--radius-lg)] border border-[var(--danger-500)] bg-[var(--danger-50)] p-4 text-sm text-[var(--danger-700)]">
          {error}
        </div>
      )}

      {loading || !data ? (
        <>
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5">
            {Array.from({ length: 5 }, (_, index) => <SkeletonStatCard key={index} />)}
          </div>
          <SkeletonChart />
        </>
      ) : (
        <>
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5">
            <StatCard label="Current Stock" value={number(data.summary.current_stock)} icon={<Boxes size={20} />} variant="default" trend="Live value" />
            <StatCard label="Units Sold" value={number(data.summary.units_sold)} icon={<ShoppingCart size={20} />} variant="primary" trend="Completed sales" />
            <StatCard label="Units Returned" value={number(data.summary.units_returned)} icon={<RotateCcw size={20} />} variant="warning" trend="Customer returns" />
            <StatCard label="Net Units Sold" value={number(data.summary.net_units_sold)} icon={<PackageCheck size={20} />} variant="success" trend="Sold minus returned" />
            <StatCard label="Sales Revenue" value={money(data.summary.sales_revenue)} icon={<Wallet size={20} />} variant="success" trend="After discounts and refunds" />
          </div>

          {!hasSales && (
            <div className="rounded-[var(--radius-lg)] border border-[var(--border-default)] bg-[var(--surface-card)] px-4 py-3 text-center text-sm text-[var(--text-secondary)]">
              No sales found for this period.
            </div>
          )}

          <div className="grid gap-6 xl:grid-cols-2">
            <Card className="flex h-[380px] flex-col !p-6" title="Best-Selling Products">
              {data.charts.best_selling_products.length === 0 ? (
                <div className="flex h-full flex-col items-center justify-center text-center">
                  <BarChart3 size={46} className="mb-3 text-[var(--gray-300)]" />
                  <p className="text-sm font-medium text-[var(--text-secondary)]">No sales in this period.</p>
                </div>
              ) : (
                <div className="mt-4 flex-1">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={data.charts.best_selling_products} margin={{ top: 10, right: 10, left: -20, bottom: 0 }}>
                      <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="var(--border-subtle)" />
                      <XAxis
                        dataKey="name"
                        stroke="var(--text-tertiary)"
                        fontSize={11}
                        tickLine={false}
                        axisLine={false}
                        dy={10}
                        tickFormatter={(value) => String(value).length > 13 ? `${String(value).slice(0, 11)}...` : String(value)}
                      />
                      <YAxis
                        stroke="var(--text-tertiary)"
                        fontSize={12}
                        tickLine={false}
                        axisLine={false}
                        allowDecimals={false}
                        domain={[0, maxBestSellingUnits]}
                        tickCount={maxBestSellingUnits < 5 ? maxBestSellingUnits + 1 : 5}
                      />
                      <Tooltip
                        cursor={{ fill: "var(--gray-50)" }}
                        contentStyle={tooltipStyle}
                        formatter={(value) => [number(String(value)), "Net Units"]}
                      />
                      <Bar dataKey="net_units_sold" name="Net Units" fill="var(--primary-500)" radius={[6, 6, 0, 0]} maxBarSize={48} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              )}
            </Card>

            <Card className="flex h-[380px] flex-col !p-6" title="Net Units Sold Over Time">
              {data.charts.sales_over_time.length === 0 ? (
                <div className="flex h-full flex-col items-center justify-center text-center">
                  <LineChartIcon size={46} className="mb-3 text-[var(--gray-300)]" />
                  <p className="text-sm font-medium text-[var(--text-secondary)]">No sales in this period.</p>
                </div>
              ) : (
                <div className="mt-4 flex-1">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={data.charts.sales_over_time} margin={{ top: 10, right: 10, left: -18, bottom: 0 }}>
                      <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="var(--border-subtle)" />
                      <XAxis dataKey="x_label" stroke="var(--text-tertiary)" fontSize={12} tickLine={false} axisLine={false} dy={10} />
                      <YAxis
                        stroke="var(--text-tertiary)"
                        fontSize={12}
                        tickLine={false}
                        axisLine={false}
                        allowDecimals={false}
                        domain={[adjustedMin, adjustedMax]}
                        tickCount={unitsTickCount}
                      />
                      <Tooltip
                        cursor={false}
                        content={({ active, payload, label }) => {
                          if (active && payload && payload.length) {
                            const val = payload[0].value;
                            return (
                              <div className="rounded-[var(--radius-md)] border p-2 text-xs" style={tooltipStyle}>
                                {label} — {val} {Number(val) === 1 ? "unit" : "units"}
                              </div>
                            );
                          }
                          return null;
                        }}
                      />
                      <Bar dataKey="net_units_sold" fill="var(--info-500)" radius={[4, 4, 0, 0]} maxBarSize={48} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              )}
            </Card>

            <Card className="flex h-[380px] flex-col !p-6" title="Revenue Over Time">
              {data.charts.sales_over_time.length === 0 ? (
                <div className="flex h-full flex-col items-center justify-center text-center">
                  <LineChartIcon size={46} className="mb-3 text-[var(--gray-300)]" />
                  <p className="text-sm font-medium text-[var(--text-secondary)]">No sales in this period.</p>
                </div>
              ) : (
                <div className="mt-4 flex-1">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={data.charts.sales_over_time} margin={{ top: 10, right: 10, left: -18, bottom: 0 }}>
                      <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="var(--border-subtle)" />
                      <XAxis dataKey="x_label" stroke="var(--text-tertiary)" fontSize={12} tickLine={false} axisLine={false} dy={10} />
                      <YAxis stroke="var(--text-tertiary)" fontSize={12} tickLine={false} axisLine={false} tickFormatter={moneyAxis} />
                      <Tooltip
                        cursor={false}
                        content={({ active, payload, label }) => {
                          if (active && payload && payload.length) {
                            return (
                              <div className="rounded-[var(--radius-md)] border p-2 text-xs" style={tooltipStyle}>
                                {label} — {money(payload[0].value)}
                              </div>
                            );
                          }
                          return null;
                        }}
                      />
                      <Bar dataKey="sales_revenue" fill="var(--success-500)" radius={[4, 4, 0, 0]} maxBarSize={48} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              )}
            </Card>
          </div>

          <Card title="Sales by Cashier" subtitle="Completed sales after refunds" className="!p-5">
            <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
              {data.charts.sales_by_cashier.length === 0 ? (
                <p className="py-6 text-sm text-[var(--text-secondary)]">No cashier sales in this period.</p>
              ) : data.charts.sales_by_cashier.map((cashier) => (
                <div key={cashier.cashier} className="rounded-[var(--radius-lg)] border border-[var(--border-subtle)] bg-[var(--surface-ground)] p-3">
                  <div className="flex items-center justify-between gap-3">
                    <div className="min-w-0">
                      <p className="truncate text-sm font-semibold text-[var(--text-primary)]">{cashier.cashier}</p>
                      <p className="text-xs text-[var(--text-tertiary)]">{cashier.sales_count} sales</p>
                    </div>
                    <p className="shrink-0 text-sm font-semibold text-[var(--success-600)]">{money(cashier.sales_revenue)}</p>
                  </div>
                </div>
              ))}
            </div>
          </Card>
        </>
      )}
    </div>
  );
}
