/* Service worker: đọc offline. Vỏ ứng dụng: cache + làm mới nền. Dữ liệu tin: mạng trước, mất mạng thì dùng bản đã lưu. */
const VERSION = "__VERSION__";
const SHELL = "btqt-shell-" + VERSION;
const DATA = "btqt-data";
const SHELL_FILES = ["./", "index.html", "style.css", "app.js", "config.json", "sources.json",
  "manifest.webmanifest", "icon.svg", "icon-192.png",
  "fonts/bevietnampro-400-vietnamese.woff2", "fonts/bevietnampro-400-latin.woff2",
  "fonts/bevietnampro-600-vietnamese.woff2", "fonts/bevietnampro-600-latin.woff2",
  "fonts/sourceserif4-400-vietnamese.woff2", "fonts/sourceserif4-400-latin.woff2",
  "fonts/playfair-800-vietnamese.woff2", "fonts/playfair-800-latin.woff2"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(SHELL).then((c) => c.addAll(SHELL_FILES)).then(() => self.skipWaiting()));
});
self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((keys) => Promise.all(keys.filter((k) => k.startsWith("btqt-shell-") && k !== SHELL).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});

async function trim(cache, max) {
  const keys = await cache.keys();
  for (let i = 0; i < keys.length - max; i++) await cache.delete(keys[i]);
}

async function networkFirst(req) {
  const cache = await caches.open(DATA);
  try {
    const res = await fetch(req);
    if (res.ok) { cache.put(req, res.clone()); trim(cache, 900); }
    return res;
  } catch (err) {
    const hit = await cache.match(req, { ignoreSearch: true });
    if (hit) return hit;
    throw err;
  }
}

async function staleWhileRevalidate(req) {
  const cache = await caches.open(SHELL);
  const hit = await cache.match(req, { ignoreSearch: true });
  const net = fetch(req).then((res) => { if (res.ok) cache.put(req, res.clone()); return res; }).catch(() => hit);
  return hit || net;
}

self.addEventListener("fetch", (e) => {
  const req = e.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== location.origin) return;
  if (req.mode === "navigate") {
    e.respondWith(fetch(req).catch(() => caches.match("index.html", { ignoreSearch: true }).then((r) => r || caches.match("./"))));
    return;
  }
  if (url.pathname.includes("/data/")) e.respondWith(networkFirst(req));
  else e.respondWith(staleWhileRevalidate(req));
});
