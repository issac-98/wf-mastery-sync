// 홈 화면 앱용: 인터넷이 잠깐 끊겨도 화면과 목록은 열리게 (서버 데이터는 늘 새로 받는다)
const CACHE = "wfm-v30";
const SHELL = ["./", "index.html", "app.css", "app.js", "manifest.webmanifest", "icon-192.png", "data/meta.json", "data/items.json"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});
self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});
// 같은 주소의 파일만: 먼저 새로 받고, 안 되면 저장해 둔 것 (새 버전을 올리면 바로 보이게)
self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== self.location.origin) return;
  e.respondWith(fetch(e.request).then((res) => {
    if (res.ok) {
      const copy = res.clone();
      caches.open(CACHE).then((c) => c.put(e.request, copy));
    }
    return res;
  }).catch(() => caches.match(e.request).then((hit) => hit || caches.match("index.html"))));
});

// 휴대폰 알림 (웹 푸시, 서버 Edge Function push 가 보냄): {title, body, tag, open}
self.addEventListener("push", (e) => {
  let d = {};
  try { d = e.data ? e.data.json() : {}; } catch { d = { body: e.data ? e.data.text() : "" }; }
  e.waitUntil(self.registration.showNotification(d.title || "WF 도우미", {
    body: d.body || "", tag: d.tag || undefined, icon: "icon-192.png", badge: "icon-192.png", data: { open: d.open || "" },
  }));
});
// 알림을 누름 → 열린 창이 있으면 그 창에서, 없으면 새로 열어서 그 글·탭으로
self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  const open = (e.notification.data && e.notification.data.open) || "";
  const url = new URL(open ? "./#open=" + encodeURIComponent(open) : "./", self.registration.scope).href;
  e.waitUntil(self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((list) => {
    const c = list.find((w) => w.url.startsWith(self.registration.scope));
    if (c) {
      if (open) c.postMessage({ open });
      return c.focus();
    }
    return self.clients.openWindow(url);
  }));
});
