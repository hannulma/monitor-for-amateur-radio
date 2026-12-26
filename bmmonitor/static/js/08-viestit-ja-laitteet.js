// ---------------- yhteiset ----------------
// ---------- Web Push -ilmoitukset (kotiruudun sovellus, selaimet) ----------
let pushMine = null;      // tämän laitteen tilaus palvelimella {id, alerts, msgs}
const isIOS = /iPad|iPhone|iPod/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
const standalone = () => window.matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;
function pushBlocker() {
  if (!window.isSecureContext) return "Ilmoitukset vaativat salatun yhteyden (HTTPS). Ota HTTPS käyttöön ohjelman koneella ja avaa https-osoite.";
  if (isIOS && !standalone()) return "iPadilla ja iPhonella ilmoitukset toimivat vain Koti-valikkoon lisätyssä sovelluksessa: Jaa → Lisää Koti-valikkoon, avaa sovellus kuvakkeesta ja palaa tähän.";
  if (!("serviceWorker" in navigator) || !("PushManager" in window) || !("Notification" in window)) return "Tämä selain ei tue push-ilmoituksia.";
  return "";
}
function b64uToBytes(s) { const b = atob(s.replace(/-/g, "+").replace(/_/g, "/") + "=".repeat((4 - s.length % 4) % 4));
  return Uint8Array.from(b, c => c.charCodeAt(0)); }
async function pushSub() {
  if (pushBlocker()) return null;
  try { const reg = await navigator.serviceWorker.getRegistration("/"); return reg ? await reg.pushManager.getSubscription() : null; }
  catch (e) { return null; }
}
async function renderPush() {
  const block = pushBlocker();
  const sub = await pushSub();
  const j = await fetchJSON("/api/push" + (sub ? "?endpoint=" + encodeURIComponent(sub.endpoint) : ""));
  const subs = (j && j.subs) || [];
  pushMine = sub && j && j.mine ? subs.find(x => x.id === j.mine) || null : null;
  try { localStorage.setItem("bmm.pushOn", pushMine ? "1" : ""); } catch (e) { /* */ }
  $("pushState").textContent = T(block || (pushMine ? "Ilmoitukset ovat käytössä tällä laitteella." :
    Notification.permission === "denied" ? "Ilmoitukset on estetty tämän laitteen asetuksissa – salli ne laitteen asetuksista (iPad: Asetukset → Ilmoitukset → HAM Monitor)." :
    "Ilmoitukset eivät ole käytössä tällä laitteella."));
  $("btnPushOn").style.display = !block && !pushMine ? "" : "none";
  $("btnPushTest").style.display = $("btnPushOff").style.display = pushMine ? "" : "none";
  $("pushKinds").style.display = pushMine ? "" : "none";
  if (pushMine) { $("pushAlerts").checked = !!pushMine.alerts; $("pushMsgs").checked = !!pushMine.msgs; }
  $("pushListBox").style.display = subs.length ? "" : "none";
  $("pushList").innerHTML = subs.map(x => `<tr${pushMine && x.id === pushMine.id ? ' class="live"' : ""}>
    <td>${esc(x.name)}${pushMine && x.id === pushMine.id ? " · " + esc(T("tämä laite")) : ""}</td><td>${esc(x.service)}</td>
    <td>${x.alerts ? "✓" : "–"}</td><td>${x.msgs ? "✓" : "–"}</td>
    <td>${x.last_ok ? esc(ago(x.last_ok)) : "–"}${x.last_err ? `<div class="err">${esc(x.last_err)}</div>` : ""}</td>
    <td><button class="small" data-pushdel="${esc(x.id)}">${esc(T("Poista"))}</button></td></tr>`).join("");
  $("pushList").querySelectorAll("[data-pushdel]").forEach(b => b.onclick = async () => {
    const own = pushMine && b.dataset.pushdel === pushMine.id;
    await api("/api/push/remove", {id: b.dataset.pushdel});
    if (own && sub) { try { await sub.unsubscribe(); } catch (e) { /* */ } }
    renderPush();
  });
}
async function fetchJSON(u) { try { const r = await fetchT(u, 15000, {}); return await r.json(); } catch (e) { return null; } }
$("btnPushOn").onclick = async () => {
  $("pushErr").textContent = "";
  try {
    const perm = await Notification.requestPermission();     // ensimmäisenä: iOS vaatii käyttäjän painalluksen
    if (perm !== "granted") { $("pushErr").textContent = T("Ilmoituksia ei sallittu."); return renderPush(); }
    const reg = await navigator.serviceWorker.register("/sw.js", {scope: "/"});
    await navigator.serviceWorker.ready;
    const j = await fetchJSON("/api/push");
    const key = b64uToBytes(j.key);
    let sub = await reg.pushManager.getSubscription();
    if (sub) {      // eri avaimella tehty vanha tilaus → uusi
      const k = sub.options && sub.options.applicationServerKey ? new Uint8Array(sub.options.applicationServerKey) : null;
      if (k && (k.length !== key.length || k.some((v, i) => v !== key[i]))) { await sub.unsubscribe(); sub = null; }
    }
    sub = sub || await reg.pushManager.subscribe({userVisibleOnly: true, applicationServerKey: key});
    const name = (isIOS ? (/iPhone/.test(navigator.userAgent) ? "iPhone" : "iPad") : "") ;
    const r = await api("/api/push/subscribe", {sub: sub.toJSON(), name, alerts: true, msgs: true});
    if (!r.ok) $("pushErr").textContent = r.error || "";
    else { await renderPush(); if (pushMine) api("/api/push/test", {id: pushMine.id}); }
  } catch (e) { $("pushErr").textContent = String(e && e.message || e); }
  renderPush();
};
$("btnPushTest").onclick = async () => {
  if (!pushMine) return;
  $("pushErr").textContent = "";
  const r = await api("/api/push/test", {id: pushMine.id});
  $("pushErr").textContent = r.ok ? "" : (r.error || T("Lähetys epäonnistui"));
  renderPush();
};
$("btnPushOff").onclick = async () => {
  const sub = await pushSub();
  if (pushMine) await api("/api/push/remove", {id: pushMine.id});
  if (sub) { try { await sub.unsubscribe(); } catch (e) { /* */ } }
  renderPush();
};
["pushAlerts", "pushMsgs"].forEach(id => $(id).onchange = async () => {
  if (pushMine) { await api("/api/push/update", {id: pushMine.id, alerts: $("pushAlerts").checked, msgs: $("pushMsgs").checked}); renderPush(); }
});
const pushOn = kind => { try { return localStorage.getItem("bmm.pushOn") === "1" && (!pushMine || !!pushMine[kind]); } catch (e) { return false; } };
if (!pushBlocker()) {
  navigator.serviceWorker.addEventListener("message", ev => { if (ev.data && ev.data.type === "open-tab" && ev.data.tab) { showTab(ev.data.tab); if (ev.data.go) unfold(ev.data.go); } });
  navigator.serviceWorker.getRegistration("/").then(r => { if (r) r.update().catch(() => { /* */ }); }).catch(() => { /* */ });
}

async function api(path, body) {
  let r;
  try { r = await fetchT(path, 60000, body === undefined ? {} : {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)}); }
  catch (e) { return {ok: false, error: e.name === "AbortError" ? T("Ohjelma ei vastannut ajoissa – yritä uudelleen") : String(e)}; }
  let j = {}; try { j = await r.json(); } catch (e) { j = {ok: false, error: "HTTP " + r.status}; }
  return j;
}
const saveCfg = obj => api("/api/config", obj);
function fmtShort(ts) { if (!ts) return ""; const d = new Date(ts * 1000), t = new Date();
  return d.toDateString() === t.toDateString() ? d.toLocaleTimeString(LOC(), {hour: "2-digit", minute: "2-digit"}) : d.toLocaleDateString(LOC(), {day: "numeric", month: "numeric"}) + " " + d.toLocaleTimeString(LOC(), {hour: "2-digit", minute: "2-digit"}); }
function where(x) { return x.tg ? `TG ${esc(x.tg)}${x.tg_name ? " " + esc(x.tg_name) : ""}` : (x.to ? "→ " + esc(x.to) : ""); }
$("btnKeySave").onclick = async () => {
  const k = $("apiKey").value.trim(), body = {devices: {my_call: $("myCall").value}};
  if (k) body.bm_api_key = k;
  const j = await saveCfg(body);
  if (j.ok) S.config = j.config;
  $("keyState").textContent = j.ok ? T(S.config.bm_api_key ? "Avain tallennettu" : "Tallennettu") : j.error; $("apiKey").value = "";
};
$("btnKeyDel").onclick = async () => { const j = await saveCfg({bm_api_key: ""}); $("keyState").textContent = j.ok ? "Ei avainta" : j.error; };

