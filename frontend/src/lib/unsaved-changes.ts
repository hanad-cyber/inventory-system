export function hasUnsavedChanges<T>(current: T, initial: T): boolean {
  return JSON.stringify(current) !== JSON.stringify(initial);
}

export const UNSAVED_CHANGES_MESSAGE = "You have unsaved changes. Leave without saving?";
