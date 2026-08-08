import type { PurchaseOrder, StockTakeSession } from "@/lib/types";


function normalizeApiBaseUrl(rawValue?: string): string {
  const value = rawValue?.trim();
  if (!value) {
    return "/api/v1";
  }

  return value.endsWith("/") ? value.slice(0, -1) : value;
}

function isAbsoluteUrl(value: string): boolean {
  return /^https?:\/\//i.test(value);
}

export const API_BASE_URL = normalizeApiBaseUrl(process.env.NEXT_PUBLIC_API_URL);

export function getApiOrigin(): string {
  if (isAbsoluteUrl(API_BASE_URL)) {
    return new URL(API_BASE_URL).origin;
  }

  if (typeof window !== "undefined") {
    return window.location.origin;
  }

  // SSR fallback - honour the PORT env var Next.js sets at runtime
  const port = process.env.PORT || "3000";
  return `http://localhost:${port}`;
}

type RequestMethod = "GET" | "POST" | "PATCH" | "DELETE" | "PUT";
type QueryValue = string | number | boolean | null | undefined;

export type DateRangeFilters = {
  startDate?: string;
  endDate?: string;
  productId?: string;
  revenueGrouping?: "hour" | "day" | "month";
};

export type PaginationFilters = {
  page?: number;
  pageSize?: number;
  q?: string;
  search?: string;
  status?: string;
};

type RequestOptions = {
  method?: RequestMethod;
  body?: unknown;
  headers?: HeadersInit;
  cache?: RequestCache;
};

export type BackupRecord = {
  id: string;
  backup_type: "manual" | "daily" | "weekly" | "monthly" | "pre_restore";
  status: "running" | "completed" | "failed";
  filename: string;
  size_bytes: number;
  sha256: string;
  object_count: number;
  media_file_count: number;
  manifest: Record<string, unknown>;
  error_message: string;
  created_by_email: string | null;
  created_at: string;
  completed_at: string | null;
};

export type BackupPolicy = {
  create_enabled: boolean;
  restore_enabled: boolean;
  encryption: string;
  retention: {
    daily: number;
    weekly: number;
    monthly: number;
  };
  latest_backup_at: string | null;
  latest_backup_id: string | null;
  private_storage: boolean;
};

export type BackupValidationResult = {
  valid: boolean;
  sha256: string;
  created_at: string | null;
  backup_type: string | null;
  database_engine: string | null;
  object_count: number;
  media_file_count: number;
  included_apps: string[];
  restore_enabled: boolean;
  checked_at: string;
};

type CurrentUser = {
  id: string;
  email: string;
  role: string;
  permissions: string[];
  profile_image?: string | null;
};

const CSRF_COOKIE_NAME = "csrftoken";
const AUTH_REFRESH_PATH = "/auth/refresh";
const AUTH_EXEMPT_PATHS = new Set(["/auth/login", "/auth/cashier-login", AUTH_REFRESH_PATH, "/auth/csrf"]);
let csrfTokenPromise: Promise<string | null> | null = null;
let currentUserPromise: Promise<CurrentUser> | null = null;
let currentUserCache: CurrentUser | null = null;

export function buildQueryString(params: Record<string, QueryValue>): string {
  const search = new URLSearchParams();

  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === "") {
      continue;
    }
    search.set(key, String(value));
  }

  return search.toString();
}

export function buildApiPath(path: string, params?: Record<string, QueryValue>): string {
  const queryString = params ? buildQueryString(params) : "";
  return queryString ? `${path}?${queryString}` : path;
}

export function buildApiUrl(path: string, params?: Record<string, QueryValue>): string {
  const queryString = params ? buildQueryString(params) : "";
  return queryString ? `${API_BASE_URL}${path}?${queryString}` : `${API_BASE_URL}${path}`;
}

function buildConnectionErrorMessage(): string {
  return "Connection unavailable. Check your network and try again.";
}

function safeStatusMessage(status: number): string {
  const messages: Record<number, string> = { 400: "Please review the information and try again.", 401: "Your session has ended. Please sign in again.", 403: "You do not have permission to perform this action.", 404: "The requested item is no longer available. Refresh and try again.", 409: "This item has already been processed or changed. Refresh and try again.", 429: "Too many requests were sent. Please wait a moment and try again." };
  return messages[status] ?? (status >= 500 ? "The action could not be completed. Please try again." : "Something went wrong. Please try again.");
}