// ---------------- kutsukortti ----------------
document.addEventListener("click", e => { const el = e.target.closest("[data-q]"); if (el && el.dataset.q && el.classList.contains("clk")) openStation(el.dataset.q); });
$("mClose").onclick = () => $("modalBg").classList.remove("open");
$("modalBg").addEventListener("click", e => { if (e.target === $("modalBg")) $("modalBg").classList.remove("open"); });
document.addEventListener("keydown", e => { if (e.key === "Escape") $("modalBg").classList.remove("open"); });
async function openStation(qv) {
  $("mTitle").textContent = qv; $("mSub").textContent = "haetaan…"; $("mBody").innerHTML = "";
  $("modalBg").classList.add("open");
  const j = await api("/api/station?q=" + encodeURIComponent(qv));
  if (!j.ok) { $("mSub").textContent = j.error || "virhe"; return; }
  const call = j.call || qv, reg = j.registry || [];
  $("mTitle").textContent = call;
  const names = [...new Set(reg.map(r => r.Name).filter(Boolean))];
  $("mSub").textContent = names.join(", ");
  const watched = j.watched;
  let h = `<div class="row" style="margin:10px 0">
    <button id="mWatch">${watched ? "Poista kaverilistalta" : "Lisää kaverilistaan"}</button>
    ${!/^\d+$/.test(call) ? `<a href="https://brandmeister.network/#/profile/${encodeURIComponent(call)}" target="_blank" rel="noopener">Brandmeister-profiili ↗</a>
    <a href="https://www.qrz.com/db/${encodeURIComponent(call)}" target="_blank" rel="noopener">QRZ ↗</a>` : ""}</div>`;
  h += `<h3>Rekisteri</h3>` + (reg.length ? `<table><thead><tr><th>DMR-ID</th><th>Nimi</th><th>APRS-tunnus</th></tr></thead><tbody>` +
    reg.map(r => `<tr><td>${esc(r.ID)}</td><td>${esc(r.Name)}</td><td>${r.SSID != null ? esc(r.Call + "-" + r.SSID) : '<span class="muted">ei asetettu</span>'}</td></tr>`).join("") + `</tbody></table>`
    : `<div class="muted">Ei rekisteritietoja.</div>`);
  const devs = j.devices || [];
  h += `<h3>Laitteet (toistimet ja hotspotit)</h3>` + (devs.length ? `<table><thead><tr><th>ID</th><th>Tyyppi</th><th>Sijainti</th><th>Taajuus</th><th>Nähty</th><th></th></tr></thead><tbody>` +
    devs.map(d => { const ls = d.last_seen ? Date.parse(d.last_seen.replace(" ", "T") + "Z") / 1000 : null;
      return `<tr><td>${esc(d.id)}</td><td>${esc(d.hardware || d.linkname || "")}</td><td class="wrap">${esc(d.city || "")}</td>
      <td>${esc(d.tx || "")}${d.rx && d.rx !== d.tx ? " / " + esc(d.rx) : ""}</td><td>${ls ? ago(ls) : ""}</td>
      <td><button data-adddev="${esc(d.id)}">Seuraa</button></td></tr>`; }).join("") + `</tbody></table>` : `<div class="muted">Ei laitteita tällä kutsulla.</div>`);
  const hd = j.heard || [];
  h += `<h3>Kuultu verkossa (ohjelman käynnistyksen jälkeen)</h3>` + (hd.length ? `<table><thead><tr><th>Aika</th><th>Missä</th><th>Kautta</th><th class="num">Kesto</th></tr></thead><tbody>` +
    hd.map(e => `<tr><td>${e.active ? '<span class="livebadge">NYT</span>' : fmtTime(e.start) + ` <span class="muted">${ago(e.start)}</span>`}</td>
      <td>${e.group ? `<span class="tg">TG ${esc(e.tg)}</span> ${esc(e.tg_name || "")}` : "→ " + esc(e.to_call || "")}</td><td class="muted">${esc(e.via)}</td>
      <td class="num">${e.dur != null ? dur(e.dur) : ""}</td></tr>`).join("") + `</tbody></table>` : `<div class="muted">Ei kuultu vielä.</div>`);
  const lc = j.local_calls || [];
  if (lc.length) h += `<h3>Puhelut seuratuissa ryhmissä</h3><table><tbody>` + lc.map(c => `<tr><td>${fmtTime(c.start)}</td><td class="tg">TG ${esc(c.tg)}</td><td class="num">${dur(c.duration)}</td></tr>`).join("") + `</tbody></table>`;
  if ((j.errors || []).length) h += `<div class="bad" style="margin-top:10px">${j.errors.map(esc).join("<br>")}</div>`;
  $("mBody").innerHTML = h;
  $("mWatch").onclick = async () => {
    const lst = [...S.config.watch.list]; const key = (/^\d+$/.test(call) ? call : call.split("-")[0]).toUpperCase();
    const i = lst.indexOf(key); if (i >= 0) lst.splice(i, 1); else lst.push(key);
    const r = await saveCfg({watch: {list: lst}}); if (r.ok) { S.config = r.config; $("mWatch").textContent = i >= 0 ? "Lisää kaverilistaan" : "Poista kaverilistalta"; }
  };
  $("mBody").querySelectorAll("[data-adddev]").forEach(b => b.onclick = async () => {
    const lst = [...S.config.devices.list]; const id = Number(b.dataset.adddev);
    if (!lst.some(d => d.id === id)) lst.push({id, note: ""});
    const r = await saveCfg({devices: {list: lst}}); b.textContent = r.ok ? "Seurannassa ✓" : r.error; b.disabled = true;
  });
}

