// ---------------- loki (QSO) ----------------
const LOG_BANDS = ["160m", "80m", "60m", "40m", "30m", "20m", "17m", "15m", "12m", "10m", "6m", "4m", "2m", "1.25m", "70cm", "33cm", "23cm"];
let logRev = -1, logAll = false, logRows = [], qsoEdit = null, logSearchT = null;
const p2 = n => String(n).padStart(2, "0");
function utcDate(ts) { const d = new Date(ts * 1000); return `${d.getUTCFullYear()}-${p2(d.getUTCMonth() + 1)}-${p2(d.getUTCDate())}`; }
function utcHM(ts) { const d = new Date(ts * 1000); return `${p2(d.getUTCHours())}:${p2(d.getUTCMinutes())}`; }
function utcDT(ts) { return ts ? `${utcDate(ts)}T${utcHM(ts)}` : ""; }
function parseUtcDT(v) {
  const m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/.exec(v || "");
  return m ? Date.UTC(+m[1], +m[2] - 1, +m[3], +m[4], +m[5]) / 1000 : null;
}
function fillBands(sel, val) {
  if (!sel.options.length) sel.innerHTML = LOG_BANDS.map(b => `<option value="${b}">${b}</option>`).join("");
  sel.value = LOG_BANDS.includes(val) ? val : "70cm";
}
// Kartan tasovalinta pienennettäväksi: otsikko "Tasot (n/m)" avaa ja sulkee listan; tila muistetaan kartoittain
function foldLayers(ctrl, map, key) {
  const box = ctrl.getContainer();
  const head = document.createElement("button");
  head.type = "button"; head.className = "lfold-head";
  head.innerHTML = '<span class="chev">▾</span><span class="lbl"></span>';
  box.insertBefore(head, box.firstChild);
  L.DomEvent.disableClickPropagation(head); L.DomEvent.disableScrollPropagation(box);
  const count = () => {
    const all = box.querySelectorAll(".leaflet-control-layers-overlays input");
    const on = [...all].filter(i => i.checked).length;
    head.querySelector(".lbl").textContent = T("Tasot ({on}/{n})", {on, n: all.length});
    head.title = box.classList.contains("lfold") ? T("Näytä tasot") : T("Piilota tasot");
  };
  let folded = true;
  try { const v = localStorage.getItem(key); if (v !== null) folded = v === "1"; } catch (e) { /* oletus: pienennetty */ }
  box.classList.toggle("lfold", folded);
  head.onclick = () => {
    const f = !box.classList.contains("lfold");
    box.classList.toggle("lfold", f);
    try { localStorage.setItem(key, f ? "1" : "0"); } catch (e) { /* */ }
    count();
  };
  map.on("overlayadd overlayremove", () => setTimeout(count, 0));
  setTimeout(count, 0);
}
// ---------------- Toistinkartta (BrandMeister-välilehti, QSO-osion vaihtoehto) ----------------
let rptMap = null, rptCountries = null, rptLayers = {}, rptPts = null, rptKey = "", rptFitKey = "", rptSeen = 0, rptQsoSeen = -1;
let BM_PANEL = "qso", RPT_VIEW = "auto", bmPanelShown = null, rptFitted = false, rptVisible = false, rptLastView = null;
try { BM_PANEL = localStorage.getItem("bmm.bmPanel") === "map" ? "map" : "qso"; RPT_VIEW = localStorage.getItem("bmm.rptView") || "auto"; } catch (e) { /* oletukset */ }
const RPT_WORLD = [[-50, -165], [78, 175]];
const RPT_AREAS = {europe: [[35, -12], [71, 42]], namerica: [[14, -168], [72, -52]], asia: [[-10, 25], [58, 150]],
  oceania: [[-48, 110], [0, 180]], africa: [[-36, -19], [38, 52]], samerica: [[-56, -82], [13, -34]]};
