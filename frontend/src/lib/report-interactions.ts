export type ReportCardState = {
  isSelected: boolean;
  ariaPressed: boolean;
};

/**
 * Keeps the visual selected state and its accessible pressed state in sync.
 */
export function getReportCardState(reportId: string, activeReportId: string): ReportCardState {
  const isSelected = reportId === activeReportId;
  return { isSelected, ariaPressed: isSelected };
}
