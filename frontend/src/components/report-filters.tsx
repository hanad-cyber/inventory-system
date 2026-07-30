"use client";

import { Input, Select } from "@/components/ui";
import {
  REPORT_DATE_OPTIONS,
  getReportDateRange,
  type ReportDatePreset,
  type ReportDateRange,
} from "@/lib/report-date-ranges";
import type { Product } from "@/lib/types";
import { Search, X } from "lucide-react";
import { useMemo, useState } from "react";

type DateRangeFilterProps = ReportDateRange & {
  preset: ReportDatePreset;
  onChange: (preset: ReportDatePreset, range: ReportDateRange) => void;
};

export function DateRangeFilter({
  preset,
  startDate,
  endDate,
  onChange,
}: DateRangeFilterProps) {
  const changePreset = (nextPreset: ReportDatePreset) => {
    if (nextPreset === "custom") {
      onChange(nextPreset, { startDate, endDate });
      return;
    }
    onChange(nextPreset, getReportDateRange(nextPreset));
  };

  return (
    <div className="flex flex-wrap items-end gap-3">
      <div className="min-w-44">
        <Select
          label="Date range"
          value={preset}
          options={REPORT_DATE_OPTIONS}
          onChange={(event) => changePreset(event.target.value as ReportDatePreset)}
        />
      </div>
      {preset === "custom" && (
        <>
          <Input
            label="Start date"
            type="date"
            value={startDate}
            max={endDate}
            onChange={(event) =>
              onChange("custom", { startDate: event.target.value, endDate })
            }
          />
          <Input
            label="End date"
            type="date"
            value={endDate}
            min={startDate}
            onChange={(event) =>
              onChange("custom", { startDate, endDate: event.target.value })
            }
          />
        </>
      )}
    </div>
  );
}

type ProductFilterProps = {
  products: Product[];
  value: string;
  onChange: (productId: string) => void;
  label?: string;
};

export function ProductFilter({ products, value, onChange, label = "Find product" }: ProductFilterProps) {
  const [search, setSearch] = useState("");
  const normalizedSearch = search.trim().toLowerCase();
  const visibleProducts = useMemo(
    () =>
      products.filter(
        (product) =>
          !normalizedSearch ||
          product.name.toLowerCase().includes(normalizedSearch) ||
          product.sku.toLowerCase().includes(normalizedSearch),
      ),
    [normalizedSearch, products],
  );

  const selectedProduct = products.find((product) => product.id === value);
  const options = [
    { value: "", label: "All products" },
    ...visibleProducts.map((product) => ({
      value: product.id,
      label: `${product.name} (${product.sku})${product.is_active === false ? " — Inactive" : ""}`,
    })),
  ];
  if (selectedProduct && !visibleProducts.some((product) => product.id === value)) {
    options.push({
      value: selectedProduct.id,
      label: `${selectedProduct.name} (${selectedProduct.sku})${selectedProduct.is_active === false ? " — Inactive" : ""}`,
    });
  }

  return (
    <div className="grid min-w-72 gap-2">
      <Input
        label={label}
        value={search}
        placeholder="Search name or SKU"
        leadingIcon={<Search size={16} />}
        onChange={(event) => setSearch(event.target.value)}
      />
      <Select
        aria-label="Selected product"
        value={value}
        options={options}
        onChange={(event) => onChange(event.target.value)}
      />
      {selectedProduct && (
        <div className="flex items-center justify-between gap-3 rounded-[var(--radius-md)] border border-[var(--border-default)] bg-[var(--surface-ground)] px-3 py-2 text-xs">
          <span className="min-w-0 text-[var(--text-secondary)]">
            Selected:{" "}
            <strong className="text-[var(--text-primary)]">
              {selectedProduct.name} ({selectedProduct.sku})
            </strong>
            {selectedProduct.is_active === false ? " — Inactive" : ""}
          </span>
          <button
            type="button"
            className="inline-flex shrink-0 items-center gap-1 font-semibold text-[var(--primary-600)] hover:text-[var(--primary-700)]"
            onClick={() => {
              onChange("");
              setSearch("");
            }}
          >
            <X size={13} />
            Clear selection
          </button>
        </div>
      )}
    </div>
  );
}
