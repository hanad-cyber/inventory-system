/**
 * Sync Manager — Orchestrates background syncing of offline sales to Django.
 *
 * Responsibilities:
 * 1. Detect online/offline status
 * 2. When online, drain the pending sales queue one-by-one
 * 3. Handle retries and error reporting
 * 4. Refresh the product catalog periodically
 */

import { API_BASE_URL, apiRequest } from "@/lib/api";
import {
  decrementLocalStock,
  enqueueSale,
  getLastCatalogSync,
  getPendingSaleCount,
  getPendingSales,
  markSaleFailed,
  markSalePermanentlyFailed,
  markSaleSynced,
  markSaleSyncing,
  purgeSyncedSales,
  refreshProductCatalog,
  type PendingSaleItem,
  type PendingSalePayment,
} from "@/lib/offline-db";

// ── Types ─────────────────────────────────────────────────────────────

export type ConnectionStatus = "online" | "offline" | "syncing";

type SyncEventType = "status_change" | "sale_synced" | "sale_failed" | "sale_abandoned" | "sync_complete" | "pending_count";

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
  quantity_on_hand?: string;
};

// ── Sync Manager Class ────────────────────────────────────────────────

class SyncManager {
  private _status: ConnectionStatus = "online";
  private _isSyncing = false;
  private _listeners: Set<SyncEventListener> = new Set();
  private _syncInterval: ReturnType<typeof setInterval> | null = null;
  private _catalogRefreshInterval: ReturnType<typeof setInterval> | null = null;
  private _initialized = false;

  /** Sync interval in milliseconds (5 seconds) */
  private readonly SYNC_INTERVAL_MS = 5_000;

  /** Catalog refresh interval (5 minutes) */
  private readonly CATALOG_REFRESH_MS = 5 * 60 * 1_000;

  /** Maximum retries before a sale is left in "failed" state */
  private readonly MAX_RETRIES = 10;

  // ── Lifecycle ─────────────────────────────────────────────────────

  initialize(): void {
    if (this._initialized || typeof window === "undefined") return;
    this._initialized = true;

    // Set initial status
    this._status = navigator.onLine ? "online" : "offline";

    // Listen for browser online/offline events
    window.addEventListener("online", this._handleOnline);
    window.addEventListener("offline", this._handleOffline);

    // Start periodic sync
    this._syncInterval = setInterval(() => {
      if (this._status !== "offline") {
        void this.syncPendingSales();
      }
    }, this.SYNC_INTERVAL_MS);

    // Start periodic catalog refresh
    this._catalogRefreshInterval = setInterval(() => {
      if (this._status !== "offline") {
        void this.refreshCatalog();
      }
    }, this.CATALOG_REFRESH_MS);

    // Purge old synced sales on startup
    void purgeSyncedSales();

    // Do an immediate sync if we have pending sales
    void this.syncPendingSales();
  }

  destroy(): void {
    if (typeof window === "undefined") return;

    window.removeEventListener("online", this._handleOnline);
    window.removeEventListener("offline", this._handleOffline);

    if (this._syncInterval) {
      clearInterval(this._syncInterval);
      this._syncInterval = null;
    }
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
    // Immediately try to sync when coming back online
    void this.syncPendingSales();
    // Refresh catalog when coming back online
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
      return true;
    } catch {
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

  // ── Sale Queueing ─────────────────────────────────────────────────

  /**
   * Queue a sale for later sync. Called when a sale is made (online or offline).
   * Returns the local sale ID and a client-generated idempotency key.
   */
  async queueSale(saleData: {
    items: PendingSaleItem[];
    payments: PendingSalePayment[];
    tax: string;
    discount: string;
    total: string;
  }): Promise<{ localId: number; clientId: string }> {
    const clientId = `${Date.now()}-${crypto.randomUUID()}`;

    const localId = await enqueueSale({
      clientId,
      items: saleData.items,
      payments: saleData.payments,
      tax: saleData.tax,
      discount: saleData.discount,
      total: saleData.total,
      created_at: new Date().toISOString(),
      status: "pending",
      retries: 0,
    });

    // Decrease local stock counts so we don't oversell
    await decrementLocalStock(saleData.items);

    // Emit updated pending count
    const count = await getPendingSaleCount();
    this._emit("pending_count", count);

    // Try to sync immediately if online
    if (this._status !== "offline") {
      void this.syncPendingSales();
    }

    return { localId, clientId };
  }

  // ── Sync Engine ───────────────────────────────────────────────────

  /**
   * Drain the pending sales queue by sending each sale to the server.
   * Sales are synced one at a time to preserve ordering and prevent
   * race conditions with stock validation.
   */
  async syncPendingSales(): Promise<void> {
    if (this._isSyncing) return;

    const isReachable = await this.checkConnectivity();
    if (!isReachable) {
      this._setStatus("offline");
      return;
    }

    this._isSyncing = true;
    this._setStatus("syncing");

    try {
      const pendingSales = await getPendingSales();

      if (pendingSales.length === 0) {
        this._setStatus("online");
        this._emit("sync_complete");
        return;
      }

      let allSucceeded = true;

      for (const sale of pendingSales) {
        if (!sale.localId) continue;

        // Skip sales that have exceeded max retries — mark them permanently failed
        if (sale.retries >= this.MAX_RETRIES) {
          await markSalePermanentlyFailed(sale.localId);
          this._emit("sale_abandoned", {
            localId: sale.localId,
            total: sale.total,
            error: sale.last_error ?? "Exceeded maximum retry attempts",
            retries: sale.retries,
          });
          allSucceeded = false;
          continue;
        }

        await markSaleSyncing(sale.localId);

        try {
          const response = await apiRequest<{
            id: string;
            receipt_no: string;
          }>("/pos/sales", {
            method: "POST",
            headers: {
              "X-Idempotency-Key": sale.clientId,
            },
            body: {
              items: sale.items,
              payments: sale.payments,
              tax: sale.tax,
              discount: sale.discount,
            },
          });

          await markSaleSynced(
            sale.localId,
            response.id,
            response.receipt_no,
          );

          this._emit("sale_synced", {
            localId: sale.localId,
            serverId: response.id,
            receiptNo: response.receipt_no,
          });
        } catch (err) {
          const message =
            err instanceof Error ? err.message : "Unknown sync error";

          // If it's a duplicate idempotency key, treat as already synced
          if (message.includes("Idempotency key already used") || message.includes("Duplicate request")) {
            await markSaleSynced(sale.localId, "duplicate", "duplicate");
            this._emit("sale_synced", {
              localId: sale.localId,
              serverId: "duplicate",
              receiptNo: "duplicate",
            });
            continue;
          }

          await markSaleFailed(sale.localId, message);
          this._emit("sale_failed", {
            localId: sale.localId,
            error: message,
          });
          allSucceeded = false;
        }
      }

      // Emit updated pending count
      const count = await getPendingSaleCount();
      this._emit("pending_count", count);

      this._setStatus(allSucceeded ? "online" : "online");
      this._emit("sync_complete");

      // Refresh catalog after successful sync to get updated stock
      if (allSucceeded && pendingSales.length > 0) {
        void this.refreshCatalog();
      }
    } catch {
      this._setStatus("offline");
    } finally {
      this._isSyncing = false;
    }
  }

  /**
   * Get the current count of pending sales.
   */
  async getPendingCount(): Promise<number> {
    return getPendingSaleCount();
  }
}

// ── Singleton Export ──────────────────────────────────────────────────

export const syncManager = new SyncManager();
