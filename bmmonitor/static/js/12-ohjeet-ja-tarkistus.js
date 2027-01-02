// ---------------- ohjattu käyttöönotto ----------------
const OB_TABS = {seuranta: "DMR-puheryhmien liikenne, omat laitteet ja kaverit", tilastot: "Puheryhmien ja asemien tilastot",
  checkin: "Verkkojen (netien) check-in-listat",
  aprs: "APRS-kartta, viestit, majakka ja iGate", viestit: "Uutis- ja tiedotesyötteet radioon",
  winlink: "Winlink-sähköposti (vaatii Pat-ohjelman)", hf: "HF-bandit: kuka kuuluu nyt, DX-klusteri", lokit: "Yhteysloki (QSO) ja ADIF-vienti",
  palvelut: "Säävaroitukset, salamat ja muut hälytykset", satelliitit: "Satelliittien ylilennot",
  valvonta: "Laivat (AIS) ja lentokoneet (ADS-B)", radiosaa: "Kelit ja eteneminen", aktivoinnit: "SOTA-, POTA- ja WWFF-aktivoinnit",
  tyokalut: "Toistimet ja majakat, lokaattorilaskin, muuntimet"};
// käyttötapa → näytettävät välilehdet (Ohjelma ja Työkalut näkyvät aina)
const OB_USE = {dmr: ["seuranta", "tilastot", "checkin", "viestit"], aprs: ["aprs"], aprsrf: ["aprs"],
  car: ["aprs", "palvelut"], log: ["hf", "lokit", "radiosaa", "aktivoinnit", "satelliitit"], watch: ["valvonta", "palvelut"], winlink: ["winlink"]};