function ccName(c) {
  try { return new Intl.DisplayNames([LANG], {type: "region"}).of(c) || c; } catch (e) { return c; }
}
function rptBox(c) {   // maan näkymälaatikko [[lat, lon], [lat, lon]]
  const x = rptCountries && rptCountries[c];
  return x ? [[x.v[1], x.v[0]], [x.v[3], x.v[2]]] : null;
}
function rptBounds(view) {
  const R = (S.rpt && S.rpt.region) || {countries: [], areas: []};
  if (view === "world") return RPT_WORLD;
  if (RPT_AREAS[view]) return RPT_AREAS[view];
  if (view && view.startsWith("c:")) return rptBox(view.slice(2)) || RPT_WORLD;
  if (view === "custom") return null;
  // automaattinen: seurattujen puheryhmien maat ja maanosat; muuten liikenteen mukaan
  if (R.areas.includes("world")) return RPT_WORLD;
  const boxes = R.countries.map(rptBox).filter(Boolean).concat(R.areas.map(a => RPT_AREAS[a]).filter(Boolean));
  if (!boxes.length) {
    const pts = (S.rpt && S.rpt.pts) || [];
    if (!pts.length) return RPT_WORLD;
    const lats = pts.map(p => p.lat), lons = pts.map(p => p.lon);
    return [[Math.min(...lats) - 1, Math.min(...lons) - 1], [Math.max(...lats) + 1, Math.max(...lons) + 1]];
  }
  let b = [[90, 180], [-90, -180]];
  boxes.forEach(x => { b = [[Math.min(b[0][0], x[0][0]), Math.min(b[0][1], x[0][1])], [Math.max(b[1][0], x[1][0]), Math.max(b[1][1], x[1][1])]]; });
  return b[1][1] - b[0][1] > 200 ? RPT_WORLD : b;
}
// Kartta on oikeasti näkyvissä (Leafletin välimuistissa oleva koko voi olla vanha, kun välilehti on piilossa).
const mapShown = m => { const el = m && m.getContainer(); return !!el && el.offsetWidth > 0 && el.offsetHeight > 0; };
// Piilotettu kartta ei saa reagoida ikkunan koon muutokseen (0 px:n koko siirtäisi keskipistettä): Leafletin oma
// koonseuranta pois (trackResize: false) ja koko päivitetään vain näkyvälle kartalle.
function watchMapSize(m, onShow) {
  let vis = false;
  new ResizeObserver(() => {
    const now = mapShown(m), became = now && !vis;
    vis = now;
    if (!now) return;
    if (onShow) onShow(became); else m.invalidateSize();
  }).observe(m.getContainer());
}
function rptFit(force) {
  if (!rptMap || !mapShown(rptMap)) return;
  const R = (S && S.rpt && S.rpt.region) || {};
  const key = RPT_VIEW + "|" + (rptCountries ? Object.keys(rptCountries).length : 0) + "|" + JSON.stringify(R) + "|" + (RPT_VIEW === "auto" && !(R.countries || []).length && !(R.areas || []).length ? ((S && S.rpt && S.rpt.pts) || []).length > 0 : "");
  if (!force && key === rptFitKey && rptFitted) return;
  rptFitKey = key; rptFitted = true;
  if (RPT_VIEW === "custom") {
    try { const v = JSON.parse(localStorage.getItem("bmm.rptCustom") || "null"); if (v) { rptMap.setView([v[0], v[1]], v[2]); return; } } catch (e) { /* */ }
  }
  rptMap.fitBounds(rptBounds(RPT_VIEW), {padding: [24, 24], animate: false});
}
function fillRptRegion() {
  const R = (S && S.rpt && S.rpt.region) || {countries: []};
  const opts = [["auto", T("Automaattinen (seuratut puheryhmät)")], ["world", T("Maailma")], ["europe", T("Eurooppa")]]
    .concat(R.countries.map(c => ["c:" + c, ccName(c)]));
  if (RPT_VIEW.startsWith("c:") && !R.countries.includes(RPT_VIEW.slice(2))) opts.push([RPT_VIEW, ccName(RPT_VIEW.slice(2))]);
  opts.push(["custom", T("Tallennettu näkymä")], ["save", T("Tallenna nykyinen näkymä")]);
  const h = opts.map(([v, t]) => `<option value="${esc(v)}">${esc(t)}</option>`).join("");
  const sel = $("rptRegion");
  if (sel.dataset.html !== h) { sel.innerHTML = h; sel.dataset.html = h; }
  sel.value = RPT_VIEW;
}
async function rptInit() {
  if (rptMap || !window.L) return;
  rptMap = L.map("rptMap", {zoomControl: true, zoomSnap: 0.25, attributionControl: true, minZoom: 1, maxZoom: 12, trackResize: false}).setView([60, 20], 3);
  rptMap.attributionControl.setPrefix(false); fsControl(rptMap);
  rptMap.attributionControl.addAttribution("Natural Earth · BrandMeister");
  rptPts = L.layerGroup().addTo(rptMap);
  try {
    const w = await (await fetchT("/static/countries.json", 20000)).json();
    rptCountries = {};
    w.countries.forEach(c => {
      rptCountries[c.c] = c;
      const polys = c.r.map(r => { const ll = []; for (let i = 0; i + 1 < r.length; i += 2) ll.push([r[i + 1], r[i]]); return ll; });
      rptLayers[c.c] = L.polygon(polys, {weight: 0.8, color: col("--muted"), opacity: 0.45, fillColor: col("--covland"), fillOpacity: 1, interactive: true})
        .bindTooltip(() => { const n = ((S.rpt && S.rpt.cc) || {})[c.c] || 0; return esc(ccName(c.c)) + (n ? " – " + esc(T("{n} lähetystä", {n})) : ""); }, {sticky: true})
        .addTo(rptMap);
    });
    rptPts.bringToFront && rptPts.eachLayer(l => l.bringToFront && l.bringToFront());
  } catch (e) { /* ei pohjakarttaa */ }
  rptMap.on("zoomend", () => { rptKey = ""; renderRpt(); });
  // näkymä talteen, jotta välilehden vaihdon jälkeen palataan samaan kohtaan (piilotettu kartta on 0 px:n kokoinen)
  rptMap.on("moveend", () => { if (mapShown(rptMap)) rptLastView = [rptMap.getCenter(), rptMap.getZoom()]; });
  watchMapSize(rptMap, became => {
    rptVisible = true;
    if (became) {
      rptMap.invalidateSize({pan: false});
      // palataan viimeksi nähtyyn näkymään vain, jos se on valitun alueen kohdalla; muuten sovitetaan alueeseen
      const ok = rptFitted && rptLastView && (RPT_VIEW === "custom" || L.latLngBounds(rptBounds(RPT_VIEW)).pad(0.6).contains(rptLastView[0]));
      if (ok) rptMap.setView(rptLastView[0], rptLastView[1], {animate: false});
      else rptFit(true);
    } else { rptMap.invalidateSize(); rptFit(); }
  });
  rptKey = ""; rptFitKey = "";
}
function renderRpt() {
  if (!rptMap || !S.rpt) return;
  rptFit();
  const R = S.rpt, z = rptMap.getZoom(), t = now();
  const key = JSON.stringify([R.pts, R.cc, Math.floor(t / 15), z < 3.5]);
  if (key === rptKey) return;
  rptKey = key;
  // maat: puhujien maatunnusten mukaan, kun koko maailma tai useampi maa näkyy
  const maxc = Math.max(1, ...Object.values(R.cc || {}));
  const land = col("--covland"), acc = col("--accent");
  Object.entries(rptLayers).forEach(([c, l]) => {
    const n = (R.cc || {})[c] || 0;
    if (z < 3.5 && n) l.setStyle({fillColor: acc, fillOpacity: 0.35 + 0.55 * Math.log(1 + n) / Math.log(1 + maxc)});
    else l.setStyle({fillColor: land, fillOpacity: 1});
  });
  rptPts.clearLayers();
  (R.pts || []).forEach(p => {
    const live = p.act.length > 0, age = Math.max(0, t - p.last);
    const op = live ? 1 : Math.max(0.25, 1 - age / (R.window || 1800));
    const m = L.circleMarker([p.lat, p.lon], {radius: live ? 7 : (p.hs ? 4 : 5.5), weight: live ? 3 : 1.5,
      color: live ? acc : col("--text"), opacity: op, fillColor: live ? acc : (p.hs ? col("--muted") : acc),
      fillOpacity: live ? 0.9 : 0.55 * op, dashArray: p.hs && !live ? "2 2" : null, className: live ? "rptlive" : ""});
    const head = p.hs ? T("Hotspot (sijainti karkeistettu)") : `${esc(p.dev || ("ID " + p.id))}${p.city ? " · " + esc(p.city) : ""}`;
    const rows = p.act.map(a => `<b>${esc(a.call)}</b> TG ${esc(a.tg)} – <span class="ok">${esc(T("lähettää"))}</span>`)
      .concat(p.recent.map(a => `${esc(a.call)} TG ${esc(a.tg)} – ${esc(ago(a.t))}`));
    m.bindTooltip(`<b>${p.hs ? esc(head) : head}</b><br>${rows.join("<br>")}<br><span class="muted">${esc(T("{n} lähetystä / 30 min", {n: p.n}))}</span>`);
    if (live) m.bindTooltip(esc(p.act.map(a => a.call).join(", ")), {permanent: true, direction: "right", offset: [8, 0], className: "rptlab"});
    m.addTo(rptPts);
  });
  const shown = (R.pts || []).length;
  $("rptInfo").textContent = T("Kartalla {n} toistinta tai hotspottia.", {n: shown})
    + (R.nopos ? " " + T("{n} lähetystä laitteista, joiden sijaintia ei tiedetä.", {n: R.nopos}) : "")
    + (R.pending ? " " + T("Haetaan {n} laitteen sijaintia BrandMeisterista…", {n: R.pending}) : "");
}
function applyBmPanel() {
  const map = BM_PANEL === "map";
  bmPanelShown = BM_PANEL;
  $("bmPanel").value = BM_PANEL;
  $("rptPane").style.display = map ? "" : "none";
  $("qsoPane").style.display = map ? "none" : "";
  $("rptRegion").style.display = map ? "" : "none";
  $("bmPanelTitle").textContent = map ? T("Toistinkartta") : T("Kirjaa yhteys (QSO) lokiin");
  fillRptRegion();
  if (map) rptInit().then(() => {
    if (!rptMap) return;
    rptVisible = $("rptMap").offsetWidth > 0;
    rptMap.invalidateSize({pan: false}); rptFitted = false; rptFit(true); rptKey = ""; renderRpt();
  });
  else { try { rptQsoSeen = (S.log && S.log.candidates || []).length; } catch (e) { /* */ } }
}
$("bmPanel").onchange = () => {
  BM_PANEL = $("bmPanel").value;
  try { localStorage.setItem("bmm.bmPanel", BM_PANEL); } catch (e) { /* */ }
  applyBmPanel(); if (S) renderQso();
};
$("rptRegion").onchange = () => {
  let v = $("rptRegion").value;
  if (v === "save") {
    if (rptMap) { const c = rptMap.getCenter(); try { localStorage.setItem("bmm.rptCustom", JSON.stringify([c.lat, c.lng, rptMap.getZoom()])); } catch (e) { /* */ } }
    v = "custom";
  }
  RPT_VIEW = v;
  try { localStorage.setItem("bmm.rptView", v); } catch (e) { /* */ }
  rptLastView = null; fillRptRegion(); rptFitted = false; rptFit(true);
};
$("qsoBadge").onclick = e => { e.preventDefault(); BM_PANEL = "qso"; try { localStorage.setItem("bmm.bmPanel", "qso"); } catch (x) { /* */ } applyBmPanel(); renderQso(); };
function renderQso() {
  const L = S.log; if (!L) return;
  if (bmPanelShown !== BM_PANEL || $("bmPanel").value !== BM_PANEL) applyBmPanel();
  if (BM_PANEL === "map") {
    const n = (L.candidates || []).length;
    if (rptQsoSeen < 0) rptQsoSeen = n;          // avattaessa olemassa olevat eivät ole uusia
    $("qsoCount").style.display = "none";
    $("qsoBadge").style.display = n > rptQsoSeen ? "" : "none";
    $("qsoBadge").textContent = T("● uusi yhteysehdokas ({n})", {n});
    if (n < rptQsoSeen) rptQsoSeen = n;
    if (TAB === "seuranta") {
      fillRptRegion(); renderRpt();
      if (Date.now() - rptSeen > 60000) { rptSeen = Date.now(); fetch("/api/rptmap/seen").catch(() => {}); }
    }
  } else { $("qsoBadge").style.display = "none"; $("qsoCount").style.display = ""; }
  $("qsoNoCall").style.display = L.my_call ? "none" : "";
  const c = L.candidates || [];
  $("qsoCount").textContent = c.length ? `(${c.length})` : "";
  $("qsoEmpty").style.display = c.length || !L.my_call ? "none" : "";
  $("qsoLogInfo").textContent = T("Lokissa {n} yhteyttä.", {n: L.count});
  const h = c.map(q => `<tr class="${q.active ? "live" : ""}">
      <td style="white-space:nowrap">${esc(utcHM(q.start))}–${esc(utcHM(q.end))}</td>
      <td><b>${esc(q.call)}</b></td><td>${esc(q.name)}</td>
      <td>${q.private ? esc(T("yksityispuhelu")) : `TG ${esc(q.tg)}${q.tg_name ? ` <span class="muted">${esc(q.tg_name)}</span>` : ""}`}</td>
      <td class="num">${esc(q.turns)}</td>
      <td style="white-space:nowrap">${q.active ? `<span class="ok">${esc(T("käynnissä"))}</span>` : `<span class="muted">${esc(T("päättynyt"))}</span>`}</td>
      <td style="white-space:nowrap"><button class="primary" data-qadd="${esc(q.id)}">${esc(T("Lisää lokiin"))}</button>
        <button data-qskip="${esc(q.id)}">${esc(T("Ohita"))}</button></td></tr>`).join("");
  if ($("qsoBody").dataset.html !== h) { $("qsoBody").innerHTML = h; $("qsoBody").dataset.html = h; }
  if (TAB === "lokit") { renderQrzState(); renderWsjtx(); if (L.rev !== logRev) loadLog(); }
  if (TAB === "winlink") renderWinlink();
}
$("qsoBody").addEventListener("click", async e => {
  const a = e.target.closest("button[data-qadd]"), k = e.target.closest("button[data-qskip]");
  if (a) {
    let j; try { j = await (await fetchT("/api/log/candidate/" + encodeURIComponent(a.dataset.qadd), 15000)).json(); } catch (err) { return; }
    if (j.ok) openQso(j.qso);
  } else if (k) {
    await api("/api/log/dismiss", {id: k.dataset.qskip});
  }
});
const MODE_QUICK = ["SSB", "CW", "AM", "FM", "RTTY", "PSK31", "DSTAR", "DMR", "C4FM"];
const MODE_NAME = {DSTAR: "D-STAR"};
const ADIF_MODE = {DMR: "DIGITALVOICE / DMR", DSTAR: "DIGITALVOICE / DSTAR", C4FM: "DIGITALVOICE / C4FM", M17: "DIGITALVOICE / M17",
  FREEDV: "DIGITALVOICE / FREEDV", PSK31: "PSK / PSK31", PSK63: "PSK / PSK63", PSK125: "PSK / PSK125", FT4: "MFSK / FT4",
  JS8: "MFSK / JS8", Q65: "MFSK / Q65", LSB: "SSB / LSB", USB: "SSB / USB"};
