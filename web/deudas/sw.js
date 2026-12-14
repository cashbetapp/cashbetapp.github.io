// CASH FINANZAS (antes Mis Deudas): guarda la app en el teléfono para que abra sin internet
const V = "deudas-v16";
const ARCH = ["./", "index.html", "manifest.webmanifest", "icon-180.png", "icon-192.png", "icon-512.png", "rapido.html"];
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

// recordatorios: el robot (robot/avisos_deudas.py) manda {t: título, b: texto, tag, u: dirección}
self.addEventListener("push", (e) => {
  let d = {};
  try { d = e.data ? e.data.json() : {}; } catch (x) { d = { b: e.data && e.data.text() }; }
  e.waitUntil(self.registration.showNotification(d.t || "CASH FINANZAS", {
    body: d.b || "", icon: "icon-192.png", badge: "icon-192.png", tag: d.tag || "aviso", data: { u: d.u || "./" }
  }));
});
self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  const u = new URL((e.notification.data && e.notification.data.u) || "./", self.registration.scope).href;
  e.waitUntil(clients.matchAll({ type: "window", includeUncontrolled: true }).then((ls) => {
    for (const c of ls) if (c.url.startsWith(self.registration.scope)) { c.navigate(u).catch(() => {}); return c.focus(); }
    return clients.openWindow(u);
  }));
});
