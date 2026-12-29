// The Pages workflow replaces the local version with the commit SHA.
const PREFIX = `selfdev-pwa:${self.registration.scope}:`;
const VERSION = PREFIX + "local-v2";
const FILES = [
  "./", "index.html", "style.css", "app.js", "transfer.js", "quotes.json", "manifest.webmanifest",
  "library-core.js", "library-formats.js", "library.js", "library-reader.js", "library-notes.js", "library-ai.js", "vendor/fflate.min.js",
  "icons/icon-192.png", "icons/icon-512.png", "icons/maskable-512.png",
  "icons/apple-touch-icon.png", "icons/favicon-32.png",
];
const ASSETS = new Set(FILES.map((file) => new URL(file, self.registration.scope).href));
// The PDF reader (1.8 MB) and the assistant are cached the first time they are used, not on install.
const LAZY = new Set(["vendor/pdfjs/pdf.min.mjs", "vendor/pdfjs/pdf.worker.min.mjs",
  ...["context", "contract", "errors", "fetch-transport", "gateway", "index", "limits", "network", "privacy", "protocol", "registry", "routing", "thinking", "types"].map((name) => `vendor/ai-core/${name}.js`)].map((file) => new URL(file, self.registration.scope).href));
const APP_URL = new URL("./", self.registration.scope).href;

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(VERSION).then((cache) =>
    cache.addAll(FILES.map((file) => new Request(new URL(file, APP_URL), { cache: "reload" })))));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys
        .filter((key) => key !== VERSION && (key.startsWith(PREFIX) || key === "selfdev-v1"))
        .map((key) => caches.delete(key))))
      .then(() => self.clients.claim())
  );
});

// Serve a complete release from its own cache and leave /flet/ to its worker.
self.addEventListener("fetch", (e) => {
  const req = e.request;
  const url = new URL(req.url);
  url.search = "";
  url.hash = "";
  if (req.method === "GET" && LAZY.has(url.href)) {
    e.respondWith(caches.open(VERSION).then(async (cache) => {
      const hit = await cache.match(url.href);
      if (hit) return hit;
      const res = await fetch(req);
      if (res.ok) cache.put(url.href, res.clone());
      return res;
    }));
    return;
  }
  if (req.method !== "GET" || !ASSETS.has(url.href)) return;
  e.respondWith(caches.open(VERSION).then(async (cache) =>
    (await cache.match(url.href)) || fetch(req)));
});

self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  e.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((list) => {
      for (const client of list) {
        const url = new URL(client.url);
        url.search = "";
        url.hash = "";
        if (url.href === APP_URL || url.href === new URL("index.html", APP_URL).href) return client.focus();
      }
      return self.clients.openWindow(APP_URL);
    })
  );
});
