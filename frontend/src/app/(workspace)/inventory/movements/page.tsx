"use client";

import { Button, Card, Input, Select, SkeletonTable, StatCard, useToast } from "@/components/ui";
import { apiRequest } from "@/lib/api";
import { getErrorMessage, type Movement } from "@/lib/types";
import clsx from "clsx";
import { ChevronDown, ChevronUp, History, RefreshCw, Search, TrendingDown, TrendingUp } from "lucide-react";
import { Fragment, useCallback, useEffect, useState } from "react";

type Response = { count: number; total_pages: number; results: Movement[]; summary?: { total: number; today_count: number; units_in: string; units_out: string } };
const number = (value: unknown) => Number(value ?? 0);
const quantity = (value: unknown) => number(value).toLocaleString(undefined, { maximumFractionDigits: 2 });

export default function MovementsPage() {
  const { addToast } = useToast();
  const [data, setData] = useState<Response>({ count: 0, total_pages: 1, results: [] });
  const [loading, setLoading] = useState(true);
  const [expanded, setExpanded] = useState<string | null>(null);
  const [filters, setFilters] = useState({ search: "", type: "", from: "", to: "" });

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const params = new URLSearchParams({ page_size: "100" });
      if (filters.search) params.set("search", filters.search);
      if (filters.type) params.set("type_group", filters.type);
      if (filters.from) params.set("date_from", filters.from);
      if (filters.to) params.set("date_to", filters.to);
      const result = await apiRequest<Response | Movement[]>(`/transactions?${params}`);
      setData(Array.isArray(result) ? { count: result.length, total_pages: 1, results: result } : result);
    } catch (error) { addToast("error", getErrorMessage(error)); }
    finally { setLoading(false); }
  }, [addToast, filters]);
  useEffect(() => { void load(); }, [load]);

  const summary = data.summary ?? { total: data.count, today_count: 0, units_in: "0", units_out: "0" };
  return <div className="space-y-6 pb-10">
    <div><h2 className="text-xl font-bold">Stock Movements</h2><p className="mt-1 text-sm text-[var(--text-secondary)]">View the history of every inventory change. Movements cannot be edited or deleted.</p></div>
    <div className="grid gap-4 md:grid-cols-3"><StatCard label="All Movements" value={quantity(summary.total)} icon={<History size={20} />} variant="primary" trend="Recorded history" /><StatCard label="Units In Today" value={`+${quantity(summary.units_in)}`} icon={<TrendingUp size={20} />} variant="success" trend="Stock added" /><StatCard label="Units Out Today" value={`-${quantity(summary.units_out)}`} icon={<TrendingDown size={20} />} variant="danger" trend="Stock removed" /></div>
    <Card className="overflow-hidden !p-0"><div className="flex items-center justify-between border-b border-[var(--border-subtle)] p-5"><div><h3 className="font-bold">Movement History</h3><p className="text-xs text-[var(--text-tertiary)]">{data.count} matching record{data.count === 1 ? "" : "s"}</p></div><Button variant="ghost" size="sm" icon={<RefreshCw size={14} />} onClick={() => void load()}>Refresh</Button></div>
      <div className="grid gap-3 border-b border-[var(--border-subtle)] p-4 sm:grid-cols-2 xl:grid-cols-4"><Input aria-label="Search movements" placeholder="Product or SKU" leadingIcon={<Search size={15} />} value={filters.search} onChange={(e) => setFilters((f) => ({ ...f, search: e.target.value }))}/><Select aria-label="Movement type" value={filters.type} onChange={(e) => setFilters((f) => ({ ...f, type: e.target.value }))} options={[{ value: "", label: "All Types" }, { value: "purchase", label: "Purchase" }, { value: "sale", label: "Sale" }, { value: "return", label: "Return" }, { value: "manual_adjustment", label: "Manual Adjustment" }, { value: "stock_take", label: "Stock Take Correction" }]}/><Input aria-label="From date" type="date" value={filters.from} onChange={(e) => setFilters((f) => ({ ...f, from: e.target.value }))}/><Input aria-label="To date" type="date" value={filters.to} onChange={(e) => setFilters((f) => ({ ...f, to: e.target.value }))}/></div>
      {loading ? <div className="p-5"><SkeletonTable rows={8}/></div> : data.results.length ? <div className="overflow-x-auto"><table className="w-full text-sm"><thead className="bg-[var(--surface-raised)] text-left text-xs uppercase text-[var(--text-tertiary)]"><tr>{["Date & time", "Type", "Product", "Change", "Reason", "Reference", ""].map((h) => <th key={h} className="px-3 py-3">{h}</th>)}</tr></thead><tbody>{data.results.map((movement) => { const change = number(movement.qty_delta); const open = expanded === movement.id; const label = movement.movement_label ?? (movement.reference_type === "stock_take" ? "Stock Take Correction" : change > 0 ? "Manual Adjustment In" : "Manual Adjustment Out"); return <Fragment key={movement.id}><tr className="cursor-pointer border-t border-[var(--border-subtle)] hover:bg-[var(--gray-50)]" onClick={() => setExpanded(open ? null : movement.id)}><td className="whitespace-nowrap px-3 py-3">{new Date(movement.created_at).toLocaleString()}</td><td className="px-3 py-3 font-semibold">{label}</td><td className="px-3 py-3"><p className="font-semibold">{movement.product_name}</p><p className="font-mono text-[10px] text-[var(--text-tertiary)]">{movement.product_sku}</p></td><td className={clsx("px-3 py-3 font-mono font-bold", change > 0 ? "text-[var(--success-600)]" : "text-[var(--danger-600)]")}>{change > 0 ? "+" : "-"}{quantity(Math.abs(change))}</td><td className="px-3 py-3">{movement.reason || "-"}</td><td className="px-3 py-3">{movement.business_reference || movement.reference_note || "-"}</td><td className="px-3 py-3">{open ? <ChevronUp size={16}/> : <ChevronDown size={16}/>}</td></tr>{open && <tr className="border-t border-[var(--border-subtle)] bg-[var(--gray-25)]"><td colSpan={7} className="px-5 py-4"><div className="grid gap-3 text-sm sm:grid-cols-3"><p><span className="block text-xs text-[var(--text-tertiary)]">Performed by</span>{movement.performed_by_name || "-"}</p><p><span className="block text-xs text-[var(--text-tertiary)]">Approved by</span>{movement.approved_by_name || "Not required"}</p><p><span className="block text-xs text-[var(--text-tertiary)]">Source</span>{movement.source || "Inventory"}</p><p><span className="block text-xs text-[var(--text-tertiary)]">Previous → new stock</span>{movement.previous_stock ?? "-"} → {movement.new_stock ?? "-"}</p><p className="sm:col-span-2"><span className="block text-xs text-[var(--text-tertiary)]">Note</span>{movement.reference_note || "-"}</p></div></td></tr>}</Fragment>; })}</tbody></table></div> : <div className="p-12 text-center"><History size={32} className="mx-auto mb-3 text-[var(--text-tertiary)]"/><p className="font-semibold">No movements found</p><p className="text-sm text-[var(--text-tertiary)]">Try changing the history filters.</p></div>}</Card>
  </div>;
}
