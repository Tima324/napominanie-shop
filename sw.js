// Napominanie Shop — сервис-воркер: только уведомления о новинках (без кэширования страниц)
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', e => e.waitUntil(self.clients.claim()));

self.addEventListener('push', e => {
  let d = {};
  try { d = e.data ? e.data.json() : {}; } catch (_) { d = { body: e.data && e.data.text() }; }
  const title = d.title || 'Napominanie Shop';
  e.waitUntil(self.registration.showNotification(title, {
    body: d.body || 'Новые товары в каталоге',
    icon: d.icon || '/img/app-192.png',
    image: d.image,
    badge: '/img/badge.png',
    tag: d.tag || 'new',
    data: { url: d.url || '/' }
  }));
});

self.addEventListener('notificationclick', e => {
  e.notification.close();
  const url = new URL(e.notification.data && e.notification.data.url || '/', self.location.origin).href;
  e.waitUntil(self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then(list => {
    for (const c of list) if ('focus' in c) { c.navigate(url); return c.focus(); }
    return self.clients.openWindow(url);
  }));
});
