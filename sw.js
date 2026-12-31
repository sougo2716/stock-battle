const CACHE_NAME = 'stock-battle-v9';
const SHELL_ASSETS = [
  './',
  './index.html',
  './manifest.webmanifest',
  './assets/css/styles.css?v=9',
  './assets/js/app.js?v=9',
  './assets/js/config.js?v=9',
  './assets/js/format.js?v=9',
  './assets/js/store.js?v=9',
  './assets/js/components/arenaHeader.js?v=9',
  './assets/js/components/performanceChart.js?v=9',
  './assets/js/components/portfolioSection.js?v=9',
  './assets/js/components/activityFeed.js?v=9',
  './assets/js/components/guideModal.js?v=9',
  './assets/js/components/mascots.js?v=9',
  './assets/js/components/icons.js?v=9',
  './assets/icons/icon.svg',
  './assets/icons/icon-192.png',
  './assets/icons/icon-512.png',
];

function isCacheableResponse(res, pathname) {
  if (!res || res.status !== 200 || res.redirected || res.type !== 'basic') {
    return false;
  }
  const ct = (res.headers.get('content-type') || '').toLowerCase();
  if (pathname.endsWith('/data/dashboard.json')) {
    return ct.includes('application/json');
  }
  if (/\.(js|css|json|webmanifest|png|svg|ico)$/.test(pathname)) {
    return !ct.includes('text/html');
  }
  return true;
}

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches
      .open(CACHE_NAME)
      .then((cache) =>
        Promise.all(
          SHELL_ASSETS.map(async (assetUrl) => {
            try {
              const res = await fetch(assetUrl, { cache: 'no-cache' });
              const resolved = new URL(assetUrl, self.location.href);
              if (isCacheableResponse(res, resolved.pathname)) {
                await cache.put(assetUrl, res.clone());
              }
            } catch {
              // Skip individual asset errors during install (e.g. auth redirect)
            }
          })
        )
      )
      .then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(keys.filter((k) => /^stock-battle-v\d+$/.test(k) && k !== CACHE_NAME).map((k) => caches.delete(k)))
      )
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (req.method !== 'GET') return;

  const url = new URL(req.url);
  if (!url.href.startsWith(self.registration.scope)) return;

  const isDashboard = url.pathname.endsWith('/data/dashboard.json');

  event.respondWith(
    fetch(req)
      .then((res) => {
        if (isCacheableResponse(res, url.pathname)) {
          const copy = res.clone();
          const cacheKey = isDashboard ? './data/dashboard.json' : req;
          caches.open(CACHE_NAME).then((cache) => cache.put(cacheKey, copy)).catch(() => {});
        }
        return res;
      })
      .catch(async () => {
        const cache = await caches.open(CACHE_NAME);
        const cached = await cache.match(isDashboard ? './data/dashboard.json' : req);
        if (cached) {
          if (isDashboard) {
            const headers = new Headers(cached.headers);
            headers.set('X-Stock-Battle-Offline', '1');
            return new Response(cached.body, {
              status: cached.status,
              statusText: cached.statusText,
              headers,
            });
          }
          return cached;
        }
        if (req.mode === 'navigate') {
          const fallback = await cache.match('./index.html');
          if (fallback) return fallback;
        }
        throw new Error('Offline and not cached');
      })
  );
});