// ---------------- kaverit & hälytykset ----------------
let seenAlerts = 0, lastNotified = 0, beepCtx = null;
const maxAlertSeq = () => S && S.alerts.length ? Math.max(...S.alerts.map(a => a.seq)) : 0;
function updateAlertBadge() {
  const open = secOpen("valv-alerts");
  if (open && S) seenAlerts = maxAlertSeq();
  const n = S ? S.alerts.filter(a => a.seq > seenAlerts).length : 0;
  $("alertBadge").style.display = n && !open ? "" : "none"; $("alertBadge").textContent = n;
  secNew("valv-alerts", open ? 0 : n);
}
function alertText(a) {
  if (a.kind === "palvelu") return [a.title, a.body || ""];
  if (a.kind === "laite_pois") return [T("Laite {call} pois verkosta", {call: a.call}), `ID ${esc(a.id)}${a.via ? " · " + a.via : ""}`];
  if (a.kind === "laite_ok") return [T("Laite {call} palasi verkkoon", {call: a.call}), `ID ${esc(a.id)}`];
  return [T("{who} aktiivinen", {who: a.call + (a.name ? " (" + a.name + ")" : "")}), `${a.tg ? "TG " + a.tg + (a.tg_name ? " " + a.tg_name : "") : "→ " + (a.to || "")}${a.via ? " · " + a.via : ""}`];
}
function beep(bad) {
  try {
    beepCtx = beepCtx || new (window.AudioContext || window.webkitAudioContext)();
    if (beepCtx.state === "suspended") beepCtx.resume();
    [0, 0.18].forEach((t0, i) => { const o = beepCtx.createOscillator(), g = beepCtx.createGain();
      o.frequency.value = bad ? 440 : (i ? 1320 : 880); o.connect(g); g.connect(beepCtx.destination);
      const t = beepCtx.currentTime + t0; g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(0.25, t + 0.02);
      g.gain.exponentialRampToValueAtTime(0.0001, t + 0.15); o.start(t); o.stop(t + 0.16); });
  } catch (e) { /* ei ääntä */ }
}
function toast(a) {
  const [title, body] = alertText(a);
  const d = document.createElement("div"); d.className = "toast" + (a.kind === "laite_pois" || a.level === "bad" ? " bad" : "");
  d.innerHTML = `<b>${esc(title)}</b><div class="muted">${esc(body)}</div>`;
  d.onclick = () => { d.remove(); if (a.kind === "kaveri" || a.kind === "testi") openStation(a.call); else if (/^aprs(follow|emg)$/.test(a.service || "")) staCard(a.call); else if (a.service === "hf") showTab("hf"); };
  $("toasts").prepend(d); setTimeout(() => d.remove(), 12000);
}
function handleAlerts() {
  if (!S) return;
  const fresh = S.alerts.filter(a => a.seq > lastNotified).sort((x, y) => x.seq - y.seq);
  if (fresh.length) {
    lastNotified = maxAlertSeq();
    const w = S.config.watch;
    fresh.slice(-3).forEach(a => {
      toast(a);
      if (a.quiet) return;                    // hiljaiset tunnit: vain listaan ja ruudulle, ei ilmoitusta
      const [title, body] = alertText(a);
      if ((w.desktop || a.kind === "palvelu") && desk()) desk().notify(title, body);
      else if ((w.desktop || a.kind === "palvelu") && !pushOn("alerts") && "Notification" in window && Notification.permission === "granted") {
        try { const n = new Notification(title, {body, tag: "bm-" + a.seq}); n.onclick = () => { window.focus(); if (/^aprs(follow|emg)$/.test(a.service || "")) staCard(a.call); else if (a.service === "hf") showTab("hf"); else openStation(a.call); }; } catch (e) { /* */ }
      }
    });
    const loud = fresh.filter(a => !a.quiet);
    if (loud.length && (w.sound || loud.some(a => a.kind === "palvelu"))) beep(loud.some(a => a.kind === "laite_pois" || a.level === "bad"));
  }
  updateAlertBadge();
}
function notifState() {
  if (desk()) return "Ilmoitukset näytetään käyttöjärjestelmän ilmoituksina.";
  if (!("Notification" in window)) return "Selain ei tue työpöytäilmoituksia.";
  return {granted: "Työpöytäilmoitukset sallittu.", denied: "Työpöytäilmoitukset estetty selaimen asetuksissa.", default: "Työpöytäilmoituksia ei ole vielä sallittu."}[Notification.permission];
}
function showNotifState() {   // lupapainike näkyy vain, kun lupaa ei ole annettu
  $("notifState").textContent = T(notifState());
  $("btnNotif").style.display = !desk() && "Notification" in window && Notification.permission !== "granted" ? "" : "none";
}
function fillWatch() {
  const w = S.config.watch;
  $("wList").value = w.list.join(" "); $("wQuiet").value = w.quiet_min; $("wScope").value = w.scope;
  $("wDesktop").checked = !!w.desktop; $("wSound").checked = !!w.sound; $("wSms").checked = !!w.sms;
  showNotifState();
}
function setCount(id, h) { const el = $(id); if (el.dataset.h !== h) { el.dataset.h = h; el.innerHTML = h; } }      // otsikon tila, myös suljetussa osiossa
function renderWatch() {
  const ws = S.watch_status || [], nw = ((S.config.watch || {}).list || []).length, on = ws.filter(x => x.active).length;
  $("frSec").classList.toggle("wlhide", !nw);          // kaverien tila näkyy vain, kun kaverilistalla on kutsuja
  setCount("frCount", nw ? `(${nw})${on ? ` · <span class="ok">${esc(T("{n} äänessä", {n: on}))}</span>` : ""}` : "");
  setCount("wCount", "· " + esc(nw ? T("{n} kutsua", {n: nw}) : T("ei kutsuja")));
  $("wBody").innerHTML = ws.map(x => `<tr class="${x.active ? "live" : ""}">
    <td>${who({call: x.call || x.key, name: x.name, id: x.id})}</td>
    <td>${x.active ? '<span class="livebadge">LÄHETYS</span>' : x.start ? '<span class="muted">kuultu</span>' : '<span class="muted">ei kuultu</span>'}</td>
    <td>${x.start ? fmtShort(x.start) + ` <span class="muted">${ago(x.start)}</span>` : ""}</td>
    <td>${x.start ? where(x) : ""}</td><td class="muted">${esc(x.via || "")}</td></tr>`).join("");
  const al = S.alerts;
  $("alertCount").textContent = al.length ? `(${al.length})` : "";
  $("alertEmpty").style.display = al.length ? "none" : "";
  const KIND = {palvelu: "Palvelu", kaveri: "Kaveri", laite_pois: '<span class="bad">Laite pois</span>', laite_ok: '<span class="ok">Laite palasi</span>', testi: "Testi"};
  const moon = a => a.quiet ? ` <span title="${esc(T("Hiljaiset tunnit: ei ilmoitusta"))}">🌙</span>` : "";
  $("alertBody").innerHTML = al.map(a => a.kind === "palvelu"
    ? `<tr><td>${fmtTime(a.time)}${moon(a)}</td><td>${esc(a.service_title)}</td><td class="wrap" colspan="2"><b class="${a.level === "bad" ? "bad" : ""}">${esc(a.title)}</b><div class="muted">${esc(a.body)}</div></td><td></td></tr>`
    : `<tr><td>${fmtTime(a.time)}${moon(a)}</td><td>${KIND[a.kind] || esc(a.kind)}</td>
    <td>${who({call: a.call, name: a.name, id: a.id})}</td><td>${where(a)}</td><td class="muted">${esc(a.via || "")}</td></tr>`).join("");
}
$("btnWSave").onclick = async () => {
  const j = await saveCfg({watch: {list: $("wList").value, quiet_min: $("wQuiet").value, scope: $("wScope").value,
    desktop: $("wDesktop").checked, sound: $("wSound").checked, sms: $("wSms").checked}});
  $("wErr").innerHTML = j.ok ? '<span class="ok">Tallennettu</span>' : esc(j.error);
  if (j.ok) { S.config = j.config; fillWatch(); }
};
$("btnWTest").onclick = () => { beep(false); api("/api/alerts/test", {}); };
$("btnNotif").onclick = async () => { if ("Notification" in window) { await Notification.requestPermission(); } showNotifState(); };

// ---------------- laitteet ----------------
let devDraft = null;
function fillDevices() {
  const d = S.config.devices;
  devDraft = d.list.map(x => ({...x}));
  $("dOff").value = d.offline_min; $("dSms").checked = !!d.sms;
  $("dKeyHint").innerHTML = S.config.bm_api_key ? '<span class="ok">API-avain käytössä – hallintapainikkeet toimivat omille laitteillesi.</span>'
    : 'Hallintapainikkeet (puheryhmien lisäys ja poisto, tyhjennys, katkaisu, nollaus) vaativat API-avaimen: BrandMeister → Asetukset → Brandmeister API-avain.';
}
async function saveDevices(list) {
  const j = await saveCfg({devices: {list: list || devDraft, offline_min: $("dOff").value, sms: $("dSms").checked}});
  $("dErr").innerHTML = j.ok ? '<span class="ok">Tallennettu</span>' : esc(j.error);
  if (j.ok) { S.config = j.config; devDraft = S.config.devices.list.map(x => ({...x})); }
  return j.ok;
}
$("btnDAdd").onclick = async () => { const id = $("dId").value.trim(); if (!id) return; devDraft = devDraft || [];
  if (!devDraft.some(d => String(d.id) === id)) devDraft.push({id, note: ""}); if (await saveDevices()) $("dId").value = ""; };