function modeList() { return ((S.log && S.log.modes) || []).map(m => m[0]); }
function modeRst(m) { const x = ((S.log && S.log.modes) || []).find(k => k[0] === m); return x ? x[1] : "59"; }
function fillModeSelect(sel, val, blank) {
  const h = (blank ? `<option value="">${esc(T("Kaikki tilat"))}</option>` : "") +
    modeList().map(m => `<option value="${esc(m)}">${esc(MODE_NAME[m] || m)}</option>`).join("");
  if (sel.dataset.h !== h) { sel.innerHTML = h; sel.dataset.h = h; }
  sel.value = val || "";
}
function setQsoMode(m, fromUser) {
  const prev = $("qMode").value;
  $("qMode").value = m;
  $("qModeBtns").querySelectorAll("button").forEach(b => { b.classList.toggle("on", b.dataset.m === m); b.setAttribute("aria-pressed", b.dataset.m === m); });
  if (fromUser && prev && prev !== m) {   // raportin oletus seuraa tilaa (59 / 599), ellei sitä ole muutettu
    for (const id of ["qRstS", "qRstR"]) if (!$(id).value || $(id).value === modeRst(prev)) $(id).value = modeRst(m);
    if (!$("qProp").dataset.user) $("qProp").value = modeProp(m);   // etenemistapa seuraa tilaa (DMR → internet)
  }
  $("qAdif").textContent = T("ADIF-tila: {m}.", {m: ADIF_MODE[m] || m});
}
$("qModeBtns").innerHTML = MODE_QUICK.map(m => `<button type="button" class="modebtn" data-m="${m}">${MODE_NAME[m] || m}</button>`).join("");
$("qModeBtns").addEventListener("click", e => { const b = e.target.closest("button[data-m]"); if (b) setQsoMode(b.dataset.m, true); });
$("qMode").onchange = () => setQsoMode($("qMode").value, true);
$("logMode").onchange = () => loadLog();
$("logProp").onchange = () => loadLog();
$("logQsl").onchange = () => loadLog();
rememberSel("logMode", "bmm.logMode"); rememberSel("logProp", "bmm.logProp"); rememberSel("logQsl", "bmm.logQsl");
$("qProp").onchange = () => { $("qProp").dataset.user = "1"; };
function openQso(q) {
  q = q || {};
  // tunniste vain lokin numeerinen id (käytetään osoitteessa)
  qsoEdit = {id: Number.isInteger(q.id) && q.id > 0 ? q.id : null, candidate: q.candidate || null, tg: q.tg, via: q.via};
  const lc = S.config.log || {};
  $("qsoTitle").textContent = T(q.id ? "Muokkaa yhteyttä" : "Yhteys lokiin");
  $("qSave").textContent = T(q.id ? "Tallenna" : "Lisää lokiin");
  $("qCall").value = q.call || ""; $("qName").value = q.name || "";
  const t = q.start || now();
  $("qStart").value = utcDT(t); $("qEnd").value = utcDT(q.end || (q.id ? null : t));
  fillBands($("qBand"), q.band || lc.band); $("qFreq").value = q.freq || "";
  const mode = q.mode_label || (q.id ? "DMR" : lc.mode || "DMR");
  fillModeSelect($("qMode"), ""); $("qMode").value = ""; setQsoMode(mode, false);
  const rst = modeRst(mode) === "59" ? (lc.rst || "59") : modeRst(mode);
  $("qRstS").value = q.rst_sent || (q.id ? "" : rst); $("qRstR").value = q.rst_rcvd || (q.id ? "" : rst);
  $("qQth").value = q.qth || ""; $("qGrid").value = q.grid || ""; $("qComment").value = q.comment || "";
  const rp = ["pota", "wwff", "sota"].find(k => q[k + "_ref"]) || "";
  $("qRefProg").value = rp; $("qRef").value = rp ? q[rp + "_ref"] : ""; $("qEvent").value = q.contest_id || "";
  const ct = ctCfg(), ctOn = !q.id && ct.on && ct.id;
  if (ctOn && !q.contest_id) $("qEvent").value = ct.id;
  $("qStx").value = q.stx || (ctOn ? ctNextStx(ct) : ""); $("qStx").dataset.auto = !q.stx && ctOn ? "1" : "";
  $("qSrx").value = q.srx || ""; $("qDx").innerHTML = "";
  const ymd = v => v && v.length === 8 ? `${v.slice(0, 4)}-${v.slice(4, 6)}-${v.slice(6)}` : "";
  $("qCardSent").value = ymd(q.card_sent); $("qCardRcvd").value = ymd(q.card_rcvd); $("qQslVia").value = q.qsl_via || "";
  $("qRefHint").textContent = rp && q.act_name ? q.act_name : ""; qRefAuto = !rp && !q.id;
  if (!q.id) qRefLookup();
  $("qProp").value = q.prop_mode != null ? q.prop_mode : modeProp(mode); $("qProp").dataset.user = q.id ? "1" : "";
  $("qDelete").style.display = q.id ? "" : "none";
  const remote = [q.qrz_logid && "QRZ", q.hamqth_logid && "HamQTH", q.hrdlog_logid && "HRDLog"].filter(Boolean);
  $("qDelRemoteL").style.display = q.id && remote.length ? "" : "none"; $("qDelRemote").checked = false;
  $("qDelRemoteT").textContent = T("poista myös palvelusta: {s}", {s: remote.join(", ")});
  const mine = S.act && S.act.mine;
  $("qInfo").textContent = q.id ? [SVCS.filter(s => q[s + "_status"]).map(s => `${SVC_NAME[s]}: ${svcLabel(q, s)[1]}`).join(" · "),
    [q.my_pota_ref, q.my_wwff_ref, q.my_sota_ref].some(Boolean) ? T("Oma kohde: {r}", {r: [q.my_pota_ref, q.my_wwff_ref, q.my_sota_ref].filter(Boolean).join(" · ")}) : ""].filter(Boolean).join(" · ")
    : mine ? T("Oma aktivointi: {r}", {r: [mine.pota, mine.wwff, mine.sota].filter(Boolean).join(" · ")}) : "";
  $("qErr").textContent = ""; $("qDelete").dataset.armed = "";
  // tyhjä lomake: taajuus ja tila radiosta, jos käyttäjä kirjaa muuta kuin DMR:ää (muuten painikkeesta)
  if (!q.id && !q.candidate && !q.call && !q.freq && !q.mode_label && (lc.mode || "DMR") !== "DMR") qsoFromRig();
  $("qsoBg").classList.add("open");
  setTimeout(() => (q.call ? $("qRstR") : $("qCall")).focus(), 50);
}
const qsoClose = () => $("qsoBg").classList.remove("open");
$("qsoClose").onclick = qsoClose; $("qCancel").onclick = qsoClose;
$("qsoBg").addEventListener("click", e => { if (e.target === $("qsoBg")) qsoClose(); });
document.addEventListener("keydown", e => { if (e.key === "Escape") qsoClose(); });
$("qSave").onclick = async () => {
  $("qErr").textContent = "";
  const start = parseUtcDT($("qStart").value), end = parseUtcDT($("qEnd").value);
  if (!start) { $("qErr").textContent = T("Anna alkuaika"); return; }
  const j = await api("/api/log", {id: qsoEdit.id, candidate: qsoEdit.candidate, tg: qsoEdit.tg, via: qsoEdit.via,
    call: $("qCall").value, name: $("qName").value, start, end, band: $("qBand").value, freq: $("qFreq").value, mode_label: $("qMode").value,
    rst_sent: $("qRstS").value, rst_rcvd: $("qRstR").value, qth: $("qQth").value, grid: $("qGrid").value, comment: $("qComment").value,
    prop_mode: $("qProp").value, stx: $("qStx").value, srx: $("qSrx").value, ...qRefs(),
    card_sent: $("qCardSent").value.replace(/-/g, ""), card_rcvd: $("qCardRcvd").value.replace(/-/g, ""), qsl_via: $("qQslVia").value.trim()});
  if (!j.ok) { $("qErr").textContent = j.error; return; }
  qsoClose(); logRev = -1; if (TAB === "lokit") loadLog();
};
// Aktivointikohde (POTA/WWFF/SOTA) ja tapahtuma (CONTEST_ID, esim. JOTA)
let qRefAuto = false, qRefTimer = null;
function qRefs() {
  const p = $("qRefProg").value, r = $("qRef").value.trim().toUpperCase();
  return {pota_ref: p === "pota" ? r : "", wwff_ref: p === "wwff" ? r : "", sota_ref: p === "sota" ? r : "",
    contest_id: $("qEvent").value.trim().toUpperCase()};
}
async function qRefLookup() {
  const call = $("qCall").value.trim(), edit = qsoEdit.id;
  // kutsu ja bandi viestin rungossa, ei osoitteessa (osoite pysyy kiinteänä)
  const j = await api("/api/activations/ref", {call, band: $("qBand").value, mode: $("qMode").value, id: edit || null});
  if (!j || !j.ok || qsoEdit.id !== edit || $("qCall").value.trim() !== call) return;
  qDxShow(j);
  if (edit) return;
  if (j.contest && $("qStx").dataset.auto === "1") $("qStx").value = j.contest.stx;   // palvelimen seuraava numero
  if (j.jota && !$("qEvent").value) $("qEvent").value = "JOTA";
  if (!qRefAuto) return;
  if (j.ref) { $("qRefProg").value = j.ref.prog; $("qRef").value = j.ref.ref; $("qRefHint").textContent = T("Aktivoi nyt: {n}", {n: j.ref.name || j.ref.ref}); }
  else if ($("qRefHint").textContent) { $("qRefProg").value = ""; $("qRef").value = ""; $("qRefHint").textContent = ""; }
}
$("qCall").addEventListener("input", () => { clearTimeout(qRefTimer); qRefTimer = setTimeout(qRefLookup, 500); });
$("qBand").addEventListener("change", () => qRefLookup());
$("qMode").addEventListener("change", () => qRefLookup());
$("qStx").addEventListener("input", () => { $("qStx").dataset.auto = ""; });
$("qModeBtns").addEventListener("click", () => setTimeout(qRefLookup, 0));
function qDxShow(j) {   // kirjauslomake: kutsun maa, uusi maa / kaista ja kilpailun tupla
  const p = [];
  if (j.dupe) p.push(`<span class="dupe">${esc(T("TUPLA: pidetty jo {b} {t} UTC", {b: j.dupe.band || "", t: utcDate(j.dupe.start) + " " + utcHM(j.dupe.start)}))}</span>`);
  if (j.dxcc) p.push(`${esc(j.dxcc.flag || "")} ${esc(j.dxcc.name)}${j.dxcc.new ? ` <span class="newdx">${esc(T("uusi maa!"))}</span>`
    : j.dxcc.new_band ? ` <span class="newdx">${esc(T("uusi kaista"))}</span>` : ""}`);
  $("qDx").innerHTML = p.join(" · ");
}
for (const id of ["qRefProg", "qRef"]) $(id).addEventListener("input", () => { qRefAuto = false; $("qRefHint").textContent = ""; });
$("qDelete").onclick = async () => {
  if (!$("qDelete").dataset.armed) { $("qDelete").dataset.armed = "1"; $("qDelete").textContent = T("Vahvista poisto"); return; }
  const qid = parseInt(qsoEdit.id, 10); if (!(qid > 0)) return;
  try { await fetchT(`/api/log/${qid}?remote=${$("qDelRemote").checked ? 1 : 0}`, 15000, {method: "DELETE"}); } catch (e) { /* */ }
  $("qDelete").textContent = T("Poista"); qsoClose(); logRev = -1; loadLog();
};
// PSK Reporter -tila: [luokka, teksti, selitys]
const PSKR_ST = {queued: ["muted", "odottaa", "Lähtee seuraavassa paketissa (noin 5 min välein)"], sent: ["ok", "✓", "Ilmoitettu PSK Reporteriin"],
  test: ["muted", "koe", "Lähetetty testivastaanottimeen"], "skip-inet": ["muted", "ohitettu (internet)", "Internetin, toistimen tai EchoLinkin kautta – ei ilmoiteta"],
  "skip-nofreq": ["muted", "ohitettu (ei taajuutta)", "Taajuus puuttuu – ei ilmoiteta"], "skip-old": ["muted", "ohitettu (vanha)", "Yli vuorokauden vanha – ei ilmoiteta"]};
