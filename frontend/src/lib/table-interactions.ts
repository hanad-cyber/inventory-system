export type SortDirection = "asc" | "desc";

export function getNextSortState(
  currentColumn: string | null,
  currentDirection: SortDirection,
  nextColumn: string,
): { column: string; direction: SortDirection } {
  if (currentColumn === nextColumn) {
    return { column: nextColumn, direction: currentDirection === "asc" ? "desc" : "asc" };
  }
  return { column: nextColumn, direction: "asc" };
}

export function isTableKeyboardActivation(key: string): boolean {
  return key === "Enter" || key === " ";
}
