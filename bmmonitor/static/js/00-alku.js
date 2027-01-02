window.bmmStage = "pääskripti alkoi";
const ICON_PLAY = '<svg viewBox="0 0 24 24"><path d="M3 9v6h4l5 5V4L7 9H3zm13.5 3A4.5 4.5 0 0 0 14 8v8a4.5 4.5 0 0 0 2.5-4z"/></svg>';
const ICON_STOP = '<svg viewBox="0 0 24 24"><path d="M6 6h12v12H6z"/></svg>';
const ICON_TRI = '<svg viewBox="0 0 24 24"><path d="M7 5v14l12-7z"/></svg>';
const player = new HosePlayer();
player.onLog = msg => clientLog(msg + (navigator.userAgent.includes("Mobile") || "ontouchend" in document ? " [kosketuslaite]" : ""));   // vianetsintä ohjelman lokiin
function tgLabel(tg) { const r = S && S.talkgroups.find(x => x.tg === tg); return r && r.name ? r.name : ""; }
function lookupCaller(id) {
  if (!S || !id) return null;
  for (const r of S.talkgroups) { if (r.active && r.active.id === id) return r.active; }
  for (const r of S.talkgroups) { if (r.last && r.last.id === id) return r.last; }
  return S.calls.find(c => c.id === id) || null;
}
function renderPlayer() {
  const on = player.groups.size > 0;
  $("dock").classList.toggle("open", on); document.body.classList.toggle("docked", on);
  if (!on) return;
  $("pChips").innerHTML = [...player.groups].map(tg => `<span class="chip"><b>TG ${tg}</b> <span class="muted">${esc(tgLabel(tg))}</span><button data-leave="${tg}" title="${esc(T("Lopeta TG {tg}", {tg}))}">×</button></span>`).join(" ");
  $("pExt").href = "https://hose.brandmeister.network/?subscribe=" + [...player.groups].join(",");
  const st = player.state;
  $("pState").textContent = st === "on" ? "KUUNTELU" : st === "connecting" ? "YHDISTETÄÄN" : "VIRHE";
  $("pState").style.color = st === "on" ? "" : "var(--warn)";
  const c = player.call;
  $("pNow").classList.toggle("talking", !!c);
  if (c) {
    const info = lookupCaller(c.src);
    const call = (info && info.call) || (c.alias ? c.alias.split(/\s+/)[0] : "") || String(c.src);
    const name = info && info.name ? info.name : "";
    $("pWho").textContent = call + (name ? " · " + name : "");
    $("pWho").dataset.q = (info && info.call) || String(c.src); $("pWho").classList.add("clk");
    $("pInfo").textContent = `→ TG ${c.tg} ${tgLabel(c.tg)} · ${dur(now() - c.start)}` + (c.alias ? ` · ${c.alias}` : "") + ` · ID ${c.src}`;
  } else {
    $("pWho").textContent = "Odotetaan liikennettä…";
    $("pInfo").textContent = player.error || "Ääni alkaa, kun joku puhuu valitussa ryhmässä.";
    $("pVu").style.width = "0";
  }
  if (player.blockedSince) {
    $("pInfo").textContent = T("Laite estää äänen – napauta tätä palkkia. iPadilla ja iPhonella tarkista myös, ettei laite ole äänettömällä.");
    $("pVu").style.width = "0";
  }
}
function listen(tg) { if (tg == null) player.stop(); else player.toggle(tg); }
document.getElementById("dock").addEventListener("click", () => { if (player.groups.size) player.ensureAudio(); });   // käyttäjän napautus avaa äänen (iOS)
let S = null;          // viimeisin tila palvelimelta
let offset = 0;        // palvelimen ja selaimen kellon ero
const $ = id => document.getElementById(id);
// ---------- Kello yläpalkissa (paikallinen + UTC); asetus tässä selaimessa ----------
const clk = {on: true, sec: false};
try { clk.on = localStorage.getItem("bmm.clock") !== "0"; clk.sec = localStorage.getItem("bmm.clockSec") === "1"; } catch (e) { /* oletus */ }
let clkTimer = null;
function clockTick() {
  const d = new Date(), lc = typeof LOC === "function" ? LOC() : undefined;
  const o = {hour: "2-digit", minute: "2-digit", second: clk.sec ? "2-digit" : undefined, hour12: false};
  const loc = d.toLocaleTimeString(lc, o), utc = d.toLocaleTimeString(lc, {...o, timeZone: "UTC"});   // sama muoto molemmissa
  const a = document.getElementById("clockLoc"), b = document.getElementById("clockUtc"), c = document.getElementById("clock");
  if (!c) return;
  if (a.textContent !== loc) a.textContent = loc;
  if (b.textContent !== utc) b.textContent = utc;
  c.title = d.toLocaleDateString(typeof LOC === "function" ? LOC() : undefined, {weekday: "long", day: "numeric", month: "numeric", year: "numeric"})
    + " · " + (Intl.DateTimeFormat().resolvedOptions().timeZone || "") + " · UTC " + d.toISOString().slice(0, 10);
}
function clockApply() {
  const c = document.getElementById("clock"); if (!c) return;
  c.style.display = clk.on ? "" : "none";
  clearTimeout(clkTimer); clearInterval(clkTimer);
  if (!clk.on) return;
  clockTick();
  const step = clk.sec ? 1000 : 60000;
  clkTimer = setTimeout(() => { clockTick(); clkTimer = setInterval(clockTick, step); }, step - Date.now() % step + 20);   // tahdistus vaihteeseen
}
clockApply();
$("clockOn").checked = clk.on; $("clockSec").checked = clk.sec;
$("clockOn").onchange = () => { clk.on = $("clockOn").checked; try { localStorage.setItem("bmm.clock", clk.on ? "1" : "0"); } catch (e) { /* */ } clockApply(); };
$("clockSec").onchange = () => { clk.sec = $("clockSec").checked; try { localStorage.setItem("bmm.clockSec", clk.sec ? "1" : "0"); } catch (e) { /* */ } clockApply(); };
// Valikon valinta muistetaan tässä selaimessa. Jos valintaa ei vielä ole (valikko täytetään myöhemmin), se jää odottamaan.
function rememberSel(id, key) {
  const el = $(id); if (!el) return;
  el.setAttribute("autocomplete", "off");
  let v = null; try { v = localStorage.getItem(key); } catch (e) { v = null; }
  if (v !== null) { if ([...el.options].some(o => o.value === v)) el.value = v; else el.dataset.want = v; }
  el.addEventListener("change", () => { delete el.dataset.want; try { localStorage.setItem(key, el.value); } catch (e) { /* */ } });
}
function fetchT(url, ms, opts) {   // fetch aikakatkaisulla, ettei jumittunut pyyntö pysäytä näkymää
  const c = new AbortController(), t = setTimeout(() => c.abort(), ms || 15000);
  return fetch(url, {...(opts || {}), signal: c.signal}).finally(() => clearTimeout(t));
}
const COLS = {};      // teeman värit muistissa: kysyminen laskee sivun tyylit uudelleen, ja kartta kysyy niitä joka merkille
const col = n => {
  const k = (document.documentElement.dataset.theme || "") + n;
  return COLS[k] || (COLS[k] = getComputedStyle(document.documentElement).getPropertyValue(n).trim());
};
// Välilehtirivi tarttuu heti yläpalkin alle: yläpalkin korkeus vaihtelee (fontit, beta-merkki, ikkunan leveys)
(function () {
  const h = document.querySelector("body > header");
  if (!h) return;
  const set = () => document.documentElement.style.setProperty("--hdrh", Math.round(h.getBoundingClientRect().height) + "px");
  set();
  if (window.ResizeObserver) new ResizeObserver(set).observe(h); else window.addEventListener("resize", set);
})();
// ---------------- teema ----------------
const themeMQ = window.matchMedia("(prefers-color-scheme: dark)");
let THEME = "dark";
function isLight() { return document.documentElement.dataset.theme === "light"; }
function applyTheme(t) {
  THEME = ["auto", "light", "dark"].includes(t) ? t : "dark";
  const eff = THEME === "auto" ? (themeMQ.matches ? "dark" : "light") : THEME;
  try { localStorage.setItem("bmm.theme", THEME); } catch (e) { /* ei tallennusta */ }
  if (document.documentElement.dataset.theme === eff) return;
  document.documentElement.dataset.theme = eff;
  try { window.pywebview && window.pywebview.api && window.pywebview.api.set_theme(eff); } catch (e) { /* */ }
  setTimeout(themeChanged, 0);
}
function themeChanged() {   // canvas- ja SVG-piirrokset lukevat värit muuttujista: piirretään uudelleen
  if (typeof TAB === "undefined") return;
  if (TAB === "satelliitit") { try { drawSatMap(); drawSky(); } catch (e) { /* */ } }
  if (TAB === "tilastot" && typeof STATS !== "undefined" && STATS) { try { drawColumns(STATS); } catch (e) { /* */ } }
  if (typeof covLand !== "undefined" && covLand) covLand.setStyle({fillColor: col("--covland")});
  if (typeof rptMap !== "undefined" && rptMap) { rptKey = ""; renderRpt(); }
  if (TAB === "aprs" && typeof covMap !== "undefined" && covMap) { renderCov(); covLoadCells(); }
  if (typeof baseCheck === "function") baseCheck();
}
themeMQ.addEventListener("change", () => { if (THEME === "auto") applyTheme("auto"); });
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const now = () => Date.now() / 1000 + offset;

