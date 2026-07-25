/**
 * Retires the legacy POS background-sync worker.
 *
 * Offline checkout is disabled, so a worker must never wake a browser and post
 * an old queued sale under whichever cashier happens to be signed in later.
 */

"use client";

import { useEffect } from "react";

function isLegacyPosSyncWorker(registration: ServiceWorkerRegistration): boolean {
  return [registration.active, registration.waiting, registration.installing].some(
    (worker) => worker?.scriptURL.includes("/pos-sw.js") === true,
  );
}

export function useServiceWorker(): void {
  useEffect(() => {
    if (typeof window === "undefined" || !("serviceWorker" in navigator)) {
      return;
    }

    void navigator.serviceWorker
      .getRegistrations()
      .then((registrations) =>
        Promise.all(
          registrations
            .filter(isLegacyPosSyncWorker)
            .map((registration) => registration.unregister()),
        ),
      )
      .catch(() => undefined);
  }, []);
}
