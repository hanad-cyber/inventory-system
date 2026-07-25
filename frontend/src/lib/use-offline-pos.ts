/**
 * React hook for the server-authoritative POS catalog.
 *
 * Provides:
 * - Connection status
 * - Frozen legacy pending-sale count
 * - Catalog loading from IndexedDB
 * - Online catalog refresh
 *
 * Offline checkout and automatic sync are intentionally disabled. Existing
 * IndexedDB sale records remain untouched for manual reconciliation.
 */

"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { syncManager, type ConnectionStatus } from "@/lib/sync-manager";
import { db, type OfflineProduct } from "@/lib/offline-db";

export type UseOfflinePOSReturn = {
  /** Current connectivity status */
  connectionStatus: ConnectionStatus;
  /** Number of legacy sale records frozen in this browser */
  pendingCount: number;
  /** Products loaded from IndexedDB (or server on first load) */
  products: OfflineProduct[];
  /** Whether the initial catalog load is in progress */
  catalogLoading: boolean;
  /** Force a catalog refresh from the server */
  refreshCatalog: () => Promise<void>;
};

export function useOfflinePOS(): UseOfflinePOSReturn {
  const [connectionStatus, setConnectionStatus] = useState<ConnectionStatus>("online");
  const [pendingCount, setPendingCount] = useState(0);
  const [products, setProducts] = useState<OfflineProduct[]>([]);
  const [catalogLoading, setCatalogLoading] = useState(true);
  const initializedRef = useRef(false);

  // Initialize connection/catalog management. It never posts pending sales.
  useEffect(() => {
    if (initializedRef.current) return;
    initializedRef.current = true;

    syncManager.initialize();

    // Only connection changes are relevant now; legacy queue events are disabled.
    const unsubscribe = syncManager.subscribe((event, data) => {
      if (event === "status_change") {
        setConnectionStatus(data as ConnectionStatus);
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

  const refreshCatalog = useCallback(async () => {
    setCatalogLoading(true);
    try {
      await syncManager.refreshCatalog();
      await loadProductsFromDB();
    } finally {
      setCatalogLoading(false);
    }
  }, []);

  return {
    connectionStatus,
    pendingCount,
    products,
    catalogLoading,
    refreshCatalog,
  };
}