const HM_FMT = {};
function fmtTime(ts) {
  if (!ts) return "";
  const d = new Date(ts * 1000), t = new Date(), k = LOC() + t.getTimezoneOffset();      // muotoilija muistissa: listoissa on satoja aikoja
  if (HM_FMT.k !== k) { HM_FMT.k = k; HM_FMT.f = new Intl.DateTimeFormat(LOC(), {hour: "2-digit", minute: "2-digit", second: "2-digit"}); }
  const hm = HM_FMT.f.format(d);
  return d.toDateString() === t.toDateString() ? hm : d.toLocaleDateString(LOC()) + " " + hm;
}
function ago(ts) {
  if (!ts) return "";
  let s = Math.max(0, Math.round(now() - ts));
  if (s < 60) return T("{n} s sitten", {n: s});
  if (s < 3600) return T("{n} min sitten", {n: Math.floor(s / 60)});
  if (s < 86400) return T("{h} h {m} min sitten", {h: Math.floor(s / 3600), m: Math.floor((s % 3600) / 60)});
  return T("{n} pv sitten", {n: Math.floor(s / 86400)});
}
function dec(v) { return String(v).replace(".", (1.5).toLocaleString(LOC()).charAt(1)); }   // desimaalierotin kielen mukaan
function dur(sec) {
  if (sec == null) return "";
  sec = Math.round(sec);
  if (sec < 60) return sec + " s";
  const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
  return (h ? h + " h " : "") + m + " min " + (h ? "" : s + " s");
}
function q(call, id) { const v = call || (id ? String(id) : ""); return v ? ` data-q="${esc(v)}"` : ""; }
function who(c) {
  if (!c) return "";
  const call = c.call || (c.id ? String(c.id) : "?");
  return `<span class="call clk"${q(c.call, c.id)}>${esc(call)}</span>` + (c.name ? ` <span class="muted">${esc(c.name)}</span>` : "");
}

