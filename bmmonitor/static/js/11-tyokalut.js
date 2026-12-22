// ---------------- oma ikkuna (pywebview) ----------------
function desk() { return (S && S.ui && S.ui.window && window.pywebview && window.pywebview.api) || null; }
function fillUi() {
  const u = (S && S.ui) || {};
  $("uiRow").style.display = u.available ? "" : "none";
  $("uiSel").value = S.config.ui || "window";
  $("uiBrowserFld").style.display = desk() ? "" : "none";
  $("quitHint").textContent = T(u.window ? "Ikkunan sulkeminen jättää ohjelman taustalle (kuvake ilmaisinalueella tai valikkorivillä). Tämä painike sulkee ohjelman kokonaan."
    : "Sulkee taustalla toimivan ohjelman. Ohjelman voi avata uudelleen käynnistämällä sen; jos se on jo käynnissä, käynnistys avaa vain tämän sivun.");
}
// Omassa ikkunassa: ulkoiset linkit oletusselaimeen ja paikallisen palvelimen latauslinkit tallennusikkunan kautta.
document.addEventListener("click", e => {
  const a = e.target.closest("a[href]"); const d = desk();
  if (!a || !d) return;
  const href = a.getAttribute("href") || "";
  if (/^https?:\/\//i.test(href) && !href.startsWith(location.origin)) { e.preventDefault(); d.open_url(href); }
  else if (href.startsWith("/api/") && /export|zip/.test(href)) { e.preventDefault(); d.save_file(href); }
}, true);
// ---------------- asetusten varmuuskopio ----------------
let bkData = null;
$("btnBkExport").onclick = () => { const h = "/api/config/export"; if (desk()) desk().save_file(h); else window.location.href = h; };
$("btnBkImport").onclick = () => { $("bkFile").value = ""; $("bkFile").click(); };
$("bkFile").onchange = async () => {
  const f = $("bkFile").files[0]; $("bkErr").textContent = ""; $("bkPreview").style.display = "none"; bkData = null;
  if (!f) return;
  try {
    const d = JSON.parse(await f.text());
    if (!d || d.kind !== "settings-backup" || typeof d.config !== "object") throw new Error(T("Tiedosto ei ole tämän ohjelman asetusten varmuuskopio."));
    bkData = d;
    const c = d.config, call = (c.devices && c.devices.my_call) || (c.messaging && c.messaging.my_call) || "–";
    const when = d.created ? new Date(d.created * 1000).toLocaleString(LOC()) : "–";
    $("bkInfo").innerHTML = `<b>${esc(f.name)}</b><br>` + esc(T("Ohjelman versio {v}, tallennettu {t}, kutsutunnus {c}, {n} asetusosiota.",
      {v: d.version || "?", t: when, c: call, n: Object.keys(c).length}));
    $("bkPreview").style.display = "";
  } catch (e) { $("bkErr").textContent = (e instanceof SyntaxError) ? T("Tiedosto ei ole tämän ohjelman asetusten varmuuskopio.") : e.message; }
};
$("btnBkCancel").onclick = () => { bkData = null; $("bkPreview").style.display = "none"; };
$("btnBkRestore").onclick = async () => {
  if (!bkData) return;
  $("btnBkRestore").disabled = true; $("bkErr").textContent = "";
  try {
    const r = await (await fetch("/api/config/restore", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(bkData)})).json();
    if (!r.ok) throw new Error(r.error || "?");
    const bad = (r.failed || []).map(x => `${x.key}: ${x.error}`).join("; ");
    $("bkInfo").textContent = T("Asetukset palautettu.") + (bad ? " " + T("Osa asetuksista ohitettiin: {x}", {x: bad}) : "");
    setTimeout(() => location.reload(), bad ? 6000 : 1200);
  } catch (e) { $("bkErr").textContent = e.message; $("btnBkRestore").disabled = false; }
};
// ---------------- Työkalut: toistimet ja majakat (SRAL), lokaattorilaskin, muuntimet ----------------
let REP = {items: [], updated: 0, error: null}, repAt = 0, repBusy = null;
async function repLoad(refresh) {
  if (repBusy) return repBusy;
  repBusy = (async () => {
    try { const j = await (await fetchT("/api/tools/stations" + (refresh ? "?refresh=1" : ""), 90000)).json(); if (j.ok) { REP = j; repAt = Date.now(); } }
    catch (e) { REP = {...REP, error: REP.error || String(e && e.message || e)}; repAt = Date.now() - 6 * 3600e3 + 300e3; }
    return REP;
  })();
  try { return await repBusy; } finally { repBusy = null; }
}
async function repEnsure() { if (!repAt || Date.now() - repAt > 6 * 3600e3) await repLoad(false); return REP; }
const REP_TYPES = {rep: "Puhetoistin", beacon: "Majakka", digi: "APRS-digi", atv: "ATV-toistin", data: "Dataverkko"};
const REP_COL = {rep: "#1e88e5", beacon: "#e65100", digi: "#43a047", atv: "#8e24aa", data: "#607d8b"};
function repNum(v, min, max) { return Number(v).toLocaleString(LOC(), {minimumFractionDigits: min, maximumFractionDigits: max}); }
function repMhz(f) { return f == null ? "" : repNum(f, 3, 4); }
function repShift(r) { return r.shift ? (r.shift > 0 ? "+" : "−") + repNum(Math.abs(r.shift), 1, 3) : ""; }
function repAccess(r) { return (r.access || []).map(a => a === "open" ? T("avoin") : a).join(", "); }
function repModes(r) { return (r.modes || []).map(m => m === "DSTAR" ? "D-STAR" : m).join(" / "); }
function repUrl(r) { return `https://automatic.sral.fi/station/${Math.max(0, parseInt(r.id, 10) || 0)}`; }
function repIcon(r, big) {
  const c = REP_COL[r.type] || REP_COL.data, px = big ? 26 : 18, g = {rep: "R", beacon: "B", digi: "D", atv: "T", data: "N"}[r.type] || "?";
  return L.divIcon({className: "stamark", iconSize: [px, px], iconAnchor: [px / 2, px / 2],
    html: `<svg width="${px}" height="${px}" viewBox="0 0 20 20"><rect x="2" y="2" width="16" height="16" rx="4" fill="${c}"${r.status !== "QRV" ? ' fill-opacity=".45"' : ""} stroke="${col("--bg")}" stroke-width="1.5"/>`
      + `<text x="10" y="14.5" text-anchor="middle" font-size="11" font-weight="700" fill="#fff" font-family="system-ui,sans-serif">${g}</text></svg>`});
}
// DMR-toistimien BrandMeister-tila (SRALin välittämä BM Suomen laitelista) ja viimeisin liikenne seuratuissa puheryhmissä
let BMS = {known: false, items: {}}, bmsAt = 0, bmsBusy = false;
async function bmsLoad(force) {
  if (bmsBusy || (!force && Date.now() - bmsAt < 60000)) return;
  bmsBusy = true;
  try { const j = await (await fetchT("/api/tools/bm", 60000)).json(); if (j.ok) BMS = j; } catch (e) { /* tila jää ennalleen */ }
  bmsAt = Date.now(); bmsBusy = false;
}
function isDmrRep(r) { return r.type === "rep" && (r.modes || []).includes("DMR"); }
function bmTip(r) {
  const b = BMS.items[r.id];
  if (!b) return T("Ei yhteydessä BrandMeisteriin juuri nyt (BrandMeister Suomen laitelista).");
  const l = b.last;
  return T("Yhteydessä BrandMeisteriin, laite {id}.", {id: b.id}) + " " + (l ? T("Viimeisin liikenne seuratuissa puheryhmissä: TG {tg}, {call}, {a}.", {tg: l.tg, call: l.call || "?", a: l.active ? T("nyt") : ago(l.t)})
    : T("Ei liikennettä seuratuissa puheryhmissä tämän laitteen kautta."));
}
function bmBadge(r, long) {
  if (!isDmrRep(r) || !BMS.known) return "";
  const b = BMS.items[r.id], tip = esc(bmTip(r));
  if (!b) return `<span class="bmb off" title="${tip}">BM –</span>`;
  const l = b.last;
  return `<span class="bmb on" title="${tip}">● BM</span>` + (l ? (l.active ? ` <span class="livebadge">TG ${esc(l.tg)}</span>`
    : ` <span class="muted">${long ? esc(T("TG {tg} {a}", {tg: l.tg, a: ago(l.t)})) : esc(bmAgo(l.t))}</span>`) : "");
}
function bmAgo(t) {      // lyhyt: 5 min / 3 h / 2 pv
  const s = Math.max(0, now() - t);
  return s < 3600 ? Math.max(1, Math.round(s / 60)) + " min" : s < 86400 ? Math.round(s / 3600) + " h" : Math.round(s / 86400) + " " + T("pv");
}
function repPopup(r, from) {
  const rows = [`<b>${esc(r.call)}</b> ${esc(r.name)}${r.status !== "QRV" ? ` <span class="bad">${esc(r.status)}</span>` : ""}`,
    `<span class="muted">${esc(T(REP_TYPES[r.type] || "Muu"))}${r.band ? " · " + esc(r.band) : ""}${r.channel ? " · " + esc(r.channel) : ""}</span>`];
  if (r.freq) rows.push(`${esc(T("Lähetys"))} <b>${esc(repMhz(r.freq))} MHz</b>${r.shift ? ` · ${esc(T("siirto"))} ${esc(repShift(r))} MHz (${esc(T("sisään"))} ${esc(repMhz(r.freq + r.shift))})` : ""}`);
  const m = [repModes(r), repAccess(r)].filter(Boolean).join(" · "); if (m) rows.push(esc(m));
  if (r.networks && r.networks.length) rows.push(esc(T("Verkko: {x}", {x: r.networks.join(", ")})));
  if (isDmrRep(r) && BMS.known) rows.push(bmBadge(r, true) + `<br><span class="muted">${esc(bmTip(r))}</span>`);
  const tech = [r.power ? r.power + " W" : "", r.asl != null ? T("{n} m mpy", {n: r.asl}) : "", r.agl != null ? T("{n} m maasta", {n: r.agl}) : "", r.loc].filter(Boolean);
  if (tech.length) rows.push(`<span class="muted">${esc(tech.join(" · "))}</span>`);
  if (r.remarks) rows.push(`<span class="muted">${esc(r.remarks.slice(0, 300))}</span>`);
  if (from) rows.push(esc(distBear(from, [r.lat, r.lon])));
  rows.push(`<a href="${esc(repUrl(r))}" target="_blank" rel="noopener">automatic.sral.fi ↗</a> · <a href="#" data-los="${+r.id}">${esc(T("Näköyhteys"))}</a>`);
  return `<div style="max-width:320px">${rows.join("<br>")}</div>`;
}
const TR_KEY = "bmm.tools.rep";
let trMap = null, trLayer = null, trHome = null, trFitKey = "", trSel = null;
function trPrefs() { try { return JSON.parse(localStorage.getItem(TR_KEY) || "{}") || {}; } catch (e) { return {}; } }
function trSave() {
  const p = {}; ["trType", "trBand", "trMode", "trKm", "trFrom"].forEach(id => { p[id] = $(id).value; }); p.trQrv = $("trQrv").checked;
  try { localStorage.setItem(TR_KEY, JSON.stringify(p)); } catch (e) { /* */ }
}
function trFrom() { return $("trFrom").value === "gps" ? (gpsPos() || covHome()) : (covHome() || gpsPos()); }
function trFiltered() {
  const ty = $("trType").value, band = $("trBand").value, mode = $("trMode").value, km = +$("trKm").value, qrv = $("trQrv").checked;
  const q = carNorm($("trQ").value), from = trFrom();
  return (REP.items || []).filter(r => (!ty || r.type === ty) && (!band || r.band === band) && (!mode || (r.modes || []).includes(mode))
      && (!qrv || r.status === "QRV") && (!q || carNorm([r.call, r.name, r.city, r.loc, (r.networks || []).join(" "), r.remarks].join(" ")).includes(q)))
    .map(r => ({...r, km: from ? kmFrom(from, r.lat, r.lon) : null}))
    .filter(r => !km || r.km == null || r.km <= km)
    .sort((a, b) => (a.km == null ? 1e9 : a.km) - (b.km == null ? 1e9 : b.km) || a.call.localeCompare(b.call));
}
function trFill() {      // bandi- ja moodivalikot luettelosta
  const p = trPrefs();
  const fillSel = (id, vals, label) => {
    const el = $(id), cur = el.dataset.init ? el.value : (p[id] || "");
    el.innerHTML = `<option value="">${esc(T(label))}</option>` + vals.map(v => `<option value="${esc(v)}">${esc(v === "DSTAR" ? "D-STAR" : v)}</option>`).join("");
    el.value = vals.includes(cur) ? cur : ""; el.dataset.init = "1";
  };
  const bands = [...new Set((REP.items || []).map(r => r.band).filter(Boolean))].sort((a, b) => parseFloat(a) - parseFloat(b) || a.localeCompare(b));
  const modes = [...new Set((REP.items || []).flatMap(r => r.modes || []))].sort();
  fillSel("trBand", bands, "Kaikki bandit"); fillSel("trMode", modes, "Kaikki moodit");
}
function trInit() {
  if (trMap) { setTimeout(() => trMap.invalidateSize(), 60); return; }
  const p = trPrefs();
  if (p.trType != null) $("trType").value = p.trType;
  if (p.trKm != null) $("trKm").value = p.trKm;
  if (p.trFrom) $("trFrom").value = p.trFrom;
  if (p.trQrv != null) $("trQrv").checked = !!p.trQrv;
  trMap = L.map("trMap", {zoomSnap: 0.5, worldCopyJump: true}).setView(covHome() || [63, 25.5], covHome() ? 8 : 5);
  baseRegister("tools", trMap, {minZoom: 3, maxZoom: 18});
  trLayer = L.layerGroup().addTo(trMap);
  ["trType", "trBand", "trMode", "trKm", "trFrom", "trQrv"].forEach(id => $(id).addEventListener("change", () => { trSave(); trRender(); }));
  $("trQ").addEventListener("input", () => trRender());
  $("trRefresh").onclick = async () => { $("trRefresh").disabled = true; trStateTxt(T("Haetaan luetteloa…"));
    await repLoad(true); $("trRefresh").disabled = false; trFill(); trRender(); };
  $("trBody").addEventListener("click", e => { const tr = e.target.closest("tr[data-rid]"); if (tr) trShow(+tr.dataset.rid); });
  setTimeout(() => trMap.invalidateSize(), 60);
}
function trShow(id) {
  trSel = id;
  const mk = trLayer.getLayers().find(l => l._rid === id); if (!mk) return;
  trMap.setView(mk.getLatLng(), Math.max(trMap.getZoom(), 11)); mk.openPopup();
  document.querySelectorAll("#trBody tr").forEach(r => r.classList.toggle("sel", +r.dataset.rid === id));
}
function homeInfo() {      // Työkalut: mistä etäisyydet lasketaan ja mistä kotisijaintia muutetaan
  const l = S && S.config && S.config.services && S.config.services.location, h = covHome();
  return h ? esc(T("Kotisijainti: {x}", {x: [l && l.label, llToLoc(h[0], h[1], 6)].filter(Boolean).join(" · ")})) + ` · <a href="#" data-goloc>${esc(T("Muuta"))}</a>`
    : `<span class="warn">${esc(T("Kotisijaintia ei ole asetettu."))}</span> <a href="#" data-goloc>${esc(T("Aseta kotisijainti"))}</a>`;
}
function trStateTxt(extra) {
  const n = (REP.items || []).length;
  $("trHome").innerHTML = homeInfo();
  $("trState").innerHTML = (extra ? `<b>${esc(extra)}</b> · ` : "") + (REP.error ? `<span class="bad">${esc(T("Haku epäonnistui: {e}", {e: REP.error}))}</span> · ` : "")
    + esc(T("{n} asemaa", {n})) + (REP.updated ? " · " + esc(T("luettelo haettu {a}", {a: ago(REP.updated)})) : "")
    + ` · ${esc(T("Lähde"))}: <a href="https://automatic.sral.fi/" target="_blank" rel="noopener">automatic.sral.fi</a> (SRAL)`;
}
function trRender() {
  if (!trMap) return;
  const list = trFiltered(), from = trFrom();
  $("trCount").textContent = list.length ? `· ${list.length}` : "";
  $("trBody").innerHTML = list.slice(0, 400).map(r => `<tr data-rid="${+r.id}" class="${r.status !== "QRV" ? "dim" : ""}${trSel === r.id ? " sel" : ""}">`
    + `<td><span class="rtype" style="background:${REP_COL[r.type] || REP_COL.data}"></span><b>${esc(r.call)}</b></td><td>${esc(r.name)}</td>`
    + `<td class="num">${esc(repMhz(r.freq))}</td><td class="num">${esc(repShift(r))}</td><td>${esc(repAccess(r))}</td><td>${esc(repModes(r))}</td><td style="white-space:nowrap">${bmBadge(r, false)}</td>`
    + `<td class="num">${r.km == null ? "" : esc(D(r.km, r.km < 10 ? 1 : 0))}</td><td>${r.km == null ? "" : esc(DIRS8()[Math.round(bearingDeg(from, [r.lat, r.lon]) / 45) % 8])}</td></tr>`).join("");
  $("trEmpty").style.display = list.length ? "none" : "";
  $("trEmpty").textContent = !(REP.items || []).length ? (REP.error ? T("Luetteloa ei saatu haettua.") : T("Haetaan luetteloa…")) : T("Ei asemia valituilla suodattimilla.");
  trLayer.clearLayers();
  list.forEach(r => { const mk = L.marker([r.lat, r.lon], {icon: repIcon(r, false), keyboard: false, title: r.call}).bindPopup(repPopup(r, from)).addTo(trLayer); mk._rid = r.id; });
  const km = +$("trKm").value;
  if (trHome) { trHome.remove(); trHome = null; }
  if (from && km) trHome = L.circle(from, {radius: km * 1000, color: col("--accent"), weight: 1, fillOpacity: .04, interactive: false}).addTo(trMap);
  const key = [$("trType").value, $("trBand").value, $("trMode").value, km, $("trFrom").value, list.length ? 1 : 0].join("|");
  if (key !== trFitKey) {
    trFitKey = key;
    if (trHome) trMap.fitBounds(trHome.getBounds(), {padding: [10, 10]});
    else if (list.length) trMap.fitBounds(L.latLngBounds(list.map(r => [r.lat, r.lon])), {padding: [20, 20], maxZoom: 11});
  }
  trChirpLink(list);
  trStateTxt();
}
async function toolsShow() {
  trInit(); tlInit(); cvInit(); losInit(); ospInit(); ospRender(); chInit(); chRender();
  if (!(REP.items || []).length) trRender();
  $("losHomeInfo").innerHTML = homeInfo();
  await repEnsure(); trFill(); trRender(); losFillList(); chRender();
  await bmsLoad(); trRender();
}
function dcShow() {
  if (dcData || dcBusy) return;
  $("dcKm").onchange = dcRender; $("dcDays").onchange = dcLoad; $("dcLoad").onclick = dcLoad; dcLoad();
}
// APRS-kartan taso "Toistimet ja majakat"
let covRep = null;
async function covRepDraw() {
  if (!covMap || !covRep || !covMap.hasLayer(covRep)) return;
  await repEnsure();
  covRep.clearLayers();
  (REP.items || []).forEach(r => L.marker([r.lat, r.lon], {icon: repIcon(r, false), keyboard: false, title: r.call}).bindPopup(repPopup(r, gpsPos() || covHome())).addTo(covRep));
}
// Autonäkymä: lähimmät toistimet paneeliin ja kartalle
let carRepL = null, carRepKey = "", carRepAt = 0;
async function carRepUpdate(p) {
  const on = !!carCfg().repeaters;
  if (!on) { if (carRepL) carRepL.clearLayers(); carRepKey = ""; $("carRep").hidden = true; return; }
  if (!p || Date.now() - carRepAt < 4000) return;
  carRepAt = Date.now();
  await repEnsure(); await bmsLoad();
  if (!carRepL) carRepL = L.layerGroup().addTo(carMap);
  const near = (REP.items || []).filter(r => r.type === "rep" && r.status === "QRV")
    .map(r => ({...r, km: kmFrom(p, r.lat, r.lon)})).sort((a, b) => a.km - b.km);
  const top = near.slice(0, 3);
  const html = top.length ? `<div class="lbl">${esc(T("Lähimmät toistimet"))}</div>` + top.map(r => `<button type="button" data-rep="${+r.id}"><b>${esc(r.call)}</b>`
      + `<span>${esc(repMhz(r.freq))}${r.shift ? " " + esc(repShift(r)) : ""}</span><span class="muted">${esc([repModes(r), repAccess(r)].filter(Boolean).join(" · "))}</span>`
      + (isDmrRep(r) && BMS.known ? `<span class="bm">${bmBadge(r, false)}</span>` : "")
      + `<span class="t">${esc(D(r.km, r.km < 10 ? 1 : 0))} ${esc(DIRS8()[Math.round(bearingDeg(p, [r.lat, r.lon]) / 45) % 8])}</span></button>`).join("")
    : `<div class="lbl">${esc(T("Lähimmät toistimet"))}</div><span class="muted">${esc(REP.error ? T("Luetteloa ei saatu haettua.") : T("Ei toistimia luettelossa."))}</span>`;
  if ($("carRep").dataset.h !== html) { $("carRep").innerHTML = html; $("carRep").dataset.h = html; }
  $("carRep").hidden = false;
  const show = near.filter(r => r.km <= 60), key = show.map(r => r.id).join(",");
  if (key !== carRepKey) {
    carRepKey = key; carRepL.clearLayers();
    show.forEach(r => { const mk = L.marker([r.lat, r.lon], {icon: repIcon(r, true), keyboard: false, title: r.call}).bindPopup(repPopup(r, null)).addTo(carRepL); mk._rid = r.id; });
  }
}
function carRepPick(e) {
  const b = e.target.closest("[data-rep]"); if (!b || !carRepL) return;
  const mk = carRepL.getLayers().find(l => l._rid === +b.dataset.rep);
  const r = (REP.items || []).find(x => x.id === +b.dataset.rep);
  if (!r) return;
  carFollow = false; $("carFollow").classList.remove("on");
  carMap.setView([r.lat, r.lon], Math.max(carMap.getZoom(), 12), {animate: true});
  if (mk) mk.openPopup();
}
// Lokaattorilaskin
function locToLL(s) {
  s = String(s || "").trim().toUpperCase();
  if (!/^[A-R]{2}[0-9]{2}([A-X]{2}([0-9]{2})?)?$/.test(s)) return null;
  let lon = (s.charCodeAt(0) - 65) * 20 - 180 + (+s[2]) * 2, lat = (s.charCodeAt(1) - 65) * 10 - 90 + (+s[3]), w = 2, h = 1;
  if (s.length >= 6) { lon += (s.charCodeAt(4) - 65) * (2 / 24); lat += (s.charCodeAt(5) - 65) * (1 / 24); w = 2 / 24; h = 1 / 24; }
  if (s.length >= 8) { lon += (+s[6]) * (w / 10); lat += (+s[7]) * (h / 10); w /= 10; h /= 10; }
  return [lat + h / 2, lon + w / 2];
}
function llToLoc(lat, lon, n = 6) {
  let x = Math.min(Math.max(lon + 180, 0), 359.999999), y = Math.min(Math.max(lat + 90, 0), 179.999999);
  let s = String.fromCharCode(65 + Math.floor(x / 20), 65 + Math.floor(y / 10));
  x %= 20; y %= 10; s += Math.floor(x / 2) + "" + Math.floor(y); x %= 2; y %= 1;
  if (n >= 6) { const a = Math.floor(x * 12), b = Math.floor(y * 24); s += String.fromCharCode(65 + a, 65 + b); x -= a / 12; y -= b / 24;
    if (n >= 8) s += Math.floor(x * 120) + "" + Math.floor(y * 240); }
  return s;
}
function tlParse(s) {
  const l = locToLL(s); if (l) return l;
  const m = String(s || "").match(/^\s*(-?\d{1,2}(?:[.,]\d+)?)\s*(?:[;,]\s*|\s+)(-?\d{1,3}(?:[.,]\d+)?)\s*$/);
  if (!m) return null;
  const lat = parseFloat(m[1].replace(",", ".")), lon = parseFloat(m[2].replace(",", "."));
  return Math.abs(lat) <= 90 && Math.abs(lon) <= 180 ? [lat, lon] : null;
}
let tlReady = false;
function tlInit() {
  if (tlReady) return; tlReady = true;
  const h = covHome(); if (h && !$("tlA").value) $("tlA").value = llToLoc(h[0], h[1], 6);
  ["tlA", "tlB"].forEach(id => $(id).addEventListener("input", tlCalc));
  $("tlHome").onclick = () => { const p = covHome(); if (p) { $("tlA").value = llToLoc(p[0], p[1], 6); tlCalc(); } };
  $("tlGps").onclick = () => { const p = gpsPos(); if (p) { $("tlA").value = `${p[0].toFixed(5)}, ${p[1].toFixed(5)}`; tlCalc(); } else $("tlOut").innerHTML = `<span class="bad">${esc(T("Ei GPS-sijaintia"))}</span>`; };
  tlCalc();
}
function tlCalc() {
  const a = tlParse($("tlA").value), b = tlParse($("tlB").value), f = v => repNum(v, 5, 5);
  const pt = p => `${esc(llToLoc(p[0], p[1], 6))} · ${esc(llToLoc(p[0], p[1], 8))} · ${esc(f(p[0]))}, ${esc(f(p[1]))}`;
  const rows = [];
  if ($("tlA").value.trim()) rows.push(`<tr><th>A</th><td>${a ? pt(a) : `<span class="bad">${esc(T("Tuntematon muoto"))}</span>`}</td></tr>`);
  if ($("tlB").value.trim()) rows.push(`<tr><th>B</th><td>${b ? pt(b) : `<span class="bad">${esc(T("Tuntematon muoto"))}</span>`}</td></tr>`);
  if (a && b) {
    const km = kmFrom(a, b[0], b[1]), d1 = bearingDeg(a, b), d2 = bearingDeg(b, a), dn = d => `${d}° ${DIRS8()[Math.round(d / 45) % 8]}`;
    rows.push(`<tr><th>${esc(T("Etäisyys"))}</th><td><b>${esc(D(km, km < 100 ? 1 : 0))}</b></td></tr>`);
    rows.push(`<tr><th>${esc(T("Suunta"))}</th><td>A → B ${esc(dn(d1))} · B → A ${esc(dn(d2))}</td></tr>`);
  }
  $("tlOut").innerHTML = rows.length ? `<table class="kv">${rows.join("")}</table>` : "";
}
// Muuntimet
let cvReady = false;
function cvNum(id) { const v = parseFloat(String($(id).value).replace(",", ".")); return isFinite(v) ? v : null; }
function cvInit() {
  if (cvReady) return; cvReady = true;
  document.querySelectorAll("#cvBox input, #cvBox select").forEach(el => el.addEventListener("input", cvCalc));
  cvCalc();
}
function cvCalc() {
  const n = (v, d = 2) => repNum(v, 0, d), out = (id, html) => { $(id).innerHTML = html; };
  // teho
  let v = cvNum("cvP"), u = $("cvPu").value;
  if (v == null) out("cvPo", "");
  else {
    const w = u === "W" ? v : u === "mW" ? v / 1000 : u === "kW" ? v * 1000 : u === "dBm" ? 10 ** ((v - 30) / 10) : 10 ** (v / 10);
    out("cvPo", w > 0 ? `${esc(n(w, w < 1 ? 4 : 2))} W · ${esc(n(10 * Math.log10(w) + 30, 1))} dBm · ${esc(n(10 * Math.log10(w), 1))} dBW` : "");
  }
  // signaalitaso (50 Ω); S9 = −73 dBm (HF) / −93 dBm (VHF/UHF), 6 dB / S-yksikkö
  v = cvNum("cvS"); u = $("cvSu").value;
  if (v == null) out("cvSo", "");
  else {
    const dbm = u === "dBm" ? v : u === "uV" ? (v > 0 ? 10 * Math.log10((v * 1e-6) ** 2 / 50) + 30 : null) : (u === "S" ? -73 : -93) + (v - 9) * 6;
    if (dbm == null) out("cvSo", "");
    else {
      const uv = Math.sqrt(10 ** ((dbm - 30) / 10) * 50) * 1e6;
      const s = s9 => { const d = dbm - s9; return d >= 0 ? `S9${d >= 1 ? "+" + Math.round(d) + " dB" : ""}` : `S${Math.max(0, Math.round(9 + d / 6))}`; };
      out("cvSo", `${esc(n(dbm, 1))} dBm · ${esc(n(uv, uv < 1 ? 3 : 2))} µV · HF ${esc(s(-73))} · VHF/UHF ${esc(s(-93))}`);
    }
  }
  // SWR
  v = cvNum("cvR"); u = $("cvRu").value;
  let g = v == null ? null : u === "swr" ? (v >= 1 ? (v - 1) / (v + 1) : null) : u === "rl" ? (v >= 0 ? 10 ** (-v / 20) : null) : (v >= 0 && v < 1 ? v : null);
  if (g == null) out("cvRo", v == null ? "" : `<span class="bad">${esc(T("Arvo ei kelpaa"))}</span>`);
  else {
    const swr = (1 + g) / (1 - g), rl = g > 0 ? -20 * Math.log10(g) : Infinity, ml = -10 * Math.log10(1 - g * g);
    out("cvRo", `SWR ${esc(n(swr, 2))}:1 · ${esc(T("paluuvaimennus"))} ${isFinite(rl) ? esc(n(rl, 1)) + " dB" : "∞"} · Γ ${esc(n(g, 3))} · `
      + `${esc(T("heijastuu"))} ${esc(n(g * g * 100, 1))} % · ${esc(T("sovitushäviö"))} ${esc(n(ml, 2))} dB`);
  }
  // aallonpituus ja antennit
  const f = cvNum("cvF"), vf = cvNum("cvVf") || 0.95;
  if (f == null || f <= 0) out("cvFo", "");
  else {
    const lam = 299.792458 / f, m = x => x >= 1 ? n(x, 2) + " m" : n(x * 100, 1) + " cm";
    out("cvFo", `λ ${esc(m(lam))} · ${esc(T("½λ-dipoli"))} ${esc(m(lam / 2 * vf))} (${esc(T("2 × {x}", {x: m(lam / 4 * vf)}))}) · ¼λ ${esc(m(lam / 4 * vf))} · ⅝λ ${esc(m(lam * 5 / 8 * vf))}`);
  }
}