const SVCS = ["qrz", "eqsl", "hamqth", "wavelog", "clublog", "hrdlog"],
  SVC_NAME = {qrz: "QRZ", eqsl: "eQSL", hamqth: "HamQTH", wavelog: "Wavelog", clublog: "Club Log", hrdlog: "HRDLog"};
const ASSISTED = ["INTERNET", "RPT", "ECH"];
function modeProp(m) { const e = ((S.log && S.log.modes) || []).find(x => x[0] === m); return e && e[2] != null ? e[2] : (["DMR", "DSTAR", "C4FM", "M17"].includes(m) ? "INTERNET" : ""); }
function svcLabel(r, svc) {
  return {ok: ["ok", "✓"], queued: ["muted", T("jonossa")], error: ["warn", T("virhe – yritetään uudelleen")],
          failed: ["bad", T("hylätty")], auth: ["bad", T(svc === "eqsl" || svc === "clublog" ? "tunnus tai salasana ei kelpaa"
            : svc === "hrdlog" ? "kutsu tai upload code ei kelpaa" : "API-avain ei kelpaa")],
          skip: ["muted", T("ohitettu (internet)")]}[r[svc + "_status"]] || ["muted", "–"];
}
function qrzLabel(r) { return svcLabel(r, "qrz"); }
const QSL_SVCS = ["qrz", "eqsl", "lotw"], QSL_NAME = {qrz: "QRZ", eqsl: "eQSL", lotw: "LoTW"};
function qslDate(v) { return v && v.length === 8 ? `${v.slice(0, 4)}-${v.slice(4, 6)}-${v.slice(6)}` : ""; }
function qslCell(r) {
  const b = QSL_SVCS.filter(s => r["qsl_" + s]).map(s => {
    const d = qslDate(r["qsl_" + s]);
    return `<span class="qslb" title="${esc(T("Vahvistettu: {s}", {s: QSL_NAME[s]}) + (d ? " " + d : ""))}">${esc(QSL_NAME[s])}</span>`;
  });
  return b.join("") || `<span class="muted">–</span>`;
}
// ---------- ADIF-tuonti ja tuonti QRZ:sta ----------
let importPending = null;     // {kind: "adif"|"qrz", text}
function importShow(msg, goText) {
  $("logImportBar").style.display = "";
  $("logImportMsg").textContent = msg;
  $("btnLogImportGo").style.display = goText ? "" : "none";
  $("btnLogImportGo").textContent = goText || "";
  $("btnLogImportGo").disabled = false;
}
function importSummary(j) {
  let m = T("Tiedostossa {t} yhteyttä: {n} uutta, {d} on jo lokissa, {b} virheellistä.", {t: j.total, n: j.new, d: j.dup, b: j.bad});
  if ((j.errors || []).length) m += " " + T("Esim. {e}", {e: j.errors.slice(0, 2).join("; ")});
  return m;
}
$("btnLogImport").onclick = () => { $("logImportFile").value = ""; $("logImportFile").click(); };
$("logImportFile").onchange = async () => {
  const f = $("logImportFile").files[0]; if (!f) return;
  if (f.size > 20 * 1024 * 1024) { importShow(T("Tiedosto on liian suuri (yli 20 Mt).")); return; }
  importShow(T("Luetaan {f}…", {f: f.name}));
  let text; try { text = await f.text(); } catch (e) { importShow(T("Tiedoston luku epäonnistui.")); return; }
  const j = await api("/api/log/import", {adif: text, dry: true});
  if (!j.ok) { importShow(T("Virhe: {e}", {e: j.error || "?"})); return; }
  importPending = {kind: "adif", text};
  importShow(importSummary(j), j.new ? T("Tuo {n} yhteyttä", {n: j.new}) : "");
};
$("btnLogImportGo").onclick = async () => {
  if (!importPending) return;
  $("btnLogImportGo").disabled = true;
  const j = importPending.kind === "adif" ? await api("/api/log/import", {adif: importPending.text, dry: false})
    : await api("/api/log/import/qrz", {dry: false});
  importPending = null;
  importShow(j.ok ? T("Tuotiin {n} yhteyttä lokiin.", {n: j.new}) : T("Virhe: {e}", {e: j.error || "?"}));
  logRev = -1; loadLog();
};
$("btnLogImportCancel").onclick = () => { importPending = null; $("logImportBar").style.display = "none"; };
$("btnQrzImport").onclick = async () => {
  $("qrzImportErr").textContent = T("Haetaan QRZ-lokia…");
  const j = await api("/api/log/import/qrz", {dry: true});
  if (!j.ok) { $("qrzImportErr").textContent = T("Virhe: {e}", {e: j.error || "?"}); return; }
  $("qrzImportErr").textContent = "";
  importPending = {kind: "qrz"};
  importShow(T("QRZ-lokissa {t} yhteyttä: {n} puuttuu omasta lokista, {d} on jo lokissa, {b} virheellistä.", {t: j.total, n: j.new, d: j.dup, b: j.bad}),
    j.new ? T("Tuo {n} yhteyttä", {n: j.new}) : "");
  $("logImportBar").scrollIntoView({block: "center", behavior: "smooth"});
};
// ---------- vahvistukset ----------
function renderQslState() {
  const Q = (S.log && S.log.qsl) || {}, st = Q.state || {}, av = Q.avail || {}, cnt = Q.counts || {};
  $("qslHead").textContent = Q.auto && QSL_SVCS.some(s => av[s]) ? T("· automaattinen") : "";
  const parts = QSL_SVCS.map(s => {
    const x = st[s] || {};
    let t = `<b>${esc(QSL_NAME[s])}</b>: `;
    if (!av[s]) t += esc(T(s === "lotw" ? "aseta käyttäjätunnus ja salasana" : s === "qrz" ? "aseta API-avain QRZ Logbook -osiossa" : "aseta salasana eQSL-osiossa"));
    else if (x.ok === false) t += `<span class="bad">${esc(T("Virhe: {e}", {e: x.error || "?"}))}</span>`;
    else if (x.checked) t += esc(T("haettu {t}", {t: ago(x.checked)})) + (x.new != null ? esc(" · " + T("{n} uutta", {n: x.new})) : "");
    else t += esc(T("ei vielä haettu"));
    return t + esc(" · " + T("vahvistettuja lokissa {n}", {n: cnt[s] || 0}));
  });
  if (Q.busy) parts.unshift(`<span class="warn">${esc(T("Haku käynnissä…"))}</span>`);
  const h = parts.join("<br>");
  if ($("qslState").dataset.html !== h) { $("qslState").innerHTML = h; $("qslState").dataset.html = h; }
  ["btnQslSync", "btnQslFull", "btnQrzImport"].forEach(id => { $(id).disabled = !!Q.busy; });
}
$("btnQslSave").onclick = async () => {
  $("qslErr").textContent = "";
  const j = await saveCfg({log: {qsl_auto: $("qslAuto").checked, lotw_user: $("lotwUser").value, lotw_pass: $("lotwPass").value}});
  if (!j.ok) { $("qslErr").textContent = j.error; return; }
  S.config = j.config; fillLogCfg(); $("qslErr").innerHTML = `<span class="ok">${esc(T("Tallennettu"))}</span>`;
};
async function qslSync(full) {
  $("qslErr").textContent = T("Haetaan vahvistuksia…");
  const j = await api("/api/log/qsl/sync", {full});
  if (!j.ok) { $("qslErr").textContent = T("Virhe: {e}", {e: j.error || "?"}); return; }
  const r = j.result || {};
  const got = Object.keys(r);
  $("qslErr").innerHTML = got.length ? `<span class="ok">${esc(T("Valmis: {n} uutta vahvistusta.", {n: got.reduce((a, s) => a + (r[s].new || 0), 0)}))}</span>`
    : esc(T("Yhtään palvelua ei ole asetettu."));
  logRev = -1; if (TAB === "lokit") loadLog();
}
$("btnQslSync").onclick = () => qslSync(false);
$("btnQslFull").onclick = () => qslSync(true);
async function loadLog() {
  const q = $("logSearch").value.trim();
  const md = $("logMode").value, pr = $("logProp").value, qs = $("logQsl").value;
  let j; try { j = await (await fetchT(`/api/log?limit=${logAll ? 0 : 200}&q=${encodeURIComponent(q)}&mode=${encodeURIComponent(md)}&prop=${pr}&qsl=${qs}`, 30000)).json(); } catch (e) { return; }
  logRev = S && S.log ? S.log.rev : -1;
  logRows = j.rows || [];
  $("logCount").textContent = j.count ? `(${j.count})` : "";
  $("logEmpty").style.display = logRows.length ? "none" : "";
  $("logEmpty").textContent = T(q || md || pr || qs ? "Ei hakua vastaavia yhteyksiä." : "Lokissa ei ole vielä yhteyksiä.");
  $("btnLogMore").style.display = !logAll && !q && !md && !pr && !qs && j.count > logRows.length ? "" : "none";
  $("logBody").innerHTML = logRows.map(r => {
    const svc = SVCS.filter(s => r[s + "_status"]).map(s => {
      const [cls, txt] = svcLabel(r, s);
      const retry = ["error", "failed", "auth", "skip"].includes(r[s + "_status"]) ?
        ` <button class="linkbtn" data-lretry="${r.id}" data-svc="${s}" title="${esc(T("Lähetä uudelleen"))}">↻</button>` : "";
      return `<span class="${cls}" title="${esc(r[s + "_error"] || "")}">${esc(SVC_NAME[s])} ${esc(txt)}${retry}</span>`;
    }).join("<br>");
    const pk = r.pskr ? PSKR_ST[r.pskr] : null;
    const svcAll = [svc, pk ? `<span class="${pk[0]}" title="${esc(T(pk[2]))}">PSKR ${esc(T(pk[1]))}</span>` : ""].filter(Boolean).join("<br>") || `<span class="muted">–</span>`;
    const hd = r.heard ? ` <span title="${esc(T("{c} kuuli sinut ({s}{snr}, {t} UTC)", {c: r.call, s: r.heard.src === "rbn" ? "RBN" : "PSK Reporter",
      snr: r.heard.snr != null ? ", " + r.heard.snr + " dB" : "", t: utcHM(r.heard.t)}))}">👂</span>` : "";
    const net = ASSISTED.includes(r.prop_mode) ? ` <span class="muted" title="${esc(T("Internetin kautta (PROP_MODE {p})", {p: r.prop_mode}))}">🌐</span>` : "";
    return `<tr><td style="white-space:nowrap">${esc(utcDate(r.start))}</td>
      <td style="white-space:nowrap">${esc(utcHM(r.start))}${r.end ? "–" + esc(utcHM(r.end)) : ""}</td>
      <td><b>${esc(r.call)}</b>${hd}</td><td>${esc(r.name || "")}</td><td>${esc(r.band || "")}</td><td style="white-space:nowrap">${esc(MODE_NAME[r.mode_label] || r.mode_label || "")}${net}</td>
      <td style="white-space:nowrap">${esc(r.rst_sent || "")}/${esc(r.rst_rcvd || "")}</td>
      <td class="logcomment" title="${esc(r.comment || "")}">${[r.pota_ref, r.wwff_ref, r.sota_ref, r.contest_id].filter(Boolean).map(x => `<span class="prog ${r.pota_ref === x ? "pota" : r.wwff_ref === x ? "wwff" : "sota"}">${esc(x)}</span> `).join("")}${r.stx || r.srx ? `<span class="muted" title="${esc(T("Kilpailusanoma: lähetetty / vastaanotettu"))}">${esc(r.stx || "–")}/${esc(r.srx || "–")}</span> ` : ""}${esc(r.comment || "")}</td>
      <td style="white-space:nowrap">${svcAll}</td>
      <td style="white-space:nowrap">${qslCell(r)}</td>
      <td><button data-ledit="${r.id}">${esc(T("Muokkaa"))}</button></td></tr>`;
  }).join("");
  safe(awCheck); safe(ctSessions); safe(cdPreview);
}
$("logBody").addEventListener("click", async e => {
  const ed = e.target.closest("button[data-ledit]"), rt = e.target.closest("button[data-lretry]");
  if (ed) openQso(logRows.find(r => String(r.id) === ed.dataset.ledit));
  if (rt) { await api(`/api/log/${rt.dataset.svc || "qrz"}/retry`, {id: +rt.dataset.lretry}); }
});
$("logSearch").oninput = () => { clearTimeout(logSearchT); logSearchT = setTimeout(loadLog, 300); };
$("btnLogMore").onclick = () => { logAll = true; loadLog(); };
$("btnLogNew").onclick = () => openQso({});
// ---------- QSL-kortit: tarrat (PDF) ----------
let cdIds = [], cdKey = "", cdTimer = null;
function cdParams(withLayout) {
  const day = (v, end) => v ? Math.floor(Date.parse(v + "T00:00:00Z") / 1000) + (end ? 86399 : 0) : "";
  const p = new URLSearchParams({sent: $("cdSent").value, from: day($("cdFrom").value), to: day($("cdTo").value, true),
    call: $("cdCall").value.trim(), direct: $("cdDirect").checked ? 1 : 0, layout: $("cdLayout").value});
  if (withLayout) p.set("skip", $("cdSkip").value || 0);
  return p.toString();
}
function fillCards() {
  const c = (S.config.log || {}).cards || {};
  if (document.activeElement && document.activeElement.closest && document.activeElement.closest('[data-fold="log-cards"]')) return;
  $("cdLayout").value = c.layout || "3x8-70x37"; $("cdPse").value = c.pse ?? "pse"; $("cdDate").value = c.date_fmt || "iso";
  $("cdFooter").value = c.footer || ""; $("cdDirect").checked = c.direct !== false;
}
async function cdPreview() {
  if (!secOpen("log-cards")) return;
  const k = logRev + "|" + cdParams();
  if (k === cdKey) return;
  let j; try { j = await (await fetchT("/api/log/cards?" + cdParams(), 15000)).json(); } catch (e) { return; }
  if (!j.ok) return;
  cdKey = k; cdIds = j.ids;
  $("cdSum").textContent = j.qsos ? `(${j.qsos})` : "";
  $("cdInfo").textContent = j.qsos ? T("{q} yhteyttä, {l} tarraa: {c}", {q: j.qsos, l: j.labels, c: j.calls.join(", ") + (j.labels > j.calls.length ? " …" : "")})
    : T("Ei yhteyksiä valinnalla.");
  $("btnCdPdf").disabled = $("btnCdMark").disabled = !j.qsos;
}
async function cdSaveOpts() {
  const j = await saveCfg({log: {cards: {layout: $("cdLayout").value, pse: $("cdPse").value, date_fmt: $("cdDate").value,
    footer: $("cdFooter").value, direct: $("cdDirect").checked}}});
  if (j.ok) S.config = j.config; else $("cdErr").textContent = j.error;
  return j.ok;
}
["cdSent", "cdFrom", "cdTo", "cdCall", "cdDirect", "cdLayout"].forEach(id => $(id).addEventListener(id === "cdCall" ? "input" : "change",
  () => { clearTimeout(cdTimer); cdTimer = setTimeout(cdPreview, 300); }));