function normalizeUserFacingError(message: string, fallback: string): string {
  const trimmed = message.trim();
  return trimmed && !/\b(traceback|exception|stack trace|sql|database error|internal server error|request failed|http \d{3}|at \/|file \/)\b/i.test(trimmed) && trimmed.length <= 300 ? trimmed : fallback;
}

function readErrorMessage(payload: unknown, fallback: string): string {
  if (!payload || typeof payload !== "object") {
    return fallback;
  }

  if ("detail" in payload && typeof payload.detail === "string") {
    return payload.detail;
  }

  const entries = Object.entries(payload as Record<string, unknown>);
  for (const [key, value] of entries) {
    if (typeof value === "string") {
      return `${key}: ${value}`;
    }

    if (Array.isArray(value)) {
      const firstEntry = value[0];
      if (typeof firstEntry === "string") {
        return `${key}: ${firstEntry}`;
      }
      if (firstEntry && typeof firstEntry === "object") {
        return readErrorMessage(firstEntry, fallback);
      }
    }

    if (value && typeof value === "object") {
      return readErrorMessage(value, fallback);
    }
  }

  return fallback;
}

async function readResponseError(res: Response, fallback: string): Promise<string> {
  const raw = await res.text().catch(() => "");
  if (!raw) {
    return fallback;
  }

  try {
    return readErrorMessage(JSON.parse(raw), fallback);
  } catch {
    // Django debug pages and reverse-proxy HTML must never be shown in a
    // manager approval modal or any other user-facing toast.
    if (/^\s*<!doctype html|^\s*<html/i.test(raw)) {
      return fallback;
    }
    return normalizeUserFacingError(raw, fallback);
  }
}

function readCookie(name: string): string | null {
  if (typeof document === "undefined") {
    return null;
  }

  const cookies = document.cookie ? document.cookie.split("; ") : [];
  for (const cookie of cookies) {
    const [cookieName, ...rest] = cookie.split("=");
    if (cookieName === name) {
      return decodeURIComponent(rest.join("="));
    }
  }

  return null;
}

async function ensureCsrfToken(): Promise<string | null> {
  if (typeof window === "undefined") {
    return null;
  }

  const existing = readCookie(CSRF_COOKIE_NAME);
  if (existing) {
    return existing;
  }

  if (!csrfTokenPromise) {
    csrfTokenPromise = fetch(`${API_BASE_URL}/auth/csrf`, {
      method: "GET",
      credentials: "include",
      cache: "no-store",
    })
      .then(() => readCookie(CSRF_COOKIE_NAME))
      .catch(() => null)
      .finally(() => {
        csrfTokenPromise = null;
      });
  }

  return csrfTokenPromise;
}

let refreshPromise: Promise<boolean> | null = null;

async function refreshSession(): Promise<boolean> {
  if (typeof window === "undefined") {
    return false;
  }

  if (refreshPromise) {
    return refreshPromise;
  }

  refreshPromise = (async () => {
    try {
      const headers: HeadersInit = {
        "Content-Type": "application/json",
      };

      const csrfToken = await ensureCsrfToken();
      if (csrfToken) {
        (headers as Record<string, string>)["X-CSRFToken"] = csrfToken;
      }

      const res = await fetch(`${API_BASE_URL}${AUTH_REFRESH_PATH}`, {
        method: "POST",
        headers,
        credentials: "include",
        cache: "no-store",
      });
      if (res.ok) {
        currentUserCache = null;
        currentUserPromise = null;
      }
      return res.ok;
    } catch {
      return false;
    } finally {
      refreshPromise = null;
    }
  })();

  return refreshPromise;
}