// Näköyhteys toistimelle / pisteeseen (maastoprofiili palvelimelta, Open-Meteo)
let losReady = false, losFTouched = false;
function losStation(txt) {
  const c = String(txt || "").trim().split(/\s+/)[0].toUpperCase();
  return c ? (REP.items || []).find(r => r.call === c && (r.type === "rep" || r.type === "beacon" || r.type === "digi" || r.type === "atv" || r.type === "data")) : null;
}
function losInit() {
  if (losReady) return; losReady = true;
  const h = covHome(); if (h && !$("losA").value) $("losA").value = llToLoc(h[0], h[1], 6);
  $("losHome").onclick = () => { const p = covHome(); if (p) $("losA").value = llToLoc(p[0], p[1], 6); };
  $("losGps").onclick = () => { const p = gpsPos(); if (p) $("losA").value = `${p[0].toFixed(5)}, ${p[1].toFixed(5)}`; };
  $("losF").addEventListener("input", () => { losFTouched = true; });
  $("losB").addEventListener("change", () => losPickB());
  $("losGo").onclick = () => losRun();
  ["losA", "losB", "losHa", "losHb", "losF"].forEach(id => $(id).addEventListener("keydown", e => { if (e.key === "Enter") losRun(); }));
}
function losFillList() {
  const opts = (REP.items || []).filter(r => r.status === "QRV").sort((a, b) => a.call.localeCompare(b.call))
    .map(r => `<option value="${esc(r.call)}">${esc([r.name, r.freq ? repMhz(r.freq) + " MHz" : ""].filter(Boolean).join(" · "))}</option>`).join("");
  if ($("losList").dataset.n !== String((REP.items || []).length)) { $("losList").innerHTML = opts; $("losList").dataset.n = String((REP.items || []).length); }
}
function losPickB() {
  const r = losStation($("losB").value); if (!r) return null;
  $("losHb").value = r.agl != null ? r.agl : 10;
  if (r.freq && !losFTouched) $("losF").value = String(r.freq);
  return r;
}
function losTo(id) {
  const r = (REP.items || []).find(x => x.id === id); if (!r) return;
  showTab("tyokalut"); unfold("tool-los");
  $("losB").value = r.call; losFTouched = false; losPickB();
  setTimeout(() => { document.querySelector('[data-fold="tool-los"]').scrollIntoView({behavior: "smooth", block: "start"}); losRun(); }, 150);
}
async function losRun() {
  losInit();
  const a = tlParse($("losA").value), st = losStation($("losB").value), b = st ? [st.lat, st.lon] : tlParse($("losB").value);
  if (!a || !b) { $("losOut").innerHTML = `<span class="bad">${esc(T("Tarkista pisteet A ja B"))}</span>`; return; }
  const q = new URLSearchParams({alat: a[0], alon: a[1], blat: b[0], blon: b[1], ha: cvNumV($("losHa").value, 10), hb: cvNumV($("losHb").value, 10),
    f: cvNumV($("losF").value, 145)});
  // SRALin korkeus on antennin korkeus merenpinnasta; käytetään sitä, jos antennin korkeutta maasta ei ole muutettu
  if (st && st.asl != null && +$("losHb").value === (st.agl != null ? st.agl : 10)) q.set("hbabs", st.asl);
  $("losGo").disabled = true; $("losOut").innerHTML = `<span class="muted">${esc(T("Haetaan maaston korkeuksia…"))}</span>`;
  let j;
  try { j = await (await fetchT("/api/tools/los?" + q, 40000)).json(); } catch (e) { j = {ok: false, error: String(e && e.message || e)}; }
  $("losGo").disabled = false;
  if (!j.ok) { $("losOut").innerHTML = `<span class="bad">${esc(T("Laskenta epäonnistui: {e}", {e: j.error || ""}))}</span>`; return; }
  $("losOut").innerHTML = losHtml(j, st);
}
function cvNumV(v, def) { const n = parseFloat(String(v).replace(",", ".")); return isFinite(n) ? n : def; }
function losHtml(j, st) {
  const W = 800, H = 240, pl = 46, pr = 12, pt = 12, pb = 26, n = j.d.length, DK = j.km || 1;
  const ys = [...j.eff, ...j.line, ...j.fres, j.ya, j.yb];
  let y0 = Math.min(...ys), y1 = Math.max(...ys); const pad = Math.max(10, (y1 - y0) * 0.08); y0 -= pad; y1 += pad;
  const X = d => pl + (W - pl - pr) * d / DK, Y = v => pt + (H - pt - pb) * (1 - (v - y0) / (y1 - y0));
  const path = arr => arr.map((v, i) => `${i ? "L" : "M"}${X(j.d[i]).toFixed(1)},${Y(v).toFixed(1)}`).join("");
  const terr = path(j.eff) + `L${X(DK).toFixed(1)},${(H - pb).toFixed(1)}L${X(0).toFixed(1)},${(H - pb).toFixed(1)}Z`;
  const good = j.verdict === "clear", warn = j.verdict === "partial";
  const lc = good ? col("--live") : warn ? col("--warn") : col("--bad");
  const yt = [y0 + pad, (y0 + y1) / 2, y1 - pad].map(v => `<text x="${pl - 6}" y="${Y(v) + 4}" text-anchor="end" class="ax">${Math.round(v)} m</text>`).join("");
  const worst = j.worst ? (() => { const i = j.d.indexOf(j.worst.km); return i >= 0 ? `<circle cx="${X(j.d[i])}" cy="${Y(j.eff[i])}" r="5" fill="${lc}"/>` : ""; })() : "";
  const svg = `<svg class="losvg" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(T("Maastoprofiili"))}">
    <path d="${terr}" fill="${col("--muted")}" fill-opacity=".28" stroke="${col("--muted")}" stroke-width="1.5"/>
    <path d="${path(j.fres)}" fill="none" stroke="${lc}" stroke-width="1.5" stroke-dasharray="5 4" opacity=".8"/>
    <path d="${path(j.line)}" fill="none" stroke="${lc}" stroke-width="2"/>
    <circle cx="${X(0)}" cy="${Y(j.ya)}" r="4" fill="${col("--accent")}"/><circle cx="${X(DK)}" cy="${Y(j.yb)}" r="4" fill="${col("--accent")}"/>${worst}
    ${yt}<text x="${X(0)}" y="${H - 8}" class="ax">A</text><text x="${X(DK)}" y="${H - 8}" text-anchor="end" class="ax">B · ${esc(D(j.km, 1))}</text></svg>`;
  const pct = Math.max(0, Math.round(j.clear_ratio * 100));
  const verdict = good ? `✓ ${T("Vapaa näköyhteys: Fresnel-vyöhykkeestä vapaana vähintään {p} %.", {p: Math.min(pct, 999)})}`
    : warn ? `⚠ ${T("Näköyhteys on, mutta maasto ulottuu Fresnel-vyöhykkeelle (vapaana {p} %). Signaali voi heiketä.", {p: pct})}`
    : `✕ ${T("Maasto estää näköyhteyden: este {k} kohdalla, {m} m näköyhteysviivan yläpuolella.", {k: D(j.worst.km, 1), m: Math.round(j.worst.above_line)})}`;
  return `<div class="losv" style="color:${lc}"><b>${esc(verdict)}</b></div>${svg}
    <div class="muted">${esc(T("Etäisyys {d} · vapaan tilan vaimennus {l} dB · antenni A {a} m ja B {b} m merenpinnasta", {d: D(j.km, 1), l: repNum(j.fspl, 0, 1), a: Math.round(j.ya), b: Math.round(j.yb)}))}${st ? " · " + esc(st.call + " " + st.name) : ""}</div>`;
}
// Toistinlistan "CHIRP-tiedosto": suodatetun listan FM-asemat CHIRP-osion SRAL-valintoihin
let trChirpIds = [];
function trChirpLink(list) {
  trChirpIds = list.filter(r => (r.modes || []).includes("FM") && r.freq).slice(0, 500).map(r => +r.id);
  const a = $("trChirp");
  a.textContent = T("CHIRP-tiedosto ({n})", {n: trChirpIds.length});
  a.classList.toggle("disabled", !trChirpIds.length);
}
$("trChirp").onclick = e => {
  e.preventDefault(); if (!trChirpIds.length) return;
  trChirpIds.forEach(id => CH.sral.add(id)); $("chSralOn").checked = true; chSave(); chRender();
  helpGoTarget("tool-chirp");
};
// ---------- CHIRP – radion ohjelmointi: RepeaterBook (pääasiallinen) ja SRAL (lisävalinta) ----------
const CH = {rb: new Set(), sral: new Set(), rbRes: [], rbInfo: null, inited: false};
function chSave() { try { localStorage.setItem("bmm.chirp", JSON.stringify({sralOn: $("chSralOn").checked, sral: [...CH.sral], band: $("chSBand").value, km: $("chSKm").value})); } catch (e) { /* */ } }
function chMsg(t, c) { $("rbMsg").innerHTML = t ? `<span class="${c || ""}">${esc(t)}</span>` : ""; }
function rbShift(r) { if (!r.input) return ""; const d = r.input - r.freq; if (Math.abs(d) < 1e-6) return ""; return Math.abs(d) > 50 ? repMhz(r.input) : (d > 0 ? "+" : "−") + repNum(Math.abs(d), 1, 3); }
function rbInfoRender() {
  const i = CH.rbInfo || {};
  $("rbTokState").innerHTML = i.stopped ? `<span class="bad">✕ ${esc(i.stopped)}</span>`
    : i.has_token ? `<span class="ok">●</span> ${esc(T("Oma tunnus tallennettu"))} <span class="muted">· ${esc(T("hakuja tänään {n}/{m}", {n: i.used_today || 0, m: i.day_max || 20}))}</span>`
    : `<span class="warn">${esc(T("RepeaterBook-haku tarvitsee oman tunnuksesi."))}</span>`;
  const na = (i.na || ["United States", "Canada", "Mexico"]).includes($("rbCountry").value.trim());
  document.querySelectorAll(".chirp .rbna").forEach(el => { el.hidden = !na || (el.querySelector("#rbState") && $("rbCountry").value.trim() !== "United States"); });
}
async function rbInfoLoad() { try { const j = await (await fetchT("/api/repeaterbook", 15000)).json(); if (j.ok) { CH.rbInfo = j; rbFillStates(); rbInfoRender(); } } catch (e) { /* */ } }
function rbFillStates() {
  const st = (CH.rbInfo && CH.rbInfo.states) || {};
  if ($("rbState").options.length) return;
  $("rbState").innerHTML = `<option value="">–</option>` + Object.entries(st).sort((a, b) => a[1].localeCompare(b[1])).map(([k, v]) => `<option value="${esc(k)}">${esc(v)}</option>`).join("");
  const l = (CH.rbInfo && CH.rbInfo.last) || {};
  $("rbCountry").value = l.country || (LANG === "fi" ? "Finland" : "");
  if (!l.country && l.state_id) $("rbCountry").value = "United States";
  $("rbState").value = l.state_id || ""; $("rbCounty").value = l.county || ""; $("rbCity").value = l.city || "";
  $("rbCall").value = l.callsign || ""; $("rbFreq").value = l.frequency || "";
}
function chInit() {
  if (CH.inited) return; CH.inited = true;
  let p = {}; try { p = JSON.parse(localStorage.getItem("bmm.chirp") || "{}"); } catch (e) { /* */ }
  $("chSralOn").checked = p.sralOn != null ? !!p.sralOn : LANG === "fi";
  (p.sral || []).forEach(id => CH.sral.add(+id));
  if (p.km) $("chSKm").value = p.km;
  CH.bandPref = p.band || "";
  $("rbCountry").oninput = rbInfoRender;
  $("rbTokEdit").onclick = e => { e.preventDefault(); $("rbTokForm").hidden = !$("rbTokForm").hidden; if (!$("rbTokForm").hidden) $("rbTok").focus(); };
  const tokSet = async v => {
    const j = await api("/api/repeaterbook", {action: "token", token: v});
    if (j.ok) { CH.rbInfo = j; $("rbTok").value = ""; $("rbTokForm").hidden = true; if (!v) { CH.rbRes = []; CH.rb.clear(); } chMsg(v ? T("Tunnus tallennettu.") : T("Tunnus ja hakutulokset poistettu."), "ok"); rbInfoRender(); chRender(); }
    else chMsg(j.error, "bad");
  };
  $("rbTokSave").onclick = () => { const v = $("rbTok").value.trim(); if (v) tokSet(v); };
  $("rbTokDel").onclick = () => { if (confirm(T("Poistetaanko RepeaterBook-tunnus ja hakutulokset?"))) tokSet(""); };
  const go = async () => {
    const q = {country: $("rbCountry").value.trim(), city: $("rbCity").value.trim(), callsign: $("rbCall").value.trim(), frequency: $("rbFreq").value.trim().replace(",", ".")};
    if (!$("rbState").closest(".fld").hidden) q.state_id = $("rbState").value;
    if (!$("rbCounty").closest(".fld").hidden) q.county = $("rbCounty").value.trim();
    chMsg(T("Haetaan…")); $("rbGo").disabled = true;
    const j = await api("/api/repeaterbook", {action: "search", q});
    $("rbGo").disabled = false;
    if (j.has_token != null) CH.rbInfo = {...(CH.rbInfo || {}), ...j};
    if (!j.ok) { CH.rbRes = []; chMsg(j.error, "bad"); rbInfoRender(); chRender(); return; }   // ei jätetä edellisen haun tuloksia näkyviin
    CH.rbRes = j.results || [];
    chMsg(T(CH.rbRes.length === 1 ? "{n} toistin" : "{n} toistinta", {n: CH.rbRes.length}) + (j.cached ? " · " + T("muistista (enintään 24 h vanha haku)") : ""), CH.rbRes.length ? "ok" : "");
    rbInfoRender(); chRender();
  };
  $("rbGo").onclick = go;
  ["rbCity", "rbCall", "rbFreq", "rbCounty"].forEach(id => { $(id).onkeydown = e => { if (e.key === "Enter") go(); }; });
  $("rbBody").onchange = e => { const cb = e.target.closest("input[data-rb]"); if (!cb) return; cb.checked ? CH.rb.add(cb.dataset.rb) : CH.rb.delete(cb.dataset.rb); chRender(); };
  $("rbAll").onchange = () => { rbFiltered().filter(r => (r.modes || []).includes("FM")).forEach(r => $("rbAll").checked ? CH.rb.add(r.id) : CH.rb.delete(r.id)); chRender(); };
  $("rbFilter").oninput = $("rbBand").onchange = $("rbFmOnly").onchange = () => chRender();
  $("chSralOn").onchange = () => { chSave(); chRender(); };
  $("chSBand").onchange = $("chSKm").onchange = () => { chSave(); chRender(); };
  $("chSQ").oninput = () => chRender();
  $("chSBody").onchange = e => { const cb = e.target.closest("input[data-sid]"); if (!cb) return; cb.checked ? CH.sral.add(+cb.dataset.sid) : CH.sral.delete(+cb.dataset.sid); chSave(); chRender(); };
  $("chSAll").onchange = () => { chSralList().forEach(r => $("chSAll").checked ? CH.sral.add(+r.id) : CH.sral.delete(+r.id)); chSave(); chRender(); };
  $("chClear").onclick = () => { CH.rb.clear(); CH.sral.clear(); chSave(); chRender(); };
  rbInfoLoad();
}
// RepeaterBookin tulosten suodatus ohjelmassa (RB: "filter the Finland results locally for the operator's channel selection")
const RB_BANDS = [["10 m", 28, 30], ["6 m", 50, 54], ["4 m", 69.9, 70.5], ["2 m", 144, 148], ["1,25 m", 219, 225], ["70 cm", 420, 450], ["23 cm", 1240, 1300]];
function rbBandOf(f) { const b = RB_BANDS.find(x => f >= x[1] && f <= x[2]); return b ? b[0] : ""; }
function rbFiltered() {
  const q = carNorm($("rbFilter").value), band = $("rbBand").value, fm = $("rbFmOnly").checked;
  return CH.rbRes.filter(r => (!band || rbBandOf(r.freq) === band) && (!fm || (r.modes || []).includes("FM"))
    && (!q || carNorm([r.call, r.city, r.landmark, r.region, String(r.freq)].join(" ")).includes(q)));
}
function chSralList() {
  const band = $("chSBand").value, km = +$("chSKm").value, q = carNorm($("chSQ").value), from = covHome() || gpsPos();
  return (REP.items || []).filter(r => r.type === "rep" && (r.modes || []).includes("FM") && r.freq && (!band || r.band === band)
      && (!q || carNorm([r.call, r.name, r.city, r.loc].join(" ")).includes(q)))
    .map(r => ({...r, km: from ? kmFrom(from, r.lat, r.lon) : null}))
    .filter(r => !km || r.km == null || r.km <= km)
    .sort((a, b) => (a.km == null ? 1e9 : a.km) - (b.km == null ? 1e9 : b.km) || a.call.localeCompare(b.call)).slice(0, 400);
}
function chRender() {
  if (!CH.inited) return;
  // RepeaterBook-tulokset
  const all = CH.rbRes;
  $("rbWrap").hidden = !all.length; $("rbCredit").hidden = !all.length; $("rbFiltRow").hidden = !all.length;
  const bands = [...new Set(all.map(r => rbBandOf(r.freq)).filter(Boolean))].sort((a, b) => RB_BANDS.findIndex(x => x[0] === a) - RB_BANDS.findIndex(x => x[0] === b));
  const bo = `<option value="">${esc(T("Kaikki bandit"))}</option>` + bands.map(b => `<option value="${esc(b)}">${esc(b)}</option>`).join("");
  if ($("rbBand").dataset.o !== bo) { const cur = $("rbBand").value; $("rbBand").innerHTML = bo; $("rbBand").dataset.o = bo; $("rbBand").value = bands.includes(cur) ? cur : ""; }
  const filt = rbFiltered(), res = filt.slice(0, 1000);
  $("rbShown").textContent = filt.length !== all.length || filt.length > res.length
    ? T("näytetään {a} / {b}", {a: res.length, b: all.length}) : "";
  const rbh = res.map(r => { const fm = (r.modes || []).includes("FM");
    return `<tr class="${/off|unknown|testing/i.test(r.status) ? "dim" : ""}"><td><input type="checkbox" data-rb="${esc(r.id)}" ${CH.rb.has(r.id) ? "checked" : ""} ${fm ? "" : "disabled"} aria-label="${esc(r.call)}"></td>`
      + `<td><b>${esc(r.call)}</b></td><td>${esc([r.city, r.landmark].filter(Boolean).join(", "))}</td><td class="num">${esc(repMhz(r.freq))}</td><td class="num">${esc(rbShift(r))}</td>`
      + `<td>${esc([r.pl, r.tsq && r.tsq !== r.pl ? "/" + r.tsq : ""].join(""))}</td><td>${esc((r.modes || []).join(" / "))}${r.cc ? ` <span class="muted">CC${esc(r.cc)}</span>` : ""}</td><td class="muted">${esc(r.status)}</td></tr>`; }).join("");
  if ($("rbBody").dataset.h !== rbh) { $("rbBody").innerHTML = rbh; $("rbBody").dataset.h = rbh; }
  const fmRes = filt.filter(r => (r.modes || []).includes("FM"));
  $("rbAll").checked = fmRes.length > 0 && fmRes.every(r => CH.rb.has(r.id));
  // SRAL
  const on = $("chSralOn").checked;
  $("chSral").hidden = !on;
  if (on) {
    if (!$("chSBand").dataset.init && (REP.items || []).length) {
      const bands = [...new Set(REP.items.filter(r => r.type === "rep" && (r.modes || []).includes("FM")).map(r => r.band).filter(Boolean))];
      $("chSBand").innerHTML = `<option value="">${esc(T("Kaikki bandit"))}</option>` + bands.map(b => `<option value="${esc(b)}">${esc(b)}</option>`).join("");
      $("chSBand").value = bands.includes(CH.bandPref) ? CH.bandPref : ""; $("chSBand").dataset.init = "1";
    }
    const list = chSralList();
    const sh = list.map(r => `<tr><td><input type="checkbox" data-sid="${+r.id}" ${CH.sral.has(+r.id) ? "checked" : ""} aria-label="${esc(r.call)}"></td><td><b>${esc(r.call)}</b></td><td>${esc(r.name)}</td>`
      + `<td class="num">${esc(repMhz(r.freq))}</td><td class="num">${esc(repShift(r))}</td><td>${esc(repAccess(r))}</td><td class="num">${r.km == null ? "" : esc(D(r.km, r.km < 10 ? 1 : 0))}</td></tr>`).join("");
    if ($("chSBody").dataset.h !== sh) { $("chSBody").innerHTML = sh; $("chSBody").dataset.h = sh; }
    $("chSAll").checked = list.length > 0 && list.every(r => CH.sral.has(+r.id));
    $("chSEmpty").style.display = list.length ? "none" : "";
    $("chSEmpty").textContent = !(REP.items || []).length ? T("Haetaan luetteloa…") : T("Ei asemia valituilla suodattimilla.");
  }
  // valinnat ja tiedosto (RepeaterBookin valinnat vain nykyisistä alle 24 h hauista)
  const rbIds = [...CH.rb].filter(id => CH.rbRes.some(r => r.id === id)), sIds = on ? [...CH.sral] : [];
  const n = rbIds.length + sIds.length;
  $("chSelN").textContent = T("Valittuja kanavia: {n}", {n});
  $("chCount").textContent = n ? `· ${n}` : "";
  const a = $("chFile");
  a.classList.toggle("disabled", !n);
  a.href = n ? "/api/tools/chirp.csv?" + [rbIds.length ? "rb=" + rbIds.map(encodeURIComponent).join(",") : "", sIds.length ? "ids=" + sIds.join(",") : ""].filter(Boolean).join("&") : "#";
}
// openSPOT-hotspotit
let ospCur = (() => { try { return localStorage.getItem("bmm.osp") || ""; } catch (e) { return ""; } })(), ospInited = false, ospSmsWait = false, ospProfKey = "", ospEditing = null;
const OSP_STATUS = {standby: "Valmiina", call: "Puhelu käynnissä", no_connector: "Yhteystapaa ei ole valittu", connecting: "Yhdistää…",
  modem_init: "Modeemi käynnistyy", modem_off: "Modeemi ei vastaa", modem_mismatch: "Modeemin versio ei täsmää", modem_fw: "Modeemin päivitys käynnissä",
  hw_error: "Laitevika", tx: "Lähettää", cwid: "Lähettää CW-tunnusta", bclo: "Kanava varattu (BCLO)", rx: "Vastaanottaa", ap: "Tukiasematila",
  no_inet: "Ei internetyhteyttä", special: "Erityinen yhteystapa käytössä", connected: "Yhdistetty", rx_ignore: "Ohittaa vastaanoton"};
