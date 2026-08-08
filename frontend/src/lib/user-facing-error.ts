const TECHNICAL_ERROR_PATTERN = /\b(traceback|exception|stack trace|sql|database error|programmingerror|integrityerror|operationalerror|internal server error|request failed|http \d{3}|at \/|file \/|line \d+)\b/i;

const STATUS_MESSAGES: Record<number, string> = {
  400: "Please review the information and try again.",
  401: "Your session has ended. Please sign in again.",
  403: "You do not have permission to perform this action.",
  404: "The requested item is no longer available. Refresh and try again.",
  409: "This item has already been processed or changed. Refresh and try again.",
  429: "Too many requests were sent. Please wait a moment and try again.",
  500: "The action could not be completed. Please try again.",
  502: "The service is temporarily unavailable. Please try again.",
  503: "The service is temporarily unavailable. Please try again.",
};

export function safeStatusMessage(status: number): string {
  return STATUS_MESSAGES[status] ?? (status >= 500
    ? "The action could not be completed. Please try again."
    : "Something went wrong. Please try again.");
}

export function normalizeUserFacingError(message: string, fallback = "Something went wrong. Please try again."): string {
  const trimmed = message.trim();
  if (!trimmed || TECHNICAL_ERROR_PATTERN.test(trimmed) || trimmed.length > 300) return fallback;
  return trimmed;
}
