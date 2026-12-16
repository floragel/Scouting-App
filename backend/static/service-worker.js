/* StanRobotix Scouting service worker.
 * - App shell (CSS/JS/fonts/icons/field image) cached so scouting forms open without signal.
 * - Pages: network first, cached copy as fallback, then the offline page.
 * - API calls are never cached (private, per-user data); failed submissions are queued
 *   in localStorage by app.js and replayed when the connection comes back.
 * __ASSET_VERSION__ is replaced by the server with a hash of the front-end files. */
const VERSION = 'scout-__ASSET_VERSION__';
const SHELL = 'shell-' + VERSION;
const PAGES = 'pages-' + VERSION;
const CDN = 'cdn-v2';

const PRECACHE = [
  '/offline',
  '/shared_assets/app.css?v=__ASSET_VERSION__',
  '/shared_assets/app.js?v=__ASSET_VERSION__',
  '/shared_assets/translator.js?v=__ASSET_VERSION__',
  '/shared_assets/auto_field_new.png',
  '/static/pwa/icon-192.png',
  '/manifest.json',
];
const CDN_HOSTS = ['cdn.tailwindcss.com', 'cdn.jsdelivr.net', 'cdnjs.cloudflare.com', 'fonts.googleapis.com', 'fonts.gstatic.com'];

self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(SHELL).then((c) => c.addAll(PRECACHE)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => ![SHELL, PAGES, CDN].includes(k)).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);

  // Third-party libraries & fonts: cache first, refresh in the background.
  if (url.origin !== location.origin) {
    if (!CDN_HOSTS.includes(url.hostname)) return;
    event.respondWith(caches.open(CDN).then(async (cache) => {
      const cached = await cache.match(req);
      const network = fetch(req).then((res) => { if (res.ok || res.type === 'opaque') cache.put(req, res.clone()); return res; }).catch(() => cached);
      return cached || network;
    }));
    return;
  }

  // Never cache API responses or auth endpoints.
  if (url.pathname.startsWith('/api/')) return;

  // Static assets: cache first.
  if (url.pathname.startsWith('/shared_assets/') || url.pathname.startsWith('/static/')) {
    event.respondWith(caches.match(req).then((cached) => cached || fetch(req).then((res) => {
      if (res.ok) { const copy = res.clone(); caches.open(SHELL).then((c) => c.put(req, copy)); }
      return res;
    })));
    return;
  }

  // Pages: network first; keep a copy of scouting pages and the dashboard for offline use.
  if (req.mode === 'navigate') {
    event.respondWith(fetch(req).then((res) => {
      if (res.ok && !res.redirected && /^\/(dashboard|scout-dashboard|match-scout|pit-scout|teams|events|rankings|drive-team-briefing)/.test(url.pathname)) {
        const copy = res.clone(); caches.open(PAGES).then((c) => c.put(req, copy));
      }
      return res;
    }).catch(async () => (await caches.match(req)) || caches.match('/offline')));
  }
});

// Tell open pages to flush their offline queue when the connection is back.
self.addEventListener('sync', (event) => {
  if (event.tag === 'flush-queue') {
    event.waitUntil(self.clients.matchAll().then((cs) => cs.forEach((c) => c.postMessage({ type: 'flush-queue' }))));
  }
});

// ─── Notifications ───
self.addEventListener('push', (event) => {
  let d = {};
  try { d = event.data ? event.data.json() : {}; } catch (_) { d = { title: 'Scouting', body: event.data && event.data.text() }; }
  event.waitUntil(self.registration.showNotification(d.title || 'Scouting', {
    body: d.body || '', tag: d.key || undefined, data: { url: d.url || '/dashboard' },
    icon: '/static/pwa/icon-192.png', badge: '/static/pwa/icon-192.png', renotify: false,
  }));
});

self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  const url = new URL((event.notification.data && event.notification.data.url) || '/dashboard', self.location.origin);
  if (url.origin !== self.location.origin) return;   // only ever open our own pages
  event.waitUntil(self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then((wins) => {
    const w = wins.find((c) => new URL(c.url).origin === url.origin);
    if (w) { w.focus(); return w.navigate(url.href); }
    return self.clients.openWindow(url.href);
  }));
});