["cdLayout", "cdPse", "cdDate", "cdDirect"].forEach(id => $(id).addEventListener("change", cdSaveOpts));
$("cdFooter").addEventListener("change", cdSaveOpts);
$("btnCdPdf").onclick = async () => {
  $("cdErr").textContent = "";
  if (!await cdSaveOpts()) return;
  window.open("/api/log/cards.pdf?" + cdParams(true), "_blank");
};
$("btnCdMark").onclick = async () => {
  const b = $("btnCdMark");
  if (!cdIds.length) return;
  if (!b.dataset.armed) { b.dataset.armed = "1"; b.textContent = T("Vahvista: {n} yhteyttä lähetetyiksi", {n: cdIds.length});
    setTimeout(() => { b.dataset.armed = ""; b.textContent = T("Merkitse kortit lähetetyiksi"); }, 6000); return; }
  b.dataset.armed = ""; b.textContent = T("Merkitse kortit lähetetyiksi");
  const j = await api("/api/log/cards/mark", {ids: cdIds});
  if (!j.ok) { $("cdErr").textContent = j.error; return; }
  $("cdErr").innerHTML = `<span class="ok">${esc(T("Merkitty {n} yhteyttä", {n: j.n}))}</span>`; cdKey = ""; cdPreview();
};
// ---------- Kilpailu: kilpailutila, tuplat, sarjanumerot, Cabrillo ----------
const CAB_BANDS = ["ALL", "160M", "80M", "40M", "20M", "15M", "10M", "6M", "4M", "2M", "222", "432", "902", "1.2G"];
let ctList = [], ctKey = "";
function ctCfg() { return (S && S.config && S.config.log && S.config.log.contest) || {}; }
function ctNextStx(c) { c = c || ctCfg(); return c.serial !== false ? String(c.next || 1).padStart(3, "0") : (c.exch || ""); }
function ctToggle() { $("ctNext").disabled = !$("ctSerial").checked; $("ctExch").disabled = $("ctSerial").checked; }
function fillContest() {
  const c = ctCfg(), cab = c.cab || {};
  if (!$("ctCabBand").options.length) $("ctCabBand").innerHTML = CAB_BANDS.map(b => `<option value="${b}">${b === "ALL" ? esc(T("Kaikki")) : b}</option>`).join("");
  $("ctOn").checked = !!c.on; $("ctId").value = c.id || ""; $("ctDupe").value = c.dupe || "band_mode";
  $("ctSerial").checked = c.serial !== false; $("ctNext").value = c.next || 1; $("ctExch").value = c.exch || "";
  $("ctCabOp").value = cab.operator || "SINGLE-OP"; $("ctCabBand").value = cab.band || "ALL"; $("ctCabMode").value = cab.mode || "MIXED";
  $("ctCabPower").value = cab.power || "LOW"; $("ctCabAssist").value = cab.assisted || "NON-ASSISTED"; $("ctCabRst").checked = cab.rst !== false;
  $("ctCabName").value = cab.name || ""; $("ctCabEmail").value = cab.email || ""; $("ctCabClub").value = cab.club || "";
  $("ctCabLoc").value = cab.location || ""; $("ctCabOps").value = cab.operators || ""; $("ctCabSoap").value = cab.soapbox || "";
  $("ctState").textContent = c.on && c.id ? `(${c.id} · ${T("seuraava sanoma {n}", {n: ctNextStx(c) || "–"})})` : "";
  ctToggle();
}
$("ctSerial").onchange = ctToggle;
async function ctSave(extra) {
  $("ctErr").textContent = "";
  const j = await saveCfg({log: {contest: {on: $("ctOn").checked, id: $("ctId").value.trim().toUpperCase(), dupe: $("ctDupe").value,
    serial: $("ctSerial").checked, next: parseInt($("ctNext").value, 10) || 1, exch: $("ctExch").value,
    cab: {operator: $("ctCabOp").value, band: $("ctCabBand").value, mode: $("ctCabMode").value, power: $("ctCabPower").value,
      assisted: $("ctCabAssist").value, rst: $("ctCabRst").checked, name: $("ctCabName").value, email: $("ctCabEmail").value,
      club: $("ctCabClub").value, location: $("ctCabLoc").value, operators: $("ctCabOps").value.toUpperCase(), soapbox: $("ctCabSoap").value},
    ...extra}}});
  if (!j.ok) { $("ctErr").textContent = j.error; return; }
  S.config = j.config; fillContest(); $("ctErr").innerHTML = `<span class="ok">${esc(T("Tallennettu"))}</span>`;
}
$("btnCtSave").onclick = () => ctSave({});
$("btnCtRestart").onclick = async () => {
  const b = $("btnCtRestart");
  if (!b.dataset.armed) { b.dataset.armed = "1"; b.textContent = T("Vahvista: numerot alusta"); setTimeout(() => { b.dataset.armed = ""; b.textContent = T("Aloita uusi kilpailu"); }, 6000); return; }
  b.dataset.armed = ""; b.textContent = T("Aloita uusi kilpailu");
  $("ctNext").value = 1; await ctSave({restart: true, next: 1});
};
async function ctSessions() {
  if (!secOpen("log-contest")) return;
  const k = String(logRev);
  if (ctKey === k) return;
  let j; try { j = await (await fetchT("/api/log/contests", 15000)).json(); } catch (e) { return; }
  ctKey = k; ctList = j.sessions || [];
  const prev = $("ctSession").value;
  $("ctSession").innerHTML = ctList.length ? ctList.map((x, i) => `<option value="${i}">${esc(x.id)} · ${esc(utcDate(x.start))}${utcDate(x.end) !== utcDate(x.start) ? "–" + esc(utcDate(x.end)) : ""} · ${esc(T("{n} yhteyttä", {n: x.n}))}</option>`).join("")
    : `<option value="">${esc(T("Lokissa ei ole kilpailuyhteyksiä"))}</option>`;
  if (prev && +prev < ctList.length) $("ctSession").value = prev;
  $("btnCtCab").disabled = !ctList.length;
}
$("btnCtCab").onclick = () => {
  const x = ctList[+$("ctSession").value]; if (!x) return;
  if (!(S.log && S.log.my_call)) { $("ctErr").textContent = T("Aseta oma kutsu lokin asetuksiin"); return; }
  const a = document.createElement("a");
  a.href = `/api/log/cabrillo?id=${encodeURIComponent(x.id)}&start=${Math.floor(x.start) - 1}&end=${Math.ceil(x.end) + 1}`;
  a.download = ""; document.body.appendChild(a); a.click(); a.remove();
};
// ---------- Diplomit: DXCC, lokaattoriruudut (VUCC), kaistat ja tilat ----------
const AW_VIEW_KEY = "bmm.awView";   // maiden nimet DXCC-listan englanninkielisinä (vakiintunut käytäntö)
let awData = null, awKey = "", awView = "dxcc", awMap = null, awLayer = null;
try { awView = localStorage.getItem(AW_VIEW_KEY) || "dxcc"; } catch (e) { /* */ }
function awQuery() {
  const q = [["lotw", "awLotw"], ["eqsl", "awEqsl"], ["qrz", "awQrz"], ["card", "awCard"]].filter(([, id]) => $(id).checked).map(([k]) => k);
  return `qsl=${q.join(",") || "none"}&direct=${$("awDirect").checked ? 1 : 0}`;
}
function awCheck() { if (secOpen("log-awards") && awKey !== logRev + "|" + awQuery()) loadAwards(); }
async function loadAwards() {
  const k = logRev + "|" + awQuery();
  let j; try { j = await (await fetchT("/api/log/awards?" + awQuery(), 30000)).json(); } catch (e) { return; }
  if (!j.ok) return;
  awKey = k; awData = j; renderAwards();
}
for (const id of ["awLotw", "awEqsl", "awQrz", "awCard", "awDirect"]) $(id).onchange = () => loadAwards();
$("awView").addEventListener("click", e => { const b = e.target.closest("button[data-v]"); if (!b) return;
  awView = b.dataset.v; try { localStorage.setItem(AW_VIEW_KEY, awView); } catch (err) { /* */ } renderAwards(); });