const OB_LAST = 6;
let obStep = 1;
function obUses() { return [...$("obUse").querySelectorAll("input[data-use]:checked")].map(x => x.dataset.use); }
function obSkipStep(n) { const u = obUses(); return n === 4 && u.length > 0 && !u.includes("dmr"); }   // puheryhmät vain DMR-käyttäjälle
function obTodo() {
  const c = S.config || {}, u = new Set(obUses()), m = c.messaging || {}, rx = S.aprsrx || {}, W = S.winlink || {};
  const loc = (c.services || {}).location || {}, call = (c.devices && c.devices.my_call) || (c.log && c.log.my_call) || m.login;
  const it = [];   // [ok, teksti, kohde]
  if (!call) it.push([false, "Kirjoita oma kutsutunnuksesi (vaihe 3).", "ob:3"]);
  if (loc.lat == null) it.push([false, "Aseta kotisijainti, niin kartat, sää ja hälytykset toimivat.", "#locText"]);
  if (u.has("dmr")) {
    it.push([((c.devices || {}).list || []).length > 0 || null, "Lisää oma hotspotisi tai paikallinen toistin, niin näet sen tilan ja liikenteen.", "bm-devices"]);
    it.push([((c.watch || {}).list || []).length > 0 || null, "Lisää kaverit, niin saat ilmoituksen, kun he ovat äänessä.", "cfg-friends"]);
    it.push([!!c.bm_api_key, "BrandMeisterin API-avain, jos haluat valvoa omia laitteitasi (vapaaehtoinen).", "#apiKey"]);
  }
  if (u.has("aprs") || u.has("aprsrf"))
    it.push([!!(m.enabled && m.login), "Ota APRS-viestit käyttöön ja anna APRS-IS-tunnus (kutsu ja SSID, esim. OH2ABC-10).", "#mLogin"]);
  if (u.has("aprsrf")) {
    it.push([(rx.radios || []).some(r => r.active), "Kytke radio tai TNC tietokoneeseen ja paina Etsi radioni.", "#rxEnabled"]);
    it.push([sdrOn("aprs", "v2") || null, "Ei radiota tietokoneen lähellä? APRS:ää voi kuunnella myös edullisella SDR-tikulla.", "cfg-sdr"]);
    it.push([null, "Yhteensopivat radiot ja ohjeet (FTM-310 + SCU-20, Direwolf + Digirig).", "doc:COMPATIBILITY"]);
  }
  if (u.has("car")) {
    it.push([!!(c.lan && c.lan.enabled), "Ota lähiverkkokäyttö käyttöön salasanalla, niin iPad tai puhelin pääsee ohjelmaan.", "cfg-lan"]);
    it.push([null, "Valitse, mitä autonäkymä näyttää.", "cfg-car"]);
  }
  if (u.has("log")) it.push([null, "Oma kutsu lokiin ja lokipalvelut (QRZ, Club Log, eQSL …).", "log-settings"]);
  if (u.has("watch")) {
    it.push([!!((c.ais || {}).enabled || (c.adsb || {}).enabled), "Valitse laivojen ja lentokoneiden tietolähde.", "valv-ais"]);
    it.push([sdrOn("adsb", "both") || null, "Lentokoneet voi kuunnella myös omalla SDR-tikulla (vapaaehtoinen).", "cfg-sdr"]);
    it.push([null, "Valitse säävaroitukset ja muut hälytykset.", "tab:palvelut"]);
  }
  if (u.has("winlink")) it.push([!!W.running, "Asenna Pat ja anna sen osoite Winlink-asetuksiin.", "wl-cfg"]);
  it.push([null, "Tarkista asennus: ohjelma kertoo, mikä vielä puuttuu.", "cfg-doctor"]);
  return it;
}
function obRenderTodo() {
  const docBase = "https://github.com/hannulma/monitor-for-amateur-radio/blob/main/docs/";
  $("obTodo").innerHTML = obTodo().map(([ok, t, go], i) => go.startsWith("doc:")
    ? `<li><span>${esc(T(t))}</span><a href="${docBase}${go.slice(4)}${LANG === "fi" ? ".fi" : ""}.md" target="_blank" rel="noopener">${esc(T("Avaa"))} ↗</a></li>`
    : `<li class="${ok ? "ok" : ""}"><span>${esc(T(t))}</span>${ok ? "" : `<button data-obgo="${i}">${esc(T("Avaa"))}</button>`}</li>`).join("");
  const list = obTodo();
  $("obTodo").querySelectorAll("button[data-obgo]").forEach(b => b.onclick = () => obGo(list[+b.dataset.obgo][2]));
}
async function obGo(go) {
  if (go.startsWith("ob:")) return obShow(+go.slice(3));
  await obDone(true);
  // kohteen välilehti piilossa → näytä se, muuten asetukseen ei pääse
  const el = go.startsWith("tab:") ? null : go.startsWith("#") ? document.querySelector(go)
    : (document.querySelector(`main section[data-fold="${go}"]`) || document.querySelector(`.setgroup[data-sg="${go}"]`));
  const tab = go.startsWith("tab:") ? go.slice(4) : el && el.closest("[data-tab]") && el.closest("[data-tab]").dataset.tab;
  if (tab && hiddenTabs().has(tab)) {
    const j = await saveCfg({hidden_tabs: [...hiddenTabs()].filter(t => t !== tab)});
    if (j.ok) { S.config = j.config; applyHiddenTabs(); fillTabPick(); }
  }
  docGo(go);
}
// Palvelujen lähteet kotisijainnin maan mukaan: palvelin valitsee, käyttäjän omaa valintaa ei muuteta
const OB_SRC = [["warnings", "Säävaroitukset"], ["traffic", "Tieliikennetiedotteet"], ["aurora", "Revontulet"], ["radiation", "Säteily"]];
async function obSources() {
  const u = obUses(), box = $("obSrcBox");
  box.style.display = "none";
  if (((S.config.services || {}).location || {}).lat == null || (u.length && !u.includes("watch") && !u.includes("car"))) return;
  const j = await saveCfg({services: {auto_sources: true}});
  if (!j.ok) return;
  S.config = j.config; fillServices();
  $("obSrc").innerHTML = OB_SRC.map(([k, name]) => {
    const c = S.config.services[k] || {}, own = c.source_by === "user" || (!c.source_by && c.enabled);
    const opt = document.querySelector(`.svc[data-svc="${k}"] [data-k="source"] option[value="${c.source}"]`);
    const land = c.source === "meteoalarm" && c.country ? ` – ${((S.services || {}).ma_countries || {})[c.country] || c.country}` : "";
    const src = own || c.source_by === "auto" ? (opt ? opt.textContent : c.source) + land : T("ei vielä saatavilla alueellasi");
    return `<li><span><b>${esc(T(name))}</b>: ${esc(src)}${own ? ` <span class="muted">(${esc(T("oma valintasi"))})</span>` : ""}</span>`
      + `<button data-obsrc="${k}">${esc(T("Vaihda"))}</button></li>`;
  }).join("");
  $("obSrc").querySelectorAll("button[data-obsrc]").forEach(b => b.onclick = async () => {
    await obGo("tab:palvelut");
    const sec = svcSec(b.dataset.obsrc);
    if (sec) { if (sec.classList.contains("folded")) setFold(sec, false); sec.scrollIntoView({block: "start"}); }
  });
  box.style.display = "";
}
function obPresetTabs() {
  const u = obUses(); if (!u.length) return;
  const want = new Set(["tyokalut", ...u.flatMap(k => OB_USE[k] || [])]);
  $("obTabs").querySelectorAll("input[data-obt]").forEach(x => { x.checked = want.has(x.dataset.obt); });
}
function obShow(n) {
  obStep = n; $("obErr").textContent = "";
  document.querySelectorAll("#obBg .obstep").forEach(el => { el.style.display = +el.dataset.ob === n ? "" : "none"; });
  $("obDots").querySelectorAll("span").forEach((d, i) => d.classList.toggle("on", i < n));
  $("obBack").style.visibility = n > 1 && n < OB_LAST ? "" : "hidden";
  $("obSkip").style.visibility = n < OB_LAST ? "" : "hidden";
  $("obNext").textContent = T(n === OB_LAST ? "Aloita käyttö" : "Seuraava");
  if (n === OB_LAST) { obRenderTodo(); safe(obSources); }
  const f = $("obBg").querySelector(`.obstep[data-ob="${n}"] input, .obstep[data-ob="${n}"] select`);
  if (f) f.focus(); else $("obNext").focus();
}
function obOpen() {
  const c = S.config;
  $("obLang").value = LANG; $("obUnits").value = c.units || "metric";
  $("obCall").value = (c.devices && c.devices.my_call) || "";
  const L = c.services && c.services.location;
  $("obLoc").value = (L && (L.label || (L.lat != null ? L.lat + ", " + L.lon : ""))) || "";
  $("obTg").value = (c.talkgroups || []).join(", ");
  const up = new Set(c.use_profiles || []);
  $("obUse").querySelectorAll("input[data-use]").forEach(x => { x.checked = up.has(x.dataset.use); });
  const hid = hiddenTabs(); let h = "";
  for (const b of document.querySelectorAll("#tabs button[data-tab]")) {
    const id = b.dataset.tab; if (id === "asetukset") continue;
    h += `<label><input type="checkbox" data-obt="${id}"${hid.has(id) ? "" : " checked"}> <b>${esc(b.firstChild.textContent.trim())}</b>`
       + ` <span class="muted">${esc(T(OB_TABS[id] || ""))}</span></label>`;
  }
  $("obTabs").innerHTML = h;
  $("obBg").classList.add("open"); obShow(1);
}
async function obDone(stay) {
  $("obBg").classList.remove("open");
  const j = await saveCfg({onboarded: true}); if (j.ok) S.config = j.config;
  render(); if (!stay) showTab(hiddenTabs().has(TAB) ? firstVisibleTab() : TAB);
}
async function obSave(n) {
  let j = {ok: true};
  if (n === 2) {
    const u = obUses(), was = (S.config.use_profiles || []).join();
    if (u.join() !== was) { j = await saveCfg({use_profiles: u}); if (j.ok) obPresetTabs(); }
  } else if (n === 3) {
    const call = $("obCall").value.trim().toUpperCase(), loc = $("obLoc").value.trim();
    if (call !== ((S.config.devices && S.config.devices.my_call) || "")) j = await saveCfg({devices: {my_call: call}});
    if (j.ok && loc) j = await saveCfg({services: {location: {text: loc}}});
  } else if (n === 4) {
    const tg = $("obTg").value.split(/[\s,;]+/).filter(Boolean);
    if (tg.length) j = await saveCfg({talkgroups: tg});
  } else if (n === 5) {
    j = await saveCfg({hidden_tabs: [...$("obTabs").querySelectorAll("input[data-obt]")].filter(x => !x.checked).map(x => x.dataset.obt)});
    if (j.ok) { S.config = j.config; applyHiddenTabs(); fillTabPick(); }
  }
  if (j.ok && j.config) S.config = j.config;
  if (!j.ok) $("obErr").textContent = j.error || "?";
  return j.ok;
}
$("obNext").onclick = async () => {
  if (obStep === OB_LAST) return obDone();
  $("obNext").disabled = true;
  try { if (await obSave(obStep)) obShow(obNextStep(obStep, 1)); } finally { $("obNext").disabled = false; }
};
function obNextStep(n, d) { do n += d; while (n > 1 && n < OB_LAST && obSkipStep(n)); return Math.min(OB_LAST, Math.max(1, n)); }
$("obBack").onclick = () => obShow(obNextStep(obStep, -1));
$("obSkip").onclick = () => obShow(obNextStep(obStep, 1));
$("obClose").onclick = () => obDone();
$("obBg").addEventListener("keydown", e => { if (e.key === "Escape") obDone(); });
$("obLang").onchange = async e => {
  const l = e.target.value; setLang(l); clockTick(); $("langSel").value = l;
  const j = await saveCfg({language: l}); if (j.ok) S.config = j.config;
  obOpen(); render();
};
$("obUnits").onchange = async e => {
  const j = await saveCfg({units: e.target.value}); if (j.ok) S.config = j.config;
  $("unitSel").value = e.target.value; unitLabels(); render();
};
$("obGeo").onclick = () => {
  if (!navigator.geolocation) { $("obErr").textContent = T("Selain ei tue sijaintia"); return; }
  $("obErr").textContent = T("Haetaan sijaintia…");
  navigator.geolocation.getCurrentPosition(pos => {
    $("obLoc").value = pos.coords.latitude.toFixed(5) + ", " + pos.coords.longitude.toFixed(5); $("obErr").textContent = "";
  }, e => { $("obErr").textContent = T("Sijaintia ei saatu: {e}", {e: e.message}); }, {timeout: 15000});
};
$("tabMenuOb").onclick = () => { tabMenu(false); obOpen(); };
$("tabMenuCar").onclick = () => { tabMenu(false); location.href = "/car"; };
$("gateBadge").onclick = e => { e.preventDefault(); helpGoTarget("aprs-g-igate"); };
let gatePrev = null, gateFlashT = null;
function renderGate() {      // yläpalkki: iGate- ja toistolaskurit viimeiset 24 h
  const el = $("gateBadge"), a = S.config && S.config.aprsrx, st = S.station, c = st && st.c24;
  const ig = !!(a && a.igate && a.igate.enabled), dg = !!(a && a.digi && a.digi.enabled);
  if (!c || (!ig && !dg)) { el.style.display = "none"; return; }
  const parts = [];
  if (ig) parts.push(`iGate <span title="${esc(T("Radiosta verkkoon (RF → IS)"))}">↑${esc(c.rf_is)}</span> <span title="${esc(T("Verkosta radioon (IS → RF)"))}">↓${esc(c.is_rf)}</span>`);
  if (dg) parts.push(`Digi <span title="${esc(T("Toistetut paketit"))}">${esc(c.digi)}</span>`);
  const html = parts.join(" · ");
  if (el.dataset.h !== html) { el.innerHTML = html; el.dataset.h = html; }
  const L = c.last || {}, at = t => t ? ago(t) : "–";
  el.title = T("Viimeiset 24 h: radiosta verkkoon {a}, verkosta radioon {b}, toistettu {c}.", {a: c.rf_is, b: c.is_rf, c: c.digi}) + "\n"
    + T("Viimeksi: radiosta verkkoon {a}, verkosta radioon {b}, toisto {c}.", {a: at(L.rf_is), b: at(L.is_rf), c: at(L.digi)}) + "\n"
    + T("Ohjelman käynnistyksestä: radiosta verkkoon {a}, verkosta radioon {b}, toistettu {c}.", {a: st.gated || 0, b: (st.is_rf || 0) + (st.is_rf_pos || 0), c: (st.digi && st.digi.digied) || 0}) + "\n"
    + T("Napsauta: APRS → Asetukset → iGate ja toisto");
  el.style.display = "";
  const sum = c.rf_is + c.is_rf + c.digi;
  if (gatePrev != null && sum > gatePrev) { el.classList.add("flash"); clearTimeout(gateFlashT); gateFlashT = setTimeout(() => el.classList.remove("flash"), 1200); }
  gatePrev = sum;
}
function maybeOnboard() {
  // vain ohjelman omalla koneella (lähiverkon laitteelle ei avata, vaikka /api/lan/me ei olisi vielä vastannut)
  if (S.config.onboarded === false && /^(127\.0\.0\.1|localhost|\[::1\])$/.test(location.hostname) && !LAN_REMOTE) obOpen();
}
// ---------------- avustaja: ohjehaku ja vianetsintä (ilman tekoälyä, paikallisesti) ----------------
const helpNorm = x => String(x || "").toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/[ø]/g, "o").replace(/[æ]/g, "ae").replace(/ß/g, "ss").replace(/þ/g, "th").replace(/ð/g, "d");
let helpIndex = null;
function helpPath(el) {
  const out = [], top = el.closest("main section[data-tab]");
  if (top) { const b = document.querySelector(`#tabs button[data-tab="${top.dataset.tab}"]`); if (b) out.push(b.firstChild.textContent.trim()); }
  let s = el.closest("main section");
  const secs = [];
  while (s) { const h = s.querySelector(":scope > h2"); if (h) secs.unshift((h.firstElementChild && h.firstElementChild.matches(".fold") ? [...h.childNodes].slice(1) : [...h.childNodes]).map(n => n.nodeType === 3 || !n.matches("button, .gchip, [data-gsaved], .switch, select, input, label") ? n.textContent : "").join("").replace(/[▼▶▾▸►◀]/g, "").replace(/\s+/g, " ").trim()); s = s.parentElement && s.parentElement.closest("main section"); }
  const sg = el.closest(".setgroup"), sgh = sg && sg.querySelector(":scope > h2");
  if (sgh) secs.push([...sgh.childNodes].filter(n => n.nodeType === 3).map(n => n.textContent).join("").trim());
  return out.concat(secs.map(x => x.split("\n")[0].trim().slice(0, 60)));
}
function helpBuild() {
  const items = [];
  for (const el of document.querySelectorAll("main section[data-tab] h2, main section[data-tab] h3, main section[data-tab] h4, main section[data-tab] label, main section[data-tab] .hint, main section[data-tab] summary, main section[data-tab] button")) {
    if (el.closest("[data-noi18n], .modal-bg, #obBg")) continue;
    const top = el.closest("main section[data-tab]");
    if (top && hiddenTabs().has(top.dataset.tab) && top.dataset.tab !== "asetukset") continue;
    const t = el.textContent.replace(/\s+/g, " ").trim();
    if (t.length < 3 || t.length > 600) continue;
    const kind = /^H/.test(el.tagName) || el.tagName === "SUMMARY" ? 3 : el.tagName === "LABEL" ? 2 : el.tagName === "BUTTON" ? 2 : 1;
    items.push({el, t, n: helpNorm(t), kind});
  }
  for (const it of items) { it.path = helpPath(it.el); it.pn = helpNorm(it.path.join(" ")); }
  helpIndex = items;
}
function helpSearch(q) {
  const words = helpNorm(q).split(/[\s,]+/).filter(w => w.length >= 2);
  if (!words.length) return [];
  const seen = new Set(), out = [];
  for (const it of helpIndex || []) {
    if (!words.every(w => it.n.includes(w) || it.pn.includes(w))) continue;
    let sc = it.kind * 2;
    for (const w of words) { if (it.n.includes(w)) sc += it.kind + (new RegExp("(^|[^a-z0-9])" + w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).test(it.n) ? 2 : 0); }
    const key = it.path.join(">") + "|" + it.t.slice(0, 60);
    if (seen.has(key)) continue;
    seen.add(key); out.push({it, sc});
  }
  return out.sort((a, b) => b.sc - a.sc).slice(0, 12).map(x => x.it);
}
function helpMark(text, q) {
  if (text.length > 180) {             // pätkä osuman ympäriltä
    const n = helpNorm(text), w = helpNorm(q).split(/[\s,]+/).filter(x => x.length >= 2)[0] || "";
    const at = Math.max(0, n.indexOf(w)), st = Math.max(0, Math.min(at - 60, text.length - 177));
    text = (st > 0 ? "…" : "") + text.slice(st, st + 177) + (st + 177 < text.length ? "…" : "");
  }
  let h = esc(text);
  for (const w of helpNorm(q).split(/[\s,]+/).filter(w => w.length >= 2)) {
    // korostus tavallisesta tekstistä (ilman aksenttien poistoa näkyvästä tekstistä)
    h = h.replace(new RegExp("(" + w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + ")", "ig"), "<mark>$1</mark>");
  }
  return h;
}
function helpGo(el) {
  if (!el) return;
  if (el.tagName === "LABEL") el = (el.htmlFor && document.getElementById(el.htmlFor)) || el.querySelector("input, select, textarea") || el;
  $("helpBg").classList.remove("open");
  const top = el.closest("main section[data-tab]");
  if (top) showTab(top.dataset.tab);
  if (!el.isConnected) el = radioCard(el.dataset.id) || $("radioList");       // radiolista piirrettiin uudelleen välilehteä avattaessa
  const sgc = el.closest(".scard");
  if (el.closest(".setgroup")) { sgShow(el.closest(".setgroup")); if (sgc) sgHelp(sgc); }
  if (el.closest(".shelp") && sgc) { if (window.matchMedia("(max-width: 1180px)").matches) sgc.classList.add("showhelp"); el = sgc.querySelector("h3") || sgc; }
  let s = el.closest("main section");
  while (s) { if (s.classList.contains("folded")) setFold(s, false); s = s.parentElement && s.parentElement.closest("main section"); }
  for (const d of [el.closest("details")].filter(Boolean)) d.open = true;
  setTimeout(() => {
    goTo(el, "center");
    const f = el.matches("input, select, textarea") ? el : (el.closest(".fld, label, .frow, h2, h3, h4") || el);
    f.classList.remove("helpflash"); void f.offsetWidth; f.classList.add("helpflash");
    if (el.matches("input, select, textarea")) setTimeout(() => el.focus({preventScroll: true}), 400);
  }, 80);
}
function helpGoTarget(t) {      // "#id" = kenttä, muuten osion data-fold-avain
  if (!t) return;
  const el = t.startsWith("#") ? document.querySelector(t) : (document.querySelector(`main section[data-fold="${t}"]`) || document.querySelector(`.setgroup[data-sg="${SG_ALIAS[t] || t}"]`));
  helpGo(t.startsWith("#") || !el ? el : (el.querySelector(":scope > h2") || el));
}
function helpRenderResults() {
  const q = $("helpQ").value, res = helpSearch(q);
  $("helpRes").innerHTML = !q.trim() ? "" : !res.length ? `<li class="muted">${esc(T("Ei osumia. Kokeile toista sanaa tai valitse vianetsinnän aihe alta."))}</li>`
    : res.map((it, i) => `<li tabindex="0" data-i="${i}"><div>${helpMark(it.t, q)}</div><div class="hp">${esc(it.path.join(" › "))}</div></li>`).join("");
  $("helpRes").querySelectorAll("li[data-i]").forEach(li => {
    const go = () => helpGo(res[+li.dataset.i].el);
    li.onclick = go; li.onkeydown = e => { if (e.key === "Enter") go(); };
  });
}
// ---------------- hiljaiset tunnit ----------------
function fillQuiet() {
  const q = S.config.quiet || {};
  $("quietOn").checked = !!q.enabled; $("quietFrom").value = q.from || "22:00"; $("quietTo").value = q.to || "07:00";
}
function renderQuiet() {
  const q = (S.config || {}).quiet || {};
  const t = !q.enabled ? T("Pois") : `${q.from}–${q.to}${S.quiet ? " · " + T("nyt käynnissä") : ""}`;
  if ($("quietCount").textContent !== t) $("quietCount").textContent = t;
}
async function saveQuiet() {
  const j = await saveCfg({quiet: {enabled: $("quietOn").checked, from: $("quietFrom").value, to: $("quietTo").value}});
  if (j.ok) { S.config = j.config; $("quietErr").innerHTML = `<span class="ok">${esc(T("Tallennettu"))}</span>`; renderQuiet(); setTimeout(() => { $("quietErr").textContent = ""; }, 2500); }
  else $("quietErr").textContent = j.error;
}
["quietOn", "quietFrom", "quietTo"].forEach(id => { $(id).onchange = saveQuiet; });
// ---------------- lähiverkon yhdistämispyynnöt ----------------
// Etälaite pyytää yhteyttä kirjautumissivulla; ohjelman omalle koneelle tulee kysymys ja sama nelinumeroinen koodi.
function renderPair() {
  const reqs = LAN_REMOTE ? [] : (S.lan_pair || []).filter(r => S.now - r.t < 120);
  const bg = $("pairBg"), r = reqs[0];
  if (!r) { bg.classList.remove("open"); bg.dataset.key = ""; return; }
  if (bg.dataset.key === r.key) return;
  bg.dataset.key = r.key;
  $("pairBody").innerHTML = `<p>${esc(T("{d} osoitteesta {ip} pyytää pääsyä ohjelmaan lähiverkon kautta.", {d: r.name || T("Laite"), ip: r.ip}))}</p>
    <div class="paircode">${esc(r.code)}</div>
    <p class="hint">${esc(T("Hyväksy vain, jos laitteessa näkyy sama koodi ja yhteyttä pyysit sinä. Hyväksytty laite pysyy kirjautuneena 30 päivää; kaikki laitteet voi kirjata ulos lähiverkkoasetuksista."))}</p>
    <div class="frow" style="gap:8px;justify-content:flex-end"><button id="pairNo">${esc(T("Hylkää"))}</button><button class="primary" id="pairYes">${esc(T("Salli"))}</button></div>`;
  const decide = async allow => { try { await api("/api/lan/pair/decide", {key: r.key, allow}); } catch (e) { /* */ } bg.classList.remove("open"); bg.dataset.key = ""; };
  $("pairYes").onclick = () => decide(true);
  $("pairNo").onclick = () => decide(false);
  bg.classList.add("open");
  try { if (document.hidden && window.Notification && Notification.permission === "granted") new Notification(T("Laite pyytää yhteyttä"), {body: r.code}); } catch (e) { /* */ }
}