async function performRequest(path: string, options: RequestOptions, retryOnUnauthorized: boolean): Promise<Response> {
  const method = options.method ?? "GET";
  const headers = new Headers(options.headers);
  const isFormData = typeof FormData !== "undefined" && options.body instanceof FormData;

  if (!headers.has("Content-Type") && options.body !== undefined && !isFormData) {
    headers.set("Content-Type", "application/json");
  }

  if (typeof window !== "undefined" && method !== "GET") {
    const csrfToken = await ensureCsrfToken();
    if (csrfToken) {
      headers.set("X-CSRFToken", csrfToken);
    }
  }

  const requestBody =
    options.body === undefined
      ? undefined
      : isFormData
        ? options.body
        : JSON.stringify(options.body);

  const res = await fetch(`${API_BASE_URL}${path}`, {
    method,
    headers,
    credentials: "include",
    body: requestBody as BodyInit | null | undefined,
    cache: options.cache ?? "no-store",
  });

  if (
    res.status === 401 &&
    retryOnUnauthorized &&
    !AUTH_EXEMPT_PATHS.has(path)
  ) {
    const refreshed = await refreshSession();
    if (refreshed) {
      return performRequest(path, options, false);
    }
  }

  return res;
}

export async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  let res: Response;
  try {
    res = await performRequest(path, options, true);
  } catch {
    throw new Error(buildConnectionErrorMessage());
  }

  if (!res.ok) {
    throw new Error(await readResponseError(res, safeStatusMessage(res.status)));
  }

  if (res.status === 204) {
    return undefined as T;
  }

  return (await res.json()) as T;
}

export async function apiBlobRequest(path: string, options: RequestOptions = {}): Promise<{ blob: Blob; filename: string }> {
  let res: Response;
  try {
    res = await performRequest(path, options, true);
  } catch {
    throw new Error(buildConnectionErrorMessage());
  }

  if (!res.ok) {
    throw new Error(await readResponseError(res, safeStatusMessage(res.status)));
  }

  const contentDisposition = res.headers.get("content-disposition") || "";
  const filenameMatch = contentDisposition.match(/filename="?([^"]+)"?/i);
  return {
    blob: await res.blob(),
    filename: filenameMatch?.[1] || "inventory-backup.zip",
  };
}

