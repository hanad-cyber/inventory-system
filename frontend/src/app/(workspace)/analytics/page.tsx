"use client";

import { Button, Card, useToast } from "@/components/ui";
import { api } from "@/lib/api";
import { useDateRange } from "@/contexts/date-context";
import { getErrorMessage } from "@/lib/types";
import { formatCurrency } from "@/lib/currency";
import { AlertCircle, BarChart3, LineChart as LineChartIcon, PackageSearch, RefreshCw, TrendingUp } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

type TopMoverRow = { product__sku?: string; product__name?: string; moved?: number | string };
type ThroughputRow = { hour?: string; count?: number | string; amount?: number | string };

function asRecord(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" ? (value as Record<string, unknown>) : {};
}

export default function AnalyticsPage() {
  const { addToast } = useToast();
  const [dashboardData, setDashboardData] = useState<Record<string, unknown> | null>(null);
  const [cashierData, setCashierData] = useState<Record<string, unknown> | null>(null);
  const [loading, setLoading] = useState(true);
  const [mounted, setMounted] = useState(false);
  const { dateRange } = useDateRange();

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [dashboardRes, cashierRes] = await Promise.all([
        api.dashboardAnalytics(dateRange),
        api.cashierAnalytics(dateRange),
      ]);
      setDashboardData(dashboardRes);
      setCashierData(cashierRes);
    } catch (err) {
      addToast("error", getErrorMessage(err));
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

  const topMovers = useMemo(() => {
    const rawCharts = asRecord(dashboardData?.charts);
    const rows = Array.isArray(rawCharts.top_movers) ? (rawCharts.top_movers as TopMoverRow[]) : [];
    return rows.map((row) => ({
      sku: row.product__sku || "Unknown",
      name: row.product__name || "Unknown",
      moved: Math.abs(Number(row.moved ?? 0))
    }));
  }, [dashboardData]);

  const throughput = useMemo(() => {
    const rawData = asRecord(cashierData);
    const rows = Array.isArray(rawData.throughput) ? (rawData.throughput as ThroughputRow[]) : [];
    return rows.map((row) => {
      // Backend sends TruncHour datetime as ISO string e.g. "2025-05-01T09:00:00+03:00"
      let hourLabel = "??:??";
      if (row.hour) {
        const hourStr = String(row.hour);
        const tIndex = hourStr.indexOf("T");
        if (tIndex !== -1) {
          hourLabel = hourStr.slice(tIndex + 1, tIndex + 6); // "09:00"
        } else {
          hourLabel = hourStr.slice(0, 5);
        }
      }
      return {
        hour: hourLabel,
        count: Number(row.count ?? 0),
        amount: Number(row.amount ?? 0),
      };
    });
  }, [cashierData]);

  return (
    <div className="space-y-6 pb-10">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Business Intelligence</h1>
          <p className="text-sm text-[var(--text-secondary)] mt-1">
            Real-time performance metrics and demand forecasting.
          </p>
        </div>
        <Button
          variant="ghost"
          size="sm"
          onClick={load}
          loading={loading}
          icon={<RefreshCw size={16} />}
        >
          Refresh Data
        </Button>
      </div>

      {/* ── Main Charts Row ── */}
      <div className="grid gap-6 xl:grid-cols-2">
        <Card
          className="!p-6 flex flex-col h-[400px]"
          title="Velocity (Top Movers)"
        >
          <div className="flex-1 mt-4">
            {mounted && !loading ? (
              topMovers.length === 0 ? (
                <div className="h-full flex flex-col items-center justify-center text-center">
                  <BarChart3 size={48} style={{ color: "var(--gray-300)" }} className="mb-3" />
                  <p className="text-sm font-medium" style={{ color: "var(--text-secondary)" }}>
                    No movement data
                  </p>
                  <p className="text-xs mt-1" style={{ color: "var(--text-tertiary)" }}>
                    Process some sales to see top movers here
                  </p>
                </div>
              ) : (
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={topMovers} margin={{ top: 10, right: 10, left: -20, bottom: 0 }}>
                    <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="var(--border-subtle)" />
                    <XAxis
                      dataKey="name"
                      stroke="var(--text-tertiary)"
                      fontSize={11}
                      tickLine={false}
                      axisLine={false}
                      dy={10}
                      tickFormatter={(value) => String(value).length > 12 ? `${String(value).slice(0, 10)}...` : String(value)}
                    />
                    <YAxis
                      stroke="var(--text-tertiary)"
                      fontSize={12}
                      tickLine={false}
                      axisLine={false}
                    />
                    <Tooltip
                      cursor={{ fill: "var(--gray-50)" }}
                      content={({ active, payload }) => {
                        if (active && payload && payload.length) {
                          const data = payload[0].payload as { name: string; sku: string; moved: number };
                          return (
                            <div className="p-3 bg-[var(--surface-card)] border border-[var(--border-default)] rounded-xl shadow-lg text-xs space-y-1">
                              <p className="font-bold text-[var(--text-primary)]">{data.name}</p>
                              <p className="font-mono text-[var(--text-tertiary)] uppercase tracking-wider">SKU: {data.sku}</p>
                              <p className="font-semibold text-[var(--primary-600)] mt-1">
                                {Number(data.moved).toLocaleString()} Units Moved
                              </p>
                            </div>
                          );
                        }
                        return null;
                      }}
                    />
                    <Bar
                      dataKey="moved"
                      fill="var(--primary-500)"
                      radius={[6, 6, 0, 0]}
                      maxBarSize={48}
                    />
                  </BarChart>
                </ResponsiveContainer>
              )
            ) : (
              <div className="h-full rounded-2xl bg-[var(--gray-50)] animate-pulse" />
            )}
          </div>
        </Card>

        <Card
          className="!p-6 flex flex-col h-[400px]"
          title="Cashier Throughput"
        >
          <div className="flex-1 mt-4">
            {mounted && !loading ? (
              throughput.length === 0 ? (
                <div className="h-full flex flex-col items-center justify-center text-center">
                  <LineChartIcon size={48} style={{ color: "var(--gray-300)" }} className="mb-3" />
                  <p className="text-sm font-medium" style={{ color: "var(--text-secondary)" }}>
                    No throughput data
                  </p>
                  <p className="text-xs mt-1" style={{ color: "var(--text-tertiary)" }}>
                    Cashier transactions will appear here once sales are processed
                  </p>
                </div>
              ) : (
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={throughput} margin={{ top: 10, right: 10, left: -20, bottom: 0 }}>
                    <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="var(--border-subtle)" />
                    <XAxis
                      dataKey="hour"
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
                      formatter={(val: number | string | undefined, name: string | undefined) => [
                        name === "amount" ? formatCurrency(val) : val,
                        name === "amount" ? "Revenue" : "Transactions",
                      ]}
                      labelStyle={{ color: "var(--text-secondary)", marginBottom: "4px" }}
                    />
                    <Line
                      type="monotone"
                      dataKey="amount"
                      stroke="var(--success-500)"
                      strokeWidth={3}
                      dot={{ r: 4, strokeWidth: 2, fill: "var(--surface-card)" }}
                      activeDot={{ r: 6, strokeWidth: 0, fill: "var(--success-600)" }}
                    />
                    <Line
                      type="monotone"
                      dataKey="count"
                      stroke="var(--info-500)"
                      strokeWidth={3}
                      dot={{ r: 4, strokeWidth: 2, fill: "var(--surface-card)" }}
                      activeDot={{ r: 6, strokeWidth: 0, fill: "var(--info-600)" }}
                    />
                  </LineChart>
                </ResponsiveContainer>
              )
            ) : (
              <div className="h-full rounded-2xl bg-[var(--gray-50)] animate-pulse" />
            )}
          </div>
        </Card>
      </div>

      {/* ── Smart Forecast Pack ── */}
      <section>
        <div className="mb-4">
          <h2 className="text-xl font-bold tracking-tight">Smart Forecast Pack</h2>
          <p className="text-sm text-[var(--text-secondary)] mt-1">
            Predictive insights based on your selected movement history.
          </p>
        </div>

        <div className="grid gap-4 md:grid-cols-3">
          <Card className="!p-5 border-t-4 border-t-[var(--info-500)] flex flex-col h-full">
            <div className="flex items-center gap-3 mb-3">
              <div className="p-2 bg-[var(--info-50)] rounded-[var(--radius-md)] text-[var(--info-600)]">
                <TrendingUp size={20} />
              </div>
              <h4 className="font-semibold text-[var(--text-primary)]">Demand Forecast</h4>
            </div>
            <p className="text-sm text-[var(--text-secondary)] leading-relaxed flex-1">
              <em className="text-[var(--text-tertiary)]">Forecasting module requires 90 days of sales data to generate projections.</em> View your top movers in the chart above to identify fast-selling items.
            </p>
          </Card>

          <Card className="!p-5 border-t-4 border-t-[var(--warning-500)] flex flex-col h-full">
            <div className="flex items-center gap-3 mb-3">
              <div className="p-2 bg-[var(--warning-50)] rounded-[var(--radius-md)] text-[var(--warning-600)]">
                <PackageSearch size={20} />
              </div>
              <h4 className="font-semibold text-[var(--text-primary)]">Dead Stock</h4>
            </div>
            <p className="text-sm text-[var(--text-secondary)] leading-relaxed flex-1">
              Products with no sales in the last 90 days are flagged as dead stock. Check the Dashboard low-stock and dead-stock alerts for specific items requiring attention.
            </p>
          </Card>

          <Card className="!p-5 border-t-4 border-t-[var(--success-500)] flex flex-col h-full">
            <div className="flex items-center gap-3 mb-3">
              <div className="p-2 bg-[var(--success-50)] rounded-[var(--radius-md)] text-[var(--success-600)]">
                <AlertCircle size={20} />
              </div>
              <h4 className="font-semibold text-[var(--text-primary)]">Inventory Signals</h4>
            </div>
            <p className="text-sm text-[var(--text-secondary)] leading-relaxed flex-1">
              Inventory signals are available on the Dashboard. Navigate there to view low stock alerts, dead stock warnings, and reorder recommendations based on your actual sales data.
            </p>
          </Card>
        </div>
      </section>
    </div>
  );
}