// BrandMeister-välilehden antennikuvake: lähetys käynnissä jossakin seuratussa puheryhmässä
function bmLiveTab() {
  const act = (S.talkgroups || []).filter(r => r.active).map(r => "TG " + r.tg);
  const el = $("bmLive"), t = act.length ? T("Lähetys käynnissä: {tg}", {tg: act.join(", ")}) : "";
  el.style.display = act.length ? "" : "none";
  if (el.title !== t) { el.title = t; el.setAttribute("aria-label", t); }
}
// APRS-välilehden uusien viestien merkki ja työpöytäilmoitus
let aprsSeen = 0, aprsNotified = null;
try { aprsSeen = +localStorage.getItem("bmm.aprsSeen") || 0; } catch (e) { aprsSeen = 0; }
function aprsIncoming() {
  // saapuneet omille kutsuille; myös oman kutsun toiselta SSID:ltä (esim. radio → ohjelman tunnus), ei täsmälleen omalta tunnukselta
  const login = (S.config.messaging.login || "").toUpperCase();
  const bases = new Set([login, ...(S.config.messaging.aprs_watch || [])].filter(Boolean).map(c => c.toUpperCase().split("-")[0]));
  return ((S.messaging && S.messaging.aprs_msgs) || []).filter(m => m.dir === "in" && !m.cmd
    && bases.has((m.to || "").toUpperCase().split("-")[0]) && (m.from || "").toUpperCase() !== login
    && (m.from || "").toUpperCase() !== (m.to || "").toUpperCase());
}
function aprsMsgBadge() {
  const msgs = aprsIncoming(), newest = msgs.reduce((t, m) => Math.max(t, m.time), 0);
  const open = secOpen("aprs-msgs");      // luettu vasta, kun APRS-viestit-osio on auki ja näkyvissä
  if (open && newest > aprsSeen) { aprsSeen = newest; try { localStorage.setItem("bmm.aprsSeen", String(aprsSeen)); } catch (e) { /* */ } }
  const n = msgs.filter(m => m.time > aprsSeen).length;
  $("aprsMsgBadge").style.display = n && !open ? "" : "none"; $("aprsMsgBadge").textContent = n;
  secNew("aprs-msgs", open ? 0 : n);
  if (aprsNotified === null) { aprsNotified = newest; return; }          // käynnistyksessä ei ilmoiteta vanhoista
  const fresh = msgs.filter(m => m.time > aprsNotified).sort((a, b) => a.time - b.time);
  if (!fresh.length) return;
  aprsNotified = newest;
  if (!S.config.messaging.notify_msgs) return;
  fresh.slice(-3).forEach(m => {
    const title = T("APRS-viesti: {c}", {c: m.from}), body = (m.text || "").slice(0, 120);
    if (desk()) desk().notify(title, body);
    else if (!pushOn("msgs") && "Notification" in window && Notification.permission === "granted") {
      try { const n = new Notification(title, {body, tag: "aprs-" + m.time}); n.onclick = () => { window.focus(); showTab("aprs"); }; } catch (e) { /* */ }
    }
  });
}
// ---------- "Tekstiviesti radioon": vastaanottajan ohje ja linkki asetuksiin ----------
const SMS_BOXES = "#propSms, #rxSms, #wSms, #dSms, #wlSms, #wlGwSms, #actSms, #flSms, #emSms, [data-tab='palvelut'] input[data-k='sms']";
let smsBoxes = null;       // ruudut ovat sivulla valmiina: haetaan kerran, ei joka sekunti
function smsHints() {
  if (!S || !S.config) return;
  const m = S.config.messaging || {}, rc = (m.recipients || []).filter(Boolean);
  let state, txt;
  if (!m.enabled) { state = "bad"; txt = T("APRS-viestien lähetys ei ole päällä, joten viestiä ei lähetetä."); }
  else if (!m.login) { state = "bad"; txt = T("Oma APRS-IS-tunnus puuttuu, joten viestiä ei lähetetä."); }
  else if (!rc.length) { state = "bad"; txt = T("Vastaanottajaa ei ole asetettu: kirjoita radiosi kutsu ja SSID (esim. OH2ABC-7)."); }
  else { state = "ok"; txt = T("Lähetetään APRS-viestinä radioon: {r}.", {r: rc.join(", ")}); }
  (smsBoxes = smsBoxes || [...document.querySelectorAll(SMS_BOXES)]).forEach(cb => {
    const lab = cb.closest("label"); if (!lab) return;
    let h = lab.nextElementSibling;
    if (!h || !h.classList.contains("smshint")) {
      h = document.createElement("div"); h.className = "hint smshint";
      lab.after(h);
      cb.addEventListener("change", smsHints);
    }
    const on = cb.checked;
    const cls = !on ? "muted" : state === "ok" ? "" : "bad";
    const html = (on ? `<span class="${cls}">${esc(state === "ok" ? txt : "⚠ " + txt)}</span> ` : `${esc(T("Vastaanottaja asetetaan kohdassa"))} `)
      + `<a href="#" data-smscfg>${esc(T("APRS → Asetukset → Viestit → Vastaanottajat"))}</a>`;
    if (h.dataset.html !== html) { h.innerHTML = html; h.dataset.html = html; }
  });
}
document.addEventListener("click", e => {
  const a = e.target.closest && e.target.closest("a[data-smscfg]");
  if (!a) return;
  e.preventDefault(); showTab("aprs"); unfold("aprs-g-msg");
  setTimeout(() => { const r = $("mRecip"); if (r) r.focus({preventScroll: true}); }, 400);
});
// Yksittäisen osion virhe ei saa pysäyttää muiden osioiden piirtoa (virhe lokiin kerran / viesti).
const renderErrs = new Set();
function safe(fn) {
  try { fn(); } catch (e) {
    console.error(e);
    const k = (fn.name || "?") + ": " + (e && e.message);
    if (!renderErrs.has(k) && renderErrs.size < 20) { renderErrs.add(k); clientLog("Piirtovirhe " + k + " " + String(e && e.stack || "").slice(0, 200)); }
  }
}
let renderPending = false;
document.addEventListener("visibilitychange", () => { if (!document.hidden && renderPending) render(); });
function render() {
  if (S && document.hidden && !CAR) { renderPending = true; return; }    // piilossa (välilehti taustalla, ikkuna pienennetty): piirretään, kun näkyy taas
  renderPending = false;
  safe(bmLiveTab); safe(aprsMsgBadge); safe(wlBadge); safe(sgChips);
  if (!S) return;
  if (CAR) safe(renderCar);
  const st = S.status;
  $("dot").className = "dot" + (st.connected ? " ok" : "");
  $("statusText").textContent = (st.demo ? "DEMO – " : "") + (st.connected
      ? T("Yhdistetty · {n} tapahtumaa", {n: st.events.toLocaleString(LOC())}) + (st.last_event ? T(" · viimeisin {ago}", {ago: ago(st.last_event)}) : "")
      : T("Ei yhteyttä") + (st.error ? ` (${st.error})` : ""));
  $("watching").textContent = T("Seurataan: {list}", {list: S.config.talkgroups.join(", ") || "–"});
  safe(renderRigMarks);
  safe(renderHfrx);
  safe(renderGate);
  safe(renderUpdate);
  safe(renderDoctor);
  safe(renderQuiet); safe(renderBackup); safe(renderRescue);
  if (TAB === "checkin") safe(renderCheckin);
  if (TAB === "tyokalut") safe(ospRender);
  if (hmVisible()) safe(hmRender);
  safe(renderQso);
  safe(renderAct);
  safe(renderHf);
  safe(renderSdr);
  safe(baseCheck);
  if (TAB === "aprs") safe(renderMaps);

  // Puheryhmät
  const rows = [...S.talkgroups].sort((a, b) => {
    const ta = a.active ? 1e12 : (a.last ? a.last.stop : 0);
    const tb = b.active ? 1e12 : (b.last ? b.last.stop : 0);
    return tb - ta || a.tg - b.tg;
  });
  $("tgCount").textContent = rows.length ? `(${rows.length})` : "";
  $("tgEmpty").style.display = rows.length ? "none" : "";
  const tgHtml = rows.map(r => {
    const a = r.active, l = r.last;
    const state = a ? `<span class="livebadge">LÄHETYS</span>` : (l ? `<span class="muted">${ago(l.stop)}</span>` : `<span class="muted">ei liikennettä</span>`);
    const p = a || l;
    return `<tr class="${a ? "live" : ""}">
      <td class="tg">${esc(r.tg)}${r.pattern && r.pattern !== String(r.tg) ? ` <span class="pill">${esc(r.pattern)}</span>` : ""}</td>
      <td>${r.tg > 90 ? `<button class="listen${player.isOn(r.tg) ? " on" : ""}" data-tg="${esc(r.tg)}" title="${player.isOn(r.tg) ? "Lopeta kuuntelu" : T("Kuuntele TG {tg}", {tg: r.tg})}">${player.isOn(r.tg) ? ICON_STOP : ICON_PLAY}</button>` : ""}</td>
      <td>${esc(r.name)}</td>
      <td>${state}</td>
      <td>${p ? fmtTime(a ? a.start : l.stop) : ""}</td>
      <td>${who(p)}</td>
      <td class="num">${a ? dur(now() - a.start) : (l ? dur(l.duration) : "")}</td>
      <td class="muted">${esc(p ? p.via : "")}</td>
      <td class="num">${esc(r.count || "")}</td>
      <td class="num">${r.airtime ? dur(r.airtime) : ""}</td></tr>`;
  }).join("");
  if ($("tgBody").dataset.html !== tgHtml) { $("tgBody").innerHTML = tgHtml; $("tgBody").dataset.html = tgHtml; }   // piirretään vain muuttuessa

  safe(renderMsg);
  safe(renderPlayer);
  safe(renderWatch);
  safe(renderDevices);
  if (TAB === "palvelut") safe(renderServices);
  if (["palvelut", "seuranta", "valvonta", "radiosaa", "aprs", "winlink"].includes(TAB)) safe(smsHints);
  if (TAB === "valvonta") { safe(renderValv); safe(rangeTick); safe(gwTick); }

  // Puhelusuodatin
  const sel = $("callFilter"), cur = sel.value;
  const tgs = [...new Set(S.calls.map(c => c.tg))].sort((a, b) => a - b);
  const opts = `<option value="">Kaikki seuratut</option>` + tgs.map(t => `<option value="${t}">${t}</option>`).join("");
  if (sel.dataset.opts !== opts) { sel.innerHTML = opts; sel.dataset.opts = opts; sel.value = cur; }
  const minDur = Number(S.config.min_duration || 0);
  $("callSkipNote").style.display = minDur > 0 ? "" : "none";
  if (minDur > 0) $("callSkipNote").innerHTML = esc(T("Alle {n} s puhelut ohitetaan asetusten mukaan ({k} ohitettu).",
    {n: minDur, k: (S.status.skipped_short || 0).toLocaleString(LOC())})) + ` <button id="btnNoSkip">Näytä kaikki puhelut</button>`;
  const limit = Number(S.config.calls_limit || 10);
  $("callScroll").style.maxHeight = limit >= 50 ? "60vh" : "none";   // pitkä lista vierii omassa ikkunassaan
  if (document.activeElement !== $("callLimit")) $("callLimit").value = String(limit);
  const calls = S.calls.filter(c => !sel.value || String(c.tg) === sel.value).slice(0, limit);
  // käynnissä olevat lähetykset ylimmiksi riveiksi (päättyessään ne siirtyvät tavallisiksi puheluriveiksi)
  const nowS = Date.now() / 1000 + offset;
  const live = S.talkgroups.filter(r => r.active && (!sel.value || String(r.tg) === sel.value)).map(r => ({...r.active, tg: r.tg}))
    .sort((a, b) => b.start - a.start);
  $("callCount").textContent = calls.length ? `(${calls.length}${sel.value ? " · TG " + sel.value : ""})` : "";
  $("callEmpty").style.display = calls.length || live.length ? "none" : "";
  const callHtml = live.map(c => `<tr class="live">
      <td>${fmtTime(c.start)}</td><td class="tg">${esc(c.tg)}</td>
      <td class="call clk"${q(c.call, c.id)}>${esc(c.call || c.id)}</td><td>${esc(c.name)}</td>
      <td class="num" style="white-space:nowrap"><span class="livebadge">LÄHETYS</span> ${dur(Math.max(0, nowS - c.start))}…</td>
      <td class="muted">${esc(c.via)}</td></tr>`).join("") + calls.map(c => `<tr>
      <td>${fmtTime(c.start)}</td><td class="tg">${esc(c.tg)}</td>
      <td class="call clk"${q(c.call, c.id)}>${esc(c.call || c.id)}</td><td>${esc(c.name)}</td>
      <td class="num">${dur(c.duration)}</td><td class="muted">${esc(c.via)}</td></tr>`).join("");
  if ($("callBody").dataset.html !== callHtml) { $("callBody").innerHTML = callHtml; $("callBody").dataset.html = callHtml; }   // piirretään vain muuttuessa

  safe(renderAprs);
}

