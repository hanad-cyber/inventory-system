/**
 * Service Worker for POS background sync.
 *
 * This worker does not cache app shell or API responses. It only wakes the
 * POS tab so pending sales can sync when connectivity returns.
 */

const SW_VERSION = "1.0.0";

self.addEventListener("install", () => {
  console.log(`[SW] POS Sync Worker v${SW_VERSION} installed`);
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  console.log(`[SW] POS Sync Worker v${SW_VERSION} activated`);
  event.waitUntil(self.clients.claim());
});

self.addEventListener("sync", (event) => {
  if (event.tag === "pos-sync-sales") {
    console.log("[SW] Background sync triggered: pos-sync-sales");
    event.waitUntil(notifyClientsToSync());
  }
});

self.addEventListener("periodicsync", (event) => {
  if (event.tag === "pos-periodic-sync") {
    console.log("[SW] Periodic background sync triggered");
    event.waitUntil(notifyClientsToSync());
  }
});

self.addEventListener("message", (event) => {
  if (event.data && event.data.type === "SKIP_WAITING") {
    self.skipWaiting();
  }
});

async function notifyClientsToSync() {
  const clients = await self.clients.matchAll({
    includeUncontrolled: true,
    type: "window",
  });

  for (const client of clients) {
    client.postMessage({ type: "POS_SYNC_REQUESTED" });
  }
}
