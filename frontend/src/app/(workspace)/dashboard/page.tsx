"use client";

import {
  Card,
  StatCard,
  SkeletonStatCard,
  SkeletonChart,
  SkeletonTable,
  useToast,
} from "@/components/ui";
import { api } from "@/lib/api";
import { useDateRange } from "@/contexts/date-context";
import { getErrorMessage } from "@/lib/types";
import { formatCurrency } from "@/lib/currency";
import { useWorkspaceAccess } from "@/components/workspace-shell";
import { AlertTriangle, Boxes, CheckCircle, Clock, PackageSearch, TrendingUp, BarChart3, PieChart as PieChartIcon, Store } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Area,
  AreaChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

const SHORT_MONTH = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

function formatChartDate(raw: string): string {
  // Backend sends ISO dates like "2025-05-01"
  const parts = raw.split("-");
  if (parts.length === 3) {
    const month = SHORT_MONTH[Number(parts[1]) - 1] ?? parts[1];
    return `${month} ${Number(parts[2])}`;
  }
  return raw.slice(5, 10);
}

const pieColors = [
  "var(--primary-500)",
  "var(--info-500)",
  "var(--danger-500)",
  "var(--warning-500)",
];

export default function DashboardPage() {
  const { addToast } = useToast();
  const [data, setData] = useState<Record<string, unknown> | null>(null);
  const [aiData, setAiData] = useState<{
    low_stock: Array<{
      product_id: string;
      product__sku: string;
      product__name: string;
      quantity_on_hand: string;
      product__reorder_level: string;
    }>;
    dead_stock: Array<{
      product_id: string;
      product__sku: string;
      product__name: string;
      quantity_on_hand: string;
    }>;
  } | null>(null);
  const [loading, setLoading] = useState(true);
  const [mounted, setMounted] = useState(false);
  const [lastUpdated, setLastUpdated] = useState<Date | null>(null);
  const { dateRange } = useDateRange();
  const { hasPermission } = useWorkspaceAccess();
  const canViewSales = hasPermission("view_sales");

  // Shift summary (managers only)
  const [shiftData, setShiftData] = useState<{
    shifts: Array<{ id: string; cashier_email: string | null; opened_at: string | null; closed_at: string | null; opening_float: string; expected_total: string; counted_total: string | null; variance: string }>;
    summary: { total_shifts: number; open_shifts: number; total_variance: string };
  } | null>(null);
  const [shiftLoading, setShiftLoading] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [analytics, insights] = await Promise.allSettled([
        api.dashboardAnalytics(dateRange),
        api.aiInsights(),
      ]);

      if (analytics.status === "fulfilled") {
        setData(analytics.value);
      } else {
        addToast("error", getErrorMessage(analytics.reason));
      }

      if (insights.status === "fulfilled") {
        setAiData(insights.value);
      }
      setLastUpdated(new Date());
    } finally {
      setLoading(false);
    }
  }, [addToast, dateRange]);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    setMounted(true);
  }, []);

  useEffect(() => {
    if (!canViewSales) return;
    async function fetchShifts() {
      setShiftLoading(true);
      try {
        const data = await api.shiftSummary();
        setShiftData(data);
      } catch {
        // Non-critical; don't toast
      } finally {
        setShiftLoading(false);
      }
    }
    void fetchShifts();
  }, [canViewSales]);

  /* ═══════════════════════════════════════
     Data Transformation
     ═══════════════════════════════════════ */

  const summary =
    (data?.summary as {
      total_products?: number;
      low_stock_count?: number;
      total_revenue?: number;
      total_revenue_30d?: number;
    }) ?? {};

  const revenueTrend = useMemo(() => {
    const raw = ((data?.charts as {
      revenue_trend?: Array<{
        day?: string;
        amount?: number | string;
        amount__sum?: number | string;
        date?: string;
      }>;
    })?.revenue_trend ?? []) as Array<Record<string, unknown>>;
    if (!raw.length) {
      return [];
    }
    return raw.map((point) => ({
      day: formatChartDate(String(point.day ?? point.date ?? "")),
      amount: Number(point.amount ?? point.amount__sum ?? 0),
    }));
  }, [data]);

  const paymentBreakdown = useMemo(() => {
    const raw = ((data?.charts as {
      payment_breakdown?: Array<{ method: string; amount: number | string }>;
    })?.payment_breakdown ?? []) as Array<{ method: string; amount: number | string }>;
    return raw.map((r) => ({ method: r.method, amount: Number(r.amount) }));
  }, [data]);

  const topMovers = useMemo(() => {
    const raw = ((data?.charts as {
      top_movers?: Array<{
        product__sku?: string;
        product__name?: string;
        moved?: string | number;
      }>;
    })?.top_movers ?? []) as Array<{
      product__sku?: string;
      product__name?: string;
      moved?: string | number;
    }>;
    return raw.length
      ? raw.map((row) => ({
        sku: row.product__sku ?? "-",
        name: row.product__name ?? "Unknown",
        moved: Math.abs(Number(row.moved ?? 0)),
      }))
      : [];
  }, [data]);

  const lowStockRows = (aiData?.low_stock ?? []).slice(0, 5);
  const deadStockRows = (aiData?.dead_stock ?? []).slice(0, 5);

  const maxMoved = Math.max(...topMovers.map((m) => m.moved), 1);
  const aiSignalCount =
    (aiData?.low_stock.length ?? 0) + (aiData?.dead_stock.length ?? 0);

  /* ═══════════════════════════════════════
     Renderers
     ═══════════════════════════════════════ */

  return (
    <div className="space-y-4 pb-10">
      {/* Last updated timestamp */}
      {lastUpdated && (
        <div className="flex items-center gap-1.5 text-xs text-[var(--text-tertiary)]">
          <Clock size={12} />
          <span>Last updated: {lastUpdated.toLocaleTimeString()}</span>
        </div>
      )}

      {/* ── KPI Row ── */}
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
        {loading ? (
          <>
            <SkeletonStatCard />
            <SkeletonStatCard />
            <SkeletonStatCard />
            <SkeletonStatCard />
          </>
        ) : (
          <>
            <Link href="/products" className="block transition-transform hover:scale-[1.02]">
              <StatCard
                label="Total Products"
                value={summary.total_products ?? 0}
                icon={<Boxes size={20} />}
                variant="default"
                trend="View catalog →"
              />
            </Link>
            <Link href="/inventory/adjustments" className="block transition-transform hover:scale-[1.02]">
              <StatCard
                label="Low Stock Alerts"
                value={summary.low_stock_count ?? 0}
                icon={<AlertTriangle size={20} />}
                variant="warning"
                trend="Need reorder attention"
                trendDirection={
                  (summary.low_stock_count ?? 0) > 0 ? "down" : "neutral"
                }
              />
            </Link>
            <Link href="/reports" className="block transition-transform hover:scale-[1.02]">
              <StatCard
                label="Revenue"
                value={formatCurrency(summary.total_revenue ?? summary.total_revenue_30d)}
                icon={<TrendingUp size={20} />}
                variant="success"
                trend="Selected range →"
              />
            </Link>
            <Link href="/analytics" className="block transition-transform hover:scale-[1.02]">
              <StatCard
                label="AI Signals"
                value={aiSignalCount}
                icon={<PackageSearch size={20} />}
                variant={aiSignalCount > 0 ? "primary" : "default"}
                trend="View analytics →"
              />
            </Link>
          </>
        )}
      </div>

      {/* ── Shift Summary (Managers only) ── */}
      {canViewSales && (
        <div className="grid gap-4 md:grid-cols-3">
          {shiftLoading || !shiftData ? (
            <>
              <SkeletonStatCard />
              <SkeletonStatCard />
              <SkeletonStatCard />
            </>
          ) : (
            <>
              <Link href="/analytics" className="block transition-transform hover:scale-[1.02]">
                <StatCard
                  label="Today's Shifts"
                  value={shiftData.summary.total_shifts}
                  icon={<Store size={20} />}
                  variant="default"
                  trend={`${shiftData.summary.open_shifts} still open →`}
                  trendDirection="neutral"
                />
              </Link>
              <StatCard
                label="Expected Float"
                value={formatCurrency(
                  shiftData.shifts.reduce((sum, s) => sum + Number(s.expected_total || 0), 0)
                )}
                icon={<BarChart3 size={20} />}
                variant="default"
                trend="Cashier expected →"
                trendDirection="neutral"
              />
              <StatCard
                label="Shift Variance"
                value={formatCurrency(shiftData.summary.total_variance)}
                icon={<Clock size={20} />}
                variant={Number(shiftData.summary.total_variance) === 0 ? "success" : "warning"}
                trend={Number(shiftData.summary.total_variance) === 0 ? "Balanced →" : "Discrepancy detected →"}
                trendDirection={Number(shiftData.summary.total_variance) === 0 ? "up" : "down"}
              />
            </>
          )}
        </div>
      )}

      {/* ── Main Bento Grid ── */}
      <div className="grid gap-4 grid-cols-1 md:grid-cols-6 xl:grid-cols-12 auto-rows-[minmax(0,1fr)]">
        <Card
          className="md:col-span-6 xl:col-span-8 xl:row-span-2 !p-5 flex flex-col"
          title="Revenue Trend"
          subtitle="Revenue for the selected date range"
        >
          <div className="mt-4 flex-1 min-h-[300px] w-full">
            {loading || !mounted ? (
              <SkeletonChart height={300} />
            ) : revenueTrend.length === 0 ? (
              <div className="h-full flex flex-col items-center justify-center text-center">
                <BarChart3 size={48} style={{ color: "var(--gray-300)" }} className="mb-3" />
                <p className="text-sm font-medium" style={{ color: "var(--text-secondary)" }}>
                  No revenue data
                </p>
                <p className="text-xs mt-1" style={{ color: "var(--text-tertiary)" }}>
                  Try selecting a different date range
                </p>
              </div>
            ) : (
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={revenueTrend} margin={{ top: 10, right: 10, left: -20, bottom: 0 }}>
                  <defs>
                    <linearGradient
                      id="colorRevenue"
                      x1="0"
                      y1="0"
                      x2="0"
                      y2="1"
                    >
                      <stop
                        offset="5%"
                        stopColor="var(--primary-500)"
                        stopOpacity={0.25}
                      />
                      <stop
                        offset="95%"
                        stopColor="var(--primary-500)"
                        stopOpacity={0}
                      />
                    </linearGradient>
                  </defs>
                  <CartesianGrid
                    strokeDasharray="4 4"
                    stroke="var(--border-subtle)"
                    vertical={false}
                  />
                  <XAxis
                    dataKey="day"
                    stroke="var(--text-tertiary)"
                    fontSize={12}
                    tickLine={false}
                    axisLine={false}
                    dy={10}
                  />
                  <YAxis
                    stroke="var(--text-tertiary)"
                    fontSize={12}
                    tickLine={false}
                    axisLine={false}
                    tickFormatter={(value) => formatCurrency(value)}
                  />
                  <Tooltip
                    contentStyle={{
                      borderRadius: "var(--radius-lg)",
                      border: "1px solid var(--border-default)",
                      boxShadow: "var(--shadow-md)",
                      background: "var(--surface-card)",
                      color: "var(--text-primary)",
                      fontSize: "13px",
                      fontWeight: 500,
                    }}
                    itemStyle={{
                      color: "var(--primary-600)",
                    }}
                    formatter={(val: number | string | undefined) => [formatCurrency(val), "Revenue"]}
                  />
                  <Area
                    type="monotone"
                    dataKey="amount"
                    stroke="var(--primary-600)"
                    fill="url(#colorRevenue)"
                    strokeWidth={3}
                  />
                </AreaChart>
              </ResponsiveContainer>
            )}
          </div>
        </Card>

        <Card
          className="md:col-span-3 xl:col-span-4 xl:row-span-1 !p-5 flex flex-col"
          title="Payment Split"
          subtitle="Revenue by method"
        >
          <div className="mt-2 flex-1 min-h-[220px] w-full flex flex-col justify-center">
            {loading || !mounted ? (
              <SkeletonChart height={220} />
            ) : paymentBreakdown.length === 0 ? (
              <div className="h-full flex flex-col items-center justify-center text-center">
                <PieChartIcon size={48} style={{ color: "var(--gray-300)" }} className="mb-3" />
                <p className="text-sm font-medium" style={{ color: "var(--text-secondary)" }}>
                  No payment data
                </p>
                <p className="text-xs mt-1" style={{ color: "var(--text-tertiary)" }}>
                  No transactions in selected period
                </p>
              </div>
            ) : (
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie
                    data={paymentBreakdown}
                    dataKey="amount"
                    nameKey="method"
                    innerRadius={60}
                    outerRadius={90}
                    paddingAngle={3}
                    stroke="none"
                  >
                    {paymentBreakdown.map((entry, idx) => (
                      <Cell
                        key={entry.method}
                        fill={pieColors[idx % pieColors.length]}
                      />
                    ))}
                  </Pie>
                  <Tooltip
                    contentStyle={{
                      borderRadius: "var(--radius-lg)",
                      border: "none",
                      boxShadow: "var(--shadow-md)",
                      background: "var(--surface-card)",
                      fontSize: "13px",
                      fontWeight: 500,
                    }}
                    formatter={(val: number | string | undefined) => [formatCurrency(val), "Total"]}
                  />
                </PieChart>
              </ResponsiveContainer>
            )}
          </div>

          {/* Legend */}
          <div className="mt-auto pt-3 space-y-2.5 border-t border-[var(--border-subtle)]">
            {!loading &&
              paymentBreakdown.map((item, idx) => (
                <div
                  key={item.method}
                  className="flex items-center justify-between"
                >
                  <div className="flex items-center gap-2">
                    <div
                      className="w-3 h-3 rounded-sm"
                      style={{
                        background: pieColors[idx % pieColors.length],
                      }}
                    />
                    <span
                      className="text-sm capitalize font-medium"
                      style={{ color: "var(--text-secondary)" }}
                    >
                      {item.method.replace("_", " ")}
                    </span>
                  </div>
                  <span
                    className="text-sm font-semibold"
                    style={{ color: "var(--text-primary)" }}
                  >
                    {formatCurrency(item.amount)}
                  </span>
                </div>
              ))}
          </div>
        </Card>
        {/* Top Movers (Visual Bar List) */}
        <Card title="Top Movers" className="md:col-span-3 xl:col-span-4 xl:row-span-1 !p-5 flex flex-col">
          {loading ? (
            <SkeletonTable rows={3} />
          ) : (
            <div className="flex-1 space-y-4 mt-2">
              {topMovers.map((row) => (
                <div key={row.sku} className="group">
                  <div className="flex justify-between items-baseline mb-1.5">
                    <span
                      className="text-sm font-semibold truncate pr-2"
                      style={{ color: "var(--text-primary)" }}
                    >
                      {row.name}
                    </span>
                    <span
                      className="text-xs font-medium"
                      style={{ color: "var(--text-tertiary)" }}
                    >
                      {row.moved.toLocaleString()} units
                    </span>
                  </div>
                  <div
                    className="h-2 w-full rounded-full overflow-hidden"
                    style={{ background: "var(--gray-100)" }}
                  >
                    <div
                      className="h-full rounded-full transition-all duration-1000 ease-out"
                      style={{
                        width: `${(row.moved / maxMoved) * 100}%`,
                        background:
                          "linear-gradient(90deg, var(--primary-500) 0%, var(--info-500) 100%)",
                      }}
                    />
                  </div>
                </div>
              ))}
            </div>
          )}
        </Card>

        {/* Low Stock Queue */}
        <Card title="Low Stock Queue" className="md:col-span-3 xl:col-span-6 xl:row-span-1 !p-5 flex flex-col">
          {!loading && lowStockRows.length > 0 && (aiData?.low_stock.length ?? 0) > 5 && (
            <p className="text-xs font-medium mb-1" style={{ color: "var(--text-tertiary)" }}>
              Showing 5 of {aiData?.low_stock.length} items
            </p>
          )}
          {loading ? (
            <SkeletonTable rows={3} />
          ) : lowStockRows.length ? (
            <div className="flex-1 space-y-3 mt-2">
              {lowStockRows.map((row) => {
                const percent = Math.min(
                  100,
                  (Number(row.quantity_on_hand) / Number(row.product__reorder_level)) * 100
                );
                const isCritical = percent <= 25;
                return (
                  <div
                    key={row.product_id}
                    className="p-3 rounded-[var(--radius-lg)] border border-transparent transition-colors hover:bg-[var(--gray-50)] hover:border-[var(--border-subtle)]"
                  >
                    <div className="flex justify-between items-start mb-2">
                      <div className="min-w-0 pr-3">
                        <p
                          className="text-sm font-medium truncate"
                          style={{ color: "var(--text-primary)" }}
                        >
                          {row.product__name}
                        </p>
                        <p
                          className="text-xs font-mono mt-0.5"
                          style={{ color: "var(--text-tertiary)" }}
                        >
                          {row.product__sku}
                        </p>
                      </div>
                      <div className="text-right flex-shrink-0">
                        <p
                          className="text-sm font-bold"
                          style={{
                            color: isCritical
                              ? "var(--danger-600)"
                              : "var(--warning-600)",
                          }}
                        >
                          {row.quantity_on_hand}
                        </p>
                        <p
                          className="text-[10px] uppercase font-semibold tracking-wider mt-0.5"
                          style={{ color: "var(--text-tertiary)" }}
                        >
                          Min: {row.product__reorder_level}
                        </p>
                      </div>
                    </div>
                    {/* Mini progress bar */}
                    <div
                      className="h-1.5 w-full rounded-full overflow-hidden"
                      style={{ background: "var(--gray-100)" }}
                    >
                      <div
                        className="h-full rounded-full transition-all duration-1000 ease-out"
                        style={{
                          width: `${percent}%`,
                          background: isCritical
                            ? "var(--danger-500)"
                            : "var(--warning-500)",
                        }}
                      />
                    </div>
                  </div>
                );
              })}
            </div>
          ) : (
            <div className="flex-1 flex flex-col items-center justify-center text-center py-6">
              <CheckCircle size={28} style={{ color: "var(--success-400)" }} className="mb-2" />
              <p className="text-sm font-medium" style={{ color: "var(--text-secondary)" }}>
                Stock levels are healthy
              </p>
            </div>
          )}
          {!loading && lowStockRows.length > 0 && (
            <Link
              href="/inventory/adjustments"
              className="mt-3 text-xs font-bold text-[var(--primary-600)] hover:text-[var(--primary-700)] transition-colors"
            >
              View all low stock →
            </Link>
          )}
        </Card>

        {/* Dead Stock Alerts */}
        <Card title="Dead Stock Alerts" className="md:col-span-3 xl:col-span-6 xl:row-span-1 !p-5 flex flex-col">
          {!loading && deadStockRows.length > 0 && (aiData?.dead_stock.length ?? 0) > 5 && (
            <p className="text-xs font-medium mb-1" style={{ color: "var(--text-tertiary)" }}>
              Showing 5 of {aiData?.dead_stock.length} items
            </p>
          )}
          {loading ? (
            <SkeletonTable rows={3} />
          ) : deadStockRows.length ? (
            <div className="flex-1 space-y-3 mt-2">
              {deadStockRows.map((row) => (
                <div
                  key={row.product_id}
                  className="flex items-start gap-3 p-3 rounded-[var(--radius-lg)]"
                  style={{
                    background: "var(--warning-50)",
                    border: "1px solid var(--warning-100)",
                  }}
                >
                  <AlertTriangle
                    size={16}
                    className="mt-0.5 flex-shrink-0"
                    style={{ color: "var(--warning-600)" }}
                  />
                  <div className="min-w-0 flex-1">
                    <p
                      className="text-sm font-medium truncate"
                      style={{ color: "var(--warning-900)" }}
                    >
                      {row.product__name}
                    </p>
                    <p
                      className="text-xs mt-1"
                      style={{ color: "var(--warning-700)" }}
                    >
                      <span className="font-semibold">{row.quantity_on_hand}</span> units stagnant
                    </p>
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <div className="flex-1 flex flex-col items-center justify-center text-center py-6">
              <CheckCircle size={28} style={{ color: "var(--success-400)" }} className="mb-2" />
              <p className="text-sm font-medium" style={{ color: "var(--text-secondary)" }}>
                No dead stock detected
              </p>
            </div>
          )}
          {!loading && deadStockRows.length > 0 && (
            <Link
              href="/products"
              className="mt-3 text-xs font-bold text-[var(--primary-600)] hover:text-[var(--primary-700)] transition-colors"
            >
              View all dead stock →
            </Link>
          )}
        </Card>
      </div>
    </div>
  );
}