const STATUS_CLASS = {"kuitattu": "ok", "vastaanotettu": "ok", "lähetetty (ei kuittausta)": "ok", "lähetetty": "warn", "jonossa": "warn", "uudelleen": "warn"};
function renderMsg() {
  const M = S.messaging, cfg = S.config.messaging;
  const a = M.aprs;
  let badge = "";
  if (a.enabled) badge = a.connected && a.verified !== false ? `<span class="ok">● APRS-IS</span>` : `<span class="bad">● APRS-IS</span>`;
  $("aprsBadge").innerHTML = badge;
  $("aprsStatus").innerHTML = !a.enabled ? `<span class="muted">${esc(T("APRS-IS-lähetys on pois päältä."))}</span> <a href="#" data-mencfg>${esc(T("Kytke päälle"))}</a>` :
    a.connected ? `<span class="${a.verified === false ? "bad" : "ok"}">${T("APRS-IS yhdistetty")}${a.server ? " (" + esc(a.server) + ")" : ""}${a.verified === true ? T(", tunnus vahvistettu") : ""}</span>${a.error ? ` <span class="bad">${esc(a.error)}</span>` : ""}` :
    `<span class="bad">${T("APRS-IS ei yhteyttä")}${a.error ? ": " + esc(a.error) : ""}</span>`;
  if (a.passcode_auto != null) $("mPassHint").textContent = T("tyhjä = {n} (laskettu)", {n: a.passcode_auto});
  const ready = !a.enabled && cfg.login && (cfg.recipients || []).length;
  const meh = ready ? `<span class="bad">${esc(T("Tunnus ja vastaanottajat on asetettu, mutta lähetys on pois päältä."))}</span>` : "";
  if ($("mEnabledHint").innerHTML !== meh) $("mEnabledHint").innerHTML = meh;
  $("feedsIsState").innerHTML = a.enabled ? `<span class="ok">● ${esc(T("APRS-IS-lähetys päällä"))}</span> · <a href="#" data-mencfg>${esc(T("APRS-IS-asetukset"))}</a>`
    : `<span class="bad">⚠ ${esc(T("APRS-IS-lähetys on pois päältä, joten syötteiden viestejä ei lähetetä."))}</span> <a href="#" data-mencfg>${esc(T("Kytke päälle APRS-asetuksista"))}</a>`;
  $("feedStatus").innerHTML = (cfg.feeds || []).map(f => {
    const st = M.feeds[f.url] || {};
    const state = !f.enabled ? `<span class="muted">pois päältä</span>` : st.error ? `<span class="bad">${esc(st.error)}</span>` :
      st.checked ? `<span class="ok">${T("OK · {n} uutista", {n: st.count})}</span>` : `<span class="muted">odottaa</span>`;
    return `<tr><td><b>${esc(f.name || st.title || "")}</b> <span class="muted">${esc(f.url)}</span></td><td>${st.checked ? ago(st.checked) : ""}</td><td class="wrap">${esc(st.latest || "")}</td><td>${state}</td></tr>`;
  }).join("");
  $("msgLogEmpty").style.display = M.log.length ? "none" : "";
  $("msgLog").innerHTML = M.log.map(m => `<tr>
    <td>${fmtTime(m.time)}</td><td>${m.dir === "in" ? "↓ saapunut" : "↑ lähtevä"}</td>
    <td class="call">${esc(m.dir === "in" ? m.from + " → " + m.to : m.to)}</td>
    <td class="wrap">${esc(m.text)}</td>
    <td class="${STATUS_CLASS[m.status] || "bad"}">${esc(T(m.status))}${m.tries > 1 ? ` (${esc(m.tries)}×)` : ""}</td></tr>`).join("");
}

