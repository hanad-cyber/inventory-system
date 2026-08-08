export type ReportPreviewState = "loading" | "error" | "empty" | "ready";

export function getReportPreviewState({
  loading,
  error,
  rowCount,
}: {
  loading: boolean;
  error: string;
  rowCount?: number;
}): ReportPreviewState {
  if (loading) return "loading";
  if (error) return "error";
  if (!rowCount) return "empty";
  return "ready";
}

export function reportPreviewPageLabel(page: number, totalPages: number, rowCount: number): string {
  return rowCount ? `Page ${page} of ${totalPages}` : "No matching records";
}
