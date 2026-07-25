/**
 * Offline-First IndexedDB Layer (Dexie.js)
 *
 * Stores:
 * 1. `products`      - Local mirror of the product catalog for offline lookups.
 * 2. `pendingSales`  - Sales completed while offline, awaiting sync.
 * 3. `syncMeta`      - Metadata about last sync timestamps.
 */

import Dexie, { type EntityTable } from "dexie";

// ── Stored Types ──────────────────────────────────────────────────────

export type OfflineProduct = {
  id: string;
  sku: string;
  name: string;
  category: string;
  unit: string;
  selling_price: string;
  reorder_level: string;
  is_active: boolean;
  requires_serial_number: boolean;
  quantity_on_hand: string;
  /** ISO timestamp of when this record was cached */
  cached_at: string;
};

export type PendingSaleItem = {
  product_id: string;
  qty: string;
  unit_price: string;
  serial_numbers?: string[];
};

export type PendingSalePayment = {
  method: string;
  amount: string;
  provider_ref: string;
  metadata: Record<string, string>;
};

export type PendingSaleStatus = "pending" | "syncing" | "failed" | "synced" | "permanently_failed";

export type PendingSale = {
  /** Auto-increment local ID */
  localId?: number;
  /** Client-generated UUID for idempotency */
  clientId: string;
  items: PendingSaleItem[];
  payments: PendingSalePayment[];
  tax: string;
  discount: string;
  /** Grand total computed at time of sale */
  total: string;
  /** ISO timestamp of when the sale was made locally */
  created_at: string;
  status: PendingSaleStatus;
  /** Number of sync attempts */
  retries: number;
  /** Last sync error message */
  last_error?: string;
  /** Server-assigned sale ID after successful sync */
  server_id?: string;
  /** Server-assigned receipt number */
  receipt_no?: string;
};

export type SyncMeta = {
  key: string;
  value: string;
};

// ── Database Definition ───────────────────────────────────────────────

class AlRaxmaOfflineDB extends Dexie {
  products!: EntityTable<OfflineProduct, "id">;
  pendingSales!: EntityTable<PendingSale, "localId">;
  syncMeta!: EntityTable<SyncMeta, "key">;

  constructor() {
    super("al-raxma-pos-offline");

    this.version(1).stores({
      products: "id, sku, name, category, is_active",
      pendingSales: "++localId, clientId, status, created_at",
      syncMeta: "key",
    });
  }
}

export const db = new AlRaxmaOfflineDB();

// ── Product Catalog Helpers ───────────────────────────────────────────

/**
 * Replace the entire local product catalog with fresh data from the server.
 * Uses a transaction to ensure atomicity.
 */
export async function refreshProductCatalog(
  products: Array<{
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
  }>,
): Promise<void> {
  const now = new Date().toISOString();
  const records: OfflineProduct[] = products.map((p) => ({
    id: p.id,
    sku: p.sku,
    name: p.name,
    category: p.category ?? "",
    unit: p.unit ?? "pcs",
    selling_price: p.selling_price,
    reorder_level: p.reorder_level ?? "0",
    is_active: p.is_active !== false,
    requires_serial_number: p.requires_serial_number === true,
    quantity_on_hand: p.quantity_on_hand ?? "0",
    cached_at: now,
  }));

  await db.transaction("rw", db.products, db.syncMeta, async () => {
    await db.products.clear();
    await db.products.bulkPut(records);
    await db.syncMeta.put({ key: "lastCatalogSync", value: now });
  });
}

/**
 * Get all active products from the local cache.
 */
export async function getLocalProducts(): Promise<OfflineProduct[]> {
  return db.products.filter((p) => p.is_active === true).toArray();
}

/**
 * Decrease the local stock count when a sale is made offline.
 * This prevents overselling from the cached catalog.
 */
export async function decrementLocalStock(
  items: PendingSaleItem[],
): Promise<void> {
  await db.transaction("rw", db.products, async () => {
    for (const item of items) {
      const product = await db.products.get(item.product_id);
      if (product) {
        const newQty = Math.max(
          0,
          Number(product.quantity_on_hand) - Number(item.qty),
        );
        await db.products.update(item.product_id, {
          quantity_on_hand: String(newQty),
        });
      }
    }
  });
}

// ── Pending Sales Queue ───────────────────────────────────────────────

/**
 * Enqueue a sale for later sync.
 */
export async function enqueueSale(sale: Omit<PendingSale, "localId">): Promise<number> {
  const id = await db.pendingSales.add(sale as PendingSale);
  return id as number;
}

/**
 * Get all pending (unsent) sales, ordered by creation time.
 */
export async function getPendingSales(): Promise<PendingSale[]> {
  return db.pendingSales
    .where("status")
    .anyOf(["pending", "failed"])
    .sortBy("created_at");
}

/**
 * Get count of pending sales.
 */
export async function getPendingSaleCount(): Promise<number> {
  return db.pendingSales
    .where("status")
    .anyOf(["pending", "failed"])
    .count();
}

/**
 * Count every legacy sale record that has not been confirmed by the server.
 * This is read-only and is used only to warn staff that records are frozen for
 * manual reconciliation; it does not retry, delete, or alter any entry.
 */
export async function getFrozenLegacySaleCount(): Promise<number> {
  return db.pendingSales
    .filter((sale) => sale.status !== "synced")
    .count();
}

/**
 * Mark a sale as syncing.
 */
export async function markSaleSyncing(localId: number): Promise<void> {
  await db.pendingSales.update(localId, { status: "syncing" });
}

/**
 * Mark a sale as synced with server response.
 */
export async function markSaleSynced(
  localId: number,
  serverId: string,
  receiptNo: string,
): Promise<void> {
  await db.pendingSales.update(localId, {
    status: "synced",
    server_id: serverId,
    receipt_no: receiptNo,
  });
}

/**
 * Mark a sale sync as failed.
 */
export async function markSaleFailed(
  localId: number,
  error: string,
): Promise<void> {
  const sale = await db.pendingSales.get(localId);
  if (sale) {
    await db.pendingSales.update(localId, {
      status: "failed",
      retries: sale.retries + 1,
      last_error: error,
    });
  }
}

/**
 * Mark a sale as permanently failed (exceeded max retries).
 * These are excluded from future sync attempts but kept for auditing.
 */
export async function markSalePermanentlyFailed(
  localId: number,
): Promise<void> {
  await db.pendingSales.update(localId, {
    status: "permanently_failed",
  });
}

/**
 * Remove synced sales older than a certain age (cleanup).
 */
export async function purgeSyncedSales(olderThanMs: number = 24 * 60 * 60 * 1000): Promise<void> {
  const cutoff = new Date(Date.now() - olderThanMs).toISOString();
  await db.pendingSales
    .where("status")
    .equals("synced")
    .filter((sale) => sale.created_at < cutoff)
    .delete();
}

/**
 * Get last catalog sync timestamp.
 */
export async function getLastCatalogSync(): Promise<string | null> {
  const meta = await db.syncMeta.get("lastCatalogSync");
  return meta?.value ?? null;
}