$("btnDSave").onclick = () => saveDevices();
$("btnDRefresh").onclick = () => api("/api/devices/refresh", {});
$("btnDFind").onclick = async () => {
  const c = $("dCall").value.trim(); if (!c) return; $("dFound").innerHTML = '<span class="muted">Haetaan…</span>';
  const j = await api("/api/devices/lookup?call=" + encodeURIComponent(c));
  if (!j.ok) { $("dFound").innerHTML = `<span class="bad">${esc(j.error)}</span>`; return; }
  $("dFound").innerHTML = j.devices.length ? `<table style="margin-top:8px"><tbody>` + j.devices.map(d => `<tr><td><b>${esc(d.callsign)}</b> ${esc(d.id)}</td>
    <td>${esc(d.hardware || "")}</td><td class="wrap">${esc(d.city || "")}</td><td>${esc(d.statusText || "")}</td>
    <td><button data-pick="${esc(d.id)}">Lisää seurantaan</button></td></tr>`).join("") + `</tbody></table>` : '<span class="muted">Ei laitteita tällä kutsulla.</span>';
  $("dFound").querySelectorAll("[data-pick]").forEach(b => b.onclick = async () => {
    devDraft = devDraft || []; if (!devDraft.some(d => String(d.id) === b.dataset.pick)) devDraft.push({id: b.dataset.pick, note: ""});
    if (await saveDevices()) { b.textContent = "Lisätty ✓"; b.disabled = true; } });
};
const SLOTNAME = s => s === 0 ? "simplex" : "TS" + s;
function devOwn(d) {   // käsin valittu, muuten automaattisesti: laitteen kutsu = oma kutsu
  const e = (S.config.devices.list || []).find(x => String(x.id) === String(d.id));
  if (e && e.own != null) return !!e.own;
  const mc = (S.config.devices.my_call || "").toUpperCase();
  return !!mc && (d.callsign || "").toUpperCase().split(/[-\s]/)[0] === mc;
}
function renderDevices() {
  const devs = S.devices || [], hasKey = !!S.config.bm_api_key, off = devs.filter(d => d.online === false).length;
  setCount("devCount", devs.length ? `(${devs.length})${off ? ` · <span class="bad">${esc(T("{n} ei verkossa", {n: off}))}</span>` : ""}` : "");
  if (TAB !== "seuranta" || document.activeElement && document.activeElement.closest && document.activeElement.closest("#devCards")) return;
  $("devEmpty").style.display = devs.length ? "none" : "";
  const html = devs.map(d => {
    const status = d.error ? `<span class="bad">${esc(d.error)}</span>` : d.online == null ? '<span class="muted">tarkistetaan…</span>'
      : d.online ? '<span class="online">● Verkossa</span>' : '<span class="offline">● Ei verkossa</span>';
    const slots = [...new Set([...(d.static || []).map(s => s.slot), ...(d.dynamic || []).map(s => s.slot), d.default_slot ?? 0])].sort();
    const chips = (arr, cls) => (arr || []).map(s => `<span class="tgchip ${cls}" title="${esc(SLOTNAME(s.slot))}"><span class="tg">${esc(s.tg)}</span><span class="muted">${esc(SLOTNAME(s.slot))}</span>${cls === "" && key ? `<button data-act="delete" data-id="${esc(d.id)}" data-slot="${esc(s.slot)}" data-tg="${esc(s.tg)}" title="Poista pysyvä TG">×</button>` : ""}</span>`).join("") || '<span class="muted">ei</span>';
    const act = d.activity;
    const fk = "dev:" + d.id, isF = folded.has(fk), own = devOwn(d), key = hasKey && own;
    return `<div class="devcard${isF ? " folded" : ""}" data-fk="${esc(fk)}">
      <div class="top"><button type="button" class="fold" data-fold="${esc(fk)}" aria-expanded="${isF ? "false" : "true"}" title="${esc(isF ? T("Avaa osio") : T("Pienennä osio otsikoksi"))}">▼</button><span class="call clk" data-q="${esc(d.callsign || d.id)}">${esc(d.callsign || "?")}</span><span class="muted">ID ${esc(d.id)}</span>${status}
        <span class="muted">${d.last_seen ? esc(T("nähty {ago}", {ago: ago(d.last_seen)})) : ""}</span><span class="spacer"></span>
        ${hasKey ? `<label class="ownsw" title="${esc(T("Näytä hallintatyökalut tälle laitteelle"))}"><input type="checkbox" data-own="${esc(d.id)}" ${own ? "checked" : ""}> ${esc(T("Oma laite"))}</label>` : ""}
        <button data-rm="${esc(d.id)}" title="Poista seurannasta">Poista seurannasta</button></div>
      <div class="muted devinfo" style="margin:4px 0 8px">${esc([d.hardware, d.firmware, d.city, d.tx ? d.tx + (d.rx && d.rx !== d.tx ? "/" + d.rx : "") + " MHz" : "", d.colorcode != null ? "CC" + d.colorcode : "", d.statusText].filter(Boolean).join(" · "))}</div>
      <div class="devmore">
      ${act ? `<div style="margin-bottom:6px">Viimeisin liikenne: ${who({call: act.call, name: act.name})} → <span class="tg">TG ${esc(act.tg)}</span> <span class="muted">${act.stop ? ago(act.stop) : "nyt"}</span></div>` : ""}
      <div><b>Pysyvät:</b> ${chips(d.static, "")}</div>
      <div style="margin-top:4px"><b>Dynaamiset:</b> ${chips(d.dynamic, "dyn")} ${(d.timed || []).length ? "<b>Ajastetut:</b> " + chips(d.timed, "dyn") : ""}</div>
      ${key ? `<div class="row form" style="margin-top:10px">
        <div><label>Lisää pysyvä TG</label><input type="text" class="addtg" style="width:90px" placeholder="244">
          <select class="addslot">${[0, 1, 2].map(s => `<option value="${s}" ${s === (d.default_slot ?? 0) ? "selected" : ""}>${SLOTNAME(s)}</option>`).join("")}</select>
          <button data-act="add" data-id="${esc(d.id)}">Lisää</button></div>
        <div>${slots.map(s => `<button data-act="drop_dynamic" data-id="${esc(d.id)}" data-slot="${s}">${esc(T("Tyhjennä dynaamiset ({s})", {s: SLOTNAME(s)}))}</button>
          <button data-act="drop_call" data-id="${esc(d.id)}" data-slot="${s}">${esc(T("Katkaise puhelu ({s})", {s: SLOTNAME(s)}))}</button>`).join(" ")}
          <button data-act="reset" data-id="${esc(d.id)}">Nollaa yhteys</button></div>
        <span class="err devmsg"></span></div>` : ""}
      </div>
    </div>`;
  }).join("");
  if ($("devCards").dataset.html !== html) { $("devCards").innerHTML = html; $("devCards").dataset.html = html; }
}
$("devCards").addEventListener("change", async e => {
  const cb = e.target.closest("input[data-own]"); if (!cb) return;
  const list = (S.config.devices.list || []).map(x => String(x.id) === cb.dataset.own ? {...x, own: cb.checked} : {...x});
  $("devCards").dataset.html = "";
  await saveDevices(list); renderDevices();
});
$("devCards").addEventListener("click", async e => {
  const fb = e.target.closest("button[data-fold]");
  if (fb) { setDevFold(fb.closest(".devcard"), !fb.closest(".devcard").classList.contains("folded")); return; }
  const rm = e.target.closest("[data-rm]");
  if (rm) { await saveDevices((S.config.devices.list || []).filter(d => String(d.id) !== rm.dataset.rm)); return; }
  const b = e.target.closest("[data-act]"); if (!b) return;
  const card = b.closest(".devcard"), msg = card.querySelector(".devmsg");
  const body = {id: Number(b.dataset.id), action: b.dataset.act, slot: Number(b.dataset.slot || 0)};
  if (b.dataset.act === "add") { body.tg = Number(card.querySelector(".addtg").value); body.slot = Number(card.querySelector(".addslot").value);
    if (!body.tg) { msg.textContent = "Anna puheryhmä"; return; } }
  if (b.dataset.act === "delete") body.tg = Number(b.dataset.tg);
  if (b.dataset.act === "reset" && !confirm(T("Nollataanko laitteen yhteys Brandmeisteriin? Laite yhdistää uudelleen hetken kuluttua."))) return;
  b.disabled = true; if (msg) msg.textContent = "…";
  const j = await api("/api/device/action", body);
  b.disabled = false;
  if (msg) msg.innerHTML = j.ok ? '<span class="ok">Tehty</span>' : esc(j.error);
  if (j.not_own) {   // Brandmeister ei sallinut: palvelin merkitsi laitteen ei-omaksi
    (S.config.devices.list || []).forEach(x => { if (String(x.id) === String(body.id)) x.own = false; });
    $("devCards").dataset.html = ""; renderDevices(); alert(j.error); }
});

// ---------------- tilastot ----------------
let STATS = null, statsTimer = null;
function fmtCompact(n) { return n >= 10000 ? dec((n / 1000).toFixed(n >= 100000 ? 0 : 1)) + T(" t.") : n.toLocaleString(LOC()); }
async function loadStats() {
  const sel = $("sTg"), cur = sel.value;
  const tgs = [...new Set([...S.talkgroups.map(r => r.tg)])].sort((a, b) => a - b);
  const opts = `<option value="">Kaikki seuratut</option>` + tgs.map(t => `<option value="${t}">TG ${t} ${esc(tgLabel(t))}</option>`).join("");
  if (sel.dataset.opts !== opts) { sel.innerHTML = opts; sel.dataset.opts = opts; sel.value = cur; }
  if (!$("bmTg").value) { const ex = S.config.talkgroups.find(p => /^\d+$/.test(p)) || (S.config.talkgroups[0] || "").replace(/[*?]/g, ""); $("bmTg").value = ex; }
  const j = await api(`/api/stats?hours=${$("sHours").value}${sel.value ? "&tg=" + sel.value : ""}`);
  if (!j.ok) {   // ei jäädä tyhjän näkymän kanssa odottamaan: kerrotaan syy ja yritetään hetken päästä uudelleen
    $("sNote").textContent = j.error || T("Tilastojen haku epäonnistui");
    clearTimeout(statsTimer); statsTimer = setTimeout(() => { if (TAB === "tilastot") loadStats(); }, 15000);
    return;
  }
  STATS = j; renderStats();
  clearTimeout(statsTimer); statsTimer = setTimeout(() => { if (TAB === "tilastot") loadStats(); }, 60000);
}
function renderStats() {
  const j = STATS;
  $("sTiles").innerHTML = [["Puheluita", fmtCompact(j.total_calls)], ["Puheaika", dur(j.total_airtime)], ["Eri asemia", fmtCompact(j.unique)],
    ["Vilkkain " + (j.bucket === 3600 ? "tunti" : "päivä"), (() => { const b = j.bins.reduce((m, x) => x.calls > m.calls ? x : m, {calls: -1}); return b.calls > 0 ? fmtBin(b.t, j.bucket) : "–"; })()]]
    .map(([l, v]) => `<div class="tile"><div class="lbl">${esc(l)}</div><div class="val">${esc(v)}</div></div>`).join("");
  drawColumns(j);
  $("sTable").innerHTML = `<table><thead><tr><th>${j.bucket === 3600 ? "Tunti" : "Päivä"}</th><th class="num">Puheluita</th><th class="num">Puheaika</th></tr></thead><tbody>` +
    j.bins.map(b => `<tr><td>${fmtBin(b.t, j.bucket)}</td><td class="num">${esc(b.calls)}</td><td class="num">${dur(b.airtime)}</td></tr>`).join("") + `</tbody></table>`;
  $("sNote").textContent = j.oldest ? T("Tilastot perustuvat tämän ohjelman tallentamiin puheluihin {t} alkaen (seuratut puheryhmät).", {t: fmtShort(j.oldest)}) : "Ei vielä tallennettuja puheluita.";
  const maxT = Math.max(1, ...j.talkers.map(x => x.airtime));
  $("sTalk").innerHTML = j.talkers.map(x => `<tr><td>${who({call: x.call, id: x.id})}</td><td>${esc(x.name)}</td><td class="num">${esc(x.calls)}</td>
    <td class="num">${dur(x.airtime)}</td><td style="width:30%"><div class="hbar"><div style="width:${(x.airtime / maxT * 100).toFixed(1)}%"></div></div></td></tr>`).join("") || `<tr><td colspan="5" class="muted">Ei dataa</td></tr>`;
  const maxG = Math.max(1, ...j.groups.map(x => x.airtime));
  $("sGroups").innerHTML = j.groups.map(x => `<tr><td class="tg">${esc(x.tg)}</td><td>${esc(x.name)}</td><td class="num">${esc(x.calls)}</td><td class="num">${esc(x.users)}</td>
    <td class="num">${dur(x.airtime)}</td><td style="width:25%"><div class="hbar"><div style="width:${(x.airtime / maxG * 100).toFixed(1)}%"></div></div></td></tr>`).join("") || `<tr><td colspan="6" class="muted">Ei dataa</td></tr>`;
}
function fmtBin(t, bucket) { const d = new Date(t * 1000);
  return bucket === 3600 ? d.toLocaleDateString(LOC(), {weekday: "short"}) + " " + String(d.getHours()).padStart(2, "0") + ":00"
    : d.toLocaleDateString(LOC(), {weekday: "short", day: "numeric", month: "numeric"}); }
