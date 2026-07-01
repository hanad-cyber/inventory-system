"use client";

import { Button, Card } from "@/components/ui";
import { AlertTriangle, RefreshCw } from "lucide-react";
import Link from "next/link";

type GlobalErrorProps = {
  error: Error & { digest?: string };
  reset: () => void;
};

export default function GlobalError({ error, reset }: GlobalErrorProps) {
  return (
    <html lang="en">
      <body>
        <div className="flex min-h-screen items-center justify-center bg-[radial-gradient(circle_at_top,_rgba(29,78,216,0.08),_transparent_45%),linear-gradient(180deg,_var(--surface-ground),_var(--gray-50))] px-4 py-10">
          <Card className="w-full max-w-xl !p-8 shadow-[var(--shadow-xl)]">
            <div className="flex h-14 w-14 items-center justify-center rounded-2xl bg-[var(--danger-50)] text-[var(--danger-600)]">
              <AlertTriangle size={28} />
            </div>
            <h1 className="mt-5 text-2xl font-bold tracking-tight text-[var(--text-primary)]">
              Application error
            </h1>
            <p className="mt-3 text-sm leading-6 text-[var(--text-secondary)]">
              The app could not finish rendering. Try again, or return to the dashboard after the issue clears.
            </p>
            <div className="mt-6 flex flex-col gap-3 sm:flex-row">
              <Button type="button" variant="primary" onClick={reset} className="gap-2">
                <RefreshCw size={16} />
                Try again
              </Button>
              <Link
                href="/dashboard"
                className="inline-flex items-center justify-center rounded-[var(--radius-lg)] border border-[var(--border-default)] bg-[var(--surface-card)] px-4 py-2 text-sm font-semibold text-[var(--text-primary)] transition-colors hover:bg-[var(--gray-50)]"
              >
                Go to dashboard
              </Link>
            </div>
            {error.digest ? (
              <p className="mt-6 text-xs text-[var(--text-tertiary)]">Error ID: {error.digest}</p>
            ) : null}
          </Card>
        </div>
      </body>
    </html>
  );
}