$("awDxSearch").addEventListener("input", () => renderAwDxcc());
$("awDxFilter").onchange = () => renderAwDxcc();
$("awGridBand").onchange = () => renderAwGrid();
function renderAwards() {
  const d = awData; if (!d) return;
  $("awView").querySelectorAll("button").forEach(b => { b.classList.toggle("on", b.dataset.v === awView); b.setAttribute("aria-pressed", b.dataset.v === awView); });
  $("awDxcc").style.display = awView === "dxcc" ? "" : "none";
  $("awGrid").style.display = awView === "grid" ? "" : "none";
  $("awMatrix").style.display = awView === "matrix" ? "" : "none";
  $("awSum").textContent = `(DXCC ${d.dxcc.confirmed}/${d.dxcc.worked} · ${T("ruutuja {n}", {n: Object.keys(d.grids.all).length})})`;
  const note = [T("{n} yhteyttä mukana", {n: d.qsos})];
  if (d.excluded) note.push(T("{n} internetin, toistimen tai EchoLinkin kautta pidettyä ei lasketa", {n: d.excluded}));
  if (d.unknown) note.push(T("{n} yhteyden maata ei tunnistettu", {n: d.unknown}));
  $("awNote").textContent = note.join(" · ") + ".";
  if (awView === "dxcc") renderAwDxcc();
  if (awView === "grid") renderAwGrid();
  if (awView === "matrix") renderAwMatrix();
}
function renderAwDxcc() {
  const d = awData; if (!d) return;
  const q = $("awDxSearch").value.trim().toLowerCase(), f = $("awDxFilter").value;
  $("awDxLegend").innerHTML = `${esc(T("Pidetty {w} / vahvistettu {c} / {t} maata", {w: d.dxcc.worked, c: d.dxcc.confirmed, t: d.dxcc.total}))} · <span class="awb c">${esc(T("vahvistettu"))}</span><span class="awb">${esc(T("pidetty"))}</span>`;
  const rows = d.dxcc.list.filter(x => (!q || x.name.toLowerCase().includes(q)) && (!f || (f === "conf") === x.conf));
  const chips = (all, conf) => all.map(b => `<span class="awb${conf.includes(b) ? " c" : ""}">${esc(b === "PH" ? T("Puhe") : b === "DG" ? T("Data") : b)}</span>`).join("");
  $("awDxBody").innerHTML = rows.map(x => `<tr><td>${esc(x.flag || "")} ${esc(x.name)}${x.deleted ? ` <span class="muted">(${esc(T("poistettu maa"))})</span>` : ""}</td>
    <td>${esc(OM_CONT[x.cont] ? T(OM_CONT[x.cont]) : x.cont || "")}</td><td>${chips(x.w, x.c)}</td><td>${chips(x.wm, x.cm)}</td>
    <td class="num">${x.n}</td><td style="white-space:nowrap">${esc(utcDate(x.first))}</td></tr>`).join("");
  $("awDxEmpty").style.display = rows.length ? "none" : "";
}
function awGridRect(g) {
  const lon = (g.charCodeAt(0) - 65) * 20 - 180 + (+g[2]) * 2, lat = (g.charCodeAt(1) - 65) * 10 - 90 + (+g[3]);
  return [[lat, lon], [lat + 1, lon + 2]];
}
async function awMapInit() {
  if (awMap || !window.L) return;
  awMap = L.map("awMap", {zoomControl: true, worldCopyJump: true, zoomSnap: 0.25, trackResize: false}).setView([55, 15], 3);
  fsControl(awMap); watchMapSize(awMap);
  try {
    const w = await (await fetchT("/static/world.json", 20000)).json();
    const polys = w.land.map(r => { const ll = []; for (let i = 0; i + 1 < r.length; i += 2) ll.push([r[i + 1], r[i]]); return ll; });
    awMap.createPane("basePane").style.zIndex = 150;
    L.polygon(polys, {pane: "basePane", stroke: false, fillColor: col("--covland"), fillOpacity: 1, interactive: false}).addTo(awMap);
  } catch (e) { /* ei pohjakarttaa */ }
  baseRegister("awards", awMap, {minZoom: 1, maxZoom: 10});
  awLayer = L.layerGroup().addTo(awMap);
}
async function renderAwGrid() {
  const d = awData; if (!d) return;
  const bands = Object.keys(d.grids.bands), sel = $("awGridBand").value;
  const h = `<option value="">${esc(T("Kaikki kaistat"))}</option>` + bands.map(b => `<option value="${esc(b)}">${esc(b === "SAT" ? T("Satelliitti") : b)}</option>`).join("");
  if ($("awGridBand").dataset.h !== h) { $("awGridBand").innerHTML = h; $("awGridBand").dataset.h = h; $("awGridBand").value = bands.includes(sel) ? sel : ""; }
  const b = $("awGridBand").value, g = b ? d.grids.bands[b] || {} : d.grids.all;
  const n = Object.keys(g).length, c = Object.values(g).filter(v => v === 2).length;
  $("awGridCount").textContent = T("pidetty {w}, vahvistettu {c} ruutua", {w: n, c});
  const vu = Object.entries(d.grids.vucc).map(([k, v]) => `${k === "SAT" ? T("Satelliitti") : k} ${v.confirmed}/${v.target}`);
  $("awVucc").textContent = vu.length ? T("VUCC (vahvistetut / tarvitaan): {x}", {x: vu.join(" · ")}) : "";
  await awMapInit(); if (!awMap) return;
  awLayer.clearLayers();
  Object.entries(g).forEach(([k, v]) => L.rectangle(awGridRect(k), {weight: 1, color: v === 2 ? "#1d9e75" : "#e0a030", fillOpacity: .45})
    .bindTooltip(`${k} · ${T(v === 2 ? "vahvistettu" : "pidetty")}`).addTo(awLayer));
  setTimeout(() => awMap.invalidateSize(), 50);
}
function renderAwMatrix() {
  const m = awData.matrix, cell = (b, c) => { const w = m.w[b][c], cf = m.c[b][c]; return w ? `<b>${cf}</b> / ${w}` : `<span class="muted">–</span>`; };
  $("awMxBody").innerHTML = m.bands.map(b => `<tr><td>${esc(b === "SAT" ? T("Satelliitti") : b)}</td>${m.classes.map(c => `<td class="num">${cell(b, c)}</td>`).join("")}</tr>`).join("")
    + `<tr><td><b>${esc(T("Yhteensä"))}</b></td>${m.classes.map(c => `<td class="num">${m.wt[c] ? `<b>${m.ct[c]}</b> / ${m.wt[c]}` : "–"}</td>`).join("")}</tr>`;
}
function fillLogCfg() {
  safe(fillContest); safe(fillCards);
  const c = S.config.log || {};
  $("logMyCall").value = c.my_call || ""; $("logMyCall").placeholder = (S.log && S.log.my_call) || "OH2ABC";
  $("logMyGrid").value = c.my_grid || ""; $("logRst").value = c.rst || "59";
  fillBands($("logBand"), c.band); $("logDetect").checked = c.detect !== false;
  fillModeSelect($("logModeDef"), c.mode || "DMR"); fillModeSelect($("logMode"), $("logMode").dataset.want || $("logMode").value, true);
  if ($("logMode").value === $("logMode").dataset.want) delete $("logMode").dataset.want;
  $("qrzOn").checked = !!c.qrz; $("qrzKey").value = c.qrz_key || ""; $("qrzNoInet").checked = c.qrz_inet === false;
  $("eqslOn").checked = !!c.eqsl; $("eqslNoInet").checked = c.eqsl_inet === false; $("eqslUser").value = c.eqsl_user || "";
  $("eqslUser").placeholder = (S.log && S.log.my_call) || ""; $("eqslPass").value = c.eqsl_pass || ""; $("eqslQth").value = c.eqsl_qth || "";
  $("hamqthOn").checked = !!c.hamqth; $("hamqthNoInet").checked = c.hamqth_inet === false; $("hamqthKey").value = c.hamqth_key || "";
  $("wavelogOn").checked = !!c.wavelog; $("wavelogNoInet").checked = c.wavelog_inet === false; $("wavelogUrl").value = c.wavelog_url || "";
  $("wavelogKey").value = c.wavelog_key || ""; wavelogStations(null, c.wavelog_station || "");
  $("clublogOn").checked = !!c.clublog; $("clublogNoInet").checked = c.clublog_inet === false; $("clublogEmail").value = c.clublog_email || "";
  $("clublogPass").value = c.clublog_pass || ""; $("clublogCall").value = c.clublog_call || ""; $("clublogApi").value = c.clublog_api || "";
  $("clublogCall").placeholder = $("hrdlogCall").placeholder = (S.log && S.log.my_call) || "";
  $("hrdlogOn").checked = !!c.hrdlog; $("hrdlogNoInet").checked = c.hrdlog_inet === false; $("hrdlogCall").value = c.hrdlog_call || "";
  $("hrdlogCode").value = c.hrdlog_code || "";
  const w = S.config.wsjtx || {};
  $("wsjtxOn").checked = !!w.enabled; $("wsjtxLog").checked = w.log !== false; $("wsjtxSpots").checked = w.spots !== false; $("wsjtxHl").checked = !!w.highlight; $("wsjtxReply").checked = !!w.reply;
  $("wsjtxPort").value = w.port || 2237; $("wsjtxBind").value = w.bind || "127.0.0.1"; $("wsjtxMcast").value = w.multicast || "";
  $("pskrOn").checked = !!c.pskr; $("pskrTest").checked = !!c.pskr_test; $("pskrGrid").value = String(c.pskr_grid || 4);
  $("qslAuto").checked = c.qsl_auto !== false; $("lotwUser").value = c.lotw_user || ""; $("lotwPass").value = c.lotw_pass || "";
  $("lotwUser").placeholder = (S.log && S.log.my_call) || "";
  renderQrzState();
}
function renderQrzState() {
  renderQslState(); renderPskrState();
  const q = (S.log && S.log.qrz) || {};
  $("qrzHead").textContent = q.enabled ? T("· päällä") : "";
  const parts = [q.key ? T("API-avain tallennettu.") : T("Ei API-avainta.")];
  if (q.ok === true) parts.push(`<span class="ok">${esc(T("✓ Yhteys toimii: {c}, QRZ-lokissa {n} yhteyttä.", {c: q.callsign || "?", n: q.count || 0}))}</span>`);
  else if (q.ok === false) parts.push(`<span class="bad">${esc(T("Virhe: {e}", {e: q.error || "?"}))}</span>`);
  if (q.pending) parts.push(esc(T("Odottaa lähetystä: {n}", {n: q.pending})));
  const h = parts.map(x => x.startsWith("<") ? x : esc(x)).join(" ");
  if ($("qrzState").dataset.html !== h) { $("qrzState").innerHTML = h; $("qrzState").dataset.html = h; }
  for (const svc of ["eqsl", "hamqth", "wavelog", "clublog", "hrdlog"]) {
    const st = (S.log && S.log[svc]) || {};
    $(svc + "Head").textContent = st.enabled ? T("· päällä") : "";
    const keyTxt = {eqsl: st.key ? "Salasana tallennettu." : "Ei salasanaa.", clublog: st.key ? "Sovellussalasana tallennettu." : "Ei sovellussalasanaa.",
      hrdlog: st.key ? "Upload code tallennettu." : "Ei upload codea."}[svc] || (st.key ? "API-avain tallennettu." : "Ei API-avainta.");
    const p = [esc(T(keyTxt))];
    if (svc === "clublog" && st.app_key === "") p.push(`<span class="warn">${esc(T("Tässä ohjelmaversiossa ei ole Club Login API-avainta: aseta oma avain."))}</span>`);
    if (svc === "clublog" && st.stopped) p.push(`<span class="bad">${esc(T("Lähetys pysäytetty, koska Club Log hylkäsi tunnukset."))}</span>`);
    if (svc === "eqsl" && st.long_pass) p.push(`<span class="bad">${esc(T("Salasana on yli 14 merkkiä – eQSL:n rajapinta ei hyväksy sitä."))}</span>`);
    if (st.ok === true) p.push(`<span class="ok">${esc(T("Yhteys toimii"))}</span>`);
    else if (st.ok === false) p.push(`<span class="bad">${esc(T("Virhe: {e}", {e: st.error || "?"}))}</span>`);
    if (st.pending) p.push(esc(T("Odottaa lähetystä: {n}", {n: st.pending})));
    const hh = p.join(" ");
    if ($(svc + "State").dataset.html !== hh) { $(svc + "State").innerHTML = hh; $(svc + "State").dataset.html = hh; }
  }
}
function eqslPassCheck() {
  const long = $("eqslPass").value.length > 14 && $("eqslPass").value !== "********";
  $("eqslPassHint").className = long ? "hint bad" : "hint";
  $("eqslPassHint").textContent = T(long ? "liian pitkä: eQSL hyväksyy enintään 14 merkkiä" : "enintään 14 merkkiä");
}
$("eqslPass").oninput = eqslPassCheck;
$("btnEqslSave").onclick = async () => {
  $("eqslErr").textContent = "";
  const j = await saveCfg({log: {eqsl: $("eqslOn").checked, eqsl_inet: !$("eqslNoInet").checked, eqsl_user: $("eqslUser").value,
    eqsl_qth: $("eqslQth").value, eqsl_pass: $("eqslPass").value}});
  if (!j.ok) { $("eqslErr").textContent = j.error; return; }
  S.config = j.config; fillLogCfg(); eqslPassCheck(); $("eqslErr").innerHTML = `<span class="ok">${esc(T("Tallennettu"))}</span>`;
};
$("btnEqslRetry").onclick = async () => { await api("/api/log/eqsl/retry", {}); $("eqslErr").innerHTML = `<span class="ok">${esc(T("Lisätty jonoon"))}</span>`; };
$("btnPskrSave").onclick = async () => {
  $("pskrErr").textContent = "";
  const j = await saveCfg({log: {pskr: $("pskrOn").checked, pskr_test: $("pskrTest").checked, pskr_grid: $("pskrGrid").value}});
  if (!j.ok) { $("pskrErr").textContent = j.error; return; }
  S.config = j.config; fillLogCfg(); $("pskrErr").innerHTML = `<span class="ok">${esc(T("Tallennettu"))}</span>`;
};
function renderPskrState() {
  const p = (S.log && S.log.pskr) || {};
  $("pskrHead").textContent = p.enabled ? (p.test ? T("· koe") : T("· päällä")) : "";
  const parts = [];
  if (p.receiver && p.receiver.length) parts.push(esc(T("Ilmoittaja: {c} {g} · {s}", {c: p.receiver[0], g: p.receiver[1] || "–", s: p.software || ""})));
  else if (p.enabled) parts.push(`<span class="bad">${esc(T("Oma kutsu puuttuu (Lokit → Asetukset)"))}</span>`);
  if (p.ok === false) parts.push(`<span class="bad">${esc(T("Virhe: {e}", {e: p.error || "?"}))}</span>`);
  if (p.sent) parts.push(esc(T("Ilmoitettu tällä käynnistyskerralla: {n}", {n: p.sent})) + (p.last ? " · " + esc(ago(p.last)) : ""));
  if (p.queued) parts.push(esc(T("Odottaa lähetystä: {n}", {n: p.queued})));
  const h = parts.join(" · ");
  if ($("pskrState").dataset.html !== h) { $("pskrState").innerHTML = h; $("pskrState").dataset.html = h; }
}
$("btnHamqthSave").onclick = async () => {
  $("hamqthErr").textContent = "";
  const j = await saveCfg({log: {hamqth: $("hamqthOn").checked, hamqth_inet: !$("hamqthNoInet").checked, hamqth_key: $("hamqthKey").value}});
  if (!j.ok) { $("hamqthErr").textContent = j.error; return; }
  S.config = j.config; fillLogCfg();
  if ($("hamqthKey").value) $("btnHamqthTest").onclick(); else $("hamqthErr").innerHTML = `<span class="ok">${esc(T("Tallennettu"))}</span>`;
};
$("btnHamqthTest").onclick = async () => {
  $("hamqthErr").textContent = T("Testataan…");
  const j = await api("/api/log/hamqth/test", {});
  $("hamqthErr").innerHTML = j.ok ? `<span class="ok">${esc(T("Yhteys toimii"))}</span>` : esc(j.error || "?");
};
$("btnHamqthRetry").onclick = async () => { await api("/api/log/hamqth/retry", {}); $("hamqthErr").innerHTML = `<span class="ok">${esc(T("Lisätty jonoon"))}</span>`; };
// ---------- Wavelog / Cloudlog, Club Log, HRDLog.net ----------
let wavelogList = [];
function wavelogStations(list, cur) {
  if (list) wavelogList = list;
  const sel = $("wavelogStation"), want = cur != null ? String(cur) : sel.value;
  const opts = wavelogList.map(x => `<option value="${esc(x.id)}">${esc(x.id + " · " + (x.name || x.call || "") + (x.active ? " ★" : ""))}</option>`);
  if (want && !wavelogList.some(x => x.id === want)) opts.unshift(`<option value="${esc(want)}">${esc(want)}</option>`);
  if (!opts.length) opts.push(`<option value="">${esc(T("testaa ensin"))}</option>`);
  sel.innerHTML = opts.join(""); sel.value = want || (wavelogList.find(x => x.active) || wavelogList[0] || {}).id || "";
}
async function svcSave(svc, body, after) {
  $(svc + "Err").textContent = "";
  const j = await saveCfg({log: body});
  if (!j.ok) { $(svc + "Err").textContent = j.error; return false; }
  S.config = j.config; fillLogCfg();
  if (after) await after(); else $(svc + "Err").innerHTML = `<span class="ok">${esc(T("Tallennettu"))}</span>`;
  return true;
}
$("btnWavelogSave").onclick = () => svcSave("wavelog", {wavelog: $("wavelogOn").checked, wavelog_inet: !$("wavelogNoInet").checked,
  wavelog_url: $("wavelogUrl").value, wavelog_key: $("wavelogKey").value, wavelog_station: $("wavelogStation").value},
  !$("wavelogStation").value && $("wavelogKey").value ? () => $("btnWavelogTest").onclick() : null);