function feedRow(f) {
  const d = document.createElement("div");
  d.className = "feedrow";
  d.innerHTML = `<label style="margin:0"><input type="checkbox" class="fen" ${f.enabled !== false ? "checked" : ""}></label>
    <input type="text" class="fname" placeholder="Etuliite" value="${esc(f.name || "")}">
    <input type="text" class="furl addr" placeholder="https://…/feed/" value="${esc(f.url || "")}">
    <input type="text" class="fcmd" placeholder="Komento" title="Radiokomento, esim. SAA" value="${esc(f.cmd || "")}">
    <span class="fbtns"><button class="fprev localonly">Esikatsele</button> <button class="fdel">Poista</button></span>`;
  d.querySelector(".fdel").onclick = () => { d.remove(); feedCmdWarn(); };
  d.querySelector(".fcmd").addEventListener("input", feedCmdWarn);
  d.querySelector(".fprev").onclick = async () => {
    const url = d.querySelector(".furl").value.trim();
    const r = await fetch("/api/feeds/preview?url=" + encodeURIComponent(url)); const j = await r.json();
    alertBox(j.ok ? `${j.title}\n\n` + j.items.map(i => "• " + i.title).join("\n") : T("Virhe: {e}", {e: j.error}));
  };
  return d;
}
// syötteen komento, joka on sama kuin botin oma komento: syöte voittaa (paitsi ohjekomennot)
const BOT_CMDS = ["OHJE", "CMD", "KOMENNOT", "COMMANDS", "NYT", "AKTIIVISET", "NOW", "KUKA", "WHO", "MISSA", "MISSÄ", "WX", "ECHO", "RST"];
const HELP_CMDS = ["OHJE", "CMD", "KOMENNOT", "COMMANDS"];
function feedCmdWarn() {
  const msgs = [];
  document.querySelectorAll("#feedRows .fcmd").forEach(i => {
    const c = i.value.trim().toUpperCase(), dup = !!c && (BOT_CMDS.includes(c) || /^TG ?\d+$/.test(c));
    i.classList.toggle("warnfld", dup);
    if (dup) msgs.push(HELP_CMDS.includes(c) || /^TG/.test(c)
      ? T("Komento {c} on botin oma komento, eikä syöte vastaa siihen. Valitse toinen nimi.", {c})
      : T("Komento {c} on myös botin oma komento. Syöte voittaa, eli botin {c}-komento ei ole käytössä.", {c}));
  });
  let w = $("feedCmdWarn");
  if (!w) { w = document.createElement("div"); w.id = "feedCmdWarn"; w.className = "hint warn"; $("feedRows").after(w); }
  w.textContent = [...new Set(msgs)].join(" ");
  w.style.display = msgs.length ? "" : "none";
}
function alertBox(text) { $("msgErr").textContent = ""; const p = document.createElement("pre"); p.className = "note"; p.style.whiteSpace = "pre-wrap"; p.textContent = text; const old = $("previewBox"); if (old) old.remove(); p.id = "previewBox"; $("feedRows").after(p); }
function fillMsg() {
  const m = S.config.messaging;
  $("mEnabled").checked = !!m.enabled; $("mEnabledTxt").textContent = T(m.enabled ? "Päällä" : "Pois"); $("mLogin").value = m.login || ""; $("mPass").value = m.passcode || "";
  $("mServer").value = m.server || ""; $("mRecip").value = (m.recipients || []).join(" ");
  $("mParts").value = m.max_parts; $("mInterval").value = Math.round(m.feed_interval / 60); $("mAscii").checked = !!m.ascii; $("mNoAck").checked = !!m.no_ack; $("mNotifyMsgs").checked = !!m.notify_msgs; $("mAprsWatch").value = (m.aprs_watch || []).join(" ");
  $("feedRows").innerHTML = ""; (m.feeds || []).forEach(f => $("feedRows").append(feedRow(f))); feedCmdWarn();
  $("mCmd").checked = m.commands_enabled !== false; $("mCmdAll").checked = !!m.commands_all; $("mQuery").checked = m.queries !== false;
  $("mCmdAllow").value = (m.commands_allow || []).join(" ");
  $("cmdExample").textContent = (m.login || "OH2ABC-13") + " TG244";
}
function collectMsg() {
  return {enabled: $("mEnabled").checked, login: $("mLogin").value, passcode: $("mPass").value, server: $("mServer").value,
    recipients: $("mRecip").value, max_parts: $("mParts").value, feed_interval: Number($("mInterval").value || 10) * 60,
    ascii: $("mAscii").checked, no_ack: $("mNoAck").checked, notify_msgs: $("mNotifyMsgs").checked, aprs_watch: $("mAprsWatch").value,
    feeds: [...document.querySelectorAll("#feedRows .feedrow")].map(d => ({enabled: d.querySelector(".fen").checked,
      name: d.querySelector(".fname").value, url: d.querySelector(".furl").value, cmd: d.querySelector(".fcmd").value})),
    commands_enabled: $("mCmd").checked, commands_all: $("mCmdAll").checked, queries: $("mQuery").checked, commands_allow: $("mCmdAllow").value};
}

