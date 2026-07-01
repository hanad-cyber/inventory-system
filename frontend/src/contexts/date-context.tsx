"use client";

import {
  createContext,
  useContext,
  useState,
  useCallback,
  type ReactNode,
} from "react";

interface DateRange {
  startDate: string; // YYYY-MM-DD
  endDate: string; // YYYY-MM-DD
}

interface DateContextType {
  dateRange: DateRange;
  setDateRange: (range: DateRange) => void;
  setLastNDays: (days: number) => void;
  setToday: () => void;
  setThisWeek: () => void;
  setThisMonth: () => void;
}

const defaultDateRange: DateRange = {
  startDate: getNDaysAgo(30),
  endDate: getToday(),
};

function getToday(): string {
  return new Date().toISOString().split("T")[0];
}

function getNDaysAgo(n: number): string {
  const date = new Date();
  date.setDate(date.getDate() - n);
  return date.toISOString().split("T")[0];
}

const DateContext = createContext<DateContextType | undefined>(undefined);

export function DateProvider({ children }: { children: ReactNode }) {
  const [dateRange, setDateRangeState] = useState<DateRange>(defaultDateRange);

  const setDateRange = useCallback((range: DateRange) => {
    setDateRangeState(range);
  }, []);

  const setLastNDays = useCallback((days: number) => {
    setDateRangeState({
      startDate: getNDaysAgo(days),
      endDate: getToday(),
    });
  }, []);

  const setToday = useCallback(() => {
    const today = getToday();
    setDateRangeState({
      startDate: today,
      endDate: today,
    });
  }, []);

  const setThisWeek = useCallback(() => {
    const today = new Date();
    const dayOfWeek = today.getDay(); // 0 = Sunday
    const startOfWeek = new Date(today);
    startOfWeek.setDate(today.getDate() - dayOfWeek);
    
    setDateRangeState({
      startDate: startOfWeek.toISOString().split("T")[0],
      endDate: today.toISOString().split("T")[0],
    });
  }, []);

  const setThisMonth = useCallback(() => {
    const today = new Date();
    const startOfMonth = new Date(today.getFullYear(), today.getMonth(), 1);
    
    setDateRangeState({
      startDate: startOfMonth.toISOString().split("T")[0],
      endDate: today.toISOString().split("T")[0],
    });
  }, []);

  return (
    <DateContext.Provider
      value={{
        dateRange,
        setDateRange,
        setLastNDays,
        setToday,
        setThisWeek,
        setThisMonth,
      }}
    >
      {children}
    </DateContext.Provider>
  );
}

export function useDateRange() {
  const context = useContext(DateContext);
  if (context === undefined) {
    throw new Error("useDateRange must be used within a DateProvider");
  }
  return context;
}