function niceMax(v) { if (v <= 5) return 5; const p = Math.pow(10, Math.floor(Math.log10(v))); for (const m of [1, 2, 2.5, 5, 10]) if (m * p >= v) return m * p; return 10 * p; }
function drawColumns(j) {
  const svg = $("sSvg"), W = svg.clientWidth || 900, H = 190, L = 36, R = 6, T = 10, B = 24;
  const bins = j.bins, n = bins.length, maxV = niceMax(Math.max(...bins.map(b => b.calls), 1));
  const band = (W - L - R) / n, bw = Math.min(24, Math.max(2, band - 2));
  const y = v => T + (H - T - B) * (1 - v / maxV);
  let g = "";
  for (let i = 0; i <= 4; i++) { const v = maxV * i / 4, yy = y(v);
    g += `<line x1="${L}" x2="${W - R}" y1="${yy}" y2="${yy}" stroke="${col("--line")}" stroke-width="1"/><text x="${L - 6}" y="${yy + 4}" text-anchor="end" fill="${col("--muted")}" font-size="11">${Math.round(v)}</text>`; }
  const every = n > 30 ? Math.ceil(n / 12) : (n > 12 ? 3 : 1);
  bins.forEach((b, i) => {
    const x = L + i * band + (band - bw) / 2, h = Math.max(0, y(0) - y(b.calls)), r = Math.min(4, bw / 2, h);
    if (b.calls > 0) g += `<path d="M${x},${y(0)} V${y(0) - h + r} Q${x},${y(0) - h} ${x + r},${y(0) - h} H${x + bw - r} Q${x + bw},${y(0) - h} ${x + bw},${y(0) - h + r} V${y(0)} Z" fill="${col("--bar")}"/>`;
    g += `<rect x="${L + i * band}" y="${T}" width="${band}" height="${H - T - B}" fill="transparent" data-i="${i}"/>`;
    if (i % every === 0) { const d = new Date(b.t * 1000);
      g += `<text x="${L + i * band + band / 2}" y="${H - 6}" text-anchor="middle" fill="${col("--muted")}" font-size="11">${j.bucket === 3600 ? String(d.getHours()).padStart(2, "0") : d.getDate() + "." + (d.getMonth() + 1) + "."}</text>`; }
  });
  g += `<line x1="${L}" x2="${W - R}" y1="${y(0)}" y2="${y(0)}" stroke="${col("--axis")}" stroke-width="1"/>`;
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`); svg.innerHTML = g;
}
$("sSvg").addEventListener("mousemove", e => {
  const r = e.target.closest("rect[data-i]"), tip = $("sTip");
  if (!r || !STATS) { tip.style.display = "none"; return; }
  const b = STATS.bins[Number(r.dataset.i)];
  tip.innerHTML = `<b>${fmtBin(b.t, STATS.bucket)}</b><br>${esc(T("{n} puhelua · {d}", {n: b.calls, d: dur(b.airtime)}))}`;
  const box = $("sChart").getBoundingClientRect();
  tip.style.display = "block"; tip.style.left = Math.min(box.width - 160, e.clientX - box.left + 12) + "px"; tip.style.top = (e.clientY - box.top - 40) + "px";
});
$("sSvg").addEventListener("mouseleave", () => { $("sTip").style.display = "none"; });
$("sTg").onchange = loadStats; $("sHours").onchange = loadStats;
window.addEventListener("resize", () => { if (STATS && TAB === "tilastot") drawColumns(STATS); });
$("btnSTable").onclick = () => { const v = $("sTable").style.display === "none"; $("sTable").style.display = v ? "" : "none"; $("btnSTable").textContent = v ? "Piilota taulukko" : "Näytä taulukkona"; };
$("btnBm").onclick = async () => {
  const tg = $("bmTg").value.trim(); if (!/^\d+$/.test(tg)) { $("bmState").textContent = "Anna puheryhmän numero"; return; }
  $("bmState").textContent = "Haetaan Brandmeisteriltä…"; $("bmBody").innerHTML = "";
  const j = await api("/api/stats/bm?tg=" + tg);
  if (!j.ok) { $("bmState").textContent = j.error; return; }
  $("bmState").textContent = T("TG {tg} {name}: {u} asemaa, {c} avausta", {tg: j.tg, name: j.name || "", u: j.total_users.toLocaleString(LOC()), c: j.total_calls.toLocaleString(LOC())})
    + (j.oldest ? T(" (vanhin {t})", {t: fmtShort(j.oldest)}) : "");
  const mx = Math.max(1, ...j.users.map(u => u.count));
  $("bmBody").innerHTML = j.users.map((u, i) => `<tr><td class="muted">${i + 1}</td><td>${who({call: u.call, id: u.id})}</td><td>${esc(u.name)}</td>
    <td class="num">${u.count.toLocaleString(LOC())}</td><td>${fmtShort(u.last)} <span class="muted">${ago(u.last)}</span></td>
    <td style="width:28%"><div class="hbar"><div style="width:${(u.count / mx * 100).toFixed(1)}%"></div></div></td></tr>`).join("");
};

// ---------------- APRS-viestit ----------------
let aprsSel = null, APRS_VIEW = [];
try { if (localStorage.getItem("bmm.aprsAll") === "1") document.getElementById("aprsAll").checked = true; } catch (e) { /* */ }
document.getElementById("aprsAll").onchange = e => {
  try { localStorage.setItem("bmm.aprsAll", e.target.checked ? "1" : "0"); } catch (x) { /* */ }
  if (S) renderAprs();
};
const APRS_ST = {"ei kuittausta": "bad", "peruttu": "muted", "kysely": "muted", "kuultu": "muted", "tiedote": "muted", "virhe: ei radioyhteyttä": "bad", "kuitattu": "ok", "vastaanotettu": "warn", "lähetetty": "warn", "jonossa": "warn", "uudelleen": "warn", "lähetetty (ei kuittausta)": "ok", "ei kuittauspyyntöä": "muted"};
function renderAprs() {
  if (TAB === "aprs") { renderAisState(); aisMaybeLoad(); renderAdsbState(); adsbMaybeLoad(); trfMaybeLoad(); warnMaybeLoad(); acLoad(); }
  if (TAB === "radiosaa") renderPropState();
  const M = S.messaging, a = M.aprs, bases = M.watch_bases || [];
  $("aprsWho").textContent = bases.length ? bases.map(b => b + "*").join(", ") : "";
  const showAll = $("aprsAll").checked;
  const msgs = [...(showAll ? [...(M.aprs_msgs || []), ...(M.other_msgs || [])] : (M.aprs_msgs || [])), ...ospAprsMsgs()].sort((x, y) => y.time - x.time);
  APRS_VIEW = msgs;
  let empty = "";
  if (!S.config.messaging.login) empty = "Aseta oma APRS-IS-tunnus ja passcode kohdassa APRS → Asetukset → Radio ja yhteydet → APRS-IS-yhteys, niin viestit näkyvät tässä.";
  else if (!a.connected && !msgs.length) empty = esc(T("APRS-IS-yhteys ei ole auki")) + (a.error ? ": " + esc(a.error) : "") + ".";
  else if (!msgs.length) empty = esc(T("Ei viestejä vielä. Näytetään kutsujen {c} kaikki saapuvat ja lähtevät APRS-viestit.", {c: bases.map(b => b + "*").join(", ")}));
  $("aprsEmpty").innerHTML = empty; $("aprsEmpty").style.display = msgs.length ? "none" : "";
  const html = msgs.map((m, i) => {
    const mine = bases.includes((m.from || "").split("-")[0]);
    const st = m.status || ""; const cls = APRS_ST[st] || "bad";
    const key = `${m.from}|${m.to}|${m.msgid}|${m.time}`;
    const other = m.dir === "other";
    return `<tr class="aprsrow${aprsSel === key ? " live" : ""}${other ? " other" : ""}" data-key="${esc(key)}" data-i="${i}" style="cursor:pointer">
      <td>${fmtTime(m.time)}</td>
      <td style="white-space:nowrap"><span class="call clk" data-q="${esc((m.from || "").split("-")[0])}">${esc(m.from)}</span> <span class="muted">→</span> <span class="call">${esc(m.to)}</span></td>
      <td class="wrap">${mine ? '<span class="muted">↑</span> ' : ""}${m.group ? `<span class="prog grp" title="${esc(T("Ryhmäviesti (ANSRVR)"))}">${esc(m.group)}</span> ` : ""}${esc(m.text)}</td>
      <td class="${cls}" style="white-space:nowrap">${esc(T(st))}${m.tries > 1 ? ` (${esc(m.tries)}×)` : ""}${m.copies > 1 ? ` <span class="muted">(${esc(m.copies)}×)</span>` : ""}${m.osp ? ` <span class="muted" title="${esc(m.ospName)}">· ${esc(m.osp.kind === "sms" ? "DMR SMS" : "openSPOT")}</span>` : routeTag(m.route)}</td></tr>`;
  }).join("");
  if ($("aprsBody").dataset.html !== html) { $("aprsBody").innerHTML = html; $("aprsBody").dataset.html = html; }
  // lähettäjävaihtoehdot: oma tunnus + seurattujen kutsujen SSID:t, jotka esiintyvät viesteissä
  const login = (S.config.messaging.login || "").toUpperCase();
  const own = new Set(login ? [login] : []);
  msgs.forEach(m => [m.from, m.to].forEach(c => { if (c && bases.includes(c.split("-")[0])) own.add(c); }));
  const opts = [...own].sort((x, y) => x === login ? -1 : y === login ? 1 : x.localeCompare(y)).map(c => `<option value="${esc(c)}">${esc(c)}${c === login ? " " + esc(T("(ohjelma)")) : ""}</option>`).join("");
  if ($("rFrom").dataset.opts !== opts) { const cur = $("rFrom").value; $("rFrom").innerHTML = opts; $("rFrom").dataset.opts = opts; if (cur && own.has(cur)) $("rFrom").value = cur; }
  const vias = ospVias();
  $("aprsReply").style.display = login || vias.length ? "" : "none";
  const vo = (login ? `<option value="">${esc(T("Ohjelma (APRS-IS / radio)"))}</option>` : "") + vias.map(v => `<option value="${esc(v.id + "|" + v.kind)}">${esc(v.label)}</option>`).join("");
  if ($("rVia").dataset.opts !== vo) { const cur = $("rVia").value; $("rVia").innerHTML = vo; $("rVia").dataset.opts = vo; if ([...$("rVia").options].some(o => o.value === cur)) $("rVia").value = cur; }
  $("rViaFld").style.display = vias.length ? "" : "none";
  $("rFrom").parentElement.style.display = $("rVia").value ? "none" : "";
  fillSvc();
  safe(renderFollow); safe(renderObjects); safe(renderWaiting);
  if (TAB === "aprs") { rfState(); radioStates(); renderStation(); renderGps(); safe(renderGpsMark); renderKissState(); renderAprsGroups(); safe(renderBln); }
  safe(blnNotify);
  const rf = M.rf || {};
  if ($("rRouteFld").dataset.on !== String(!!rf.enabled)) {
    $("rRouteFld").dataset.on = String(!!rf.enabled); $("rRouteFld").style.display = rf.enabled ? "" : "none";
    $("rRoute").value = S.config.messaging.route || "auto";
  }
}
// ---------- Tiedotteet (BLN) ja ryhmät (ANSRVR) ----------
let blnNotified = null, blnFilled = false;
function blnName(b) {
  const k = b.kind === "ann" ? T("Ilmoitus {l}", {l: b.line}) : T("Tiedote {l}", {l: b.line});   // ryhmä näkyy merkkinä
  return k;
}
function renderBln() {
  const B = (S.messaging && S.messaging.bln) || {rx: [], own: [], groups: []}, m = S.config.messaging || {};
  if (!blnFilled) {
    blnFilled = true;
    $("blnOn").checked = m.bln !== false; $("blnIs").checked = m.bln_is !== false; $("blnNotify").checked = !!m.bln_notify;
    $("grpKeep").checked = m.groups_keep !== false; $("blnKm").value = String(m.bln_km ?? 1000);
    $("blnGroups").value = (m.bln_groups || []).join(" ");
    $("blnRoute").value = (S.messaging.rf || {}).enabled ? "both" : "is";
  }
  const rx = B.rx || [];
  $("blnHead").textContent = rx.length ? T("· {n} tiedotetta", {n: rx.length}) : "";
  const html = rx.map(b => `<tr${b.changed ? ' class="live"' : ""}><td style="white-space:nowrap">${fmtTime(b.last)}${b.count > 1 ? ` <span class="muted">(${esc(b.count)}×)</span>` : ""}</td>
    <td><span class="call clk" data-q="${esc((b.from || "").split("-")[0])}">${esc(b.from)}</span></td>
    <td style="white-space:nowrap">${b.group ? `<span class="prog grp">${esc(b.group)}</span> ` : ""}${esc(blnName(b))}</td>
    <td class="wrap">${esc(b.text)}</td><td>${routeTag(b.route)}</td></tr>`).join("");
  if ($("blnBody").dataset.html !== html) { $("blnBody").innerHTML = html; $("blnBody").dataset.html = html; }
  $("blnEmpty").style.display = rx.length ? "none" : "";
  $("blnEmpty").textContent = m.bln === false ? T("Tiedotteiden näyttö on pois päältä.") : T("Ei tiedotteita viimeisen vuorokauden ajalta.");
  const own = (B.own || []).map(b => `<div class="hint" style="margin:4px 0"><b>${esc(b.addr)}</b> · ${esc(b.text)} · <span class="muted">${esc(T("lähetetty {n}×", {n: b.sent}))}
    · ${esc(T("seuraava {t}", {t: fmtTime(b.next)}))} · ${esc(T("päättyy {t}", {t: fmtTime(b.until)}))} · ${esc(b.route === "both" ? "RF+IS" : b.route === "rf" ? "RF" : "IS")}</span>
    <button class="linkbtn" data-blnstop="${esc(b.addr)}">${esc(T("Lopeta"))}</button></div>`).join("");
  if ($("blnOwn").dataset.html !== own) { $("blnOwn").innerHTML = own; $("blnOwn").dataset.html = own; }
  const gl = (B.groups || []).map(g => `<span class="prog grp" style="margin-right:4px">${esc(g.name)}</span><span class="muted">${g.last_msg ? esc(T("viimeisin viesti {a}", {a: ago(g.last_msg)})) : ""}${g.cq_wait ? " · " + esc(T("seuraava viesti {m} min päästä", {m: Math.ceil(g.cq_wait / 60)})) : ""}</span>
    <button class="linkbtn" data-grpleave="${esc(g.name)}">${esc(T("Eroa"))}</button>`).join(" &nbsp; ");
  const gh = gl || `<span class="muted">${esc(T("Et ole liittynyt ryhmiin."))}</span>`;
  if ($("grpList2").dataset.html !== gh) { $("grpList2").innerHTML = gh; $("grpList2").dataset.html = gh; }
  const dl = ["HOTG", "JOTA", ...(B.groups || []).map(g => g.name)].filter((x, i, a) => a.indexOf(x) === i).map(x => `<option value="${esc(x)}">`).join("");
  if ($("grpList").dataset.html !== dl) { $("grpList").innerHTML = dl; $("grpList").dataset.html = dl; }
}
function blnNotify() {
  const B = S.messaging && S.messaging.bln; if (!B) return;
  const newest = (B.rx || []).reduce((t, b) => Math.max(t, b.first || 0), 0);
  if (blnNotified === null) { blnNotified = newest; return; }
  const fresh = (B.rx || []).filter(b => (b.first || 0) > blnNotified);
  if (!fresh.length) return;
  blnNotified = newest;
  if (!S.config.messaging.bln_notify || S.quiet) return;
  fresh.slice(0, 3).forEach(b => {
    const title = T("APRS-tiedote: {c}", {c: b.from}), body = (b.group ? b.group + ": " : "") + (b.text || "");
    if (desk()) desk().notify(title, body);
    else if ("Notification" in window && Notification.permission === "granted") {
      try { const n = new Notification(title, {body, tag: "bln-" + b.from + b.addr}); n.onclick = () => { window.focus(); showTab("aprs"); }; } catch (e) { /* */ }
    }
  });
}
$("blnText").addEventListener("input", () => { $("blnCount").textContent = `${$("blnText").value.length}/67`; });
$("blnGroup").addEventListener("input", () => {
  if ($("blnGroup").value.trim() && !/^[0-9]$/.test($("blnLine").value)) $("blnLine").value = "1";
});
$("blnSend").onclick = async () => {
  $("blnErr").textContent = "";
  const j = await api("/api/aprs/bln/send", {line: $("blnLine").value, group: $("blnGroup").value.trim().toUpperCase(),
    text: $("blnText").value, route: $("blnRoute").value, hours: +$("blnHours").value});
  if (!j.ok) { $("blnErr").textContent = j.error || "?"; return; }
  $("blnText").value = ""; $("blnCount").textContent = "";
  $("blnErr").innerHTML = `<span class="ok">${esc(T("Tiedote {a} lähetetty", {a: j.bulletin.addr}))}</span>`;
};
$("blnOwn").addEventListener("click", async e => {
  const b = e.target.closest("button[data-blnstop]"); if (!b) return;
  await api("/api/aprs/bln/stop", {addr: b.dataset.blnstop});
});
async function grpCmd(action, group, text) {
  $("grpErr").textContent = "";
  const j = await api("/api/aprs/group", {action, group, text});
  if (!j.ok) { $("grpErr").textContent = j.error || "?"; return false; }
  $("grpErr").innerHTML = `<span class="ok">${esc(T("Lähetetty ANSRVR:lle: {b}", {b: j.body}))}</span>`;
  return true;
}
$("grpJoin").onclick = () => grpCmd("join", $("grpName").value.trim().toUpperCase());
$("grpSend").onclick = async () => { if (await grpCmd("cq", $("grpName").value.trim().toUpperCase(), $("grpText").value)) $("grpText").value = ""; };
$("grpList2").addEventListener("click", e => {
  const b = e.target.closest("button[data-grpleave]"); if (b) grpCmd("leave", b.dataset.grpleave);
});
$("blnSave").onclick = async () => {
  $("blnCfgErr").textContent = "";
  const j = await saveCfg({messaging: {bln: $("blnOn").checked, bln_is: $("blnIs").checked, bln_notify: $("blnNotify").checked,
    groups_keep: $("grpKeep").checked, bln_km: +$("blnKm").value, bln_groups: $("blnGroups").value}});
  if (!j.ok) { $("blnCfgErr").textContent = j.error; return; }
  S.config = j.config; $("blnCfgErr").innerHTML = `<span class="ok">${esc(T("Tallennettu"))}</span>`;
  if ($("blnNotify").checked && !desk() && "Notification" in window && Notification.permission === "default") Notification.requestPermission();
};
function routeTag(r) {
  if (!r) return "";
  if (r === "both") return ` <span class="muted" title="${esc(T("Radio (RF) ja APRS-IS"))}">· RF+IS</span>`;
  const t = r.split("+").map(x => x === "rf" ? "RF" : "IS").join("+");
  return ` <span class="muted" title="${esc(T(r.includes("+") ? "Tuli sekä radiolta että APRS-IS:stä" : r === "rf" ? "Radio" : "APRS-IS"))}">· ${esc(t)}</span>`;
}
// openSPOTin viestit APRS-viestilistaan: openSPOT3:n APRS-jono ja DMR-tekstiviestit (kaikki mallit)
function ospAprsMsgs() {
  const out = [];
  ((S.openspot && S.openspot.devices) || []).forEach(d => {
    const name = d.name || d.host, me = d.aprs_call || "openSPOT";
    (d.aprs || []).forEach(a => out.push({time: a.t, from: a.out ? me : a.call, to: a.out ? a.call : me, text: a.text, dir: a.out ? "out" : "in",
      msgid: "o" + a.id, status: OSP_APRS_ST[a.state] || "", osp: {id: d.id, kind: "aprs", peer: a.call}, ospName: name}));
    (d.sms || []).forEach(m => out.push({time: m.t, from: m.sent ? name : (m.src || "?"), to: m.dst + (m.group ? " " + T("(ryhmä)") : ""), text: m.text,
      dir: m.sent ? "out" : "in", msgid: "s" + m.t, status: m.sent ? "lähetetty" : "vastaanotettu",
      osp: {id: d.id, kind: "sms", peer: m.sent ? m.dst : m.src}, ospName: name}));
  });
  return out;
}
function ospVias() {
  const v = [];
  ((S.openspot && S.openspot.devices) || []).filter(d => d.online).forEach(d => {
    const n = d.name || d.host;
    if (d.kind === "osb") v.push({id: d.id, kind: "aprs", label: T("{n}: APRS", {n})});
    if (!d.modem_mode || d.modem_mode === "DMR") v.push({id: d.id, kind: "sms", label: T("{n}: DMR SMS", {n})});
  });
  return v;
}
$("rVia").onchange = () => { $("rFrom").parentElement.style.display = $("rWhenFld").style.display = $("rVia").value ? "none" : ""; updateCount(); };
$("aprsBody").addEventListener("click", e => {
  if (e.target.closest(".clk")) return;
  const tr = e.target.closest("tr[data-key]"); if (!tr) return;
  const m = APRS_VIEW[Number(tr.dataset.i)]; if (!m) return;
  if (m.osp) {     // openSPOTin viesti: vastaus saman laitteen kautta
    aprsSel = tr.dataset.key;
    const val = m.osp.id + "|" + m.osp.kind;
    if ([...$("rVia").options].some(o => o.value === val)) $("rVia").value = val;
    $("rTo").value = m.osp.peer || ""; $("rVia").onchange();
    $("rText").focus(); renderAprs(); return;
  }
  $("rVia").value = ""; $("rVia").onchange && $("rVia").onchange();
  const bases = S.messaging.watch_bases || [];
  const mine = bases.includes((m.from || "").split("-")[0]);
  aprsSel = tr.dataset.key;
  // vastaus: saapuneeseen -> lähettäjälle, vastaanottajan tunnuksella; omaan lähtevään -> samalle vastaanottajalle
  $("rTo").value = mine ? m.to : m.from;
  const frm = mine ? m.from : m.to;
  if ([...$("rFrom").options].some(o => o.value === frm)) $("rFrom").value = frm;
  $("rText").focus(); updateCount(); renderAprs();
});
// APRS-palvelut: valinta täyttää vastaanottajan ja viestin alun (malli NeoAPRS:stä)
const APRS_SVC = [
  {id: "thu", grp: "APRS Thursday", name: "Lähetä tervehdys (CQ HOTG)", to: "ANSRVR", text: "CQ HOTG ",
    help: "Kirjoita tervehdys perään. Viesti menee kaikille ryhmän HOTG jäsenille, ja liityt ryhmään 12 tunniksi (saat muiden viestit). Netti on torstaisin 00.00–23.59 UTC, ja viestin pitää päästä internetiin (APRS-IS tai iGate)."},
  {id: "thu-k", grp: "APRS Thursday", name: "Pidä jäsenyys voimassa (K HOTG)", to: "ANSRVR", text: "K HOTG",
    help: "Lähetä sellaisenaan: jatkaa jäsenyyttä 12 tunnilla lähettämättä viestiä muille. Saat edelleen ryhmän viestit radioosi."},
  {id: "thu-u", grp: "APRS Thursday", name: "Eroa ryhmästä (U HOTG)", to: "ANSRVR", text: "U HOTG",
    help: "Lähetä sellaisenaan, kun lopetat: ryhmän viestit eivät enää tule radioosi (vähentää paikallista APRS-liikennettä). Vastaus on esim. Removed from HOTG."},
  {id: "thu-ph", grp: "APRS Thursday", name: "Kirjaudu ilman yleislähetystä (HOTG)", to: "APRSPH", text: "HOTG ",
    help: "Kirjoita lyhyt viesti perään. Osallistumisesi kirjataan #APRSThursday-yhteenvetoon (APRSPH), mutta viestiä ei lähetetä ryhmän jäsenille."},
  {id: "ans", grp: "ANSRVR", name: "ANSRVR: ryhmäviesti", to: "ANSRVR", text: "CQ ",
    help: "Kirjoita ryhmän nimi ja teksti, esim. CQ HOTG Terve. Kaikki ryhmään liittyneet saavat viestin, ja liityt ryhmään."},
  {id: "ota-cq", grp: "APRS OTA", name: "Ketkä ovat äänessä", to: "OTA", text: "CQ",
    help: "Lähetä sellaisenaan: vastaus luettelee asemat, joilla on aktivointi käynnissä (aprsota.org)."},
  {id: "ota-chase", grp: "APRS OTA", name: "Jahtaa aktivointia", to: "OTA", text: "CHASE ",
    help: "Kirjoita aktivoijan kutsu ja lyhyt teksti. Lähetä sen jälkeen sijaintisi 5 minuutin kuluessa."},
  {id: "ota-host", grp: "APRS OTA", name: "Aktivoi", to: "OTA", text: "HOST ",
    help: "Kirjoita lyhyt kuvaus aktivoinnista. Lähetä sen jälkeen sijaintisi radiolla 5 minuutin kuluessa."},
  {id: "apspot", grp: "APSPOT", name: "Ilmoita oma aktivointi", to: "APSPOT", text: "! POTA ",
    help: "Kirjoita ohjelma, kohde, taajuus (MHz), moodi ja kommentti, esim. ! POTA FI-0012 145.500 FM. Ohjelmat POTA, WWFF ja SOTA. Helpompi lomake: Aktivoinnit-välilehti."},
  {id: "apspot-spots", grp: "APSPOT", name: "Aktivoinnit nyt", to: "APSPOT", text: "spots pota",
    help: "Vastaus luettelee viimeisimmät aktivoinnit. Vaihda pota tilalle wwff tai sota."},
  {id: "email", grp: "EMAIL-2", name: "Lähetä sähköposti", to: "EMAIL-2", text: "",
    help: "Kirjoita sähköpostiosoite, välilyönti ja teksti, esim. nimi@example.com Terveisiä. Kaikki yhteensä enintään 67 merkkiä. Lyhenne: lähetä ensin \"koti nimi@example.com\", sen jälkeen riittää \"koti Terveisiä\" (\"koti L\" luettelee lyhenteet sähköpostiin, \"koti R\" poistaa). Vastaukset radioon tulevat vain lyhenteiksi tallennetuista osoitteista."},
  {id: "email-get", grp: "EMAIL-2", name: "Hae odottavat viestit (GET)", to: "EMAIL-2", text: "GET",
    help: "Lähetä sellaisenaan: EMAIL-2 lähettää kuittaamatta jääneet sähköpostit uudelleen (säilyvät enintään 24 h, tulevat 10 s välein). Hyödyllinen, jos radio ei ollut kuulolla viestin tullessa."},
  ...[["?APRSD", "Mitä asemia kuulet suoraan?", "Vastaus luettelee asemat, jotka vastaanottaja on kuullut suoraan."], ["?APRST", "Mitä reittiä kyselyni tuli?", "Vastauksessa on polku, jota pitkin viestisi tuli perille: hyvä kuuluvuuden testaamiseen."],
    ["?APRSP", "Lähetä sijaintisi", "Asema lähettää sijaintinsa heti."], ["?APRSS", "Lähetä tilaviestisi", "Asema lähettää tilaviestinsä tai kertoo ohjelmansa nimen."]].map(([q, n, h]) => (
    {id: "q" + q, grp: "Kyselyt asemalle", name: n, to: "", text: q, help: h, more: "Kirjoita vastaanottajaksi aseman kutsu. Kaikki radiot ja ohjelmat eivät vastaa kyselyihin."})),
  {id: "bot", grp: "BM Monitor", name: "Oma botti: komennot radiosta", info: true,
    help: "BM Monitorin botti vastaa radiollesi: lähetä radiosta APRS-viesti tunnukselle {l}, esim. OHJE (tai CMD), niin saat komentoluettelon. Komennot asetetaan kohdassa APRS → Asetukset → Viestit → Komennot radiosta."}];
function fillSvc() {
  const sel = $("rSvc"), cur = sel.value;
  const groups = [...new Set(APRS_SVC.map(x => x.grp))];
  const h = `<option value="">${esc(T("Valitse palvelu…"))}</option>` + groups.map(g => {
    const items = APRS_SVC.filter(x => x.grp === g);
    if (items.length === 1) return `<option value="${items[0].id}">${esc(T(items[0].name))}</option>`;
    return `<optgroup label="${esc(T(g))}">${items.map(x => `<option value="${x.id}">${esc(T(x.name))}</option>`).join("")}</optgroup>`;
  }).join("");
  if (sel.dataset.h !== h) { sel.innerHTML = h; sel.dataset.h = h; sel.value = cur; }
}
$("rSvc").addEventListener("change", () => {
  const x = APRS_SVC.find(s => s.id === $("rSvc").value); if (!x) { $("rMsg").textContent = ""; return; }
  const login = (S.config.messaging.login || "").toUpperCase();
  $("rMsg").innerHTML = `<span class="muted">ⓘ ${esc(T(x.help, {l: login || "-"}))}${x.more ? " " + esc(T(x.more)) : ""}</span>`;
  if (x.info) return;
  if (x.to) $("rTo").value = x.to; else if (APRS_SVC.some(s => s.to && s.to === $("rTo").value)) $("rTo").value = "";       // kysely: vastaanottaja on käyttäjän valitsema asema
  if (!$("rText").value.trim() || APRS_SVC.some(s => s.text && $("rText").value === s.text)) $("rText").value = x.text;
  $("rText").focus(); const n = $("rText").value.length; $("rText").setSelectionRange(n, n); updateCount();
});
// merkkilaskuri: palvelin laskee lähetettävän tekstin (samat muunnokset kuin lähetyksessä) ja sen jaon viesteihin
let cntT = null, cntSeq = 0, cntState = {truncated: false, chars: 0};
function cntShow(j, email) {
  const el = $("rCount");
  cntState = {truncated: !!j.truncated && !email, chars: j.chars, over: email && j.chars > j.max};
  el.className = "msgcount" + (cntState.truncated || cntState.over ? " bad" : j.chars > j.max ? " warn" : "");
  if (!j.chars) { el.textContent = ""; el.title = ""; return; }
  if (email) el.textContent = `${j.chars}/${j.max}` + (j.chars > j.max ? " · " + T("liian pitkä sähköpostiksi") : "");
  else if (j.chars <= j.max) el.textContent = `${j.chars}/${j.max}`;
  else el.textContent = T("{n} merkkiä · {p} viestiä", {n: j.chars, p: j.parts.length})
    + (j.truncated ? " · " + T("loppu ei mahdu (enintään {m} viestiä)", {m: j.max_parts}) : "");
  el.title = j.parts.length > 1 ? j.parts.map((p, i) => `${i + 1}/${j.parts.length}: ${p}`).join("\n") : "";
}
function updateCount() {
  clearTimeout(cntT);
  const text = $("rText").value, email = /^EMAIL-2$/i.test($("rTo").value.trim()), seq = ++cntSeq;
  if (!text.trim()) { cntShow({chars: 0, max: 67, parts: []}, email); return; }
  cntT = setTimeout(async () => {
    try {
      const j = await (await fetchT("/api/aprs/preview", 8000, {method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({text})})).json();
      if (seq === cntSeq && j.ok) cntShow(j, email);
    } catch (e) { /* laskuri ei ole välttämätön */ }
  }, 120);
}
$("rText").addEventListener("input", () => { if ($("rMsg").querySelector(".bad")) $("rMsg").textContent = ""; updateCount(); });
$("rTo").addEventListener("input", updateCount);
$("rText").addEventListener("keydown", e => { if (e.key === "Enter") $("rSend").click(); });
$("rSend").onclick = async () => {
  if (cntState.truncated && $("rText").value.trim()) {
    $("rMsg").innerHTML = `<span class="bad">${esc(T("Viesti on liian pitkä: lyhennä sitä, jotta se mahtuu enintään {m} viestiin.", {m: 3}))}</span>`; return;
  }
  if (/^EMAIL-2$/i.test($("rTo").value.trim()) && $("rText").value.length > 67) {
    $("rMsg").innerHTML = `<span class="bad">${esc(T("Sähköpostiviesti saa olla enintään 67 merkkiä osoite mukaan lukien"))}</span>`; return;
  }
  const via = $("rVia").value;
  if (via) {      // openSPOTin kautta: APRS (openSPOT3) tai DMR-tekstiviesti
    const [id, kind] = via.split("|"), to = $("rTo").value.trim(), text = $("rText").value.trim();
    if (!to || !text) { $("rMsg").innerHTML = `<span class="bad">${esc(T("Anna vastaanottaja ja viesti."))}</span>`; return; }
    if (kind === "sms" && !/^\d+$/.test(to)) { $("rMsg").innerHTML = `<span class="bad">${esc(T("DMR-tekstiviestin vastaanottaja on DMR ID (numero)."))}</span>`; return; }
    $("rMsg").textContent = T("Lähetetään…");
    const j = await api("/api/openspot", kind === "sms" ? {action: "sms", id, dst: +to, text} : {action: "aprs", id, to: to.toUpperCase(), text});
    if (j.ok) { if (j.openspot) S.openspot = j.openspot; $("rMsg").innerHTML = `<span class="ok">${esc(T("Lähetetty openSPOTin kautta – tila päivittyy listaan"))}</span>`; $("rText").value = ""; updateCount(); renderAprs(); }
    else $("rMsg").innerHTML = `<span class="bad">${esc(j.error)}</span>`;
    return;
  }
  $("rMsg").textContent = T("Lähetetään…");
  const j = await api("/api/aprs/send", {from: $("rFrom").value, to: $("rTo").value, text: $("rText").value,
    route: S.messaging.rf && S.messaging.rf.enabled ? $("rRoute").value : "is", wait: +$("rWhen").value || 0});
  if (j.ok && j.waiting) { $("rMsg").innerHTML = `<span class="ok">${esc(T("Viesti odottaa. Se lähtee, kun {c} kuuluu.", {c: $("rTo").value.trim().toUpperCase()}))}</span>`; $("rText").value = ""; $("rWhen").value = "0"; updateCount(); return; }
  if (j.ok) { $("rMsg").innerHTML = `<span class="ok">${esc(T("Lähetetty") + (j.route === "rf" ? T(" radiolla") : j.route === "both" ? T(" radiolla ja APRS-IS:ään") : "") + (j.parts > 1 ? T(" ({n} osaa)", {n: j.parts}) : "") + T(" – tila päivittyy listaan"))}</span>`; $("rText").value = ""; updateCount(); }
  else $("rMsg").innerHTML = `<span class="bad">${esc(j.error)}</span>`;
};

