/**
 * POS catalog connection manager.
 *
 * Offline checkout is deliberately disabled. Older pending sale records remain
 * in IndexedDB for manual reconciliation, but this module must never post,
 * alter, retry, or purge them automatically.
 */

import { API_BASE_URL, apiRequest } from "@/lib/api";
import {
  getLastCatalogSync,
  getFrozenLegacySaleCount,
  refreshProductCatalog,
} from "@/lib/offline-db";

// ── Types ─────────────────────────────────────────────────────────────

export type ConnectionStatus = "online" | "offline";

type SyncEventType = "status_change";

type SyncEventListener = (event: SyncEventType, data?: unknown) => void;

type ProductApiResponse = {
  id: string;
  sku: string;
  name: string;
  category?: string;
  unit?: string;
  selling_price: string;
  reorder_level?: string;
  is_active?: boolean;
  requires_serial_number?: boolean;
  quantity_on_hand?: string;
};

// ── Sync Manager Class ────────────────────────────────────────────────

class SyncManager {
  private _status: ConnectionStatus = "online";
  private _listeners: Set<SyncEventListener> = new Set();
  private _catalogRefreshInterval: ReturnType<typeof setInterval> | null = null;
  private _initialized = false;

  /** Catalog refresh interval (5 minutes) */
  private readonly CATALOG_REFRESH_MS = 5 * 60 * 1_000;

  // ── Lifecycle ─────────────────────────────────────────────────────

  initialize(): void {
    if (this._initialized || typeof window === "undefined") return;
    this._initialized = true;

    // Set initial status
    this._status = navigator.onLine ? "online" : "offline";

    // Listen for browser online/offline events
    window.addEventListener("online", this._handleOnline);
    window.addEventListener("offline", this._handleOffline);

    // Start periodic catalog refresh
    this._catalogRefreshInterval = setInterval(() => {
      if (this._status !== "offline") {
        void this.refreshCatalog();
      }
    }, this.CATALOG_REFRESH_MS);
  }

  destroy(): void {
    if (typeof window === "undefined") return;

    window.removeEventListener("online", this._handleOnline);
    window.removeEventListener("offline", this._handleOffline);

    if (this._catalogRefreshInterval) {
      clearInterval(this._catalogRefreshInterval);
      this._catalogRefreshInterval = null;
    }

    this._listeners.clear();
    this._initialized = false;
  }

  // ── Event System ──────────────────────────────────────────────────

  subscribe(listener: SyncEventListener): () => void {
    this._listeners.add(listener);
    return () => this._listeners.delete(listener);
  }

  private _emit(event: SyncEventType, data?: unknown): void {
    for (const listener of this._listeners) {
      try {
        listener(event, data);
      } catch {
        // Don't let a listener error break sync
      }
    }
  }

  // ── Status ────────────────────────────────────────────────────────

  get status(): ConnectionStatus {
    return this._status;
  }

  private _setStatus(newStatus: ConnectionStatus): void {
    if (this._status !== newStatus) {
      this._status = newStatus;
      this._emit("status_change", newStatus);
    }
  }

  // ── Online/Offline Handlers ───────────────────────────────────────

  private _handleOnline = (): void => {
    this._setStatus("online");
    // Refresh the catalog when coming back online. Pending legacy sales remain frozen.
    void this.refreshCatalog();
  };

  private _handleOffline = (): void => {
    this._setStatus("offline");
  };

  // ── Network Check ─────────────────────────────────────────────────

  /**
   * Perform a lightweight network check to verify API is actually reachable.
   * navigator.onLine can be unreliable (returns true even without internet).
   */
  async checkConnectivity(): Promise<boolean> {
    try {
      const controller = new AbortController();
      const timeout = setTimeout(() => controller.abort(), 3_000);

      const res = await fetch(`${API_BASE_URL}/auth/csrf`, {
        method: "GET",
        credentials: "include",
        cache: "no-store",
        signal: controller.signal,
      });

      clearTimeout(timeout);
      return res.ok || res.status === 403;
    } catch {
      return false;
    }
  }

  // ── Catalog Refresh ───────────────────────────────────────────────

  /**
   * Fetch the full product catalog from the server and cache it in IndexedDB.
   * Returns true if successful.
   */
  async refreshCatalog(): Promise<boolean> {
    try {
      const data = await apiRequest<
        ProductApiResponse[] | { results: ProductApiResponse[] }
      >("/products");
      const rows = Array.isArray(data) ? data : data.results ?? [];
      await refreshProductCatalog(rows);
      this._setStatus("online");
      return true;
    } catch {
      this._setStatus("offline");
      return false;
    }
  }

  /**
   * Check if the catalog needs an initial sync.
   */
  async needsCatalogSync(): Promise<boolean> {
    const lastSync = await getLastCatalogSync();
    return lastSync === null;
  }

  /**
   * Get the count of frozen legacy sale records without altering them.
   */
  async getPendingCount(): Promise<number> {
    return getFrozenLegacySaleCount();
  }
}

// ── Singleton Export ──────────────────────────────────────────────────

export const syncManager = new SyncManager();