$("btnWavelogTest").onclick = async () => {
  if ($("wavelogUrl").value !== ((S.config.log || {}).wavelog_url || "") || ($("wavelogKey").value && $("wavelogKey").value !== "********")) {
    const j0 = await saveCfg({log: {wavelog_url: $("wavelogUrl").value, wavelog_key: $("wavelogKey").value}});
    if (!j0.ok) { $("wavelogErr").textContent = j0.error; return; }
    S.config = j0.config;
  }
  $("wavelogErr").textContent = T("Testataan…");
  const j = await api("/api/log/wavelog/test", {});
  if (j.ok) {
    wavelogStations(j.stations || [], (S.config.log || {}).wavelog_station || "");
    if (!(S.config.log || {}).wavelog_station && $("wavelogStation").value) {
      const j2 = await saveCfg({log: {wavelog_station: $("wavelogStation").value}}); if (j2.ok) S.config = j2.config;
    }
    $("wavelogErr").innerHTML = `<span class="ok">${esc(T("Yhteys toimii: {n} asemaprofiilia", {n: (j.stations || []).length}))}</span>`;
  } else $("wavelogErr").textContent = j.error || "?";
};
$("btnClublogSave").onclick = () => svcSave("clublog", {clublog: $("clublogOn").checked, clublog_inet: !$("clublogNoInet").checked,
  clublog_email: $("clublogEmail").value, clublog_pass: $("clublogPass").value, clublog_call: $("clublogCall").value, clublog_api: $("clublogApi").value});