function fillBmCfg() {       // BrandMeister → Asetukset
  $("tgInput").value = S.config.talkgroups.join(" ");
  $("dataFilter").value = S.config.data_filter;
  $("minDur").value = S.config.min_duration;
  $("logCsv").checked = !!S.config.log_csv;
  $("keyState").textContent = S.config.bm_api_key ? "Avain tallennettu" : "Ei avainta";
  $("apiKey").value = ""; $("myCall").value = S.config.devices.my_call || "";
}
function fillSettings() {    // Ohjelma-välilehti
  $("verInfo").textContent = ""; aboutLine(); fillUi(); $("themeSel").value = S.config.theme || "dark";
  safe(fillCarCfg); safe(fillQuiet); safe(fillBackup);
  $("langSel").value = LANG; $("unitSel").value = S.config.units || "metric"; $("updAuto").checked = S.config.update_check !== false; $("updBeta").checked = !!S.config.update_beta;
  const p = S.paths;
  $("paths").innerHTML = [["Asetukset", p.config], ["Puheluloki", p.calls_csv], ["SMS/data-loki", p.data_csv], ["Datan raakatapahtumat", p.raw]]
    .map(([k, v]) => `${esc(T(k))}: ${esc(v)}`).join("<br>");
}

const RF_HINTS = {auto: "Radiolla, jos vastaanottaja on kuultu radiolla äskettäin; muuten APRS-IS.",
  is: "Viestit lähtevät vain APRS-IS:n kautta.", rf: "Viestit lähtevät vain radiolla.",
  both: "Sama viesti lähtee radiolla ja APRS-IS:ään; vastaanottaja saa sen kerran."};
