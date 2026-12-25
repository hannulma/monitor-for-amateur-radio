/* Monitor for Amateur Radio – service worker: vain push-ilmoitukset (ei välimuistia, ei offline-tilaa). */
"use strict";

self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", ev => ev.waitUntil(self.clients.claim()));

self.addEventListener("push", ev => {
  let d = {};
  try { d = ev.data ? ev.data.json() : {}; } catch (e) { d = {title: ev.data ? ev.data.text() : ""}; }
  const title = d.title || "HAM Monitor";
  // iOS vaatii, että jokaisesta push-viestistä näytetään ilmoitus
  ev.waitUntil(self.registration.showNotification(title, {
    body: d.body || "",
    tag: d.tag || undefined,
    icon: "/static/icons/icon-192.png",
    badge: "/static/icons/icon-192.png",
    data: {tab: d.tab || "", go: d.go || ""},
  }));
});

self.addEventListener("notificationclick", ev => {
  ev.notification.close();
  const tab = (ev.notification.data && ev.notification.data.tab) || "";
  const go = (ev.notification.data && ev.notification.data.go) || "";
  const url = "/" + (tab ? "#" + tab + (go ? ":" + go : "") : "");
  ev.waitUntil((async () => {
    const list = await self.clients.matchAll({type: "window", includeUncontrolled: true});
    for (const c of list) {
      if (new URL(c.url).origin === self.location.origin) {
        try { c.postMessage({type: "open-tab", tab, go}); } catch (e) { /* */ }
        return c.focus();
      }
    }
    return self.clients.openWindow(url);
  })());
});
