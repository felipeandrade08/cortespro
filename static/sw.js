// Service worker do CortesPro (PWA).
// - Arquivos fixos (fontes, ícones, scripts) vêm do cache: o app abre rápido.
// - Tela e API sempre buscam o PC primeiro (os dados são ao vivo).
// - Se o CortesPro estiver fechado no PC, mostra um aviso em vez de "site não encontrado".
const CACHE = "cortespro-v2";
const SHELL = ["/static/i18n.js", "/static/brand/logo-horizontal-escuro.svg", "/static/brand/favicon.svg",
  "/static/brand/icone-192.png", "/static/brand/fundo-app.svg", "/static/fonts/bricolage.woff2"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});
self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});

const OFFLINE = `<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>CortesPro</title><body style="margin:0;min-height:100vh;display:grid;place-items:center;background:#0E1A1B;color:#E9F2EF;font-family:system-ui;text-align:center;padding:24px">
<div><img src="/static/brand/logo-horizontal-escuro.svg" style="height:40px"><p style="color:#8CA7A2;max-width:320px;margin:20px auto">
O CortesPro está fechado no PC (ou o PC está fora da rede). Abra o CortesPro no computador e toque em tentar de novo.</p>
<button onclick="location.reload()" style="background:#F2E34B;border:0;border-radius:8px;padding:12px 20px;font-weight:700;font-size:15px">Tentar de novo</button></div>`;

self.addEventListener("fetch", (e) => {
  const u = new URL(e.request.url);
  if (e.request.method !== "GET" || u.origin !== location.origin) return;
  if (u.pathname.startsWith("/static/")) {
    e.respondWith(caches.match(e.request).then((hit) => hit || fetch(e.request).then((r) => {
      if (r.ok) { const copy = r.clone(); caches.open(CACHE).then((c) => c.put(e.request, copy)); }
      return r;
    })));
    return;
  }
  if (e.request.mode === "navigate") {
    e.respondWith(fetch(e.request).catch(() => new Response(OFFLINE, { headers: { "Content-Type": "text/html; charset=utf-8" } })));
  }
});