// ---------------- asennuksen tarkistus ----------------
let DOC_SYS = null, docBusy = false, docAt = 0;
const DOC_URL = "/api/doctor";
const DOC_AREAS = [["base", "Perusasetukset"], ["aprs", "APRS"], ["winlink", "Winlink"], ["log", "Lokit"], ["dev", "Laitteet"],
  ["valv", "Valvonta"], ["svc", "Palvelut ja syötteet"]];
function doctorItems() {
  const c = S.config || {}, out = [], add = (area, ok, t, fix, go) => out.push({area, ok, t, fix: fix || "", go: go || ""});
  const m = c.messaging || {}, ma = (S.messaging || {}).aprs || {}, rx = S.aprsrx || {}, st = S.station || {}, rxc = c.aprsrx || {};
  const loc = (c.services || {}).location || {}, upMin = S.started ? (S.now - S.started) / 60 : 99;
  // perusasetukset
  const myCall = (c.log && c.log.my_call) || m.login || ((rxc.beacon || {}).call) || "";
  add("base", !!myCall, myCall ? T("Oma kutsu: {c}", {c: myCall}) : T("Oma kutsu puuttuu."),
    myCall ? "" : T("Kirjoita kutsusi kohtaan Lokit → Asetukset → Oma kutsu; sitä käytetään lokissa ja APRS:ssä."), myCall ? "" : "#logMyCall");
  add("base", loc.lat != null, loc.lat != null ? T("Kotisijainti asetettu ({l}).", {l: loc.locator || loc.label || ""}) : T("Kotisijaintia ei ole asetettu."),
    loc.lat != null ? "" : T("Moni toiminto (sää, hälytykset, laivat, lentokoneet, satelliitit, toistinkartta) tarvitsee sijainnin. Anna koordinaatit tai lokaattori."), loc.lat != null ? "" : "#locText");
  const bs = S.status || {};
  if (bs.connected) add("base", true, T("BrandMeister-yhteys toimii."));
  else if (upMin > 1) add("base", false, T("BrandMeister-yhteys ei ole auki{e}.", {e: bs.error ? ": " + bs.error : ""}),
    T("Tarkista verkkoyhteys. Jos verkko toimii, katkos voi olla BrandMeisterin päässä; ohjelma yhdistää uudelleen itse."));
  if ((c.devices || []).length && !c.bm_api_key) add("base", null, T("BrandMeisterin API-avainta ei ole tallennettu."),
    T("Laitteiden valvonta tarvitsee API-avaimen (BrandMeister SelfCare → Profile → API Keys)."), "#apiKey");
  const up = S.update || {};
  if (up.available && up.latest) add("base", null, T("Uusi versio {v} on saatavilla.", {v: up.latest}), "", "cfg-update");
  // APRS
  if (m.enabled) {
    if (!m.login) add("aprs", false, T("APRS-IS-tunnus puuttuu."), T("Anna oma kutsusi ja SSID, esim. OH2ABC-13."), "#mLogin");
    else if (!ma.connected) { if (upMin > 1) add("aprs", false, T("APRS-IS-yhteys ei ole auki: {e}", {e: ma.error || T("ei vielä yhdistetty")}), T("Tarkista verkkoyhteys ja palvelimen nimi."), "#mServer"); }
    else if (ma.verified === false) add("aprs", false, T("Passcode ei kelpaa – APRS-IS ei välitä lähetyksiä."), T("Jätä passcode tyhjäksi, niin se lasketaan kutsustasi, tai tarkista se."), "#mPass");
    else add("aprs", true, T("APRS-IS-yhteys auki ja passcode hyväksytty ({s}).", {s: ma.server || ""}));
  }
  // radion ohjaus (Hamlib): kaikki radiot, myös pelkkä ohjaus; puuttuva rigctld tulee taustatarkistuksesta
  for (const r of rx.radios || []) {
    const g = r.rig, cr = (rxc.radios || []).find(x => x.id === r.id) || {}, area = r.type === "rig" ? "dev" : "aprs", n = r.name || r.id;
    if (!g || cr.enabled === false || (!rxc.enabled && r.type !== "rig") || g.error === "no-rigctld") continue;
    if (g.ok) add(area, true, T("{n}: radion ohjaus toimii ({f} MHz).", {n, f: bcnMhz(g.hz)}));
    else if (upMin > 1) add(area, false, `${n}: ${rdRigErr(g)}`, T((cr.rig || {}).kind === "start" ? "Tarkista, että radio on päällä ja CAT-portti, malli ja nopeus ovat oikein."
      : "Tarkista, että rigctld on käynnissä ja osoite ja portti ovat oikein."), "radio:" + r.id);
  }
  if (rxc.enabled) {
    const act = (rx.radios || []).filter(r => r.active && r.type !== "rig");
    if (!act.length) add("aprs", false, T("Yhtään radiota ei ole lisätty tai otettu käyttöön."), "", "#radioList");
    for (const r of act) {
      const n = r.name || r.id;
      if (!r.connected) { if (upMin > 1) add("aprs", false, T("{n}: ei yhteyttä – {e}", {n, e: r.error || T("odottaa")}),
        radioFix(r.type), "#radioList"); continue; }
      if (!r.count && upMin > 15) add("aprs", null, T("{n}: yhdistetty, mutta paketteja ei ole kuultu.", {n}),
        T("Tarkista taajuus (esim. 144,800 MHz), äänitaso ja että radion kohinasalpa ei ole liian kiinni."), "#radioList");
      else if (r.level && r.level.n >= 3 && (r.level.avg > 90 || r.level.avg < 15)) add("aprs", null,
        T("{n}: äänitaso {a}", {n, a: r.level.avg}) + " " + T(r.level.avg > 90 ? "(liian suuri – pienennä)" : "(pieni – suurenna)"),
        T("Hyvä taso on noin 50. Säädä radion tai äänikortin äänenvoimakkuutta."), "#radioList");
      else add("aprs", true, T("{n}: yhdistetty, {k} pakettia.", {n, k: r.count || 0}));
    }
    if (m.rf_tx && !rx.can_tx) add("aprs", false, T("Yhdelläkään yhdistetyllä radiolla ei ole valintaa Lähetys sallittu."), T("APRS-viestit radiolla on päällä, mutta mikään radio ei saa lähettää."), "#radioList");
    if (rx.kiss && rx.kiss.error) add("aprs", false, T("KISS-palvelin: {e}", {e: rx.kiss.error}), T("Portti voi olla toisen ohjelman käytössä; vaihda portti."));
  }
  if ((rxc.beacon || {}).enabled && st.beacon_error) add("aprs", false, T("Majakka: {e}", {e: st.beacon_error}), "", "#bcEnabled");
  for (const w of st.beacon_wait || []) add("aprs", null, bcnWaitText(w), T("Majakka lähtee itsestään, kun radio on taas APRS-taajuudella."), "#bcEnabled");
  if (st.gate_error) add("aprs", false, T("iGate: {e}", {e: st.gate_error}), "", "#igEnabled");
  // Winlink (Pat ja rigctld tulevat taustatarkistuksesta)
  const wc = c.winlink || {}, W = S.winlink || {};
  if (wc.enabled && W.running) {
    if (W.radio && W.radio.msg && !W.radio.applied) add("winlink", null, T("Radioyhteydet: {e}", {e: W.radio.msg}), "", "wl-radiocfg");
    if (W.gw && W.gw.error) add("winlink", false, T("Gateway-valvonta: {e}", {e: W.gw.error}), "", "dev-wlgw");
    if (wc.log_qso !== false && W.local && W.logged && !W.logged.file) add("winlink", null, T("Patin tapahtumalokia (eventlog.json) ei löytynyt tältä koneelta."),
      T("Radioyhteyksiä ei kirjata lokiin. Kirjaus toimii, kun Pat on samalla koneella."), "wl-cfg");
  }
  // lokit
  const L = S.log || {};
  for (const k of SVCS) { const x = L[k] || {}; if (x.enabled && x.ok === false) add("log", false, `${SVC_NAME[k]}: ${x.error || T("virhe")}`, T("Tarkista käyttäjätunnus tai avain."), "log-" + k); }
  if (L.pskr && L.pskr.enabled && L.pskr.ok === false) add("log", false, `PSK Reporter: ${L.pskr.error || ""}`, "", "log-pskr");
  const wj = c.wsjtx || {}, w = S.wsjtx || {};
  if (wj.enabled) {
    if (w.error) add("log", false, `WSJT-X: ${w.error}`, T("Portti voi olla toisen ohjelman käytössä."), "#wsjtxPort");
    else if (!w.active && upMin > 5) add("log", null, T("WSJT-X:stä ei tule viestejä. Tarkista WSJT-X:ssä File → Settings → Reporting: UDP Server {a}, portti {p}.",
      {a: wj.multicast || (wj.bind === "0.0.0.0" ? T("tämän koneen osoite") : wj.bind || "127.0.0.1"), p: wj.port || 2237}), "", "#wsjtxPort");
    else if (w.active) add("log", true, T("Yhteys toimii: {c}.", {c: (w.client || "WSJT-X") + (w.version ? " " + w.version : "")}));
  }
  // laitteet
  const gc = c.gps || {}, g = S.gps || {};
  if (gc.enabled) {
    if (gc.source === "serial" && !gc.port) add("dev", false, T("GPS: sarjaporttia ei ole valittu."), "", "#gpsPort");
    else if (g.error) add("dev", false, `GPS: ${g.error}`, "", gc.source === "serial" ? "#gpsPort" : "#gpsHost");
    else if (g.connected && !g.data) add("dev", false, T("Vastaanottimelta ei tule dataa: tarkista portti ja nopeus (automaattinen kokeilee tavallisimmat)."), "", "#gpsPort");
    else if (g.data && !(g.fix >= 2)) add("dev", null, T("Ei sijaintia: vastaanotin näkee {v} satelliittia. Vie GPS ulos tai ikkunan lähelle; kylmäkäynnistys voi kestää useita minuutteja.", {v: g.view ?? 0}), "", "#gpsEnabled");
    else if (g.fix >= 2) add("dev", true, T("Sijainti on kiinni: {l}.", {l: g.locator}));
  }
  for (const d of ((S.openspot || {}).devices || [])) {
    if (d.online) add("dev", true, T("{n}: yhteys toimii.", {n: d.name || d.host}));
    else if (upMin > 1) add("dev", false, T("{n}: ei yhteyttä{e}.", {n: d.name || d.host, e: d.error ? " – " + d.error : ""}), T("Tarkista, että laite on päällä ja samassa verkossa, ja sen osoite."), "tool-osp");
  }
  for (const r of (S.sdr || {}).sticks || []) {
    const [k, t] = sdrStatus(r);
    if (r.use !== "off" || (r.here && !r.open)) add("dev", k === "ok" ? true : k === "bad" ? false : null, `${T("SDR-tikku")} (${r.name}): ${t}`, "", "cfg-sdr");
  }
  // valvonta
  for (const [k, nm, go] of [["ais", T("Laivat (AIS)"), "#aisSource"], ["adsb", T("Lentokoneet (ADS-B)"), "#adsbSource"]]) {
    const cc = c[k] || {}, x = S[k] || {};
    if (!cc.enabled) continue;
    if (loc.lat == null) add("valv", false, `${nm}: ${T("Aseta kotisijainti Palvelut-välilehdellä.")}`, "", "#locText");
    else if (x.ok === false) add("valv", false, `${nm}: ${x.error || T("virhe")}`, "", go);
    else if (x.ok) add("valv", true, `${nm}: ${T("toimii")}`);
  }
  const ac = c.acars || {}, A = S.acars || {};
  if (ac.enabled) for (const x of (A.sources || [])) add("valv", x.error ? false : x.n ? true : null,
    `ACARS ${x.src}: ${x.error || (x.n ? T("{n} viestiä, viimeisin {a}", {n: x.n, a: ago(x.last)}) : T("odottaa viestejä"))}`,
    x.error ? T("Portti voi olla toisen ohjelman käytössä tai acars_router ei vastaa.") : x.n ? "" : T("Tarkista, että dekooderi lähettää viestit tämän koneen osoitteeseen ja porttiin."), "#acCfgLink");
  // palvelut ja syötteet
  const sv = S.services || {}, sc = c.services || {};
  const wcfg = sc.warnings || {}, tcfg = sc.traffic || {};
  const trfHome = (sv.location || {}).traffic_source, trfName = v => { const o = document.querySelector(`.svc[data-svc="traffic"] [data-k="source"] option[value="${v}"]`); return o ? o.textContent : v; };
  if (tcfg.enabled && trfHome && tcfg.source_by !== "user" && trfHome !== (tcfg.source || "digitraffic"))
    add("svc", null, T("Tieliikennetiedotteiden maa on {a}, mutta kotisijaintisi mukaan se olisi {b}.", {a: trfName(tcfg.source || "digitraffic"), b: trfName(trfHome)}), T("Vaihda maa kohdassa Palvelut → Tieliikennetiedotteet, jos haluat kotiseutusi tiedotteet."), "tab:palvelut");
  if ((sc.lightning || {}).enabled && loc.lat != null && (loc.lat < 53.5 || loc.lat > 71.5 || loc.lon < 4 || loc.lon > 32))
    add("svc", null, T("Salamahälytys kattaa vain Pohjoismaat ja Baltian – kotisijaintisi on alueen ulkopuolella, joten salamoita ei tule."), "", "tab:palvelut");
  if (wcfg.enabled && (wcfg.source || "fmi") === "fmi" && loc.lat != null && (loc.lat < 59.3 || loc.lat > 70.2 || loc.lon < 19 || loc.lon > 31.8))
    add("svc", null, T("Säävaroitusten lähde on Ilmatieteen laitos, mutta kotisijainti on Suomen ulkopuolella."),
      T(loc.lon < -50 ? "Valitse lähteeksi NWS / NOAA (Yhdysvallat) tai Environment Canada (Kanada)." : "Valitse lähteeksi MeteoAlarm ja oma maasi."), "tab:palvelut");
  for (const k of SVC) if ((sc[k] || {}).enabled && (sv[k] || {}).error) {
    const h = (svcSec(k) && svcSec(k).querySelector("h2")); const nm = h ? h.childNodes[0].textContent.replace(/^[^\p{L}]+/u, "").trim() : k;
    add("svc", null, `${nm}: ${sv[k].error}`, T("Usein tilapäinen verkkovirhe; ohjelma yrittää uudelleen."), "tab:palvelut");
  }
  for (const f of (m.feeds || [])) { const x = ((S.messaging || {}).feeds || {})[f.url]; if (f.enabled !== false && x && x.error) add("svc", null, `${f.name || f.url}: ${x.error}`, "", "msg-feeds"); }
  return out;
}
function radioFix(type) {      // radion yhteysvian korjausohje radion tyypin mukaan
  return type === "dw_audio" ? T("Tarkista äänikortin valinta ja että radio on kytketty.")
    : SERIAL_RTYPES.includes(type) ? T("Tarkista, että laite on päällä, kaapeli kiinni ja sarjaportti oikea.")
    : T("Tarkista, että ohjelma (esim. Direwolf) on käynnissä ja osoite ja portti ovat oikein.");
}
const radioCard = id => [...document.querySelectorAll("#radioList .radio")].find(x => x.dataset.id === id);
function docGo(g) {        // "tab:välilehti", "radio:id" = radion asetukset, muuten kenttä tai osio
  if (!g) return;
  if (g.startsWith("tab:")) showTab(g.slice(4));
  else if (g.startsWith("radio:")) {
    if (!radioCard(g.slice(6))) showTab("aprs");               // lista piirretään, kun välilehti avataan ensimmäisen kerran
    helpGo(radioCard(g.slice(6)) || $("radioList"));
  }
  else helpGoTarget(g);
}
async function doctorLoad(force) {
  if (docBusy) return; docBusy = true; $("btnDoc").disabled = true; $("docInfo").textContent = T("Tarkistetaan…");
  try { const j = await (await fetchT(DOC_URL + (force ? "?force=1" : ""), 15000)).json(); if (j.ok) { DOC_SYS = j.items; docAt = Date.now(); } }
  catch (e) { /* */ }
  docBusy = false; $("btnDoc").disabled = false; renderDoctor();
}
function renderDoctor() {
  if (!S || !S.config) return;
  let items = [];
  try { items = doctorItems(); } catch (e) { console.log(e); }
  items = [...(DOC_SYS || []).map(x => ({...x, t: T(x.t, x.p || {}), fix: x.fix ? T(x.fix, x.p || {}) : ""})), ...items];
  const bad = items.filter(x => x.ok === false).length, warn = items.filter(x => x.ok === null).length;
  const cnt = !DOC_SYS ? "" : bad || warn ? "· " + [bad ? T("{n} korjattavaa", {n: bad}) : "", warn ? T("{n} huomiota", {n: warn}) : ""].filter(Boolean).join(", ") : "· " + T("kaikki kunnossa");
  if ($("docCount").textContent !== cnt) { $("docCount").textContent = cnt; sgChips(); }
  const b = $("docBadge"); b.textContent = bad || ""; b.style.display = DOC_SYS && bad ? "" : "none";
  b.title = bad ? T("Asennuksen tarkistus: {n} korjattavaa", {n: bad}) : "";
  if (TAB !== "asetukset") return;
  $("docInfo").textContent = docBusy ? T("Tarkistetaan…") : docAt ? T("tarkistettu {a}", {a: ago(docAt / 1000)}) : "";
  const order = {false: 0, null: 1, true: 2};
  const h = DOC_AREAS.map(([a, nm]) => {
    const its = items.filter(x => x.area === a).sort((x, y) => order[x.ok] - order[y.ok]);
    if (!its.length) return "";
    return `<div class="docgrp">${esc(T(nm))}</div>` + its.map((x, i) => `<div class="docit"><span class="di ${x.ok === true ? "ok" : x.ok === false ? "bad" : "warn"}">${x.ok === true ? "✓" : x.ok === false ? "✕" : "!"}</span>
      <span class="dt">${esc(x.t)}${x.fix ? `<span class="dfix">${esc(x.fix)}</span>` : ""}</span>${x.go && x.ok !== true ? `<a href="#" data-docgo="${esc(x.go)}">${esc(T("Avaa asetus"))} →</a>` : ""}</div>`).join("");
  }).join("");
  if ($("docList").dataset.h !== h) { $("docList").innerHTML = h; $("docList").dataset.h = h; }
}
$("btnDoc").onclick = () => doctorLoad(true);
document.addEventListener("click", e => { const a = e.target.closest("[data-docgo]"); if (a) { e.preventDefault(); docGo(a.dataset.docgo); } });
setInterval(() => { if (S && S.config) doctorLoad(false); }, 600000);
setTimeout(() => doctorLoad(false), 20000);
// vianetsintä: tarkistukset ohjelman tilasta. ok: true = kunnossa, false = vika, null = huomio
function helpTopics() {
  const c = S.config || {}, m = c.messaging || {}, ma = (S.messaging || {}).aprs || {}, rx = S.aprsrx || {}, ig = (c.aprsrx || {}).igate || {};
  const st = S.station || {}, loc = c.services && c.services.location, radios = rx.radios || [], act = radios.filter(r => r.active && r.type !== "rig");
  const loginOk = !!m.login, isOk = ma.connected && ma.verified === true;
  const isItem = () => !m.enabled ? {ok: false, t: T("APRS-IS-lähetys on pois päältä."), go: "#mEnabled"}
    : !m.login ? {ok: false, t: T("APRS-IS-tunnus puuttuu."), go: "#mLogin"}
    : !ma.connected ? {ok: false, t: T("APRS-IS-yhteys ei ole auki: {e}", {e: ma.error || T("ei vielä yhdistetty")}), go: "#mServer"}
    : ma.verified !== true ? {ok: false, t: T("Passcode ei kelpaa – APRS-IS ei välitä lähetyksiä."), go: "#mPass"}
    : {ok: true, t: T("APRS-IS-yhteys auki ja passcode hyväksytty ({s}).", {s: ma.server || ""})};
  const radioItems = () => {
    const out = [];
    if (!rx.enabled) out.push({ok: false, t: T("Radioiden vastaanotto on pois päältä."), go: "#rxEnabled"});
    else if (!act.length) out.push({ok: false, t: T("Yhtään radiota ei ole lisätty tai otettu käyttöön."), go: "#radioList"});
    else for (const r of act) out.push(r.connected ? {ok: true, t: T("{n}: yhdistetty, {k} pakettia.", {n: r.name || r.id, k: r.count || 0})}
      : {ok: false, t: T("{n}: ei yhteyttä – {e}", {n: r.name || r.id, e: r.error || T("odottaa")}), go: "#radioList"});
    return out;
  };
  const locItem = () => loc && loc.lat != null ? {ok: true, t: T("Kotisijainti asetettu ({l}).", {l: loc.locator || loc.label || ""})}
    : {ok: false, t: T("Kotisijaintia ei ole asetettu."), go: "#locText"};
  return [
    {t: T("Viestit eivät tule radioon"), run: () => {
      const out = [isItem()];
      out.push((m.recipients || []).length ? {ok: true, t: T("Vastaanottajat: {r}", {r: m.recipients.join(", ")})}
        : {ok: false, t: T("Vastaanottajia ei ole asetettu (radiosi kutsu-SSID, esim. OH2ABC-7)."), go: "#mRecip"});
      out.push({ok: null, t: T("DMR-radioon viesti kulkee BrandMeisterin kautta: kytke sama kutsu-SSID radiosi DMR-ID:hen BM SelfCaren APRS-asetuksissa.")});
      out.push({ok: null, t: T("FM-radioon viesti kulkee iGaten kautta: lähistöllä pitää olla iGate, joka välittää viestejä radioon ja on kuullut radiosi äskettäin.")});
      return out; }},
    {t: T("APRS-kartalla ei näy asemia"), run: () => {
      const out = radioItems();
      if (rx.enabled && act.some(r => r.connected) && !(rx.count > 0)) out.push({ok: null, t: T("Radio on yhdistetty, mutta paketteja ei ole vielä kuultu: tarkista taajuus (esim. 144,800 MHz) ja äänitaso.")});
      out.push(locItem());
      return out; }},
    {t: T("Radio ei lähetä"), run: () => {
      const out = radioItems();
      out.push(rx.can_tx ? {ok: true, t: T("Lähetykseen sallittu radio on yhdistetty.")}
        : {ok: false, t: T("Yhdelläkään yhdistetyllä radiolla ei ole valintaa Lähetys sallittu."), go: "#radioList"});
      out.push(m.rf_tx ? {ok: true, t: T("APRS-viestit radiolla on sallittu.")} : {ok: null, t: T("APRS-viestien lähetys radiolla on pois päältä (vain APRS-IS)."), go: "aprs-g-msg"});
      if (st.beacon_error) out.push({ok: false, t: T("Majakka: {e}", {e: st.beacon_error}), go: "#bcEnabled"});
      for (const w of st.beacon_wait || []) out.push({ok: null, t: bcnWaitText(w), go: "#bcEnabled"});
      return out; }},
    {t: T("iGate ei välitä"), run: () => {
      const out = [];
      if (!ig.enabled && !ig.is_rf) out.push({ok: false, t: T("iGate on pois päältä."), go: "#igEnabled"});
      out.push(isItem());
      out.push(...radioItems());
      if (st.gate_error) out.push({ok: false, t: st.gate_error, go: "#igEnabled"});
      if (st.is_rf_error) out.push({ok: false, t: T("Verkko → radio: {e}", {e: st.is_rf_error}), go: "#igIsRf"});
      if (ig.enabled) out.push({ok: null, t: T("Radio → verkko: välitetty {n} pakettia, ohitettu {k}", {n: st.gated || 0, k: st.skipped || 0})});
      if (st.rejected) out.push({ok: null, t: T("Hylätty {n} pakettia (ei radioamatöörikutsu tai rajattu)", {n: st.rejected}), go: "#igState"});
      return out; }},
    {t: T("Hälytykset eivät tule"), run: () => {
      const sv = c.services || {}, on = ["lightning", "warnings", "space", "aurora", "radiation", "traffic", "satellites"].filter(k => sv[k] && sv[k].enabled);
      const out = [locItem()];
      out.push(on.length ? {ok: true, t: T("Käytössä olevia palveluja: {n}.", {n: on.length})} : {ok: false, t: T("Yhtään hälytyspalvelua ei ole otettu käyttöön (Palvelut-välilehti)."), go: "#locText"});
      const perm = typeof Notification === "undefined" ? "unsupported" : Notification.permission;
      out.push(perm === "granted" ? {ok: true, t: T("Työpöytäilmoitukset sallittu.")}
        : perm === "denied" ? {ok: false, t: T("Työpöytäilmoitukset on estetty selaimen asetuksista.")}
        : {ok: null, t: T("Työpöytäilmoituksia ei ole vielä sallittu – salli ne, kun selain kysyy.")});
      out.push({ok: null, t: T("Puhelimeen ja tablettiin: Ohjelma → Ilmoitukset puhelimeen ja tablettiin."), go: "cfg-push"});
      return out; }},
    {t: T("WSJT-X:n yhteydet eivät tule lokiin"), run: () => {
      const wc = c.wsjtx || {}, w = S.wsjtx || {}, out = [];
      if (!wc.enabled) return [{ok: false, t: T("WSJT-X-liitäntä ei ole päällä: laita Kuuntele WSJT-X:ää / JTDX:ää päälle."), go: "#wsjtxOn"}];
      if (wc.log === false) out.push({ok: false, t: T("Kirjaa yhteydet lokiin ei ole päällä."), go: "#wsjtxLog"});
      if (w.error) return [...out, {ok: false, t: w.error, go: "#wsjtxPort"}];
      out.push(w.listening ? {ok: true, t: T("Ohjelma kuuntelee UDP-porttia {p}.", {p: wc.port || 2237})} : {ok: null, t: T("Avataan porttia…")});
      if (!w.active) out.push({ok: false, t: T("WSJT-X:stä ei tule viestejä. Tarkista WSJT-X:ssä File → Settings → Reporting: UDP Server {a}, portti {p}.",
        {a: wc.multicast || (wc.bind === "0.0.0.0" ? T("tämän koneen osoite") : wc.bind || "127.0.0.1"), p: wc.port || 2237}), go: "#wsjtxPort"});
      else out.push({ok: true, t: T("Yhteys toimii: {c}.", {c: (w.client || "WSJT-X") + (w.version ? " " + w.version : "")})});
      if (w.skipped) out.push({ok: false, t: T("{n} yhteyttä hylättiin (esim. virheellinen kutsu tai aika) – katso loki.", {n: w.skipped})});
      out.push({ok: null, t: T("Yhteys kirjataan, kun painat WSJT-X:ssä Log QSO -ikkunassa OK. Sama yhteys (kutsu, bandi, alku ±2 min) kirjataan vain kerran.")});
      if (!(S.log && S.log.my_call)) out.push({ok: false, t: T("Oma kutsu puuttuu (Lokit → Asetukset)"), go: "#logMyCall"});
      return out; }},
    {t: T("GPS ei anna sijaintia"), run: () => {
      const gc = c.gps || {}, g = S.gps || {}, out = [];
      if (!gc.enabled) return [{ok: false, t: T("GPS-vastaanotin ei ole käytössä: laita Käytä GPS-vastaanotinta päälle."), go: "#gpsEnabled"}];
      out.push({ok: true, t: T("GPS-vastaanotin on käytössä.")});
      if (gc.source === "serial" && !gc.port) return [...out, {ok: false, t: T("Sarjaporttia ei ole valittu: valitse GPS-tikun portti (Windows COM-portti, Linux /dev/ttyACM0 tai ttyUSB0, Mac /dev/cu.usbmodem…)."), go: "#gpsPort"}];
      if (g.error) out.push({ok: false, t: g.error, go: gc.source === "serial" ? "#gpsPort" : "#gpsHost"});
      else if (!g.connected) out.push({ok: null, t: T("Yhdistetään vastaanottimeen…")});
      else out.push({ok: true, t: gc.source === "serial" ? T("Portti on auki ({b} bit/s).", {b: g.baud || "–"}) : T("Yhteys on auki.")});
      if (g.connected) out.push(g.data ? {ok: true, t: T("NMEA-dataa tulee ({n} lausetta).", {n: g.lines || 0})}
        : {ok: false, t: T("Vastaanottimelta ei tule dataa: tarkista portti ja nopeus (automaattinen kokeilee tavallisimmat).")});
      if (g.data) out.push(g.fix >= 2 ? {ok: true, t: T("Sijainti on kiinni: {l}.", {l: g.locator})}
        : {ok: false, t: T("Ei sijaintia: vastaanotin näkee {v} satelliittia. Vie GPS ulos tai ikkunan lähelle; kylmäkäynnistys voi kestää useita minuutteja.", {v: g.view ?? 0})});
      const b = (c.aprsrx || {}).beacon || {};
      if (b.pos_source === "gps") out.push({ok: null, t: T("Majakka käyttää GPS-sijaintia eikä lähde, ennen kuin sijainti on kiinni.")});
      if (gc.source === "serial") out.push({ok: null, t: T("Vain yksi ohjelma voi käyttää sarjaporttia kerrallaan. Jos GPS:ää käyttää myös toinen ohjelma, valitse lähteeksi gpsd (Linux, Mac).")});
      return out; }},
    {t: T("Kartta ei näy ilman verkkoa"), run: () => {
      const M = S.maps || {}, inst = M.installed || [], areas = inst.filter(x => x.id !== "world");
      const out = [c.map_base === "offline" ? {ok: true, t: T("Karttojen pohjana on ladattu kartta.")}
        : {ok: false, t: T("Karttojen pohjana on verkkokartta, joka ei toimi ilman verkkoa: valitse Ladattu kartta."), go: "#mapBase"}];
      out.push(M.ready ? {ok: true, t: T("Koko maailman karkea kartta on ladattu.")}
        : {ok: false, t: T("Koko maailman karttaa ei ole ladattu: hae karttaluettelo ja lataa kartta, kun verkko on käytössä."), go: "#omRefresh"});
      out.push(areas.length ? {ok: true, t: T("Tarkkoja karttoja ladattu: {n}.", {n: areas.map(x => omName(x.id.slice(0, 2)) + (x.id.length > 2 ? " (" + x.id + ")" : "")).join(", ")})}
        : {ok: false, t: T("Yhtään maata ei ole ladattu: ilman verkkoa näkyy vain karkea maailmankartta."), go: "#omSearch"});
      if (loc && loc.lat != null && areas.length) {
        const inside = areas.some(x => x.bbox && loc.lon >= x.bbox[0] && loc.lat >= x.bbox[1] && loc.lon <= x.bbox[2] && loc.lat <= x.bbox[3]);
        out.push(inside ? {ok: true, t: T("Kotisijainti on ladatun kartan alueella.")}
          : {ok: null, t: T("Kotisijainti ei ole ladatun kartan alueella – lataa kartta alueelle, jossa liikut."), go: "#omSearch"});
      }
      const upd = (M.available || []).filter(x => x.update).length;
      if (upd) out.push({ok: null, t: T("Päivitys saatavilla {n} kartalle.", {n: upd}), go: "#omList"});
      out.push({ok: null, t: T("Ilman verkkoa toimivat APRS-kartta ja Radiosää ladatulla pohjalla, radiolla kuullut asemat, oma majakka ja loki. Verkkoa tarvitsevat APRS-IS, BrandMeister, PSKReporter ja RBN, aktivoinnit, lentokoneet verkosta ja hälytyspalvelut.")});
      out.push({ok: null, t: T("Kentälle: lataa kartat kotona, valitse pohjaksi Ladattu kartta ja tarkista ennen lähtöä, että radio on yhdistetty. Lähiverkon puhelin tai tabletti näkee saman kartan ilman verkkoyhteyttä.")});
      return out; }},
    {t: T("BrandMeister-liikennettä ei näy"), run: () => {
      const s = S.status || {};
      return [s.connected ? {ok: true, t: T("Yhteys BrandMeisteriin auki.")} : {ok: false, t: T("Ei yhteyttä BrandMeisteriin: {e}", {e: s.error || T("yhdistetään")})},
        (c.talkgroups || []).length ? {ok: true, t: T("Seurattavat puheryhmät: {g}", {g: c.talkgroups.join(", ")})}
          : {ok: false, t: T("Seurattavia puheryhmiä ei ole asetettu."), go: "#tgInput"},
        {ok: null, t: T("Lyhyet painallukset voivat olla piilotettuina asetuksella Älä huomioi lyhyitä painalluksia."), go: "bm-settings"}]; }},
    {t: T("Laivoja tai lentokoneita ei näy"), run: () => {
      const a = S.ais || {}, b = S.adsb || {}, out = [locItem()];
      out.push(!a.enabled ? {ok: null, t: T("Laivat (AIS) eivät ole käytössä."), go: "#aisSource"} : a.error ? {ok: false, t: T("Laivat: {e}", {e: a.error}), go: "#aisSource"} : {ok: true, t: T("Laivat: {n} kpl.", {n: a.count || 0})});
      out.push(!b.enabled ? {ok: null, t: T("Lentokoneet (ADS-B) eivät ole käytössä."), go: "#adsbSource"} : b.error ? {ok: false, t: T("Lentokoneet: {e}", {e: b.error}), go: "#adsbSource"} : {ok: true, t: T("Lentokoneet: {n} kpl.", {n: b.count || 0})});
      out.push({ok: null, t: T("Kartalla tasot valitaan oikean yläkulman tasovalinnasta.")});
      return out; }},
    {t: T("Winlink-posti ei kulje"), run: () => {
      const w = S.winlink || {};
      return [w.found ? {ok: true, t: T("Pat löytyi ({v}).", {v: w.version || ""})} : {ok: false, t: T("Pat-ohjelmaa ei löydy tältä koneelta (getpat.io)."), go: "#wlEnabled"},
        w.running ? {ok: true, t: T("Pat käynnissä.")} : {ok: false, t: T("Pat ei ole käynnissä."), go: "wl-status"},
        w.mycall ? {ok: true, t: T("Pat-kutsu: {c}", {c: w.mycall})} : {ok: false, t: T("Patin asetuksista puuttuu kutsu."), go: "wl-status"},
        w.error ? {ok: false, t: w.error, go: "wl-status"} : {ok: null, t: T("Viimeisin haku: {r}", {r: w.last_result || T("ei vielä")})}]; }},
    {t: T("Lähiverkon laite ei saa yhteyttä"), run: () => [
      {ok: null, t: T("Kytke Selainkäyttö lähiverkossa päälle ja aseta salasana; avaa listan osoite laitteen selaimessa."), go: "cfg-lan"},
      {ok: null, t: T("Windowsissa verkkoprofiilin pitää olla Yksityinen ja portti sallittu palomuurissa (painike asetuksissa)."), go: "cfg-lan"},
      {ok: null, t: T("Vierasverkko tai reitittimen AP-eristys estää laitteita näkemästä toisiaan.")}]},
    {t: T("Päivitys ei onnistu"), run: () => {
      const u = S.update || {};
      return [u.error ? {ok: false, t: u.error, go: "cfg-update"} : {ok: true, t: T("Päivitystarkistus kunnossa ({t}).", {t: u.checked ? ago(u.checked) : T("ei vielä")})},
        {ok: null, t: T("Nykyinen versio: {v}", {v: S.version || ""}), go: "cfg-update"}]; }},
  ];
}
let helpTopic = -1;
function helpRenderTopics() {
  const tops = helpTopics();
  $("helpTopics").innerHTML = tops.map((x, i) => `<button data-i="${i}" class="${i === helpTopic ? "on" : ""}">${esc(x.t)}</button>`).join("");
  $("helpTopics").querySelectorAll("button").forEach(b => b.onclick = () => { helpTopic = +b.dataset.i; helpRenderTopics(); });
  if (helpTopic < 0 || !tops[helpTopic]) { $("helpDiag").innerHTML = ""; return; }
  let items;
  try { items = tops[helpTopic].run(); } catch (e) { items = [{ok: null, t: String(e)}]; }
  $("helpDiag").innerHTML = `<ul class="diag">` + items.map((x, i) => `<li><span class="ic">${x.ok === true ? "✅" : x.ok === false ? "❌" : "ℹ️"}</span>`
    + `<span>${esc(String(x.t || "").length > 260 ? String(x.t).slice(0, 257) + "…" : x.t)}</span>${x.go ? ` <a href="#" data-i="${i}">${esc(T("Avaa asetus"))}</a>` : ""}</li>`).join("") + "</ul>";
  $("helpDiag").querySelectorAll("a[data-i]").forEach(a => a.onclick = e => { e.preventDefault(); helpGoTarget(items[+a.dataset.i].go); });
}
function helpOpen(q) {
  helpBuild();
  $("helpBg").classList.add("open");
  if (q != null) $("helpQ").value = q;
  helpRenderResults(); helpRenderTopics();
  setTimeout(() => $("helpQ").focus(), 30);
}
$("helpBtn").onclick = () => helpOpen();
$("tabMenuHelp").onclick = () => { tabMenu(false); helpOpen(); };
$("helpClose").onclick = () => $("helpBg").classList.remove("open");
$("helpQ").addEventListener("input", helpRenderResults);
$("helpQ").addEventListener("keydown", e => { if (e.key === "ArrowDown") { const f = $("helpRes").querySelector("li[data-i]"); if (f) { e.preventDefault(); f.focus(); } } });
$("helpRes").addEventListener("keydown", e => {
  const li = document.activeElement; if (!li || !li.matches("li[data-i]")) return;
  if (e.key === "ArrowDown" && li.nextElementSibling) { e.preventDefault(); li.nextElementSibling.focus(); }
  if (e.key === "ArrowUp") { e.preventDefault(); (li.previousElementSibling || $("helpQ")).focus(); }
});
document.addEventListener("keydown", e => { if (e.key === "Escape" && $("helpBg").classList.contains("open")) $("helpBg").classList.remove("open"); });
document.addEventListener("keydown", e => {
  if (e.key !== "?" || e.ctrlKey || e.metaKey || e.altKey) return;
  const a = document.activeElement;
  if (a && (a.matches("input, textarea, select, [contenteditable]"))) return;
  if (document.querySelector(".modal-bg.open")) return;
  e.preventDefault(); helpOpen();
});
function aboutLine() {
  const y = (S.date || "").slice(0, 4) || new Date().getFullYear();
  $("aboutLine").innerHTML = `<b>Monitor for Amateur Radio</b> ${esc(S.version || "")}, ${esc(T("tekijä"))} OH2BEA (${esc(y)})`;
}
let fbInfo = null;
function fbZipHref() {
  const q = new URLSearchParams({logs: $("fbLogs").checked ? "1" : "0", call: $("fbCall").value, message: $("fbMsg").value.slice(0, 2000)});
  return "/api/feedback/bundle?" + q.toString();
}
async function fbRefresh() {
  try {
    fbInfo = await (await fetch("/api/feedback/info?logs=" + ($("fbLogs").checked ? "1" : "0"))).json();
    const kb = Math.max(1, Math.round(fbInfo.size / 1024));
    $("fbZip").textContent = `monitor-support-${(($("fbCall").value || fbInfo.call || "anon").toUpperCase())}.zip`;
    $("fbZip").title = T("Sisältö: {f}", {f: fbInfo.files.join(", ")});
    $("fbSize").textContent = `${kb} ${T("kt")} · ${fbInfo.files.length} ${T("tiedostoa")}`;
    if (!fbInfo.enabled) $("fbErr").textContent = T("Palautteen lähetys ei ole vielä käytössä – tallenna paketti ja lähetä se itse.");
  } catch (e) { $("fbErr").textContent = String(e); }
}
$("btnFb").onclick = async () => {
  $("fbErr").textContent = ""; $("fbSend").disabled = false;
  $("fbBg").classList.add("open");
  await fbRefresh();
  if (!$("fbCall").value) $("fbCall").value = (fbInfo && fbInfo.call) || "";
  $("fbMsg").focus();
};
const fbClose = () => $("fbBg").classList.remove("open");
$("fbClose").onclick = fbClose; $("fbCancel").onclick = fbClose;
$("fbBg").addEventListener("click", e => { if (e.target === $("fbBg")) fbClose(); });
$("fbLogs").onchange = fbRefresh;
$("fbCall").oninput = () => { $("fbZip").textContent = `monitor-support-${($("fbCall").value || "anon").toUpperCase()}.zip`; };
$("fbZip").onclick = e => { e.preventDefault(); if (desk()) desk().save_file(fbZipHref()); else window.location.href = fbZipHref(); };
$("fbSend").onclick = async () => {
  const msg = $("fbMsg").value.trim();
  if (!msg) { $("fbErr").textContent = T("Kirjoita viesti"); $("fbMsg").focus(); return; }
  $("fbSend").disabled = true; $("fbErr").innerHTML = `<span class="muted">${esc(T("Lähetetään…"))}</span>`;
  try {
    const r = await fetch("/api/feedback/send", {method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({message: msg, call: $("fbCall").value, email: $("fbMail").value, logs: $("fbLogs").checked})});
    const j = await r.json();
    if (j.ok) { $("fbMsg").value = ""; fbClose(); { const d = document.createElement("div"); d.className = "toast"; d.innerHTML = `<b>${esc(T("Palaute lähetetty – kiitos!"))}</b>`;
      d.onclick = () => d.remove(); $("toasts").appendChild(d); setTimeout(() => d.remove(), 6000); } }
    else { $("fbErr").textContent = j.error; $("fbSend").disabled = false; }
  } catch (e) { $("fbErr").textContent = String(e); $("fbSend").disabled = false; }
};
