/**
 * React hook for the POS offline sync system.
 *
 * Provides:
 * - Connection status (online/offline/syncing)
 * - Pending sale count
 * - Catalog loading from IndexedDB
 * - Sale queueing (works offline or online)
 */

"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { syncManager, type ConnectionStatus } from "@/lib/sync-manager";
import { db, type OfflineProduct } from "@/lib/offline-db";

export type UseOfflinePOSReturn = {
  /** Current connectivity status */
  connectionStatus: ConnectionStatus;
  /** Number of sales waiting to be synced */
  pendingCount: number;
  /** Products loaded from IndexedDB (or server on first load) */
  products: OfflineProduct[];
  /** Whether the initial catalog load is in progress */
  catalogLoading: boolean;
  /** Queue a sale for sync */
  queueSale: (saleData: {
    items: Array<{ product_id: string; qty: string; unit_price: string }>;
    payments: Array<{
      method: string;
      amount: string;
      provider_ref: string;
      metadata: Record<string, string>;
    }>;
    tax: string;
    discount: string;
    total: string;
  }) => Promise<{ localId: number; clientId: string }>;
  /** Force a catalog refresh from the server */
  refreshCatalog: () => Promise<void>;
  /** Force a sync attempt */
  forceSync: () => Promise<void>;
  /** Whether a sync just completed (briefly true for toast notifications) */
  lastSyncEvent: {
    type: "sale_synced" | "sale_failed" | "sale_abandoned" | "sync_complete" | null;
    data?: unknown;
  };
};

export function useOfflinePOS(): UseOfflinePOSReturn {
  const [connectionStatus, setConnectionStatus] = useState<ConnectionStatus>("online");
  const [pendingCount, setPendingCount] = useState(0);
  const [products, setProducts] = useState<OfflineProduct[]>([]);
  const [catalogLoading, setCatalogLoading] = useState(true);
  const [lastSyncEvent, setLastSyncEvent] = useState<{
    type: "sale_synced" | "sale_failed" | "sale_abandoned" | "sync_complete" | null;
    data?: unknown;
  }>({ type: null });

  const initializedRef = useRef(false);

  // Request persistent storage
  useEffect(() => {
    if (typeof navigator !== "undefined" && navigator.storage && navigator.storage.persist) {
      navigator.storage.persist().then((granted) => {
        if (!granted) {
          console.warn("Persistent storage not granted. Offline data is at risk.");
        }
      });
    }
  }, []);

  // Prevent closing window if pending sales exist
  useEffect(() => {
    const handleBeforeUnload = (e: BeforeUnloadEvent) => {
      if (pendingCount > 0) {
        e.preventDefault();
        e.returnValue = "You have unsynced sales! If you leave, this data will be lost forever.";
        return e.returnValue;
      }
    };

    if (pendingCount > 0) {
      window.addEventListener("beforeunload", handleBeforeUnload);
    }
    return () => window.removeEventListener("beforeunload", handleBeforeUnload);
  }, [pendingCount]);

  // Initialize sync manager and load catalog
  useEffect(() => {
    if (initializedRef.current) return;
    initializedRef.current = true;

    syncManager.initialize();

    // Subscribe to sync events
    const unsubscribe = syncManager.subscribe((event, data) => {
      switch (event) {
        case "status_change":
          setConnectionStatus(data as ConnectionStatus);
          break;
        case "pending_count":
          setPendingCount(data as number);
          break;
        case "sale_synced":
          setLastSyncEvent({ type: "sale_synced", data });
          // Reload products after sync to get updated stock
          void loadProductsFromDB();
          break;
        case "sale_failed":
          setLastSyncEvent({ type: "sale_failed", data });
          break;
        case "sale_abandoned":
          setLastSyncEvent({ type: "sale_abandoned", data });
          break;
        case "sync_complete":
          setLastSyncEvent({ type: "sync_complete" });
          // Reload products after sync
          void loadProductsFromDB();
          break;
      }
    });

    // Initial catalog load
    void initializeCatalog();

    // Load initial pending count
    void syncManager.getPendingCount().then(setPendingCount);

    // Set initial connection status
    setConnectionStatus(syncManager.status);

    return () => {
      unsubscribe();
    };
  }, []);

  async function loadProductsFromDB() {
    try {
      const allProducts = await db.products.toArray();
      setProducts(allProducts);
    } catch {
      // IndexedDB might not be available
    }
  }

  async function initializeCatalog() {
    setCatalogLoading(true);
    try {
      // Try to load from IndexedDB first (instant)
      const cached = await db.products.toArray();
      if (cached.length > 0) {
        setProducts(cached);
        setCatalogLoading(false);
      }

      // Try to refresh from server in the background
      const success = await syncManager.refreshCatalog();
      if (success) {
        // Reload from DB with fresh data
        const fresh = await db.products.toArray();
        setProducts(fresh);
      }
    } catch {
      // If all fails, we still have whatever was in the DB
    } finally {
      setCatalogLoading(false);
    }
  }

  const queueSale = useCallback(
    async (saleData: {
      items: Array<{ product_id: string; qty: string; unit_price: string }>;
      payments: Array<{
        method: string;
        amount: string;
        provider_ref: string;
        metadata: Record<string, string>;
      }>;
      tax: string;
      discount: string;
      total: string;
    }) => {
      const result = await syncManager.queueSale(saleData);
      // Reload products from DB to reflect decremented stock
      await loadProductsFromDB();
      return result;
    },
    [],
  );

  const refreshCatalog = useCallback(async () => {
    setCatalogLoading(true);
    try {
      await syncManager.refreshCatalog();
      await loadProductsFromDB();
    } finally {
      setCatalogLoading(false);
    }
  }, []);

  const forceSync = useCallback(async () => {
    await syncManager.syncPendingSales();
  }, []);

  return {
    connectionStatus,
    pendingCount,
    products,
    catalogLoading,
    queueSale,
    refreshCatalog,
    forceSync,
    lastSyncEvent,
  };
}
