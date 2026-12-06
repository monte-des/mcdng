// MCdng's service worker: keeps the app on the device so it opens without a connection.
// The page comes from the network when it answers within a few seconds, so a new version (a fix) is used at
// once; the request asks the server whether the page changed, which costs little when it did not. Without a
// connection, or when the network is slow, the page comes from the cache. Icons and the manifest come from the
// cache and are refreshed in the background. Requests to Google (sign-in, Drive) are never touched.

const CACHE = 'mcdng-__VERSION__';
const FILES = ['./', 'manifest.webmanifest', 'icons/icon-180.png', 'icons/icon-192.png', 'icons/icon-512.png'];

self.addEventListener('install', event => {
  event.waitUntil(caches.open(CACHE).then(cache => cache.addAll(FILES)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', event => {
  event.waitUntil(caches.keys()
    .then(keys => Promise.all(keys.filter(key => key.startsWith('mcdng-') && key !== CACHE).map(key => caches.delete(key))))
    .then(() => self.clients.claim()));
});

self.addEventListener('fetch', event => {
  const request = event.request;
  if (request.method !== 'GET' || new URL(request.url).origin !== location.origin) return;
  // Every address of the page (with ?query or after a sign-in) is the one page.
  const key = request.mode === 'navigate' ? './' : request;
  event.respondWith(caches.open(CACHE).then(async cache => {
    const cached = await cache.match(key, { ignoreSearch: request.mode === 'navigate' });
    const fresh = fetch(request.mode === 'navigate' ? new Request(request.url, { cache: 'no-cache' }) : request).then(response => {
      if (response.ok) cache.put(key, response.clone());
      return response;
    });
    if (!cached) return fresh;
    if (request.mode !== 'navigate') {
      event.waitUntil(fresh.catch(() => {}));
      return cached;
    }
    const slow = new Promise(resolve => setTimeout(() => resolve(cached), 4000));
    return Promise.race([fresh.catch(() => cached), slow]);
  }));
});