function fillRf() {
  const m = S.config.messaging;
  $("rfTx").checked = !!m.rf_tx; $("rfRoute").value = m.route || "auto";
  $("rfHeard").value = m.rf_heard_min || 30;
  rfFields(); rfState(); rfPathInfo();
}
function rfFields() {
  $("rfRouteHint").textContent = T(RF_HINTS[$("rfRoute").value] || "");
  $("rfHeardFld").style.display = $("rfRoute").value === "auto" ? "" : "none";
  $("rfFields").style.opacity = $("rfTx").checked ? "" : "0.55";
}
$("rfRoute").onchange = rfFields; $("rfTx").onchange = rfFields;
function rfState() {
  const rx = S.aprsrx || {};
  const txr = (rx.radios || []).find(r => r.connected && (S.config.aprsrx.radios || []).some(c => c.id === r.id && c.tx));
  const [cls, txt] = !rx.enabled ? ["muted", T("Radiot eivät ole käytössä")] :
    txr ? ["ok", "● " + T("Lähetysradio: {n}", {n: txr.name})] : ["bad", "● " + T("Ei radiota, jolla voi lähettää")];
  const h = `<span class="${cls}">${esc(txt)}</span>`;
  if ($("rfState").innerHTML !== h) $("rfState").innerHTML = h;
}
$("btnRfSave").onclick = async () => {
  $("rfErr").textContent = "";
  const j = await saveCfg({messaging: {rf_tx: $("rfTx").checked, route: $("rfRoute").value, rf_path: $("bcPath").value,
    rf_heard_min: $("rfHeard").value}});
  if (!j.ok) { $("rfErr").textContent = j.error; return; }
  S.config = j.config; fillRf(); $("rfErr").innerHTML = `<span class="ok">${esc(T("Tallennettu"))}</span>`;
};

// Yhteinen lähetyspolku (majakka ja radioviestit). Vanha, muokattu radioviestien polku säilyy valikossa omana vaihtoehtonaan.
const BEACON_PATHS = ["", "WIDE1-1", "WIDE2-1", "WIDE1-1,WIDE2-1"];
function txPathSet(v) {
  v = String(v ?? "WIDE2-1").replace(/\s/g, "").toUpperCase();
  const sel = $("bcPath");
  [...sel.options].forEach(o => { if (o.dataset.custom) o.remove(); });
  if (![...sel.options].some(o => o.value === v)) { const o = new Option(v, v); o.dataset.custom = "1"; sel.add(o); }
  sel.value = v; rfPathInfo();
}
function rfPathInfo() {
  const el = $("rfPathInfo"); if (!el) return;
  const v = $("bcPath").value;
  el.textContent = T("{p} – muutetaan kohdassa Radio ja yhteydet → Lähetys radiolla", {p: v || T("ei polkua")});
}
