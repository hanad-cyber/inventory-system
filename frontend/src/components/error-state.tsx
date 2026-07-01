"use client";

import Link from "next/link";
import { Button, Card } from "@/components/ui";

type ErrorStateProps = {
  title: string;
  message: string;
  detail?: string;
  onRetry?: () => void;
  retryLabel?: string;
  secondaryHref?: string;
  secondaryLabel?: string;
};

export function ErrorState({
  title,
  message,
  detail,
  onRetry,
  retryLabel = "Try again",
  secondaryHref,
  secondaryLabel,
}: ErrorStateProps) {
  return (
    <div className="flex min-h-screen items-center justify-center bg-[radial-gradient(circle_at_top,_rgba(29,78,216,0.08),_transparent_45%),linear-gradient(180deg,_var(--surface-ground),_var(--gray-50))] px-4 py-10">
      <Card className="w-full max-w-xl !p-8 text-center shadow-[var(--shadow-xl)]">
        <div className="mx-auto mb-5 flex h-14 w-14 items-center justify-center rounded-2xl bg-[var(--danger-50)] text-[var(--danger-600)]">
          <span className="text-2xl font-bold">!</span>
        </div>
        <h1 className="text-2xl font-bold tracking-tight text-[var(--text-primary)]">
          {title}
        </h1>
        <p className="mt-3 text-sm leading-6 text-[var(--text-secondary)]">
          {message}
        </p>
        {detail && (
          <p className="mt-4 rounded-[var(--radius-lg)] border border-[var(--border-subtle)] bg-[var(--gray-50)] px-4 py-3 text-left text-xs font-mono text-[var(--text-secondary)]">
            {detail}
          </p>
        )}
        <div className="mt-6 flex flex-col gap-3 sm:flex-row sm:justify-center">
          {onRetry && (
            <Button variant="primary" onClick={onRetry}>
              {retryLabel}
            </Button>
          )}
          {secondaryHref && secondaryLabel && (
            <Link
              href={secondaryHref}
              className="inline-flex items-center justify-center rounded-[var(--radius-lg)] border border-[var(--border-default)] bg-[var(--surface-card)] px-4 py-2 text-sm font-semibold text-[var(--text-primary)] transition-colors hover:bg-[var(--gray-50)]"
            >
              {secondaryLabel}
            </Link>
          )}
        </div>
      </Card>
    </div>
  );
}
