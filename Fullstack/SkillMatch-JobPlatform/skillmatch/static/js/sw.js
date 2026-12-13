// Minimal service worker so Chrome/Android treats this site as an
// installable PWA. Caches the app shell (CSS/JS) for faster repeat loads;
// everything else (pages, API calls) always goes to the network so the
// app stays live and real-time (no stale data shown offline).
const CACHE_NAME = "skillmatch-shell-v1";
const SHELL_ASSETS = [
  "/static/css/style.css",
  "/static/js/script.js",
  "/static/js/live.js",
  "/static/img/logo.svg",
  "/static/img/icon-192.png",
  "/static/img/icon-512.png",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(SHELL_ASSETS))
  );
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k)))
    )
  );
  self.clients.claim();
});

self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);
  // Only cache-first for our own static shell assets; everything else
  // (HTML pages, /api/*, /stream) always goes straight to the network.
  if (SHELL_ASSETS.includes(url.pathname)) {
    event.respondWith(
      caches.match(event.request).then((cached) => cached || fetch(event.request))
    );
  }
});
