"use client";

import { ToastProvider } from "@/components/ui";
import { DateProvider } from "@/contexts/date-context";
import { ThemeProvider } from "@/contexts/theme-context";
import type { ReactNode } from "react";

/**
 * Client-side providers wrapper.
 * Wraps children with all global providers (Toast, Date, etc.)
 */
export function Providers({ children }: { children: ReactNode }) {
  return (
    <ThemeProvider>
      <ToastProvider>
        <DateProvider>{children}</DateProvider>
      </ToastProvider>
    </ThemeProvider>
  );
}
