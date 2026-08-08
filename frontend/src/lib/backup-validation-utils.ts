export type SelectedBackupFile = Pick<File, "name" | "size">;

export function selectedBackupFileDetails(file: SelectedBackupFile | null): SelectedBackupFile | null {
  return file;
}

export function shouldClearSelectedBackupFile(validationSucceeded: boolean): boolean {
  return validationSucceeded;
}
