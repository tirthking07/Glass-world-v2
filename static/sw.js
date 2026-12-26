const STATIC_CACHE = "ledger-static-v5";
const STATIC_ASSETS = [
  "/static/css/style.css",
  "/static/js/customer.js",
  "/static/js/owner.js",
  "/static/icons/icon.svg",
  "/static/icons/icon-192.png",
  "/static/icons/icon-512.png"
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(STATIC_CACHE).then((cache) => cache.addAll(STATIC_ASSETS)).catch(() => null)
  );
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(
        keys
          .filter((key) => key !== STATIC_CACHE)
          .map((key) => caches.delete(key))
      )
    )
  );
  self.clients.claim();
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") {
    return;
  }

  const url = new URL(req.url);
  if (url.origin !== self.location.origin) {
    return;
  }

  // Never cache API JSON responses, bills, statements, or health checks
  if (
    url.pathname.startsWith("/api/") ||
    url.pathname.startsWith("/bill/") ||
    url.pathname.startsWith("/orders/") ||
    url.pathname.startsWith("/owner/customers/") ||
    url.pathname === "/health" ||
    url.pathname === "/manifest.json"
  ) {
    return;
  }

  // Cache-first with background refresh for static assets only
  if (url.pathname.startsWith("/static/")) {
    event.respondWith(
      caches.match(req).then((cached) => {
        const networkFetch = fetch(req)
          .then((res) => {
            if (res && res.ok) {
              const copy = res.clone();
              caches.open(STATIC_CACHE).then((cache) => cache.put(req, copy));
            }
            return res;
          })
          .catch(() => cached);
        return cached || networkFetch;
      })
    );
    return;
  }

  // Network-first for HTML app shells so auth/page state is always fresh
  if (req.mode === "navigate" || url.pathname === "/" || url.pathname === "/customer-app" || url.pathname === "/owner-app") {
    event.respondWith(
      fetch(req).catch(() => caches.match(req))
    );
  }
});
