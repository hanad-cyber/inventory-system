/**
 * Retired POS background-sync worker.
 *
 * Offline sale posting is disabled until it can preserve the original cashier,
 * shift, and terminal identity. An updated legacy worker unregisters itself;
 * it deliberately has no sync or periodic-sync handlers.
 */

self.addEventListener("install", () => {
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(self.registration.unregister());
});
