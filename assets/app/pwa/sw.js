/**
 * OMRS Service Worker（作用域 /）。
 * - 导航只走网络，断网时回退到预缓存的 /offline；工作台 HTML 与任何 /api/ 都不进缓存。
 * - /assets/_v/<版本>/ 内容寻址地址缓存优先，只存同源 ok 响应；按同名文件替换旧版本。
 * - 系统分享（POST /share-target）在这里拦截：图片暂存 Cache Storage，303 跳 /?unlocked=1#/create?shared=<id> 由页面附到 AI 侧栏。
 */
const VERSION = '3.0.0-1';
const SHELL = `omrs-shell-${VERSION}`;
const ASSETS = 'omrs-assets';
const SHARE = 'omrs-share';
const OFFLINE = '/offline';
const SHARE_TTL = 24 * 3600 * 1000;
const VERSIONED = '/assets/_v/';

self.addEventListener('install', event => {
  event.waitUntil(caches.open(SHELL)
    .then(cache => cache.addAll([new Request(OFFLINE, { cache: 'reload' }), new Request('/pwa/icon-192.png', { cache: 'reload' })]))
    .then(() => self.skipWaiting()));
});

self.addEventListener('activate', event => {
  event.waitUntil((async () => {
    const keep = new Set([SHELL, ASSETS, SHARE]);
    await Promise.all((await caches.keys()).filter(name => !keep.has(name)).map(name => caches.delete(name)));
    await pruneShares().catch(() => {});
    await self.clients.claim();
  })());
});

async function pruneShares(now = Date.now()) {
  const cache = await caches.open(SHARE);
  for (const request of await cache.keys()) {
    const response = await cache.match(request);
    const at = Number(response?.headers.get('X-Shared-At')) || 0;
    if (now - at > SHARE_TTL) await cache.delete(request);
  }
}

async function receiveShare(request) {
  let files = [];
  try {
    files = (await request.formData()).getAll('files')
      .filter(file => file && typeof file === 'object' && /^image\//.test(file.type || ''));
  } catch { files = []; }
  if (!files.length) return Response.redirect('/?unlocked=1#/create?shared=empty', 303);
  const id = Date.now().toString(36) + Math.random().toString(36).slice(2, 8);
  const cache = await caches.open(SHARE);
  const at = String(Date.now());
  await Promise.all(files.map((file, index) => cache.put(`/__share/${id}/${index}`, new Response(file, {
    headers: { 'Content-Type': file.type, 'X-Name': encodeURIComponent(file.name || `shared-${index + 1}.jpg`), 'X-Shared-At': at },
  }))));
  pruneShares().catch(() => {});
  return Response.redirect(`/?unlocked=1#/create?shared=${id}`, 303);
}

// 字体、样式和脚本各有自己的版本。每次启动只在首次未命中时索引一次旧条目。
const logicalName = url => new URL(url).pathname.slice(VERSIONED.length).replace(/^[^/]+\//, '');
let index;
async function cacheFirst(request, event) {
  let cache, previous, entries;
  const name = logicalName(request.url);
  try {
    cache = await caches.open(ASSETS);
    const hit = await cache.match(request);
    if (hit) return hit;
    index ||= cache.keys().then(keys => new Map(keys.map(key => [logicalName(key.url), key.url])));
    entries = await index;
    previous = entries.get(name);
  } catch { return fetch(request); }

  // 组版本改变时，先请服务端比对单文件内容。304 只复用正文，模块相对地址必须以新 URL 为准。
  const old = previous && previous !== request.url && request.mode !== 'no-cors'
    ? await cache.match(previous).catch(() => null) : null;
  const etag = old?.headers.get('ETag');
  let response;
  if (etag && /^W\/"[a-f0-9]{64}"$/.test(etag)) {
    const headers = new Headers(request.headers);
    headers.set('If-None-Match', etag);
    response = await fetch(request, { headers, cache: 'no-store' });
    if (response.status === 304 && response.headers.get('ETag') === etag) {
      const fields = new Headers(old.headers);
      fields.delete('Content-Encoding');
      fields.delete('Content-Length');
      response = new Response(old.body, { headers: fields });
    } else if (response.status === 304) {
      // 中间缓存移除了标签，不能把未确认的旧正文挂在新地址下。
      response = await fetch(request, { cache: 'reload' });
    }
  } else response = await fetch(request);
  if (response.status === 200 && !response.redirected && ['basic', 'default'].includes(response.type)
      && response.headers.get('Cache-Control')?.includes('immutable')) {
    const copy = response.clone();
    event.waitUntil(cache.put(request, copy).then(async () => {
      entries.set(name, request.url);
      if (previous && previous !== request.url) await cache.delete(previous);
    }).catch(() => {}));
  }
  return response;
}

self.addEventListener('fetch', event => {
  const { request } = event;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;
  if (request.method === 'POST' && url.pathname === '/share-target') {
    event.respondWith(receiveShare(request));
    return;
  }
  if (request.method !== 'GET') return;
  if (request.mode === 'navigate') {
    event.respondWith(fetch(request).catch(async () => (await caches.match(OFFLINE)) || Response.error()));
    return;
  }
  if (url.pathname.startsWith(VERSIONED) && !url.search && !request.headers.has('range')) event.respondWith(cacheFirst(request, event));
});