$("btnHrdlogSave").onclick = () => svcSave("hrdlog", {hrdlog: $("hrdlogOn").checked, hrdlog_inet: !$("hrdlogNoInet").checked,
  hrdlog_call: $("hrdlogCall").value, hrdlog_code: $("hrdlogCode").value});
for (const svc of ["wavelog", "clublog", "hrdlog"]) {
  $("btn" + svc[0].toUpperCase() + svc.slice(1) + "Retry").onclick = async () => {
    await api(`/api/log/${svc}/retry`, {}); $(svc + "Err").innerHTML = `<span class="ok">${esc(T("Lisätty jonoon"))}</span>`;
  };
}
// ---------- WSJT-X / JTDX ----------
$("btnWsjtxSave").onclick = async () => {
  $("wsjtxErr").textContent = "";
  const j = await saveCfg({wsjtx: {enabled: $("wsjtxOn").checked, log: $("wsjtxLog").checked, spots: $("wsjtxSpots").checked, highlight: $("wsjtxHl").checked, reply: $("wsjtxReply").checked,
    port: +$("wsjtxPort").value || 2237, bind: $("wsjtxBind").value.trim() || "127.0.0.1", multicast: $("wsjtxMcast").value.trim()}});
  if (!j.ok) { $("wsjtxErr").textContent = j.error; return; }
  S.config = j.config; fillLogCfg(); $("wsjtxErr").innerHTML = `<span class="ok">${esc(T("Tallennettu"))}</span>`;
};
function renderWsjtx() {
  const w = S.wsjtx || {};
  $("wsjtxHead").textContent = w.enabled ? (w.active ? T("· {c} yhdistetty", {c: w.client || "WSJT-X"}) : T("· päällä")) : "";
  const p = [];
  if (!w.enabled) p.push(esc(T("Pois päältä.")));
  else if (w.error) p.push(`<span class="bad">${esc(w.error)}</span>`);
  else if (!w.listening) p.push(esc(T("Avataan porttia…")));
  else if (!w.active) p.push(`<span class="warn">${esc(T("Kuunnellaan UDP-porttia {p}{m} – digiohjelmasta ei ole tullut viestejä. Tarkista sen Reporting-asetukset.",
    {p: w.port, m: w.multicast ? " (" + w.multicast + ")" : ""}))}</span>`);
  else {
    p.push(`<span class="ok">● ${esc((w.client || "WSJT-X") + (w.version ? " " + w.version : ""))}</span>`);
    if (w.dial) p.push(esc(`${dec((w.dial / 1e6).toFixed(3))} MHz ${w.band || ""} ${w.mode || ""}`));
    if (w.transmitting) p.push(`<span class="warn">${esc(T("lähettää"))}</span>`);
    if (w.dx_call) p.push(esc(T("yhteydessä: {c}", {c: w.dx_call})));
    p.push(esc(T("vastaanottoja 15 min: {n}", {n: w.decodes15 || 0})));
    if (w.marked) p.push(esc(T("korostettuja: {n}", {n: w.marked})));
    const more = (w.clients || []).filter(c => c.id !== w.client);
    if (more.length) p.push(esc(T("myös {l}", {l: more.map(c => c.id + (c.dial ? " " + dec((c.dial / 1e6).toFixed(3)) + " MHz" : "")).join(", ")})));
  }
  if (w.logged) p.push(esc(T("kirjattu lokiin tällä käynnistyskerralla: {n}", {n: w.logged}))
    + (w.last_logged ? " · " + esc(T("viimeisin {c} {b} {m}", {c: w.last_logged.call || "", b: w.last_logged.band || "", m: w.last_logged.mode || ""})) : ""));
  if (w.enabled && (S.config.wsjtx || {}).spots !== false && !(S.config.propagation || {}).enabled)
    p.push(esc(T("Vastaanotot näkyvät Radiosään kartalla, kun Radiosää on päällä.")));
  const h = p.join(" · ");
  if ($("wsjtxState").dataset.html !== h) { $("wsjtxState").innerHTML = h; $("wsjtxState").dataset.html = h; }
}
$("btnLogCfgSave").onclick = async () => {
  $("logCfgErr").textContent = "";
  const j = await saveCfg({log: {my_call: $("logMyCall").value, my_grid: $("logMyGrid").value, rst: $("logRst").value,
    band: $("logBand").value, detect: $("logDetect").checked, mode: $("logModeDef").value}});
  if (!j.ok) { $("logCfgErr").textContent = j.error; return; }
  S.config = j.config; fillLogCfg(); $("logCfgErr").innerHTML = `<span class="ok">${esc(T("Tallennettu"))}</span>`;
};
$("btnQrzSave").onclick = async () => {
  $("qrzErr").textContent = "";
  const j = await saveCfg({log: {qrz: $("qrzOn").checked, qrz_inet: !$("qrzNoInet").checked, qrz_key: $("qrzKey").value}});
  if (!j.ok) { $("qrzErr").textContent = j.error; return; }
  S.config = j.config; fillLogCfg();
  if ($("qrzKey").value) $("btnQrzTest").onclick(); else $("qrzErr").innerHTML = `<span class="ok">${esc(T("Tallennettu"))}</span>`;
};
$("btnQrzTest").onclick = async () => {
  $("qrzErr").textContent = T("Testataan…");
  const j = await api("/api/log/qrz/test", {});
  $("qrzErr").innerHTML = j.ok ? `<span class="ok">${esc(T("Yhteys toimii"))}</span>` : esc(j.error || "?");
};
$("btnQrzRetry").onclick = async () => { await api("/api/log/qrz/retry", {}); $("qrzErr").innerHTML = `<span class="ok">${esc(T("Lisätty jonoon"))}</span>`; };