const OSP_BATT = {0: "akulla", 1: "laturi tunnistetaan", 2: "latautuu", 3: "latautuu", 4: "latautuu", 5: "ladattu"};
function ospDevs() { return (S && S.openspot && S.openspot.devices) || []; }
function ospDev() { const d = ospDevs(); return d.find(x => x.id === ospCur) || d[0] || null; }
function ospCfg(id) { return (((S && S.config && S.config.openspot) || {}).devices || []).find(x => x.id === id) || null; }
function ospMsg(text, cls) { $("ospMsg").innerHTML = text ? `<span class="${cls || ""}">${esc(text)}</span>` : ""; }
async function ospDo(body, okText) {
  const d = ospDev(); if (!d && body.action !== "save") return;
  const j = await api("/api/openspot", {id: d && d.id, ...body});
  if (!j.ok) { ospMsg(j.error || "?", "bad"); return null; }
  if (j.openspot) S.openspot = j.openspot;
  if (j.cfg && S.config) S.config.openspot = j.cfg;
  ospMsg(okText || "", "ok"); ospRender(); return j;
}
function ospForm(dev) {
  ospEditing = dev ? dev.id : "";
  const c = dev ? ospCfg(dev.id) : null;
  $("ospForm").hidden = false;
  $("ospName").value = dev ? dev.name : ""; $("ospHost").value = dev ? dev.host : "";
  $("ospPw").value = ""; $("ospPw").placeholder = c && c.has_password ? T("ennallaan") : "";
  $("ospDel").style.display = dev ? "" : "none";
  $("ospHost").focus();
}
function ospInit() {
  if (ospInited) return; ospInited = true;
  $("ospSel").onchange = () => { ospCur = $("ospSel").value; try { localStorage.setItem("bmm.osp", ospCur); } catch (e) { /* */ } ospProfKey = ""; ospRender(); };
  $("ospAdd").onclick = () => ospForm(null);
  $("ospEdit").onclick = () => { const d = ospDev(); if (d && d.id !== "demo") ospForm(d); };
  $("ospCancel").onclick = () => { $("ospForm").hidden = true; };
  $("ospSave").onclick = async () => {
    const j = await ospDo({action: "save", id: ospEditing || undefined, name: $("ospName").value, host: $("ospHost").value, password: $("ospPw").value}, T("Tallennettu."));
    if (j) { $("ospForm").hidden = true; if (j.id) { ospCur = j.id; try { localStorage.setItem("bmm.osp", ospCur); } catch (e) { /* */ } } ospRender(); }
  };
  $("ospDel").onclick = async () => {
    const d = ospDevs().find(x => x.id === ospEditing); if (!d || !confirm(T("Poistetaanko laite {n}?", {n: d.name || d.host}))) return;
    const j = await ospDo({action: "remove", id: d.id}, T("Laite poistettu.")); if (j) $("ospForm").hidden = true;
  };
  $("ospRe").onclick = () => ospDo({action: "reconnect"}, T("Yhdistetään…"));
  $("ospBak").onclick = async () => {
    const d = ospDev(); if (!d) return;
    ospMsg(T("Haetaan varmuuskopiota…"));
    const r = await fetchT("/api/openspot/backup?id=" + encodeURIComponent(d.id), 60000).catch(e => null);
    if (!r || !r.ok) { let e = ""; try { e = (await r.json()).error; } catch (x) { /* */ } ospMsg(e || T("Varmuuskopio epäonnistui."), "bad"); return; }
    const blob = await r.blob(), cd = r.headers.get("Content-Disposition") || "", m = cd.match(/filename="([^"]+)"/);
    const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = m ? m[1] : "openspot.cfg"; document.body.appendChild(a); a.click();
    setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 1000);
    ospMsg(T("Varmuuskopio tallennettu: {f}", {f: a.download}), "ok");
  };
  const call = tg => ospDo({action: "quickcall", tg: +tg, ts: +$("ospTs").value, private: $("ospPriv").checked}, T("Pikakutsu lähetetty: {tg}", {tg}));
  $("ospCall").onclick = () => { const tg = $("ospTg").value.trim(); if (/^\d+$/.test(tg)) call(tg); else ospMsg(T("Anna puheryhmän numero."), "bad"); };
  $("ospTg").onkeydown = e => { if (e.key === "Enter") $("ospCall").click(); };
  $("ospSlots").onclick = e => { const b = e.target.closest("[data-tg]"); if (b) { $("ospTs").value = b.dataset.ts; $("ospPriv").checked = b.dataset.p === "1"; call(b.dataset.tg); } };
  $("ospProfGo").onclick = () => {
    const d = ospDev(), n = +$("ospProf").value; if (!d || n === d.active_cp) return;
    if (!confirm(T("Vaihdetaanko asetusprofiiliksi {p}? Laite käynnistyy uudelleen.", {p: (d.profiles[n] || "") + " (" + (n + 1) + ")"}))) return;
    ospDo({action: "profile", n}, T("Profiili vaihdettu, laite käynnistyy uudelleen."));
  };
  $("ospSmsGo").onclick = async () => {
    const to = $("ospSmsTo").value.trim(), text = $("ospSmsText").value.trim();
    if (!/^\d+$/.test(to) || !text) { ospMsg(T("Anna DMR ID ja viesti."), "bad"); return; }
    const j = await ospDo({action: "sms", dst: +to, text, group: $("ospSmsGrp").checked}, T("Viesti lähetetään…"));
    if (j) { $("ospSmsText").value = ""; ospSmsWait = true; }
  };
  $("ospSmsText").onkeydown = e => { if (e.key === "Enter") $("ospSmsGo").click(); };
  $("ospAprsGo").onclick = async () => {
    const to = $("ospAprsTo").value.trim().toUpperCase(), text = $("ospAprsText").value.trim();
    if (!to || !text) { ospMsg(T("Anna vastaanottaja ja viesti."), "bad"); return; }
    if (await ospDo({action: "aprs", to, text}, T("Viesti jonossa, laite odottaa kuittausta."))) $("ospAprsText").value = "";
  };
  $("ospAprsText").onkeydown = e => { if (e.key === "Enter") $("ospAprsGo").click(); };
  $("ospPocGo").onclick = async () => {
    const ric = $("ospRic").value.trim(), text = $("ospPocText").value.trim(), alert = $("ospPocAlert").checked;
    if (!/^\d+$/.test(ric) || (!text && !alert)) { ospMsg(T("Anna RIC ja viesti."), "bad"); return; }
    if (await ospDo({action: "pocsag", ric: +ric, text, alert}, T("Hakulaiteviesti jonossa."))) $("ospPocText").value = "";
  };
  $("ospPocText").onkeydown = e => { if (e.key === "Enter") $("ospPocGo").click(); };
  $("ospRestGo").onclick = async () => {
    const d = ospDev(), f = $("ospRestFile").files[0], n = +$("ospRestProf").value;
    if (!d || !f || isNaN(n)) { ospMsg(T("Valitse kohdeprofiili ja varmuuskopiotiedosto."), "bad"); return; }
    if (f.size > 65536) { ospMsg(T("Tiedosto ei ole openSPOTin asetusprofiili."), "bad"); return; }
    const name = (d.profiles[n] || T("(nimetön)")) + " (" + (n + 1) + ")";
    if (!confirm(T("Palautetaanko {f} profiiliin {p}? Profiilin nykyiset asetukset korvautuvat. Käytössä oleva profiili ei muutu.", {f: f.name, p: name}))) return;
    ospMsg(T("Palautetaan…"));
    let j; try { j = await (await fetchT(`/api/openspot/restore?id=${encodeURIComponent(d.id)}&profile=${n}`, 60000,
      {method: "POST", headers: {"Content-Type": "application/octet-stream"}, body: f})).json(); } catch (e) { j = {ok: false, error: String(e && e.message || e)}; }
    if (j.ok) { $("ospRestFile").value = ""; if (j.openspot) S.openspot = j.openspot; ospRender();
      ospMsg(T("Palautettu profiiliin {p}. Syötä yhteyden salasana laitteen web-liittymässä ennen kuin otat profiilin käyttöön.", {p: n + 1}), "ok"); }
    else ospMsg(j.error || T("Palautus epäonnistui."), "bad");
  };
  const dapMsg = (t, c) => { $("ospDapMsg").innerHTML = t ? `<span class="${c || ""}">${esc(t)}</span>` : ""; };
  $("ospDapCfg").onclick = e => {
    e.preventDefault(); const c = (S.config && S.config.dapnet) || {};
    $("ospDapUser").value = c.user || ""; $("ospDapPw").value = ""; $("ospDapPw").placeholder = c.has_password ? "********" : T("salasana");
    $("ospDapDef").value = c.group || ""; $("ospDapForm").hidden = !$("ospDapForm").hidden;
  };
  $("ospDapSave").onclick = async () => {
    const j = await api("/api/openspot", {action: "dapnet_save", user: $("ospDapUser").value, group: $("ospDapDef").value,
      ...($("ospDapPw").value ? {password: $("ospDapPw").value} : {})});
    if (j.ok) { if (S.config) S.config.dapnet = j.dapnet; $("ospDapForm").hidden = true; dapMsg(T("Tallennettu."), "ok"); ospDapRender(); }
    else dapMsg(j.error, "bad");
  };
  $("ospDapGo").onclick = async () => {
    const c = (S.config && S.config.dapnet) || {};
    const to = $("ospDapTo").value.trim(), text = $("ospDapText").value.trim(), group = $("ospDapGrp").value.trim() || c.group || "";
    if (!c.user || !c.has_password) { dapMsg(T("Anna ensin DAPNET-käyttäjätunnus ja salasana."), "bad"); $("ospDapForm").hidden = false; return; }
    if (!to || !text) { dapMsg(T("Anna vastaanottajan kutsu ja viesti."), "bad"); return; }
    if (!confirm(T("Lähetetäänkö viesti DAPNET-verkon lähetinryhmässä {g} kutsulle {c}?", {g: group, c: to}))) return;
    dapMsg(T("Lähetetään…"));
    const j = await api("/api/openspot", {action: "dapnet", to, text, group});
    if (j.ok) { if (S.config) S.config.dapnet = j.dapnet; $("ospDapText").value = ""; dapMsg(T("Lähetetty DAPNETiin."), "ok"); ospDapRender(); }
    else dapMsg(j.error, "bad");
  };
  $("ospDapText").onkeydown = e => { if (e.key === "Enter") $("ospDapGo").click(); };
  ospDapRender();
}
function ospDapRender() {
  const c = (S && S.config && S.config.dapnet) || {};
  if (!$("ospDapGrp").value && c.group) $("ospDapGrp").value = c.group;
  const sent = c.sent || [];
  $("ospDapMsg").dataset.sent = sent.length;
  const lst = sent.length ? `<h3>${esc(T("DAPNET-viestit"))}</h3>` + sent.map(m => `<div style="margin:3px 0"><span class="muted">${esc(fmtShort(m.t))}</span> → <b>${esc(m.to)}</b> <span class="muted">${esc(m.group)}</span>: ${esc(m.text)}</div>`).join("") : "";
  if (($("ospDap").dataset.l || "") !== lst) { let el = $("ospDapList"); if (!el) { el = document.createElement("div"); el.id = "ospDapList"; $("ospDap").appendChild(el); } el.innerHTML = lst; $("ospDap").dataset.l = lst; }
}
const OSP_APRS_ST = {rx: "vastaanotettu", queued: "jonossa", wait: "lähetetty", ack: "kuitattu", timeout: "ei kuittausta", cancel: "peruttu"};
const OSP_POC_ST = {queued: "jonossa", sent: "lähetetty", timeout: "aikakatkaisu"};
const OSP_DAPNET = {0: "ei käytössä", 1: "alustetaan", 2: "yhdistetään", 3: "yhdistetty"};
function ospCallOf(c) { const v = c.call || (c.src && !/^\d+$/.test(c.src) ? c.src : ""); return /^[A-Z0-9/-]+$/i.test(v) ? v : ""; }
function ospRender() {
  if (!ospInited || !S) return;
  const devs = ospDevs(), d = ospDev();
  $("ospCount").textContent = devs.length ? `· ${devs.filter(x => x.online).length}/${devs.length}` : "";
  const sel = devs.map(x => `<option value="${esc(x.id)}">${esc(x.name || x.host)}</option>`).join("");
  if ($("ospSel").dataset.k !== sel) { $("ospSel").innerHTML = sel; $("ospSel").dataset.k = sel; }
  if (d) $("ospSel").value = d.id;
  $("ospSel").style.display = devs.length > 1 ? "" : "none";
  ["ospEdit", "ospRe", "ospBak"].forEach(k => { $(k).style.display = d ? "" : "none"; });
  $("ospAdd").style.display = devs.filter(x => x.id !== "demo").length >= ((S.openspot && S.openspot.max) || 4) ? "none" : "";
  $("ospCtl").style.display = d ? "" : "none";
  if (!d) {
    $("ospStat").innerHTML = `<div class="muted">${esc(T("Ei laitteita. Lisää openSPOT-laite sen osoitteella ja web-liittymän salasanalla."))}</div>`;
    $("ospCalls").innerHTML = ""; $("ospCallsEmpty").style.display = "none"; $("ospSms").innerHTML = ""; $("ospAprsList").innerHTML = ""; $("ospPocList").innerHTML = "";
    $("ospAprsList").dataset.h = $("ospPocList").dataset.h = ""; ospDapRender(); return;
  }
  const st = d.status ? T(OSP_STATUS[d.status] || d.status) : "";
  const tal = d.talking;
  const head = `<b>${esc(d.name || d.host)}</b> <span class="muted" style="font-size:12px">${esc([d.model, d.fw && "fw " + d.fw, d.host].filter(Boolean).join(" · "))}</span>`;
  let body;
  if (!d.online) body = `<div style="margin:4px 0"><span class="${d.paused ? "warn" : "bad"}">${esc(d.error || T("Yhdistetään…"))}</span></div>`;
  else {
    const kv = (k, v) => v ? `<div><span class="k">${esc(T(k))}</span><span>${v}</span></div>` : "";
    const batt = d.batt && d.batt.percent != null ? esc(d.batt.percent + " %") + (OSP_BATT[d.batt.state] ? ` <span class="muted">${esc(T(OSP_BATT[d.batt.state]))}</span>` : (d.batt.state >= 6 ? ` <span class="bad">${esc(T("akkuvika"))}</span>` : "")) : "";
    const sig = [d.rssi != null ? esc(d.rssi + " dBm") : "", d.wifi != null ? esc(T("Wi-Fi {v} dBm", {v: d.wifi})) : ""].filter(Boolean).join(" · ");
    body = `<div class="ospstat">${kv("Tila", `<span class="ok">● ${esc(st || T("Yhdistetty"))}</span>`)}`
      + kv("Yhteys", d.connector ? esc(d.connector_name || "#" + d.connector) : `<span class="warn">${esc(T("Yhteystapaa ei ole valittu"))}</span>`)
      + kv("Puheryhmä / reflektori", d.connected_to ? `<b>${esc(d.connected_to)}</b>` : "–")
      + kv("Moodi", d.modem_mode && d.modem_mode !== "idle" ? esc(d.modem_mode) : "–")
      + kv("Signaali", sig) + kv("Akku", batt) + `</div>`;
    if (tal) body += `<div style="margin:2px 0 4px"><span class="livebadge">${esc(T("PUHE"))}</span> <b>${esc(tal.call || tal.src)}</b>${tal.call && tal.call !== tal.src ? ` <span class="muted">${esc(tal.src)}</span>` : ""}${tal.ta ? " " + esc(tal.ta) : ""} → ${esc(tal.dst)} <span class="muted">TS${esc(tal.ts)} · ${esc(tal.from_modem ? T("radiolta") : T("verkosta"))}</span></div>`;
  }
  const sh = head + body;
  if ($("ospStat").dataset.h !== sh) { $("ospStat").innerHTML = sh; $("ospStat").dataset.h = sh; }
  const dmr = !d.modem_mode || d.modem_mode === "DMR";
  $("ospSmsRow").hidden = !dmr; $("ospSmsOff").hidden = dmr;
  if (!dmr) $("ospSmsOff").textContent = T("Tekstiviestit toimivat vain, kun laite on DMR-tilassa (nyt {m}).", {m: d.modem_mode});
  const slots = (d.slots || []).map(s => `<button type="button" class="pill" data-tg="${esc(s[0])}" data-p="${s[1] ? 1 : 0}" data-ts="${s[2] ? 2 : 1}">${esc(s[0])}</button>`).join(" ");
  if ($("ospSlots").dataset.k !== slots) { $("ospSlots").innerHTML = slots ? `<span class="muted">${esc(T("Tallennetut"))}:</span> ` + slots : ""; $("ospSlots").dataset.k = slots; }
  const pk = d.id + "|" + (d.profiles || []).join("|") + "|" + d.active_cp;
  if (pk !== ospProfKey) {
    ospProfKey = pk;
    $("ospProf").innerHTML = (d.profiles || []).map((n, i) => `<option value="${i}">${i + 1}. ${esc(n || T("(nimetön)"))}${i === d.active_cp ? " ✓" : ""}</option>`).join("");
    if (d.active_cp != null) $("ospProf").value = d.active_cp;
  }
  $("ospCtl").querySelectorAll("button,input,select").forEach(el => { el.disabled = !d.online; });
  if (ospSmsWait && (d.sms_tx === "ok" || d.sms_tx === "fail")) {
    ospSmsWait = false;
    ospMsg(d.sms_tx === "ok" ? T("Viesti lähetetty.") : T("Viestin lähetys epäonnistui."), d.sms_tx === "ok" ? "ok" : "bad");
  }
  const calls = d.calls || [];
  $("ospCalls").innerHTML = calls.map(c => `<tr class="${c.dur == null ? "live" : ""}"><td>${esc(fmtTime(c.t))}</td><td><b${ospCallOf(c) ? ` data-q="${esc(ospCallOf(c))}"` : ""}>${esc(ospCallOf(c) || c.src)}</b>${ospCallOf(c) && ospCallOf(c) !== c.src ? ` <span class="muted">${esc(c.src)}</span>` : ""}${c.ta ? ` <span class="muted">${esc(c.ta)}</span>` : ""}</td>`
    + `<td>${esc(c.dst)}${c.private ? ` <span class="muted">${esc(T("yksityinen"))}</span>` : ""}</td>`
    + `<td>${esc([c.mode, c.mode === "DMR" ? "TS" + c.ts : "", c.data ? T("data") : "", c.from_modem ? T("radiolta") : T("verkosta")].filter(Boolean).join(" · "))}</td>`
    + `<td class="num">${c.dur == null ? `<span class="livebadge">${esc(T("PUHE"))}</span>` : c.dur < 1 ? "&lt; 1 s" : esc(dur(c.dur))}</td>`
    + `<td class="num">${c.ber == null ? "" : esc(dec(c.ber)) + " %"}</td><td class="num">${c.rssi ? esc(c.rssi) + " dBm" : ""}</td></tr>`).join("");
  $("ospCallsEmpty").style.display = calls.length ? "none" : "";
  const osb = d.kind === "osb";
  ["ospAprsRow", "ospPocRow", "ospRestRow"].forEach(k => { $(k).hidden = !osb; });
  $("ospOsbOnly").hidden = osb || !d.online;
  $("ospAprsCall").textContent = d.aprs_call ? T("lähettäjä {c}", {c: d.aprs_call}) : "";
  const ps = d.pocsag_state || {};
  $("ospPocState").textContent = [d.pocsag_freq ? dec((d.pocsag_freq / 1e6).toFixed(4)) + " MHz" : "",
    ps.state === 4 ? T("lähettää") : ps.state === 2 || ps.state === 3 ? T("odottaa {s} s", {s: ps.sec}) : "",
    d.dapnet != null && d.dapnet > 0 ? "DAPNET: " + T(OSP_DAPNET[d.dapnet] || "") : ""].filter(Boolean).join(" · ");
  const rk = d.id + "|" + (d.profiles || []).join("|") + "|" + d.active_cp;
  if ($("ospRestProf").dataset.k !== rk) {
    $("ospRestProf").dataset.k = rk;
    $("ospRestProf").innerHTML = (d.profiles || []).map((n, i) => i === d.active_cp ? "" : `<option value="${i}">${i + 1}. ${esc(n || T("(nimetön)"))}</option>`).join("");
  }
  if (d.restore) ospMsg(T("Palautetaan… {a}/{b}", {a: d.restore.done, b: d.restore.total}));
  const ap = d.aprs || [];
  const aph = ap.length ? `<h3>${esc(T("APRS-viestit (openSPOT3)"))}</h3>` + ap.map(a => `<div style="margin:3px 0"><span class="muted">${esc(fmtShort(a.t))}</span> `
    + (a.out ? `→ <b>${esc(a.call)}</b>` : `<b>${esc(a.call)}</b> →`) + `: ${esc(a.text)} <span class="${a.state === "ack" ? "ok" : a.state === "timeout" ? "bad" : "muted"}">${esc(T(OSP_APRS_ST[a.state] || ""))}</span></div>`).join("") : "";
  if ($("ospAprsList").dataset.h !== aph) { $("ospAprsList").innerHTML = aph; $("ospAprsList").dataset.h = aph; }
  const pc = d.pocsag || [];
  const pch = pc.length ? `<h3>${esc(T("POCSAG-hakulaiteviestit"))}</h3>` + pc.map(p => `<div style="margin:3px 0"><span class="muted">${esc(fmtShort(p.t))}</span> RIC <b>${esc(p.ric)}</b>${p.alert ? " 🔔" : ""}: ${esc(p.text)} <span class="${p.state === "sent" ? "ok" : p.state === "timeout" ? "bad" : "muted"}">${esc(T(OSP_POC_ST[p.state] || ""))}</span></div>`).join("") : "";
  if ($("ospPocList").dataset.h !== pch) { $("ospPocList").innerHTML = pch; $("ospPocList").dataset.h = pch; }
  ospDapRender();
  const sms = d.sms || [];
  $("ospSms").innerHTML = sms.length ? `<h3>${esc(T("Tekstiviestit"))}</h3>` + sms.map(m => `<div style="margin:3px 0"><span class="muted">${esc(fmtShort(m.t))}</span> <b>${esc(m.sent ? T("Lähetetty") : m.src)}</b> → ${esc(m.dst)}${m.group ? " " + esc(T("(ryhmä)")) : ""}: ${esc(m.text)}</div>`).join("") : "";
}
// APRS-digikattavuus
let dcBusy = false, dcData = null;
async function dcLoad() {
  if (dcBusy) return; dcBusy = true;
  $("dcSum").textContent = T("Haetaan…");
  try { dcData = await (await fetchT("/api/tools/digicover?days=" + encodeURIComponent($("dcDays").value), 60000)).json(); } catch (e) { dcData = {ok: false, error: String(e && e.message || e)}; }
  dcBusy = false; dcRender();
}
function dcRender() {
  if (!dcData) return;
  if (!dcData.ok) { $("dcSum").innerHTML = `<span class="bad">${esc(dcData.error || "")}</span>`; return; }
  const from = covHome() || gpsPos(), km = +$("dcKm").value;
  const list = (dcData.items || []).map(r => ({...r, km: from ? kmFrom(from, r.lat, r.lon) : null}))
    .filter(r => !km || r.km == null || r.km <= km).sort((a, b) => (a.km == null ? 1e9 : a.km) - (b.km == null ? 1e9 : b.km));
  const qrv = list.filter(r => r.status === "QRV"), ok = qrv.filter(r => r.via).length;
  $("dcCount").textContent = list.length ? `· ${ok}/${qrv.length}` : "";
  const cell = h => h ? `${esc(ago(h.last))} · ${esc(T("{n} pakettia", {n: h.n}))}${h.as ? ` <span class="muted">${esc(h.as)}</span>` : ""}` : "–";
  $("dcBody").innerHTML = list.map(r => {
    const st = r.status !== "QRV" ? `<span class="muted">${esc(r.status)}</span>` : r.via ? `<span class="ok">✓ ${esc(T("toistaa"))}</span>`
      : r.direct ? `<span class="warn">${esc(T("kuuluu, ei toistoja"))}</span>` : `<span class="bad">${esc(T("ei kuultu"))}</span>`;
    return `<tr class="${r.status !== "QRV" ? "dim" : ""}"><td><b>${esc(r.call)}</b></td><td>${esc(r.name)}</td><td class="num">${r.km == null ? "" : esc(D(r.km, r.km < 10 ? 1 : 0))}</td>`
      + `<td>${cell(r.via)}</td><td>${cell(r.direct)}</td><td>${st}</td></tr>`;
  }).join("");
  $("dcEmpty").style.display = list.length ? "none" : "";
  $("dcEmpty").textContent = T("Ei rekisteröityjä digejä valitulla alueella.");
  $("dcSum").innerHTML = !dcData.rx_on ? `<span class="warn">${esc(T("APRS-vastaanotto radiolla ei ole käytössä, joten kuultuja digejä ei ole. Ota se käyttöön: APRS → Asetukset → Radio ja yhteydet."))}</span>`
    : esc(T("{ok}/{n} lähialueen toiminnassa olevasta digistä on toistanut kuulemiasi paketteja {d} vrk:n aikana.", {ok, n: qrv.length, d: dcData.days}))
      + (dcData.rx_connected ? "" : ` <span class="warn">${esc(T("Radioyhteys on nyt poikki."))}</span>`);
}
// Radiosää: majakat (SRAL) ja onko niitä kuultu
let propBcn = null, propBcnAt = 0;
async function propBcnDraw(force) {
  if (!propMap || !propBcn || !propMap.hasLayer(propBcn)) return;
  if (!force && Date.now() - propBcnAt < 60000) return;
  propBcnAt = Date.now();
  let j; try { j = await (await fetchT("/api/tools/beacons?mins=" + encodeURIComponent(Math.max(60, +$("propWin").value || 60)), 60000)).json(); } catch (e) { return; }
  if (!j.ok) return;
  const groups = {};
  (j.items || []).forEach(r => { const k = r.call + "|" + r.lat.toFixed(3) + "|" + r.lon.toFixed(3); (groups[k] = groups[k] || []).push(r); });
  propBcn.clearLayers();
  Object.values(groups).forEach(g => {
    const r0 = g[0], heard = g.some(r => r.heard);
    const rows = g.sort((a, b) => a.freq - b.freq).map(r => `${esc(repMhz(r.freq))} MHz ${esc(repModes(r))}${r.status !== "QRV" ? " " + esc(r.status) : ""} – `
      + (r.heard ? `<span class="ok">${esc(T("kuultu {a}", {a: ago(r.heard.t)}))}</span> ${esc([r.heard.rc, r.heard.rp != null ? r.heard.rp + " dB" : "", r.heard.src === "rbn" ? "RBN" : "PSK Reporter"].filter(Boolean).join(" · "))}`
        : `<span class="muted">${esc(T("ei raportteja"))}</span>`)).join("<br>");
    L.marker([r0.lat, r0.lon], {icon: L.divIcon({className: "stamark", iconSize: [18, 18], iconAnchor: [9, 9],
        html: `<svg width="18" height="18" viewBox="0 0 20 20"><path d="M10 2 L18 18 L2 18 Z" fill="${heard ? col("--live") : col("--muted")}" stroke="${col("--bg")}" stroke-width="1.5"/></svg>`}),
      keyboard: false, title: r0.call})
      .bindPopup(`<div style="max-width:320px"><b>${esc(r0.call)}</b> ${esc(r0.name)}<br>${rows}<br><span class="muted">${esc(T("PSK Reporterin ja RBN:n raportit, jotka ohjelma saa (oma kutsu ja oma alue); kuulumattomuus ei tarkoita, että majakka olisi hiljaa."))}</span><br>`
        + `<a href="${esc(repUrl(r0))}" target="_blank" rel="noopener">automatic.sral.fi ↗</a></div>`).addTo(propBcn);
  });
}
document.addEventListener("click", e => { const b = e.target.closest("[data-los]"); if (b) { e.preventDefault(); losTo(+b.dataset.los); } });
document.addEventListener("click", e => { if (e.target.closest("[data-goloc]")) { e.preventDefault(); helpGoTarget("#locText"); } });