function filenameFromContentDisposition(contentDisposition: string, fallback: string): string {
  const filenameMatch = contentDisposition.match(/filename\*?=(?:UTF-8''|\")?([^\";]+)/i);
  return filenameMatch?.[1] ? decodeURIComponent(filenameMatch[1].trim()) : fallback;
}

function hasZipSignature(bytes: ArrayBuffer): boolean {
  const signature = new Uint8Array(bytes.slice(0, 4));
  return signature.length === 4 && signature[0] === 0x50 && signature[1] === 0x4b && [0x03, 0x05, 0x07].includes(signature[2]);
}

async function apiZipDownload(path: string): Promise<{ blob: Blob; filename: string }> {
  let res: Response;
  try {
    res = await performRequest(path, {}, true);
  } catch {
    throw new Error(buildConnectionErrorMessage());
  }

  if (!res.ok) {
    throw new Error(await readResponseError(res, safeStatusMessage(res.status)));
  }

  const bytes = await res.arrayBuffer();
  const contentLengthHeader = res.headers.get("content-length");
  const declaredLength = contentLengthHeader === null ? null : Number(contentLengthHeader);
  if (declaredLength !== null && Number.isFinite(declaredLength) && declaredLength >= 0 && bytes.byteLength !== declaredLength) {
    throw new Error("Backup download was incomplete. Please try again.");
  }
  if (!hasZipSignature(bytes)) {
    throw new Error("Backup download did not return a ZIP package. Please try again or contact an administrator.");
  }

  return {
    blob: new Blob([bytes], { type: "application/zip" }),
    filename: filenameFromContentDisposition(
      res.headers.get("content-disposition") || "",
      "inventory-backup.zip",
    ),
  };
}

export function clearCurrentUserCache() {
  currentUserCache = null;
  currentUserPromise = null;
}

function clearPosCartStorage(): void {
  if (typeof window === "undefined") {
    return;
  }

  try {
    for (let index = localStorage.length - 1; index >= 0; index -= 1) {
      const key = localStorage.key(index);
      if (key === "al-raxma-pos-cart" || key?.startsWith("al-raxma-pos-cart:")) {
        localStorage.removeItem(key);
      }
    }
  } catch {
    // Storage may be disabled. Server logout remains the security boundary.
  }
}

export function setCurrentUserCache(user: CurrentUser) {
  currentUserCache = user;
  currentUserPromise = Promise.resolve(user);
}

export async function getCurrentUser(): Promise<CurrentUser> {
  if (currentUserCache) {
    return currentUserCache;
  }

  if (!currentUserPromise) {
    currentUserPromise = apiRequest<CurrentUser>("/auth/me")
      .then((user) => {
        currentUserCache = user;
        return user;
      })
      .catch((error) => {
        currentUserPromise = null;
        throw error;
      });
  }

  return currentUserPromise;
}

export const api = {
  login: (payload: { email: string; password: string }) =>
    apiRequest<CurrentUser>("/auth/login", {
      method: "POST",
      body: payload,
    }).then((user) => {
      setCurrentUserCache(user);
      return { user };
    }),

  cashierLogin: (payload: { email: string; password: string; pin: string }) =>
    apiRequest<{ user: CurrentUser }>("/auth/cashier-login", {
      method: "POST",
      body: payload,
    }).then((result) => {
      setCurrentUserCache(result.user);
      return result;
    }),

  logout: async () => {
    const result = await apiRequest<{ detail: string }>("/auth/logout", { method: "POST", body: {} });
    csrfTokenPromise = null; // Invalidate cached CSRF so a fresh cookie is fetched next session
    clearPosCartStorage();
    clearCurrentUserCache();
    return result;
  },
  me: () => getCurrentUser(),
  dashboardAnalytics: (filters: DateRangeFilters = {}) =>
    apiRequest<Record<string, unknown>>(
      buildApiPath("/analytics/dashboard", {
        start_date: filters.startDate,
        end_date: filters.endDate,
        product_id: filters.productId,
        revenue_grouping: filters.revenueGrouping,
      }),
    ),
  cashierAnalytics: (filters: DateRangeFilters = {}) =>
    apiRequest<Record<string, unknown>>(
      buildApiPath("/analytics/cashier", {
        start_date: filters.startDate,
        end_date: filters.endDate,
      }),
    ),
  aiInsights: () =>
    apiRequest<{
      low_stock: Array<{ product_id: string; product__sku: string; product__name: string; quantity_on_hand: string; product__reorder_level: string }>;
      dead_stock: Array<{ product_id: string; product__sku: string; product__name: string; quantity_on_hand: string }>;
    }>("/ai/insights"),
  stockTakeSessions: (filters: { status?: string; q?: string } = {}) =>
    apiRequest<StockTakeSession[] | { results: StockTakeSession[] }>(
      buildApiPath("/stock-takes", {
        status: filters.status,
        q: filters.q,
      }),
    ),
  purchaseOrders: (filters: PaginationFilters = {}) =>
    apiRequest<PurchaseOrder[] | {
      results: PurchaseOrder[];
      summary?: {
        all: number;
        cancelled: number;
        draft: number;
        pending_approval: number;
        rejected: number;
        ordered: number;
        partially_received: number;
        received: number;
      };
    }>(
      buildApiPath("/purchase-orders", {
        page: filters.page,
        page_size: filters.pageSize,
        q: filters.q,
        status: filters.status,
      }),
    ),
  pendingPurchaseOrderApprovals: () =>
    apiRequest<PurchaseOrder[] | { results: PurchaseOrder[]; count: number }>(
      buildApiPath("/purchase-orders", {
        status: "pending_approval",
        approval_queue: "1",
        page_size: 100,
      }),
    ),
  createPurchaseOrder: (payload: {
    supplier_id: string;
    expected_at?: string;
    notes?: string;
    lines: Array<{ product_id: string; qty_ordered: string; unit_cost: string }>;
  }) =>
    apiRequest<PurchaseOrder>("/purchase-orders", {
      method: "POST",
      body: payload,
    }),
  updatePurchaseOrder: (
    orderId: string,
    payload: {
      supplier_id: string;
      expected_at?: string;
      notes?: string;
      lines: Array<{ product_id: string; qty_ordered: string; unit_cost: string }>;
    },
  ) =>
    apiRequest<PurchaseOrder>(`/purchase-orders/${orderId}`, {
      method: "PUT",
      body: payload,
    }),
  submitPurchaseOrder: (orderId: string) =>
    apiRequest<PurchaseOrder>(`/purchase-orders/${orderId}/submit`, {
      method: "POST",
    }),
  approvePurchaseOrder: (orderId: string) =>
    apiRequest<PurchaseOrder>(`/purchase-orders/${orderId}/approve`, {
      method: "POST",
    }),
  rejectPurchaseOrder: (orderId: string, reason: string) =>
    apiRequest<PurchaseOrder>(`/purchase-orders/${orderId}/reject`, {
      method: "POST",
      body: { reason },
    }),
  returnPurchaseOrderToDraft: (orderId: string) =>
    apiRequest<PurchaseOrder>(`/purchase-orders/${orderId}/return-to-draft`, {
      method: "POST",
    }),
  deletePurchaseOrder: (orderId: string) =>
    apiRequest<void>(`/purchase-orders/${orderId}`, {
      method: "DELETE",
    }),
  deletePurchaseOrderLine: (orderId: string, lineId: string) =>
    apiRequest<PurchaseOrder>(`/purchase-orders/${orderId}/lines/${lineId}`, {
      method: "DELETE",
    }),
  cancelPurchaseOrder: (orderId: string, reason: string) =>
    apiRequest<PurchaseOrder>(`/purchase-orders/${orderId}/cancel`, {
      method: "POST",
      body: { reason },
    }),
  receivePurchaseOrder: (
    orderId: string,
    payload: {
      idempotency_key: string;
      lines: Array<{ line_id: string; qty_received: string; unit_cost?: string }>;
    },
  ) =>
    apiRequest<PurchaseOrder>(`/purchase-orders/${orderId}/receive`, {
      method: "POST",
      body: payload,
    }),
  stockTakeSession: (sessionId: string) =>
    apiRequest<StockTakeSession>(`/stock-takes/${sessionId}`),
  createStockTakeSession: (payload: { title: string; notes?: string }) =>
    apiRequest<StockTakeSession>("/stock-takes", {
      method: "POST",
      body: payload,
    }),
  upsertStockTakeLine: (
    sessionId: string,
    payload: { product_id: string; counted_qty: string; notes?: string },
  ) =>
    apiRequest<StockTakeSession>(`/stock-takes/${sessionId}/lines`, {
      method: "POST",
      body: payload,
    }),
  deleteStockTakeLine: (sessionId: string, lineId: string) =>
    apiRequest<StockTakeSession>(`/stock-takes/${sessionId}/lines/${lineId}`, {
      method: "DELETE",
    }),
  auditTrail: (filters: PaginationFilters & { event_type?: string } = {}) =>
    apiRequest<{
      count: number; results: Array<{
        id: string;
        actor_email: string | null;
        actor_role: string | null;
        event_type: string;
        entity_type: string;
        entity_id: string | null;
        metadata: Record<string, unknown>;
        created_at: string;
      }>
    }>(buildApiPath("/audit-trail", {
      page: filters.page,
      page_size: filters.pageSize,
      event_type: filters.event_type,
      q: filters.q,
    })),
  shiftSummary: () => apiRequest<{ date: string; shifts: Array<{ id: string; cashier_email: string | null; opened_at: string | null; closed_at: string | null; opening_float: string; expected_total: string; counted_total: string | null; variance: string }>; summary: { total_shifts: number; open_shifts: number; total_variance: string } }>("/pos/shifts/today"),
  completeStockTakeSession: (sessionId: string) =>
    apiRequest<StockTakeSession>(`/stock-takes/${sessionId}/complete`, {
      method: "POST",
    }),
  submitStockTakeSession: (sessionId: string) =>
    apiRequest<StockTakeSession>(`/stock-takes/${sessionId}/submit`, { method: "POST" }),
  requestStockTakeRecount: (sessionId: string, reason: string) =>
    apiRequest<StockTakeSession>(`/stock-takes/${sessionId}/request-recount`, { method: "POST", body: { reason } }),
  backupPolicy: () => apiRequest<BackupPolicy>("/backups/policy"),
  backups: () => apiRequest<BackupRecord[]>("/backups"),
  createBackup: (payload: { backup_type?: BackupRecord["backup_type"] } = {}) =>
    apiRequest<BackupRecord>("/backups", {
      method: "POST",
      body: payload,
    }),
  downloadBackup: (backupId: string) => apiZipDownload(`/backups/${backupId}/download`),
  validateBackup: (file: File) => {
    const formData = new FormData();
    formData.set("file", file);
    return apiRequest<BackupValidationResult>("/backups/validate", {
      method: "POST",
      body: formData,
    });
  },
  clearFailedBackups: () => apiRequest<{ deleted_files: number; deleted_records: number; recovered_bytes: number }>("/backups/failed", { method: "DELETE" }),
};
