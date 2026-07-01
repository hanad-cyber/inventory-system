/**
 * Service Worker registration for POS Background Sync.
 *
 * Registers the SW and sets up the Background Sync tag so the browser
 * can wake up our sync logic even if the tab was closed during an outage.
 */

"use client";

import { useEffect } from "react";
import { syncManager } from "@/lib/sync-manager";

export function useServiceWorker(): void {
  useEffect(() => {
    if (typeof window === "undefined" || !("serviceWorker" in navigator)) {
      return;
    }

    let registration: ServiceWorkerRegistration | null = null;

    async function register() {
      try {
        registration = await navigator.serviceWorker.register("/pos-sw.js", {
          scope: "/",
        });
        console.log("[POS] Service Worker registered:", registration.scope);

        // Request background sync permission
        if ("sync" in registration) {
          try {
            await (registration as ServiceWorkerRegistration & { sync: { register: (tag: string) => Promise<void> } }).sync.register("pos-sync-sales");
          } catch {
            // Background Sync not available in this browser — that's OK,
            // the polling-based sync in SyncManager handles it.
          }
        }
      } catch (err) {
        console.warn("[POS] Service Worker registration failed:", err);
      }
    }

    // Listen for sync-requested messages from the SW
    function handleMessage(event: MessageEvent) {
      if (event.data?.type === "POS_SYNC_REQUESTED") {
        void syncManager.syncPendingSales();
      }
    }

    navigator.serviceWorker.addEventListener("message", handleMessage);
    void register();

    return () => {
      navigator.serviceWorker.removeEventListener("message", handleMessage);
    };
  }, []);
}

/**
 * Request a background sync registration.
 * Call this whenever a new sale is queued so the SW knows to sync
 * when connectivity returns.
 */
export async function requestBackgroundSync(): Promise<void> {
  if (typeof window === "undefined" || !("serviceWorker" in navigator)) {
    return;
  }

  try {
    const registration = await navigator.serviceWorker.ready;
    if ("sync" in registration) {
      await (registration as ServiceWorkerRegistration & { sync: { register: (tag: string) => Promise<void> } }).sync.register("pos-sync-sales");
    }
  } catch {
    // Background Sync not available — SyncManager polling handles it
  }
}
