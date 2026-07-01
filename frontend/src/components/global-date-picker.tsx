"use client";

import { useState } from "react";
import { Calendar as CalendarIcon, ChevronDown } from "lucide-react";
import { useDateRange } from "@/contexts/date-context";

const PRESETS = [
  { label: "Today", days: 0 },
  { label: "Last 7 days", days: 7 },
  { label: "Last 30 days", days: 30 },
  { label: "Last 90 days", days: 90 },
];

export function GlobalDatePicker() {
  const { dateRange, setDateRange, setLastNDays } = useDateRange();
  const [isOpen, setIsOpen] = useState(false);

  // Format the display date
  const formatDisplayDate = () => {
    const start = new Date(dateRange.startDate);
    const end = new Date(dateRange.endDate);
    
    if (dateRange.startDate === dateRange.endDate) {
      return start.toLocaleDateString("en-US", { month: "short", day: "numeric" });
    }
    
    return `${start.toLocaleDateString("en-US", { month: "short", day: "numeric" })} - ${end.toLocaleDateString("en-US", { month: "short", day: "numeric" })}`;
  };

  const handlePresetClick = (days: number) => {
    setLastNDays(days);
    setIsOpen(false);
  };

  const handleDateChange = (type: "start" | "end", value: string) => {
    setDateRange({
      ...dateRange,
      [type === "start" ? "startDate" : "endDate"]: value,
    });
  };

  return (
    <div className="relative">
      <button
        onClick={() => setIsOpen(!isOpen)}
        className="flex items-center gap-2 px-3 py-1.5 rounded-[var(--radius-md)] text-sm font-medium transition-colors"
        style={{
          background: "var(--gray-50)",
          border: "1px solid var(--border-default)",
          color: "var(--text-secondary)",
        }}
        onMouseEnter={(e) => {
          e.currentTarget.style.borderColor = "var(--border-strong)";
          e.currentTarget.style.background = "var(--gray-100)";
        }}
        onMouseLeave={(e) => {
          e.currentTarget.style.borderColor = "var(--border-default)";
          e.currentTarget.style.background = "var(--gray-50)";
        }}
      >
        <CalendarIcon size={14} />
        <span className="hidden sm:inline">{formatDisplayDate()}</span>
        <span className="sm:hidden">Date</span>
        <ChevronDown size={14} className={`transition-transform ${isOpen ? "rotate-180" : ""}`} />
      </button>

      {isOpen && (
        <>
          <div
            className="fixed inset-0 z-40"
            onClick={() => setIsOpen(false)}
          />
          <div
            className="absolute right-0 top-full mt-2 w-72 rounded-[var(--radius-lg)] shadow-[var(--shadow-lg)] z-50 p-4"
            style={{
              background: "var(--surface-card)",
              border: "1px solid var(--border-default)",
            }}
          >
            {/* Presets */}
            <div className="grid grid-cols-2 gap-2 mb-4">
              {PRESETS.map((preset) => (
                <button
                  key={preset.label}
                  onClick={() => handlePresetClick(preset.days)}
                  className="px-3 py-2 text-sm rounded-[var(--radius-md)] transition-colors text-left"
                  style={{
                    background: "var(--gray-50)",
                    color: "var(--text-secondary)",
                    border: "1px solid var(--border-default)",
                  }}
                  onMouseEnter={(e) => {
                    e.currentTarget.style.background = "var(--primary-50)";
                    e.currentTarget.style.color = "var(--primary-700)";
                    e.currentTarget.style.borderColor = "var(--primary-200)";
                  }}
                  onMouseLeave={(e) => {
                    e.currentTarget.style.background = "var(--gray-50)";
                    e.currentTarget.style.color = "var(--text-secondary)";
                    e.currentTarget.style.borderColor = "var(--border-default)";
                  }}
                >
                  {preset.label}
                </button>
              ))}
            </div>

            {/* Custom Range */}
            <div className="space-y-3">
              <div>
                <label className="block text-xs font-medium mb-1" style={{ color: "var(--text-tertiary)" }}>
                  Start Date
                </label>
                <input
                  type="date"
                  value={dateRange.startDate}
                  onChange={(e) => handleDateChange("start", e.target.value)}
                  className="w-full px-3 py-2 text-sm rounded-[var(--radius-md)] border transition-colors"
                  style={{
                    background: "var(--surface-ground)",
                    borderColor: "var(--border-default)",
                    color: "var(--text-primary)",
                  }}
                  onFocus={(e) => {
                    e.currentTarget.style.borderColor = "var(--primary-400)";
                    e.currentTarget.style.outline = "none";
                  }}
                  onBlur={(e) => {
                    e.currentTarget.style.borderColor = "var(--border-default)";
                  }}
                />
              </div>
              <div>
                <label className="block text-xs font-medium mb-1" style={{ color: "var(--text-tertiary)" }}>
                  End Date
                </label>
                <input
                  type="date"
                  value={dateRange.endDate}
                  onChange={(e) => handleDateChange("end", e.target.value)}
                  className="w-full px-3 py-2 text-sm rounded-[var(--radius-md)] border transition-colors"
                  style={{
                    background: "var(--surface-ground)",
                    borderColor: "var(--border-default)",
                    color: "var(--text-primary)",
                  }}
                  onFocus={(e) => {
                    e.currentTarget.style.borderColor = "var(--primary-400)";
                    e.currentTarget.style.outline = "none";
                  }}
                  onBlur={(e) => {
                    e.currentTarget.style.borderColor = "var(--border-default)";
                  }}
                />
              </div>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
