// Mis Deudas: guarda la app en el teléfono para que abra sin internet
const V = "deudas-v13";
const ARCH = ["./", "index.html", "manifest.webmanifest", "icon-180.png", "icon-192.png", "icon-512.png"];
self.addEventListener("install", (e) => { e.waitUntil(caches.open(V).then((c) => c.addAll(ARCH))); self.skipWaiting(); });
self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k.startsWith("deudas-") && k !== V).map((k) => caches.delete(k)))));
  self.clients.claim();
});
// solo los archivos de la app (Google, Firebase y la IA van directo, sin guardar)
self.addEventListener("fetch", (e) => {
  if (e.request.method !== "GET" || new URL(e.request.url).origin !== location.origin) return;
  // no-cache: siempre pregunta a GitHub si hay versión nueva (si no, el teléfono guarda la vieja 10 minutos)
  e.respondWith(fetch(e.request, { cache: "no-cache" }).then((r) => { const c = r.clone(); caches.open(V).then((k) => k.put(e.request, c)); return r; })
    .catch(() => caches.match(e.request, { ignoreSearch: true }).then((r) => r || caches.match("index.html"))));
});
