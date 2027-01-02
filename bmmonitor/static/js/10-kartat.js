// ---------- Kartta koko ruudulle (kaikki kartat) ----------
// Fullscreen API, jos laite tukee (tietokone, iPad); muuten osio täyttää ikkunan (esim. iPhonen Safari).
let fsSec = null;
const fsApi = el => el.requestFullscreen || el.webkitRequestFullscreen;
const fsElement = () => document.fullscreenElement || document.webkitFullscreenElement || null;
function fsAfter() {
  legsPlace(); scPlace(); ownPlace();
  [covMap, propMap, rptMap].forEach(m => { if (m) setTimeout(() => m.invalidateSize(), 60); });
  if (typeof satRedraw === "function") setTimeout(satRedraw, 60);
  document.querySelectorAll(".fsbtn a, button.fsbtn").forEach(b => { const on = !!fsSec; b.title = T(on ? "Pienennä" : "Koko ruutu"); b.setAttribute("aria-pressed", String(on)); });
}
function fsSet(sec, on) {
  if (!on) {
    if (fsSec) { fsSec.classList.remove("fs", "sidehide"); delete fsSec.dataset.fsapi; }
    fsSec = null; document.body.classList.remove("fsopen"); fsAfter(); return;
  }
  if (fsSec && fsSec !== sec) fsSet(fsSec, false);
  fsSec = sec; sec.classList.add("fs"); document.body.classList.add("fsopen");
  const side = sec.querySelector(".covside, .satside");
  if (side && !side.querySelector(".fsside")) {
    const b = document.createElement("button"); b.type = "button"; b.className = "fsside";
    b.onclick = () => { sec.classList.toggle("sidehide"); b.textContent = T(sec.classList.contains("sidehide") ? "Tiedot ▸" : "Tiedot ▾"); };
    b.textContent = T("Tiedot ▾"); side.prepend(b);
  }
  fsAfter();
}
async function fsToggle(sec) {
  if (fsSec === sec) {
    if (fsElement()) { try { await (document.exitFullscreen || document.webkitExitFullscreen).call(document); } catch (e) { fsSet(sec, false); } }
    else fsSet(sec, false);
    return;
  }
  fsSet(sec, true);
  const req = fsApi(sec);
  if (req) { try { await req.call(sec); } catch (e) { /* jää ikkunan kokoiseksi */ } }
}
["fullscreenchange", "webkitfullscreenchange"].forEach(ev => document.addEventListener(ev, () => {
  if (!fsElement() && fsSec && fsSec.dataset.fsapi === "1") fsSet(fsSec, false);
  if (fsElement() && fsSec) fsSec.dataset.fsapi = "1"; else if (fsSec) delete fsSec.dataset.fsapi;
  fsAfter();
}));
document.addEventListener("keydown", e => { if (e.key === "Escape" && fsSec && !fsElement()) fsSet(fsSec, false); });
// Selitteet kartan alla vaakariveillä; koko ruudulla ja kapealla näytöllä sivupaneelissa
const legsNarrow = window.matchMedia("(max-width: 980px)");
function legsPlace() {
  document.querySelectorAll(".covwrap").forEach(w => {
    const l = w.querySelector(".maplegs"), side = w.querySelector(".covside"), col = w.querySelector(".mapcol"); if (!l) return;
    const inSide = legsNarrow.matches || w.closest("section").classList.contains("fs");
    if (l.parentElement !== (inSide ? side : col)) { if (inSide) side.insertBefore(l, $("covFarH").parentElement === side ? $("covFarH") : null); else col.appendChild(l); }
  });
}
legsNarrow.addEventListener("change", legsPlace); legsPlace();
// ---------- APRS-kartta: oma GPS-sijainti, etäisyys ja suunta, mittatyökalu ----------
function bearingDeg(a, b) {
  const r = Math.PI / 180, f1 = a[0] * r, f2 = b[0] * r, dl = (b[1] - a[1]) * r;
  const y = Math.sin(dl) * Math.cos(f2), x = Math.cos(f1) * Math.sin(f2) - Math.sin(f1) * Math.cos(f2) * Math.cos(dl);
  return (Math.round(Math.atan2(y, x) / r) + 360) % 360;
}
function distBear(a, b) {      // "12,3 km · 245° LO"
  const km = kmFrom(a, b[0], b[1]), d = bearingDeg(a, b);
  return `${D(km, km < 10 ? 1 : 0)} · ${d}° ${DIRS8()[Math.round(d / 45) % 8]}`;
}
function distLine(ll) {        // ponnahdusikkunan viimeinen rivi: etäisyys ja suunta GPS-sijainnista tai kotoa
  const me = myPos();
  return !me || (Math.abs(ll.lat - me[0]) < 1e-6 && Math.abs(ll.lng - me[1]) < 1e-6) ? ""
    : `<div class="dbline muted">📏 ${esc(gpsPos() ? T("Sinusta (GPS)") : T("Kotisijainnista"))}: ${esc(distBear(me, [ll.lat, ll.lng]))}</div>`;
}
let covGpsMark = null, covGpsKind = "", covMeasure = null;
function gpsArrowIcon(course) {
  const svg = course == null
    ? `<svg width="18" height="18" viewBox="0 0 18 18"><circle cx="9" cy="9" r="6.5" fill="#2f7df6" stroke="#fff" stroke-width="2.5"/></svg>`
    : `<svg width="24" height="24" viewBox="0 0 24 24" style="transform:rotate(${course}deg)"><path d="M12 2 L19 21 L12 16.5 L5 21 Z" fill="#2f7df6" stroke="#fff" stroke-width="2" stroke-linejoin="round"/></svg>`;
  const n = course == null ? 18 : 24;
  return L.divIcon({html: svg, className: "", iconSize: [n, n], iconAnchor: [n / 2, n / 2]});
}
function renderGpsMark() {
  if (!covMap) return;
  const p = gpsPos(), g = S.gps || {};
  if (!p) { if (covGpsMark) { covMap.removeLayer(covGpsMark); covGpsMark = null; covGpsKind = ""; } return; }
  const course = g.speed != null && g.speed >= 2 && g.course != null ? g.course : null;
  const kind = course == null ? "dot" : "arrow" + Math.round(course / 5);
  if (!covGpsMark) {
    covGpsMark = L.marker(p, {icon: gpsArrowIcon(course), keyboard: false, zIndexOffset: 1000})
      .bindTooltip("", {className: "covlbl", direction: "right", offset: [10, 0]}).addTo(covMap);
    covGpsKind = kind;
  } else {
    covGpsMark.setLatLng(p);
    if (kind !== covGpsKind) { covGpsMark.setIcon(gpsArrowIcon(course)); covGpsKind = kind; }
  }
  covGpsMark.setTooltipContent(T("Oma sijainti (GPS)") + (g.speed != null && g.speed >= 2 ? " · " + KMH(g.speed) : "") + (g.locator ? " · " + g.locator : ""));
}
function covTools(map) {
  const C = L.Control.extend({options: {position: "topleft"}, onAdd() {
    const d = L.DomUtil.create("div", "leaflet-bar leaflet-control fsbtn");
    const me = L.DomUtil.create("a", "", d), ms = L.DomUtil.create("a", "", d);
    me.href = ms.href = "#"; me.textContent = "⌖"; ms.textContent = "📏";
    me.title = T("Keskitä omaan sijaintiin"); ms.title = T("Mittaa etäisyys ja suunta: klikkaa pisteitä kartalla, lopeta painikkeesta tai Esc-näppäimellä");
    me.setAttribute("role", "button"); ms.setAttribute("role", "button");
    L.DomEvent.disableClickPropagation(d);
    L.DomEvent.on(me, "click", e => { L.DomEvent.preventDefault(e); const p = myPos(); if (p) map.setView(p, Math.max(map.getZoom(), 12)); });
    L.DomEvent.on(ms, "click", e => { L.DomEvent.preventDefault(e); measureToggle(map, ms); });
    return d;
  }});
  new C().addTo(map);
  map.on("click", e => { if (covMeasure && covMeasure.active) measureAdd(map, e.latlng); });
  map.on("popupopen", e => {      // etäisyys ja suunta omasta sijainnista; markNew-merkit ja lentokoneet lisäävät rivin itse (distLine)
    const src = e.popup._source, c = e.popup.getContent();
    if (!src || !src.getLatLng || src === covGpsMark || typeof c !== "string") return;
    e.popup.setContent(c.replace(/<div class="dbline[^]*$/, "") + distLine(src.getLatLng()));   // sisältö päivittyy, rivi vain kerran
  });
  document.addEventListener("keydown", e => { if (e.key === "Escape" && covMeasure && covMeasure.active) measureStop(map); });
}
function measureToggle(map, btn) {
  if (covMeasure && covMeasure.active) { measureStop(map); return; }
  if (covMeasure) covMeasure.layer.remove();
  covMeasure = {active: true, pts: [], layer: L.layerGroup().addTo(map), btn};
  btn.classList.add("on"); map.getContainer().classList.add("measuring"); map.doubleClickZoom.disable();
}
function measureStop(map) {
  if (!covMeasure) return;
  covMeasure.active = false; covMeasure.btn.classList.remove("on");
  map.getContainer().classList.remove("measuring"); map.doubleClickZoom.enable();
  if (covMeasure.pts.length < 2) { covMeasure.layer.remove(); covMeasure = null; }
}
function measureAdd(map, ll) {
  const m = covMeasure, pts = m.pts; pts.push([ll.lat, ll.lng]);
  m.layer.clearLayers();
  L.polyline(pts, {color: "#2f7df6", weight: 3, dashArray: "6 6", interactive: false}).addTo(m.layer);
  let total = 0;
  pts.forEach((p, i) => {
    let txt = i === 0 ? T("Alku") : "";
    if (i > 0) {
      const seg = kmFrom(pts[i - 1], p[0], p[1]); total += seg;
      txt = `${distBear(pts[i - 1], p)}` + (i > 1 ? ` · ${T("yhteensä {d}", {d: D(total, total < 10 ? 1 : 0)})}` : "");
      if (i === pts.length - 1 && i === 1) {
        const back = bearingDeg(p, pts[0]);
        txt += ` · ${T("takaisin {d}°", {d: back})}`;
      }
    }
    L.circleMarker(p, {radius: 4, color: "#fff", weight: 2, fillColor: "#2f7df6", fillOpacity: 1, interactive: false})
      .bindTooltip(txt, {permanent: true, direction: "auto", offset: [8, 0], className: "mslbl"}).addTo(m.layer);
  });
}
function fsControl(map) {      // Leaflet-painike zoomauspainikkeiden alle
  const C = L.Control.extend({options: {position: "topleft"}, onAdd() {
    const d = L.DomUtil.create("div", "leaflet-bar leaflet-control fsbtn"), a = L.DomUtil.create("a", "", d);
    a.href = "#"; a.textContent = "⛶"; a.title = T("Koko ruutu"); a.setAttribute("role", "button");
    L.DomEvent.disableClickPropagation(d);
    L.DomEvent.on(a, "click", e => { L.DomEvent.preventDefault(e); fsToggle(map.getContainer().closest("main section")); });
    return d;
  }});
  new C().addTo(map);
}
$("satFs").onclick = e => { e.preventDefault(); fsToggle($("satCanvas").closest("main section")); };
function propShow() {
  fillProp();
  propInit().then(() => {
    setTimeout(() => {
      if (!propMap) return;
      propMap.invalidateSize();
      if (!propMap._bmmFitted && propMap.getSize().x > 0) { propMap._bmmFitted = true; propMap.fitBounds(PROP_WORLD); }
    }, 50);
    propLoad(); tropoLoad();
  });
  clearInterval(propTimer); propTimer = setInterval(() => { if (TAB === "radiosaa") { propLoad(); propDrawGrey(); tropoLoad(); } }, 30000);
}
async function propLoad() {
  if (!propMap) return;
  const bands = propBandSel();
  const q = new URLSearchParams({mins: $("propWin").value, modes: $("propMode").value,
    bands: bands.length === PROP_BANDS.length ? "" : bands.join(",") || "none"});
  try { propData = await (await fetchT("/api/prop?" + q, 30000)).json(); } catch (e) { return; }
  renderProp(); propBcnDraw();
}
function propPopup(p) {
  const who = p.kind === "mine" ? T("{c} kuuli sinut", {c: p.call}) : p.kind === "heard" ? T("{n} kuuli asemaa {c}", {n: p.near, c: p.call})
    : T("{c} kuuli asemaa {n}", {c: p.call, n: p.near});
  const f = p.f ? ` · ${dec((p.f / 1e6).toFixed(4))} MHz` : "";
  const src = p.src === "rbn" ? "Reverse Beacon Network · " + T("sijainti maan tarkkuudella")
    : p.src === "wsjtx" || p.src === "sdr" ? (p.src === "sdr" ? T("Oma SDR-tikku") : "WSJT-X") + (p.loc ? "" : " · " + T("sijainti maan tarkkuudella")) : "PSK Reporter";
  return `<b>${esc(who)}</b><br>${esc(p.b)} · ${esc(p.md || "?")}${f}${p.rp != null ? ` · ${p.rp > 0 ? "+" : ""}${p.rp} dB` : ""}`
    + `${p.wpm ? ` · ${p.wpm} ${p.md === "RTTY" ? "Bd" : "WPM"}` : ""}<br>`
    + `${esc(D(p.km))} · ${p.az}° ${esc(DIRS8()[Math.round(p.az / 45) % 8])}<br><span class="muted">${esc(ago(p.t))} · ${esc(src)}</span>`;
}
function renderProp() {
  if (!propMap || !propData) return;
  [propMine, propHf, propVhf].forEach(l => l.clearLayers());
  if (propHome) { propMap.removeLayer(propHome); propHome = null; }
  const pts = propData.points || [];
  for (const p of pts) {
    const c = PROP_COL[p.b] || "#999";
    const layer = p.kind === "mine" ? propMine : (PROP_HF.includes(p.b) ? propHf : propVhf);
    const path = propGc([p.olat, p.olon], [p.lat, p.lon]);
    L.polyline(path, {color: c, weight: 1.2, opacity: p.kind === "mine" ? 0.75 : 0.45, interactive: false}).addTo(layer);
    // päätepiste viivan päähän: päivämäärärajan yli kulkeva viiva jatkuu kartan seuraavalle kierrokselle (lon > 180)
    L.circleMarker(path[path.length - 1], {radius: p.kind === "mine" ? 5 : 4, color: col("--panel"), weight: 1, fillColor: c, fillOpacity: 0.95})
      .bindPopup(propPopup(p)).addTo(layer);
  }
  if (propData.home) propHome = L.circleMarker(propData.home, {radius: 7, color: col("--panel"), weight: 2, fillColor: col("--accent"), fillOpacity: 1})
    .bindTooltip(esc(propData.call || propData.grid || "")).addTo(propMap);
  $("propCount").textContent = pts.length ? `(${pts.length.toLocaleString(LOC())})` : "";
  const sum = propData.summary || [];
  const D8 = DIRS8();
  const h = sum.map(b => {
    const tot = b.sect.reduce((x, y) => x + y, 0) || 1;
    const dirs = b.sect.map((n, i) => [n, i]).filter(x => x[0] / tot >= 0.15).sort((x, y) => y[0] - x[0]).slice(0, 3).map(x => D8[x[1]]).join(" ");
    return `<tr><td><span class="bdot" style="background:${PROP_COL[b.b] || "#999"}"></span>${esc(b.b)} <small>${esc(b.modes.join(", "))}</small></td>`
      + `<td class="num">${b.n.toLocaleString(LOC())}${b.mine ? ` <small title="${esc(T("Minut kuultiin"))}">(${b.mine})</small>` : ""}</td>`
      + `<td class="num" title="${esc(b.farcall)}">${esc(D(b.far))}</td><td>${esc(dirs)}</td></tr>`;
  }).join("");
  if ($("propSum").dataset.h !== h) { $("propSum").innerHTML = h; $("propSum").dataset.h = h; }
  $("propSumEmpty").style.display = sum.length ? "none" : "";
  const lh = sum.length ? `<span class="muted">${esc(T("Suluissa: minut kuultiin. Suunnat omalta alueelta."))}</span>` : "";
  if ($("propLegend").dataset.h !== lh) { $("propLegend").innerHTML = lh; $("propLegend").dataset.h = lh; }
}

// tropoarvio, revontuliovaali, APRS-mittari ja avaruussää
const TROPO_WORD = ["normaali", "kohonnut", "voimakas", "kanavointi todennäköinen"];
const AUR_WORD = ["rauhallista", "mahdollisia", "todennäköisiä", "voimakkaita"];
$("tropoH").onchange = () => tropoLoad();
$("tropoH").setAttribute("autocomplete", "off"); $("tropoH").value = "0";      // ennuste avautuu aina "nyt"
rememberSel("propWin", "bmm.propWin"); rememberSel("propMode", "bmm.propMode");
async function tropoLoad() {
  if (!propMap) return;
  try { tropoData = await (await fetchT("/api/tropo?h=" + $("tropoH").value, 30000)).json(); } catch (e) { return; }
  renderTropo();
}
function renderTropo() {
  const d = tropoData; if (!d || !propMap) return;
  propTropo.clearLayers(); propOval.clearLayers();
  const [sl, so] = d.step || [1.5, 3];
  for (const c of d.cells || []) {
    if (!c.idx) continue;
    const fill = c.idx === 3 ? "#e03131" : "#f59f00", op = [0, 0.18, 0.34, 0.45][c.idx];
    L.rectangle([[c.lat - sl / 2, c.lon - so / 2], [c.lat + sl / 2, c.lon + so / 2]], {renderer: propCanvas, stroke: false, fillColor: fill, fillOpacity: op})
      .bindTooltip(esc(T(TROPO_WORD[c.idx])) + (c.grad != null ? ` · ${dec(String(c.grad))} N/km` : "")).addTo(propTropo);
  }
  for (const [la, lo, p] of d.oval || []) {
    L.rectangle([[la, lo], [la + 2, lo + 2]], {renderer: propCanvas, stroke: false, fillColor: "#40c057",
      fillOpacity: Math.min(0.65, 0.08 + p / 100 * 0.8), interactive: false}).addTo(propOval);
  }
  const st = d.state || {};
  let now = "";
  if (st.ok === false) now = `<span class="bad">${esc(T("Virhe: {e}", {e: st.error || "?"}))}</span>`;
  else if (d.home_now != null) now = `${esc(T("Kotona nyt"))}: <span class="tlev l${d.home_now}">${esc(T(TROPO_WORD[d.home_now]))}</span>`
    + (d.time ? ` <span class="muted">· ${esc(T("kartalla {t}", {t: fmtShort(d.time)}))}</span>` : "");
  else now = `<span class="muted">${esc(T(S.prop && S.prop.enabled ? "Ennustetta haetaan…" : "Radiosää ei ole päällä – kytke se otsikon kytkimestä."))}</span>`;
  if ($("tropoNow").dataset.h !== now) { $("tropoNow").innerHTML = now; $("tropoNow").dataset.h = now; }
  const strip = (d.outlook || []).slice(0, 12).map(o => {
    const dt = new Date(o.t * 1000), hh = dt.getHours();
    const lab = hh < 6 ? dt.toLocaleDateString(LOC(), {weekday: "short"}) : String(hh).padStart(2, "0");
    return `<span class="l${o.idx}" title="${esc(fmtShort(o.t) + " · " + T(TROPO_WORD[o.idx]))}">${esc(lab)}</span>`; }).join("");
  if ($("tropoStrip").dataset.h !== strip) { $("tropoStrip").innerHTML = strip; $("tropoStrip").dataset.h = strip; }
  const leg = [1, 2, 3].map(i => `<span><span class="tlev l${i}">&nbsp;</span> ${esc(T(TROPO_WORD[i]))}</span>`).join(" ")
    + ` <span><span class="tlev" style="background:rgba(64,192,87,.5)">&nbsp;</span> ${esc(T("revontulet"))}</span>`;
  if ($("tropoLegend").dataset.h !== leg) { $("tropoLegend").innerHTML = leg; $("tropoLegend").dataset.h = leg; }
  const a = d.aprs || {};
  let ah = "";
  if (a.now_km) ah = T("APRS: kauimmainen suoraan kuultu tunnin aikana {c} {d}", {c: a.now_call, d: D(a.now_km)})
    + (a.typical_km ? " · " + T("tavallisesti {d}", {d: D(a.typical_km)}) + (a.now_km > a.typical_km * 1.5 ? " ↑" : "") : "");
  else if (S.config.aprsrx && S.config.aprsrx.enabled) ah = T("APRS: ei suoraan kuultuja sijainteja viimeisen tunnin aikana.");
  if ($("tropoAprs").dataset.h !== ah) { $("tropoAprs").textContent = ah; $("tropoAprs").dataset.h = ah; }
  const sv = S.services || {}, sp = sv.space || {}, au = sv.aurora || {};
  const parts = [];
  if (sp.kp != null && sp.checked) parts.push(T("Kp nyt") + " " + dec(String(sp.kp)));
  if (au.level != null && au.checked && !au.error) parts.push(T("revontulet") + ": " + T(AUR_WORD[au.level] || ""));
  const sh = parts.length ? parts.join(" · ") : T("Kp ja revontulet: kytke Avaruussää tai Revontulihälytys päälle Palvelut-välilehdellä.");
  if ($("tropoSpace").dataset.h !== sh) { $("tropoSpace").textContent = sh; $("tropoSpace").dataset.h = sh; }
}
function renderPropState() {
  const a = (S && S.prop) || {};
  let h;
  if (!a.enabled) h = esc(T("Radiosää ei ole päällä – kytke se otsikon kytkimestä."));
  else if (!a.call && !a.grid) h = `<span class="warn">${esc(T("Aseta oma kutsu (Lokit) tai sijainti (Palvelut)"))}</span>`;
  else if (a.ok === false) h = `<span class="bad">${esc(T("Virhe: {e}", {e: a.error || "?"}))}</span>`;
  else if (a.connected) h = `<span class="ok">● ${esc(T("Yhdistetty PSK Reporteriin"))}</span>` + (a.updated ? " · " + esc(T("viimeisin raportti {a}", {a: ago(a.updated)})) : "");
  else h = esc(T("Yhdistetään…"));
  const rb = a.rbn || {};
  if (a.enabled && propCfg().rbn !== false) {
    if (!a.call) h += `<br><span class="muted">${esc(T("RBN: aseta oma kutsu (Lokit → Asetukset)"))}</span>`;
    else if (rb.ok === false) h += `<br><span class="bad">RBN: ${esc(rb.error || "?")}</span>`;
    else if (rb.connected) h += `<br><span class="ok">● ${esc(T("Yhdistetty Reverse Beacon Networkiin"))}</span>`;
  }
  if ($("propStatus").dataset.h !== h) { $("propStatus").innerHTML = h; $("propStatus").dataset.h = h; }
}
function fillProp() {
  const c = propCfg(), a = (S && S.prop) || {};
  $("propEnabled").checked = !!c.enabled; $("propEnabledTxt").textContent = T(c.enabled ? "Päällä" : "Pois");
  $("propMine").checked = c.mine !== false; $("propArea").checked = c.area !== false; $("propRbn").checked = c.rbn !== false;
  $("propAlertOpen").checked = !!c.alert_open; $("propAlertTropo").checked = !!c.alert_tropo; $("propSms").checked = !!c.sms;
  const toLog = `<a href="#" data-propgo="log">${esc(T("Lokit → Asetukset"))}</a>`, toLoc = `<a href="#" data-propgo="loc">${esc(T("Palvelut → Oma sijainti"))}</a>`;
  const who = [(a.call ? esc(T("Oma kutsu: {c}", {c: a.call})) : esc(T("Omaa kutsua ei ole asetettu."))) + ` (${toLog})`,
    (a.grid ? esc(T("Oma ruutu: {g}", {g: a.grid})) : esc(T("Sijaintia ei ole asetettu."))) + ` (${toLoc})`].join(" · ");
  if ($("propWho").dataset.h !== who) { $("propWho").innerHTML = who; $("propWho").dataset.h = who; }
  renderPropState();
}
$("propWho").onclick = e => {
  const g = e.target.closest("[data-propgo]"); if (!g) return;
  e.preventDefault();
  if (g.dataset.propgo === "log") { showTab("lokit"); unfold("log-cfg"); }
  else { showTab("palvelut"); setTimeout(() => { $("locText").scrollIntoView({behavior: "smooth", block: "center"}); $("locText").focus(); }, 80); }
};
$("propEnabled").onchange = async () => {
  const on = $("propEnabled").checked;
  $("propEnabledTxt").textContent = T(on ? "Päällä" : "Pois");
  const j = await saveCfg({propagation: {enabled: on}});
  if (!j.ok) { $("propEnabled").checked = !on; $("propEnabledTxt").textContent = T(!on ? "Päällä" : "Pois"); return; }
  S.config = j.config; setTimeout(propLoad, 4000);
};
$("btnPropSave").onclick = async () => {
  $("propErr").textContent = "";
  const j = await saveCfg({propagation: {mine: $("propMine").checked, area: $("propArea").checked, rbn: $("propRbn").checked,
    alert_open: $("propAlertOpen").checked, alert_tropo: $("propAlertTropo").checked, sms: $("propSms").checked}});
  if (!j.ok) { $("propErr").textContent = j.error; return; }
  S.config = j.config; fillProp(); $("propErr").innerHTML = `<span class="ok">${esc(T("Tallennettu"))}</span>`;
};


// ---------------- Selainkäyttö lähiverkossa ----------------
var LAN_REMOTE = false;   // var: showTab voi ajaa ennen tätä riviä
fetch("/api/lan/me").then(r => r.json()).then(j => {
  LAN_REMOTE = !!j.remote;
  if (!LAN_REMOTE) return;
  document.body.classList.add("remote");
  $("lanLogout").style.display = "";
  document.querySelectorAll("input[type=password]").forEach(i => { i.disabled = true; i.title = T("Avaimia ja salasanoja voi muuttaa vain ohjelman omalla koneella."); });
  // palvelin hylkää osoitemuutokset etälaitteelta; estetään kirjoitus jo kentässä
  const addrMsg = T("Palvelin- ja syöteosoitteita voi muuttaa vain ohjelman omalla koneella.");
  document.addEventListener("beforeinput", e => { if (e.target.closest && e.target.closest(".addr")) { e.preventDefault(); e.target.title = addrMsg; } }, true);
  document.addEventListener("focusin", e => { if (e.target.closest && e.target.closest(".addr")) e.target.title = addrMsg; }, true);
  if (j.mode === "view") { document.body.classList.add("viewonly"); $("lanLogout").textContent = T("Vain katselu") + " · " + T("Kirjaudu ulos"); }
}).catch(() => {});
$("lanLogout").onclick = async e => { e.preventDefault(); await fetch("/api/lan/logout", {method: "POST"}); location.href = "/login"; };
function renderLan(j) {
  if (!j) return;
  let h;
  if (j.running) h = `<span class="ok">● ${esc(T("Käytössä portissa {p}", {p: j.port}))}</span>`
    + (j.https && j.https.running ? ` · <span class="ok">🔒 ${esc(T("HTTPS portissa {p}", {p: j.https.port}))}</span>` : "")
    + (j.https && j.https.error ? ` · <span class="bad">${esc(j.https.error)}</span>` : "")
    + (j.sessions ? ` · ${esc(T("kirjautuneita etälaitteita: {n}", {n: j.sessions}))}` : "");
  else if (j.error) h = `<span class="bad">${esc(j.error)}</span>`;
  else h = `<span class="muted">${esc(T("Ei käytössä."))}</span>`;
  $("lanState").innerHTML = h;
  const tlsOn = j.https && j.https.running;
  const links = tlsOn ? j.https.links : (j.links || (j.addresses || []).map(u => ({url: u})));
  const ordered = [...links.filter(a => a.tailscale), ...links.filter(a => !a.tailscale)];
  $("lanQr").innerHTML = ordered.map(a => `<figure class="${a.tailscale ? "ts" : a.virtual ? "virt" : ""}"><img src="/api/lan/qr.svg?u=${encodeURIComponent(a.url)}" alt="QR">`
    + `<figcaption><a href="${esc(a.url)}" target="_blank" rel="noopener">${esc(a.url)}</a>`
    + (a.name ? `<br><span class="muted">${esc(a.mdns ? T("koneen nimi – toimii, jos laite tukee .local-nimiä") : a.tsname ? T("Tailscale-nimi (MagicDNS)") : a.name)}</span>` : "")
    + (a.primary ? ` <span class="ok">${esc(T("suositeltu"))}</span>` : "")
    + (a.ipv6 ? ` <span class="muted" title="${esc(T("Toimii laitteilla, joilla on IPv6-yhteys samaan verkkoon"))}">· IPv6</span>` : "")
    + (a.tailscale ? ` <span class="ok">· ${esc(T("Tailscale – toimii myös kodin ulkopuolelta"))}</span>`
      : a.virtual ? ` <span class="muted">· ${esc(T("virtuaali- tai VPN-sovitin"))}</span>` : "")
    + `</figcaption></figure>`).join("");
  renderLanTls(j);
  const ts = j.tailscale || {};
  $("lanAwayState").innerHTML = !ts.found ? esc(T("Tailscalea ei löytynyt tältä koneelta."))
    : !ts.running ? `<span class="bad">${esc(T("Tailscale on asennettu, mutta ei yhteydessä – kirjaudu Tailscaleen tällä koneella."))}</span>`
    : `<span class="ok">● ${esc(T("Tailscale käytössä: {a}", {a: [...(ts.ips || []), ts.name].filter(Boolean).join(", ")}))}</span>`
      + (j.running ? "" : " " + esc(T("Ota selainkäyttö lähiverkossa käyttöön, niin osoite tulee listaan.")));
  if (ts.found && ts.running && j.running) $("lanAway").open = true;
  $("lanHttpsPending").style.display = "none";
  if (j.running && j.platform === "win32") loadLanFw(); else $("lanFw").style.display = "none";
  $("lanPwHint").textContent = j.has_password ? T("Salasana on asetettu. Jätä kentät tyhjiksi, jos et halua vaihtaa sitä.")
    : T("Aseta salasana (vähintään 8 merkkiä).");
}
function renderLanTls(j) {
  const el = $("lanTls"), t = j.https || {};
  if (!t.running) { el.style.display = "none"; el.innerHTML = ""; return; }
  const ca = t.ca || {}, caUrl = (t.ca_urls || [])[0] || "", https = ((t.links || [])[0] || {}).url || "";
  const step = (n, txt) => `<li><b>${esc(T(n))}</b> ${esc(T(txt))}</li>`;
  el.style.display = "";
  el.innerHTML = `<div class="note" style="margin-top:10px"><b>${esc(T("Varmentajan asennus laitteisiin"))}</b><br>
    ${esc(T("Tee tämä kerran jokaisella laitteella. Varmentaja on tämän ohjelman oma eikä kelpaa muihin sivustoihin."))}
    <div class="lanqr" style="margin-top:8px">${caUrl ? `<figure><img src="/api/lan/qr.svg?u=${encodeURIComponent(caUrl)}" alt="QR"><figcaption><a href="${esc(caUrl)}">${esc(caUrl)}</a><br><span class="muted">${esc(T("1. varmentajan lataus"))}</span></figcaption></figure>` : ""}
      ${https ? `<figure><img src="/api/lan/qr.svg?u=${encodeURIComponent(https)}" alt="QR"><figcaption><a href="${esc(https)}">${esc(https)}</a><br><span class="muted">${esc(T("4. ohjelma salatulla yhteydellä"))}</span></figcaption></figure>` : ""}</div>
    <b>${esc(T("iPad ja iPhone"))}</b>
    <ol style="margin:4px 0 8px 18px;padding:0">
      ${step("Lataa varmentaja:", "lue ensimmäinen QR-koodi Safarilla (tai Kameralla ja avaa Safarissa) ja valitse Salli. Kohdassa Laite valitse iPad tai iPhone.")}
      ${step("Asenna:", "Asetukset → Profiili ladattu (ylhäällä Apple-tilin alla; tai Yleiset → VPN ja laitehallinta) → Asenna → anna laitteen pääsykoodi → Asenna.")}
      ${step("Merkitse luotetuksi:", "Asetukset → Yleiset → Tietoja → Varmenteiden luotettavuusasetukset (alimpana) → kytke päälle BM Monitor local CA → Jatka. Ilman tätä vaihetta Safari varoittaa yhä.")}
      ${step("Avaa ohjelma:", "lue toinen QR-koodi (https-osoite). Safarin ei pitäisi varoittaa, ja ohjelma pyytää kirjautumaan.")}
      ${step("Kotiruudulle:", "Jaa → Lisää Koti-valikkoon vasta vaiheen 3 jälkeen – muuten iPad ei saa kuvaketta ja näyttää pelkän kirjaimen. Poista vanha http-kuvake, se ei siirry uuteen osoitteeseen.")}
    </ol>
    <div class="hint">${esc(T("Jos Safari varoittaa yhä: tarkista vaihe 3, ja että avaamasi osoite on varmenteen osoitteissa:"))}
      <code style="word-break:break-all">${esc((ca.names || []).join(", ") || "–")}</code>.
      ${esc(T("Sormenjälki (SHA-256), jonka iPad näyttää varmentajan tiedoissa:"))}<br><code style="word-break:break-all">${esc(ca.fingerprint || "–")}</code>
      <br>${esc(T("Voimassa {d} asti. Tällä koneella:", {d: ca.until || "–"}))} <a href="/bmmonitor-ca.crt" download>${esc(T("Lataa varmentaja"))}</a></div>
    <details class="lantrouble"><summary>Android</summary><ol>
      <li>${esc(T("Lataa varmentaja selaimella."))}</li>
      <li>${esc(T("Asetukset → Suojaus → Salaus ja tunnistetiedot → Asenna varmenne → CA-varmenne → valitse ladattu tiedosto."))}</li></ol></details>
    <details class="lantrouble"><summary>Windows</summary><ol>
      <li>${esc(T("Avaa ladattu tiedosto → Asenna varmenne → Nykyinen käyttäjä → Sijoita kaikki varmenteet seuraavaan säilöön → Luotetut päävarmenteiden myöntäjät."))}</li></ol></details>
    <details class="lantrouble"><summary>macOS</summary><ol>
      <li>${esc(T("Avaa ladattu tiedosto Avainnippujen hallinnassa (kirjautuminen), kaksoisnapsauta BM Monitor local CA → Luottamus → Käytä tätä varmennetta: Luota aina."))}</li></ol></details>
  </div>`;
}
function renderLanFw(f) {
  const el = $("lanFw");
  if (!f || !f.supported) { el.style.display = "none"; return; }
  const old = (f.old_ports || []).filter(p => p !== f.port);
  let h = f.rule ? `<span class="ok">● ${esc(T("Windowsin palomuuri: portti sallittu yksityisissä verkoissa"))}</span>`
    : old.length ? `<span class="bad">● ${esc(T("Windowsin palomuurin sääntö on vanhalle portille {o}, mutta ohjelma käyttää nyt porttia {p}.", {o: old.join(", "), p: f.port}))}</span>`
    : `<span class="bad">● ${esc(T("Windowsin palomuuri: portille ei ole sallintasääntöä"))}</span>`;
  if (f.rule && old.length) h += `<br><span class="muted">${esc(T("Palomuurissa on myös vanha sääntö portille {o}; päivitys poistaa sen.", {o: old.join(", ")}))}</span>`;
  if (f.blocked) h += `<br><span class="bad">${esc(T("Palomuurissa on ohjelman saapuvat yhteydet estävä sääntö ({n} kpl). Painike poistaa sen käytöstä.", {n: f.blocked}))}</span>`;
  if ((f.public || []).length) h += `<br><span class="bad">${esc(T("Verkkoyhteys {x} on Julkinen-profiilissa: vaihda se Yksityiseksi Windowsin verkkoasetuksista.", {x: f.public.join(", ")}))}</span>`;
  if (f.error) h += `<br><span class="muted">${esc(f.error)}</span>`;
  if (!f.rule || f.blocked || old.length) h += ` <button id="btnLanFw">${esc(T(old.length ? "Päivitä palomuurisääntö" : "Salli palomuurissa"))}</button>`;
  el.innerHTML = h; el.style.display = "";
  const b = $("btnLanFw");
  if (b) b.onclick = async () => {
    b.disabled = true; b.textContent = T("Hyväksy Windowsin kysymys…");
    try { const j = await (await fetch("/api/lan/firewall", {method: "POST"})).json(); renderLanFw(j); $("lanErr").textContent = j.error || ""; }
    catch (e) { b.disabled = false; }
  };
}
async function loadLanFw() {
  try { renderLanFw(await (await fetch("/api/lan/firewall")).json()); } catch (e) { /* ei tietoa */ }
}
async function fillLan() {
  const c = S.config.lan || {};
  $("lanEnabled").checked = !!c.enabled; $("lanPort").value = c.port || 8766; $("lanMode").value = c.mode || "full";
  $("lanHttps").checked = !!c.https;
  $("lanPw").value = ""; $("lanPw2").value = "";
  try { renderLan(await (await fetch("/api/lan")).json()); } catch (e) { /* ei tilaa */ }
}
$("btnLanSave").onclick = async () => {
  $("lanErr").textContent = "";
  const body = {enabled: $("lanEnabled").checked, port: $("lanPort").value, mode: $("lanMode").value, https: $("lanHttps").checked};
  if ($("lanPw").value || $("lanPw2").value) {
    if ($("lanPw").value !== $("lanPw2").value) { $("lanErr").textContent = T("Salasanat eivät täsmää"); return; }
    body.password = $("lanPw").value;
  }
  const r = await fetch("/api/lan", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});
  const j = await r.json().catch(() => ({ok: false, error: "?"}));
  if (!j.ok) { $("lanErr").textContent = j.error; return; }
  S.config = j.config; $("lanPw").value = ""; $("lanPw2").value = ""; renderLan(j);
  $("lanErr").innerHTML = `<span class="ok">${esc(T("Tallennettu"))}</span>`;
};
$("lanHttps").addEventListener("change", () => {
  $("lanHttpsPending").style.display = $("lanHttps").checked && $("lanTls").style.display === "none" ? "" : "none";
});
$("btnLanLogoutAll").onclick = async () => { renderLan(await (await fetch("/api/lan/logout_all", {method: "POST"})).json()); };
// ---------------- APRS-kuuluvuus (radiot) ----------------
let covMap = null, covCells = null, covMarks = null, covVia = null, covRes = 0, covTimer = null, covSum = null;
let covStations = null, covDigis = null, covStaData = null, covLabels = false;
let covAct = null, covActKey = "", covMarkKey = "";
let covWx = null, covObj = null, covIs = null, covGateData = [], covWxData = [], covObjData = [], covIsData = [];
const COV_LAYERS_KEY = "bmm.covLayers";
// asemien merkit: muoto + väri (ei pelkkä väri): kiinteä ●, liikkuva ▲, iGate ◆, sää ■
const STA_KIND = {fixed: ["Kiinteä", "--sta-fixed", "M6 1a5 5 0 1 0 0 10A5 5 0 0 0 6 1z"],
  mobile: ["Liikkuva", "--sta-mobile", "M6 0.5L11.5 10.5H0.5z"], igate: ["iGate", "--sta-igate", "M6 0L12 6L6 12L0 6z"],
  wx: ["Sää", "--sta-wx", "M1.5 1.5h9v9h-9z"], digi: ["Digi", "--warn", "M6 1a5 5 0 1 0 0 10A5 5 0 0 0 6 1z"],
  obj: ["Objekti", "--sta-obj", "M6 0.8l1.6 3.4 3.7.4-2.8 2.5.8 3.7L6 8.9 2.7 10.8l.8-3.7L.7 4.6l3.7-.4z"],
  is: ["APRS-IS", "--sta-is", "M6 2.5a3.5 3.5 0 1 0 0 7 3.5 3.5 0 0 0 0-7z"]};
function covSymOn() { try { return localStorage.getItem("bmm.covSym") !== "0"; } catch (e) { return true; } }
function staIcon(kind, sel, hollow, sym) {       // hollow: iGaten radioon välittämä; "net" = tieto verkosta (APRS-IS), ei radiolla kuultu
  const sh = sym && covSymOn() ? symHtml(sym, 20) : "";
  if (sh) return L.divIcon({className: "stamark sym" + (hollow === "net" ? " net" : hollow ? " hollow" : ""), iconSize: [20, 20], iconAnchor: [10, 10], html: sh});
  const k = STA_KIND[kind] || STA_KIND.fixed;
  const paint = hollow ? `fill="none" stroke="${col(k[1])}" stroke-width="1.8"` : `fill="${col(k[1])}" stroke="${col("--bg")}" stroke-width="${sel ? 2.5 : 1.5}"`;
  return L.divIcon({className: "stamark" + (hollow === "net" ? " net" : ""), iconSize: [12, 12], iconAnchor: [6, 6],
    html: `<svg width="12" height="12" viewBox="0 0 12 12"><path d="${k[2]}" ${paint}/></svg>`});
}
// ---------- karttamerkkien kevyt piirto ----------
// Nimilappu merkin oikealla puolella. Leafletin oma lappu mittaa kokonsa joka sijoituksessa, jolloin selain laskee koko sivun
// asettelun uudelleen jokaisen merkin kohdalla (satoja merkkejä = sekuntien jumi). Tässä pystykeskitys tehdään tyylillä.
let MapLabel = null;
function mapLabel(html, off, cls, perm) {
  MapLabel = MapLabel || L.Tooltip.extend({_setPosition(pos) {
    const c = this._container;
    c.classList.add("leaflet-tooltip-right");
    L.DomUtil.setPosition(c, pos.add(L.point(this.options.offset)).add(this._getAnchor()));
    c.style.transform += " translateY(-50%)";
  }});
  return new MapLabel({permanent: !!perm, direction: "right", offset: [off, 0], className: cls}).setContent(html);
}
// Merkeistä piirretään vain kartan näkyvä alue ympäristöineen, ja jo näkyvästä merkistä muutetaan vain se, mikä on muuttunut
// (avoin kortti pysyy auki). items: {id, at: [lat, lon], icon(), label, perm, off, cls, z, popup()}, lines: {id, sig, make()}
const MARK_PAD = 0.4;
function markSync(map, group, items, lines) {
  const st = group._marks || (group._marks = {on: new Map(), lineOn: new Map()});
  st.items = new Map(items.map(it => [it.id, it])); st.lines = new Map((lines || []).map(l => [l.id, l]));
  markDraw(map, group);
}
function markDraw(map, group) {
  const st = group && group._marks; if (!st) return;
  const show = map.hasLayer(group), size = map.getSize();
  if (show && !(size.x && size.y)) return;             // kartta piilossa: piirretään, kun se tulee näkyviin
  const area = show ? map.getBounds().pad(MARK_PAD) : null;
  st.on.forEach((m, id) => {
    const it = st.items.get(id);
    if (!show || !it || !(area.contains(it.at) || m.isPopupOpen())) { group.removeLayer(m); st.on.delete(id); }
  });
  st.lineOn.forEach((l, id) => {
    const want = st.lines.get(id);
    if (!show || !want || want.sig !== l._sig) { group.removeLayer(l); st.lineOn.delete(id); }
  });
  if (!show) return;
  st.lines.forEach((l, id) => { if (!st.lineOn.has(id)) { const o = l.make(); o._sig = l.sig; st.lineOn.set(id, o); group.addLayer(o); } });
  st.items.forEach((it, id) => {
    const m = st.on.get(id);
    if (!m) { if (area.contains(it.at)) { const n = markNew(it); st.on.set(id, n); group.addLayer(n); } }
    else if (m._it !== it) markUpdate(m, it);
  });
}
const iconKey = ic => ic.options.className + ic.options.iconSize + ic.options.html;
function markNew(it) {
  const ic = it.icon(), m = L.marker(it.at, {icon: ic, keyboard: false, zIndexOffset: it.z || 0});
  m._it = it; m._icKey = iconKey(ic);
  m.bindTooltip(mapLabel(it.label, it.off || 6, it.cls || "covlbl", it.perm));
  if (it.popup) m.bindPopup(() => m._it.popup() + distLine(m.getLatLng()));
  return m;
}
function markUpdate(m, it) {
  const old = m._it, ic = it.icon(), key = iconKey(ic); m._it = it;
  if (old.at[0] !== it.at[0] || old.at[1] !== it.at[1]) m.setLatLng(it.at);
  if (key !== m._icKey) { m._icKey = key; m.setIcon(ic); }
  if ((old.z || 0) !== (it.z || 0)) m.setZIndexOffset(it.z || 0);
  if (!!old.perm !== !!it.perm || old.cls !== it.cls) m.unbindTooltip().bindTooltip(mapLabel(it.label, it.off || 6, it.cls || "covlbl", it.perm));
  else if (old.label !== it.label) m.setTooltipContent(it.label);
  if (it.popup) popupRefresh(m);
}
function popupRefresh(m) {         // avoimen kortin tiedot ajan tasalle siirtämättä karttaa
  if (!m.isPopupOpen()) return;
  const p = m.getPopup(), pan = p.options.autoPan;
  p.options.autoPan = false; p.update(); p.options.autoPan = pan;
}
const markTrail = (id, pts, color) => ({id, sig: [pts.length, pts[0], pts[pts.length - 1], color].join("|"), make: () => trailPoly(pts, color)});
const covMarkGroups = () => [covStations, covWx, covObj, covIs, covAis, covAct, covFol, covOwn];
function covLayersSaved() { try { return JSON.parse(localStorage.getItem(COV_LAYERS_KEY) || "null") || {}; } catch (e) { return {}; } }
function covLayerOn(name) { const v = covLayersSaved()[name]; return ["is", "trf", "rep", "trains", "cams", "warn"].includes(name) ? v === true : v !== false; }
const COV_DARK = ["#16405a", "#1f5f86", "#2c82b6", "#4fb3ff", "#b3e0ff"];    // vähän → paljon (yksi sävy, tumma pohja)
const COV_LIGHT = ["#c6e0f4", "#8fc2ea", "#4f9cd9", "#1f6fb5", "#0b3f75"];   // vaalea pohja: vähän = vaalea
const covColors = () => isLight() ? COV_LIGHT : COV_DARK;
let covLand = null;
function covHome() { const l = S.config.services && S.config.services.location; return l && l.lat != null ? [l.lat, l.lon] : null; }
function covResFor(z) { return z >= 12 ? 1 : z >= 11 ? 2 : z >= 10 ? 3 : z >= 9 ? 5 : z >= 8 ? 8 : z >= 7 ? 15 : z >= 6 ? 30 : 60; }
let covReady = null;       // yksi alustus: välilehti voi avautua uudelleen ennen kuin pohjakartta on ladattu
function covInit() { return covReady || (window.L ? (covReady = covBuild()) : Promise.resolve()); }
async function covBuild() {
  symLoad();     // nimet ponnahdusikkunoihin
  covMap = L.map("covMap", {zoomControl: true, worldCopyJump: true, attributionControl: true, trackResize: false}).setView(covHome() || [60.2, 24.9], 8);
  fsControl(covMap); watchMapSize(covMap); covTools(covMap); covMap.on("contextmenu", ownMapMenu);
  try {   // ilman verkkoa näkyy ainakin maailmankartta
    const w = await (await fetchT("/static/world.json", 20000)).json();
    const polys = w.land.map(r => { const ll = []; for (let i = 0; i + 1 < r.length; i += 2) ll.push([r[i + 1], r[i]]); return ll; });
    covMap.createPane("basePane").style.zIndex = 150;     // karttatiilten (200) alle: näkyy vain, jos tiilet puuttuvat
    covLand = L.polygon(polys, {pane: "basePane", stroke: false, fillColor: col("--covland"), fillOpacity: 1, interactive: false}).addTo(covMap);
  } catch (e) { /* ei pohjakarttaa */ }
  baseRegister("aprs", covMap, {minZoom: 2, maxZoom: 18});
  covCells = L.layerGroup(); covStations = L.layerGroup(); covDigis = L.layerGroup(); covMarks = L.layerGroup().addTo(covMap);
  covWx = L.layerGroup(); covObj = L.layerGroup(); covIs = L.layerGroup(); covAis = L.layerGroup(); covAct = L.layerGroup();
  covAdsb = L.layerGroup(); covTrf = L.layerGroup(); covRep = L.layerGroup(); covTrain = L.layerGroup(); covCam = L.layerGroup(); covWarn = L.layerGroup();
  const layers = {cells: covCells, stations: covStations, digis: covDigis, wx: covWx, obj: covObj, is: covIs, act: covAct, trf: covTrf, rep: covRep,
    trains: covTrain, cams: covCam, warn: covWarn};
  Object.entries(layers).forEach(([k, l]) => { if (covLayerOn(k)) l.addTo(covMap); });
  if (aisCfg().enabled) covAis.addTo(covMap);
  if (adsbCfg().enabled) covAdsb.addTo(covMap);         // laivataso: tila asetuksissa (haku vain kun päällä)
  foldLayers(L.control.layers(null, {"RF-kuuluvuus": covCells, "APRS-asemat": covStations, "Digipiitterit": covDigis,
    "Sääasemat": covWx, "Objektit": covObj, "APRS-IS-asemat": covIs, "Aktivoijat (POTA, WWFF)": covAct, "Laivat (AIS)": covAis, "Lentokoneet (ADS-B)": covAdsb,
    "Tieliikenne": covTrf, "Toistimet ja majakat (SRAL)": covRep, "Junat (Suomi)": covTrain, "Kelikamerat (Suomi ja Ruotsi)": covCam,
    "Säävaroitukset": covWarn},
    {collapsed: false, position: "topright"}).addTo(covMap), covMap, "bmm.covLayersFold");
  trfLoad(); warnLoad(); covRepDraw(); covDtLoad(); covDtTimer();
  aisLayerChanged(); adsbLayerChanged(); covActKey = ""; covActDraw();
  const remember = () => { const o = {}; Object.entries(layers).forEach(([k, l]) => { o[k] = covMap.hasLayer(l); });
    try { localStorage.setItem(COV_LAYERS_KEY, JSON.stringify(o)); } catch (e) { /* ei tallennusta */ } };
  covMap.on("overlayadd", e => { remember(); if (e.layer === covStations || e.layer === covWx) covLoadStations();
    if (e.layer === covCells) covLoadCells(); if ([covWx, covObj, covIs].includes(e.layer)) covLoadExtra(); if (e.layer === covTrf) trfLoad(); if (e.layer === covWarn) warnLoad(); if (e.layer === covRep) covRepDraw();
    if (e.layer === covTrain || e.layer === covCam) { covDtLoad(); covDtTimer(); } });
  covMap.on("overlayadd overlayremove", e => { if ([covStations, covDigis, covWx, covIs].includes(e.layer)) { renderStations(); renderExtra(); } });   // sama asema vain kerran
  covMap.on("overlayremove", e => { remember(); if (e.layer === covAis) aisLayerChanged(); if (e.layer === covAdsb) adsbLayerChanged(); if (e.layer === covWarn) warnLoad();
    if (e.layer === covTrain) { covTrain.clearLayers(); covDtTimer(); } if (e.layer === covCam) covCam.clearLayers(); });
  covMap.on("moveend", () => { clearTimeout(dtMoveT); dtMoveT = setTimeout(() => covDtLoad(), 800); });
  covMap.on("overlayadd", e => { if (e.layer === covAis) aisLayerChanged(); if (e.layer === covAdsb) adsbLayerChanged(); });
  covMap.on("zoomend", () => { if (covMap.hasLayer(covAdsb)) renderAdsb(); });
  covMap.on("moveend resize overlayadd overlayremove", () => covMarkGroups().forEach(g => markDraw(covMap, g)));    // näkyvän alueen merkit
  covMap.on("dragstart", () => { adsbFollow = ""; });
  covMap.on("zoomend", () => {
    if (covResFor(covMap.getZoom()) !== covRes) covLoadCells();
    if ((covMap.getZoom() >= 10) !== covLabels) { renderStations(); renderExtra(); renderAis(); }
  });
}
// ---------- offline-kartta (MapLibre GL + ladatut PMTiles-kartat, ruudut ohjelman kautta /vtiles/…) ----------
const OM_ATTR = '© <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a> · <a href="https://protomaps.com" target="_blank" rel="noopener">Protomaps</a>';
const OM_LANG = {fi: "fi", en: "en", de: "de", es: "es", fr: "fr", it: "it", sv: "sv", nb: "no", da: "da", is: "en"};
let omLoading = null;
function loadScript(src) {
  return new Promise((ok, fail) => { const e = document.createElement("script"); e.src = src; e.onload = ok; e.onerror = () => fail(new Error(src)); document.head.appendChild(e); });
}
function omLoad() {
  if (!omLoading) {
    const css = document.createElement("link"); css.rel = "stylesheet"; css.href = "/static/vendor/maplibre/maplibre-gl.css"; document.head.appendChild(css);
    omLoading = loadScript("/static/vendor/maplibre/maplibre-gl.js")
      .then(() => Promise.all([loadScript("/static/vendor/maplibre/leaflet-maplibre-gl.js"), loadScript("/static/vendor/maplibre/basemaps.js")]))
      .catch(e => { omLoading = null; throw e; });
  }
  return omLoading;
}
function omWanted() { return !!(S && S.config.map_base === "offline" && S.maps && S.maps.ready); }
function omStyle() {
  const th = isLight() ? "light" : "dark", o = location.origin, fl = basemaps.namedFlavor(th), lang = OM_LANG[LANG] || "en";
  const world = basemaps.layers("world", fl, {lang});
  const detail = basemaps.layers("detail", fl, {lang}).filter(l => l.type !== "background").map(l => ({...l, id: "d_" + l.id}));
  return {version: 8, glyphs: o + "/static/vendor/maplibre/fonts/{fontstack}/{range}.pbf", sprite: o + "/static/vendor/maplibre/sprites/" + th,
    sources: {world: {type: "vector", tiles: [o + "/vtiles/world/{z}/{x}/{y}.mvt"], minzoom: 0, maxzoom: 6},
              detail: {type: "vector", tiles: [o + "/vtiles/detail/{z}/{x}/{y}.mvt"], minzoom: 7, maxzoom: 14}},
    layers: [...world, ...detail]};
}
// Pohjakartta kaikille Leaflet-kartoille (APRS ja Radiosää): verkkotiilet tai ladattu offline-kartta.
const BASES = {};   // nimi → {map, layer, key, minZoom, maxZoom}
function baseKeyNow() {
  return omWanted() ? ["om", isLight(), LANG, (S.maps.installed || []).map(x => x.id + x.build).join()].join("|") : "net|" + (S.config.map_tiles || "");
}
function baseRegister(name, map, opts) { BASES[name] = {map, layer: null, key: "", ...opts}; baseSet(BASES[name]); }
function baseCheck() {   // pohja vaihtuu: tila, ladatut kartat, teema, kieli tai tiilipalvelu
  if (!S) return;
  const k = baseKeyNow();
  Object.values(BASES).forEach(b => { if (b.key !== k) baseSet(b); });
}
function baseDrop(b) {
  if (b.layer) b.map.removeLayer(b.layer);
  b.layer = null;
  b.map.attributionControl && b.map.attributionControl.removeAttribution(OM_ATTR);
}
function baseNet(b) {
  baseDrop(b);
  b.layer = L.tileLayer("/tiles/{z}/{x}/{y}.png?u=" + encodeURIComponent((S.config.map_tiles || "").slice(-24)),
    {maxZoom: b.maxZoom, minZoom: b.minZoom, className: "darktiles", attribution: esc(S.config.map_tiles_attr || "")}).addTo(b.map);
}
function baseSet(b) {
  const want = b.key = baseKeyNow();
  if (!want.startsWith("om|")) return baseNet(b);
  omLoad().then(() => {
    if (b.key !== want) return;
    baseDrop(b);
    b.layer = L.maplibreGL({style: omStyle(), interactive: false}).addTo(b.map);
    b.map.attributionControl && b.map.attributionControl.addAttribution(OM_ATTR);
    b.layer.bringToBack && b.layer.bringToBack();
  }).catch(e => {   // kirjasto ei latautunut → verkkokartta; ei uutta yritystä ennen kuin tila muuttuu
    console.error("offline-kartta", e);
    if (b.key === want) { baseNet(b); b.key = want; }
  });
}
function omName(id) {
  if (id === "world") return T("Koko maailma (karkea, aina mukana)");
  try { return new Intl.DisplayNames([LOC()], {type: "region"}).of(id) || id; } catch (e) { return id; }
}
function omSize(n) { return n >= 1e9 ? (n / 1e9).toLocaleString(LOC(), {maximumFractionDigits: 1}) + " GB" : Math.max(1, Math.round(n / 1e6)) + " MB"; }
let omKey = "", omFull = null, omFullLoading = false;
const omOpen = new Set();
const OM_CONT = {EU: "Eurooppa", AS: "Aasia", AF: "Afrikka", NA: "Pohjois-Amerikka", SA: "Etelä-Amerikka", OC: "Oseania", AN: "Antarktis"};
function omLabel(r) {
  const base = r.id === "world" ? omName("world") : omName(r.country || r.id.slice(0, 2));
  return r.part && r.part.of > 1 ? base + " · " + T("osa {n}/{m}", {n: r.part.n, m: r.part.of}) : base;
}
async function omFetchFull() {
  if (omFullLoading) return;
  omFullLoading = true;
  try { omFull = await (await fetchT("/api/maps", 20000)).json(); omKey = ""; renderMaps(); } catch (e) { /* yritetään myöhemmin */ }
  omFullLoading = false;
}
function renderMaps() {
  const M = S.maps; if (!M || !$("omList")) return;
  if (!omFull) { omFetchFull(); }
  const F = omFull || M, job = M.job, busy = !!(job && !job.finished), remote = LAN_REMOTE;
  if (document.activeElement !== $("mapBase")) $("mapBase").value = S.config.map_base || "online";
  $("mapBaseHint").textContent = S.config.map_base === "offline" && !M.ready
    ? T("Lataa ensin vähintään yksi kartta alta – siihen asti käytetään verkkokarttaa.") : "";
  $("omInfo").textContent = F.error ? T("Virhe: {e}", {e: F.error})
    : F.build ? T("Kartat {d} · vapaata levytilaa {f}", {d: F.build.replace(/^(\d{4})(\d\d)(\d\d)$/, "$3.$2.$1"), f: M.free != null ? omSize(M.free) : "?"})
    : T("Hae luettelo nähdäksesi ladattavat kartat.");
  $("omRefresh").disabled = remote;
  const inst = Object.fromEntries((M.installed || []).map(x => [x.id, x]));
  const upd = new Set((M.available || []).filter(x => x.update).map(x => x.id));
  let rows = (F.available && F.available.length ? F.available : (M.installed || []).map(x => ({...x, country: x.id.slice(0, 2)})))
    .map(r => ({...r, installed: !!inst[r.id], update: upd.has(r.id) || (r.update && !!inst[r.id]), label: omLabel(r)}));
  const q = ($("omSearch").value || "").trim().toLowerCase();
  if (q) rows = rows.filter(r => r.label.toLowerCase().includes(q) || r.id.toLowerCase().startsWith(q));
  const key = JSON.stringify([rows.map(r => [r.id, r.installed, r.update, r.size]), busy, job && job.ids, remote, LANG, q, [...omOpen]]);
  if (key === omKey) { omJobLine(M, job, busy, remote); return; }
  omKey = key;
  const row = r => {
    const st = r.installed ? (r.update ? T("Päivitys saatavilla") : T("Ladattu")) : "";
    const show = r.bbox && r.id !== "world" ? `<button type="button" class="linkbtn" data-omshow="${esc(r.id)}" title="${esc(T("Näytä rajaus APRS-kartalla"))}">${esc(T("Näytä"))}</button> ` : "";
    const btn = remote ? "" : r.installed
      ? (r.update ? `<button type="button" data-omget="${esc(r.id)}"${busy ? " disabled" : ""}>${esc(T("Päivitä"))}</button> ` : "")
        + `<button type="button" data-omdel="${esc(r.id)}"${busy ? " disabled" : ""}>${esc(T("Poista"))}</button>`
      : `<button type="button" data-omget="${esc(r.id)}"${busy ? " disabled" : ""}>${esc(T("Lataa"))}</button>`;
    return `<tr class="omrow"><td>${esc(r.label)}</td><td class="num">${esc(omSize(r.size || 0))}</td><td>${esc(st)}</td><td>${show}${btn}</td></tr>`;
  };
  const tbl = list => `<table class="tbl"><tbody>${list.sort((a, b) => a.label.localeCompare(b.label, LOC())).map(row).join("")}</tbody></table>`;
  const world = rows.filter(r => r.id === "world"), rest = rows.filter(r => r.id !== "world");
  const homeCc = S.act && S.act.home_cc;
  const groups = Object.keys(OM_CONT).map(c => [c, rest.filter(r => (r.continent || "") === c)])
    .concat([["", rest.filter(r => !OM_CONT[r.continent])]]).filter(([, l]) => l.length);
  let html = world.length ? tbl(world) : "";
  if (!rows.length) html = `<div class="muted">${esc(q ? T("Ei osumia.") : T("Ei ladattuja karttoja."))}</div>`;
  for (const [c, l] of groups) {
    const n = l.filter(r => r.installed).length;
    const open = q || omOpen.has(c) || (!omOpen.has("_init") && (n || l.some(r => r.country === homeCc)));
    if (open && !q) omOpen.add(c);
    html += `<details data-omgrp="${esc(c)}"${open ? " open" : ""}><summary>${esc(c ? T(OM_CONT[c]) : T("Muut"))} <span class="muted">(${l.length}${n ? " · " + esc(T("ladattu {n}", {n})) : ""})</span></summary>${tbl(l)}</details>`;
  }
  omOpen.add("_init");
  $("omList").innerHTML = html;
  omJobLine(M, job, busy, remote);
}
function omJobLine(M, job, busy, remote) {
  if (busy) {
    const pct = job.total ? Math.floor(100 * job.done / job.total) : 0;
    const cur = job.current || job.ids[0], r = ((omFull && omFull.available) || []).find(x => x.id === cur) || {id: cur, country: cur.slice(0, 2)};
    const txt = T("Ladataan {a}: {p} % ({d} / {t})", {a: omLabel(r), p: pct, d: omSize(job.done), t: omSize(job.total)});
    if ($("omJob").dataset.t !== txt + remote) {
      $("omJob").dataset.t = txt + remote;
      $("omJob").innerHTML = esc(txt) + (remote ? "" : ` <button type="button" id="omCancel">${esc(T("Keskeytä"))}</button>`);
    }
  } else {
    $("omJob").dataset.t = "";
    $("omJob").textContent = job && job.error ? T("Lataus ei onnistunut: {e}", {e: job.error}) + " " + T("Lataus jatkuu kohdasta, johon se jäi, kun yrität uudelleen.")
      : job && job.finished ? T("Valmis: kartat ladattu.") : "";
  }
}
let omRect = null;
function omShow(id) {
  const r = (((omFull && omFull.available) || []).concat(S.maps.installed || [])).find(x => x.id === id);
  if (!r || !r.bbox || !covMap) return;
  const [w, s, e, n] = r.bbox, b = [[s, w], [n, e]];
  if (omRect) covMap.removeLayer(omRect);
  omRect = L.rectangle(b, {color: col("--accent"), weight: 2, fill: false, dashArray: "6 4", interactive: false}).addTo(covMap);
  covMap.fitBounds(b, {padding: [20, 20]});
  $("covMap").scrollIntoView({behavior: "smooth", block: "center"});
  setTimeout(() => { if (omRect) { covMap.removeLayer(omRect); omRect = null; } }, 10000);
}
$("mapBase").onchange = async () => {
  const j = await saveCfg({map_base: $("mapBase").value});
  if (j.ok) { S.config = j.config; baseCheck(); renderMaps(); } else $("mapBaseHint").textContent = j.error;
};
$("omRefresh").onclick = async () => {
  $("omRefresh").disabled = true; $("omInfo").textContent = T("Haetaan…");
  const j = await api("/api/maps/refresh", {}); $("omRefresh").disabled = false;
  if (j && j.available) { omFull = j; omKey = ""; renderMaps(); } else $("omInfo").textContent = T("Virhe: {e}", {e: (j && j.error) || "?"});
};
$("omSearch").addEventListener("input", () => renderMaps());
$("omList").addEventListener("toggle", e => {
  const d = e.target.closest("[data-omgrp]"); if (!d) return;
  if (d.open) omOpen.add(d.dataset.omgrp); else omOpen.delete(d.dataset.omgrp);
}, true);
$("omList").addEventListener("click", async e => {
  const g = e.target.closest("[data-omget]"), d = e.target.closest("[data-omdel]"), sh = e.target.closest("[data-omshow]");
  if (sh) omShow(sh.dataset.omshow);
  else if (g) {
    const j = await api("/api/maps/download", {ids: [g.dataset.omget]});
    if (j.ok) { omFull = j; omKey = ""; renderMaps(); } else $("omJob").textContent = j.error;
  } else if (d) {
    const r = ((omFull && omFull.available) || []).find(x => x.id === d.dataset.omdel) || {id: d.dataset.omdel, country: d.dataset.omdel.slice(0, 2)};
    if (!confirm(T("Poistetaanko kartta {a}?", {a: omLabel(r)}))) return;
    const j = await api("/api/maps/delete", {id: d.dataset.omdel});
    if (j.ok) { omFull = j; omKey = ""; renderMaps(); } else $("omJob").textContent = j.error;
  }
});
$("omJob").addEventListener("click", async e => { if (e.target.id === "omCancel") await api("/api/maps/cancel", {}); });
function covShow() {
  covInit().then(() => { setTimeout(() => covMap && covMap.invalidateSize(), 50); covRefresh(); });
  clearInterval(covTimer); covTimer = setInterval(() => { if (TAB === "aprs") covRefresh(); }, 60000);
}
// radiovalinta: näkyy vain, kun radioita on käytössä vähintään kaksi; valinta muistetaan
function covRadioOpts() {
  const el = $("covRadio"), rs = ((S && S.aprsrx && S.aprsrx.radios) || []).filter(r => r.active), two = rs.length > 1;
  const h = `<option value="">${esc(T("Kaikki radiot"))}</option>` + (two ? rs.map(r => `<option value="${esc(r.id)}">${esc(r.name)}</option>`).join("") : "");
  if (el.dataset.h !== h) {
    const v = el.dataset.want || el.value; el.innerHTML = h; el.dataset.h = h;
    el.value = rs.some(r => two && r.id === v) ? v : ""; if (v && !el.value) el.dataset.want = v; else delete el.dataset.want;
  }
  el.style.display = two ? "" : "none";
}
const covRadioId = () => $("covRadio").value;
async function covRefresh() { covRadioOpts(); await Promise.all([covLoadSummary(), covLoadCells(), covLoadStations(), covLoadExtra()]); }
// Suodatin koskee kaikkia APRS-tasoja: rajattuna kartalla on vain se, minkä oma radio on kuullut niin
const covFiltered = () => $("covMode").value !== "all" || !!covVia || !!covRadioId();
const covQuery = more => new URLSearchParams({period: $("covPeriod").value, mode: $("covMode").value, via: covVia || "", radio: covRadioId(), ...more});
const covRun = {cells: 0, sta: 0, extra: 0};        // vain uusimman haun tulos piirretään, kun suodatinta vaihdetaan nopeasti
async function covExtra(layer) {
  try { return (await (await fetchT("/api/aprsrx/extra?" + covQuery({layer}), 30000)).json()).items || []; }
  catch (e) { return null; }
}
// Jäljet: laivat, lentokoneet ja APRS-asemat erikseen (pituus minuutteina, 0 = pois), muistetaan selaimessa
const trailMin = k => { try { return +(localStorage.getItem("bmm.trail." + k) || 0) || 0; } catch (e) { return 0; } };
document.querySelectorAll("[data-trail]").forEach(sel => {
  sel.value = String(trailMin(sel.dataset.trail));
  sel.addEventListener("change", () => {
    try { localStorage.setItem("bmm.trail." + sel.dataset.trail, sel.value); } catch (e) { /* */ }
    ({ships: () => aisLoad(), planes: () => adsbLoad(), stations: () => covLoadStations()})[sel.dataset.trail]();
  });
  sel.addEventListener("click", e => e.stopPropagation());
});
const trailPoly = (pts, color) => L.polyline(pts, {color, weight: 2, opacity: 0.55, interactive: false});
const trailLine = (pts, color, layer) => pts && pts.length > 1 ? trailPoly(pts, color).addTo(layer) : null;
async function covLoadStations() {
  if (!covMap || !(covMap.hasLayer(covStations) || covMap.hasLayer(covWx))) return;
  const run = ++covRun.sta;
  let j; try { j = await (await fetchT("/api/aprsrx/stations?" + covQuery({trail: trailMin("stations")}), 30000)).json(); } catch (e) { return; }
  const gate = covFiltered() ? [] : (await covExtra("gate")) || [];       // iGaten radioon välittämät: alkuperäistä asemaa radio ei kuullut
  if (run !== covRun.sta) return;
  covStaData = j.stations || []; covGateData = gate;
  renderStations(); renderExtra();
}
async function covLoadExtra() {
  if (!covMap) return;
  const run = ++covRun.extra;
  const [wx, obj, is] = await Promise.all([covMap.hasLayer(covWx) ? covExtra("wx") : [], covMap.hasLayer(covObj) ? covExtra("obj") : [],
    covMap.hasLayer(covIs) && !covFiltered() ? covExtra("is") : []]);
  if (run !== covRun.extra) return;
  covWxData = wx || []; covObjData = obj || []; covIsData = is || [];
  renderExtra();
}
// säätiedot asetusten yksiköissä
function wxText(d, short) {
  if (!d) return "";
  const imp = IMPERIAL(), r = [];
  const temp = d.temp != null ? (imp ? Math.round(d.temp * 9 / 5 + 32) + " °F" : dec(d.temp.toFixed(1)) + " °C") : null;
  if (short) return temp || (d.wind != null ? (imp ? Math.round(d.wind / 0.44704) + " mph" : dec(d.wind.toFixed(1)) + " m/s") : "");
  const sp = v => imp ? Math.round(v / 0.44704) + " mph" : dec(v.toFixed(1)) + " m/s";
  const mm = v => imp ? dec((v / 25.4).toFixed(2)) + " in" : dec(v.toFixed(1)) + " mm";
  if (temp) r.push([T("Lämpötila"), temp]);
  if (d.wind != null) r.push([T("Tuuli"), sp(d.wind) + (d.wind_dir != null ? ` (${d.wind_dir}°)` : "") + (d.gust != null ? ", " + T("puuskat {g}", {g: sp(d.gust)}) : "")]);
  if (d.humidity != null) r.push([T("Kosteus"), d.humidity + " %"]);
  if (d.pressure != null) r.push([T("Ilmanpaine"), imp ? dec((d.pressure * 0.02953).toFixed(2)) + " inHg" : dec(d.pressure.toFixed(1)) + " hPa"]);
  if (d.rain_1h != null) r.push([T("Sade 1 h"), mm(d.rain_1h)]);
  if (d.rain_24h != null) r.push([T("Sade 24 h"), mm(d.rain_24h)]);
  if (d.rain_mid != null) r.push([T("Sade keskiyöstä"), mm(d.rain_mid)]);
  return r.map(([k, v]) => `${esc(k)}: ${esc(v)}`).join("<br>");
}
function extraHow(it) {
  if (it.source === "is") return T("APRS-IS") + (it.reporter ? " · " + T("iGate {r}", {r: it.reporter}) : "");
  if (it.source === "gate") return T("iGaten {r} kautta (APRS-IS)", {r: it.reporter});
  return it.direct ? T("suoraan") : T("digin {d} kautta", {d: it.via});
}
const objPopup = o => `<b>${esc(o.name)}</b> <span class="muted">${esc(T(o.data && o.data.type === "item" ? "Item" : "Objekti"))}${o.sym ? " · " + esc(o.sym) : ""}</span><br>`
  + (o.data && o.data.comment ? esc(o.data.comment) + "<br>" : "")
  + `${esc(T("Ilmoittaja"))}: ${esc((o.data && o.data.src) || o.reporter)}<br><span class="muted">${esc(T("Päivitetty {a}", {a: ago(o.time)}))} · ${esc(extraHow(o))}</span>`;
function renderExtra() {
  if (!covWx) return;
  // sääasemat: säätiedot + radiolla kuullut (myös iGaten välittämät) sääsymbolin asemat, joilta ei ole säätietoja
  const wxNames = new Set(covWxData.map(w => w.name)), rfNames = new Set((covStaData || []).map(st => st.call));
  const wxList = covWxData.concat((covStaData || []).filter(st => st.kind === "wx" && !wxNames.has(st.call))
    .map(st => ({name: st.call, lat: st.lat, lon: st.lon, time: st.last, source: "rf", direct: st.via_direct, via: st.via, data: null, km: st.km})))
    .concat(covGateData.filter(g => g.kind === "wx" && !wxNames.has(g.name) && !rfNames.has(g.name)).map(g => ({...g, data: null})));
  covNum.net = 0;
  markSync(covMap, covWx, wxList.map(w => {
    const t = wxText(w.data, true), net = w.source === "is" && !w.rf ? "net" : w.source === "gate" && !w.rf;
    if (net === "net" && covMap.hasLayer(covWx)) covNum.net++;
    return {id: w.name, at: [w.lat, w.lon], icon: () => staIcon("wx", false, net, w.sym), z: net ? -1000 : 0, cls: covLbl(net),
      label: esc(covLabels ? `${w.name}${t ? " · " + t : ""}` : t || w.name), perm: covLabels || !!t,
      popup: () => `<b>${esc(w.name)}</b> <span class="muted">${esc(T("Sääasema"))}</span><br>${wxText(w.data) || esc(T("Ei säätietoja"))}<br>`
        + `<span class="muted">${esc(T("Havainto {a}", {a: ago(w.time)}))} · ${esc(extraHow(w))}${w.km != null && !myPos() ? " · " + esc(D(w.km)) : ""}</span>`
        + (w.rf ? `<br><span class="muted">${esc(T("Kuultu myös radiolla {a} ({h})", {a: ago(w.rf.time), h: extraHow(w.rf)}))}</span>` : "") + cardBtn(w.name)};
  }));
  markSync(covMap, covObj, covObjData.filter(o => !ownHas(o.name)).map(o => ({id: o.name, at: [o.lat, o.lon], icon: () => staIcon("obj", false, false, o.sym),
    label: esc(o.name), perm: covLabels, cls: "covlbl", popup: () => objPopup(o)})));
  // verkon asemista vain ne, joita ei jo näy kartalla: oman radion havainto voittaa
  const own = new Set(covMap.hasLayer(covStations) ? [...(covStaData || []).map(st => st.call), ...covGateData.map(g => g.name)] : []);
  if (covMap.hasLayer(covDigis)) covDigiCalls().forEach(c => own.add(c));
  if (covMap.hasLayer(covWx)) wxList.forEach(w => own.add(w.name));
  if (covMap.hasLayer(covObj)) covObjData.forEach(o => own.add(o.name));
  const net = (covMap.hasLayer(covIs) ? covIsData : []).filter(st => !own.has(st.name) && !(st.obj && ownHas(st.name)));
  covNum.net += net.length;
  renderFolMarks(new Set([...own, ...net.map(st => st.name)]));
  markSync(covMap, covIs, net.map(st => ({id: st.name, at: [st.lat, st.lon], icon: () => staIcon("is", false, "net", st.sym),
    ...staMark(st.name, covLbl("net"), -1000),
    popup: () => st.obj ? objPopup(st) : `<b>${esc(st.name)}</b> <span class="muted">APRS-IS${st.sym ? " · " + esc(st.sym) : ""}</span><br>` + emgLine(st.name)
      + `<span class="muted">${esc(T("Sijainti ilmoitettu {a}", {a: ago(st.time)}))} · ${esc(extraHow(st))}${st.km != null && !myPos() ? " · " + esc(D(st.km)) : ""}</span>` + cardBtn(st.name)})));
  covStaLegend();
}
const covNum = {sta: 0, net: 0};          // kartalla nyt: radiolta (myös iGaten kautta) ja verkosta
const covLbl = net => "covlbl" + (net === "net" ? " net" : "");
const covDigiCalls = () => ((covSum && covSum.digis) || []).filter(d => d.lat != null).map(d => d.call);
function staPopup(st) {
  const k = STA_KIND[st.kind] || STA_KIND.fixed;
  const how = st.via_direct ? T("suoraan") : T("digin {d} kautta", {d: st.via});
  return `<b>${esc(st.call)}</b> <span class="muted">${esc(T(k[0]))}${st.sym ? " · " + esc(symName(st.sym) || st.sym) : ""}</span><br>` + emgLine(st.call)
    + `${esc(T("Viimeksi kuultu"))}: ${esc(ago(st.last))} (${esc(how)})${st.lora ? ` <small class="lorab">LoRa</small>` : ""}<br>`
    + `${esc(T("Paketteja"))}: ${esc(st.packets)}${st.direct ? " · " + esc(T("suoraan {n}", {n: st.direct})) : ""}<br>`
    + (st.km != null && !myPos() ? `${esc(T("Etäisyys"))}: ${esc(D(st.km))}<br>` : "")
    + (st.path ? `${esc(T("Polku"))}: <code>${esc(st.path)}</code><br>` : "")
    + `<span class="muted">${esc(T("Sijainti ilmoitettu {a}", {a: ago(st.pos_time)}))}</span>` + staMoved(st) + cardBtn(st.call);
}
function staMoved(st) {        // merkki on siinä, missä radio kuuli aseman; verkko voi tietää uudemman paikan
  const n = !covFiltered() && covMap.hasLayer(covIs) && covIsData.find(x => x.name === st.call);
  const k = n && n.time > st.pos_time + 60 ? covMap.distance([st.lat, st.lon], [n.lat, n.lon]) / 1000 : 0;
  return k > 0.5 ? `<br><span class="muted">${esc(T("Verkosta uudempi sijainti {a}: {d} tästä", {a: ago(n.time), d: D(k, k < 10 ? 1 : 0)}))}</span>` : "";
}
function renderStations() {
  if (!covStations) return;
  covLabels = covMap.getZoom() >= 10;
  const digiCalls = new Set(covMap.hasLayer(covDigis) ? covDigiCalls() : []);      // digit omassa tasossaan
  const shown = (covStaData || []).filter(st => !digiCalls.has(st.call) && st.kind !== "wx");
  const rf = new Set(shown.map(st => st.call));
  const gate = covGateData.filter(g => !rf.has(g.name) && g.kind !== "wx");
  markSync(covMap, covStations, shown.map(st => ({id: st.call, at: [st.lat, st.lon], icon: () => staIcon(st.kind, false, false, st.sym),
    ...staMark(st.call, "covlbl", 0, st.lora), popup: () => staPopup(st)}))
    .concat(gate.map(g => ({id: "gate:" + g.name, at: [g.lat, g.lon], icon: () => staIcon(g.kind, false, true, g.sym),      // iGaten radioon välittämä: ontto merkki
      ...staMark(g.name, "covlbl", 0),
      popup: () => `<b>${esc(g.name)}</b> <span class="muted">${esc(T((STA_KIND[g.kind] || STA_KIND.fixed)[0]))}${g.sym ? " · " + esc(g.sym) : ""}</span><br>`
        + `${esc(extraHow(g))}<br>${g.km != null && !myPos() ? esc(T("Etäisyys")) + ": " + esc(D(g.km)) + "<br>" : ""}`
        + `<span class="muted">${esc(T("Sijainti ilmoitettu {a}", {a: ago(g.time)}))} · ${esc(T("ei mukana RF-kuuluvuudessa"))}</span>` + cardBtn(g.name)}))),
    shown.filter(st => st.trail && st.trail.length > 1).map(st => markTrail(st.call, st.trail, "#7e57c2")));
  covNum.sta = covMap.hasLayer(covStations) ? shown.length + gate.length : 0; covNum.lora = covNum.sta ? shown.filter(st => st.lora).length : 0;
  covStaLegend();
}
function covLayerNote() {      // tasoluettelo kertoo, kun suodatin piilottaa APRS-IS-tason; valinta säilyy
  const off = covFiltered() && covMap.hasLayer(covIs);
  document.querySelectorAll("#covMap .leaflet-control-layers-overlays input").forEach(i => {
    if (i.layerId !== L.stamp(covIs)) return;
    const lab = i.closest("label"); let n = lab.querySelector(".lnote");
    lab.classList.toggle("lhid", off);
    if (off && !n) { n = document.createElement("small"); n.className = "lnote"; lab.appendChild(n); }
    if (n) n.textContent = off ? T("piilossa suodattimen takia") : "";
  });
}
function covStaLegend() {
  covLayerNote();
  const filt = covFiltered(), dim = (cls, sym) => `<span class="stamark sym ${cls}">${symHtml(sym, 14)}</span>`;
  const h = `<span class="stalegend">` + (covSymOn()
    ? `<span>${symHtml("/-", 14)}${esc(T("APRS-symbolit"))}</span>` + (filt ? "" : `<span>${dim("hollow", "/-")}${esc(T("iGaten kautta"))}</span>`)
    : ["fixed", "mobile", "igate", "wx", "obj"].map(k =>
    `<span><svg width="10" height="10" viewBox="0 0 12 12"><path d="${STA_KIND[k][2]}" fill="${col(STA_KIND[k][1])}"/></svg>${esc(T(STA_KIND[k][0]))}</span>`).join("")
    + (filt ? "" : `<span><svg width="10" height="10" viewBox="0 0 12 12"><path d="${STA_KIND.fixed[2]}" fill="none" stroke="${col("--sta-fixed")}" stroke-width="1.8"/></svg>${esc(T("iGaten kautta"))}</span>`))
    + (covNum.lora ? `<span><small class="lorab">LoRa</small>${esc(T("kuultu LoRa-radiolla"))}</span>` : "") + (covNum.net ? `<span>${covSymOn() ? dim("net", "/-") : `<svg width="10" height="10" viewBox="0 0 12 12"><path d="${STA_KIND.is[2]}" fill="none" stroke="${col("--sta-is")}" stroke-width="1.8"/></svg>`}${esc(T("Verkosta (APRS-IS)"))}</span>` : "")
    + (covMap && covMap.hasLayer(covAct) && (((S.act && S.act.aprs) || []).length || covActRefs().length)
      ? `<span>${covActSvg("#1d9e75").replace('width="18" height="18"', 'width="12" height="12"')}${esc(T("Aktivoija (POTA)"))}</span>`
        + `<span>${covActSvg("#ef9f27").replace('width="18" height="18"', 'width="12" height="12"')}${esc(T("Aktivoija (WWFF)"))}</span>`
        + `<span>${covActRefSvg("#888", false, false).replace('width="16" height="16"', 'width="12" height="12"')}${esc(T("Aktivointi kohteessa"))}</span>`
        + `<span>${covActRefSvg("#888", false, true).replace('width="16" height="16"', 'width="12" height="12"')}${esc(T("Suunniteltu aktivointi"))}</span>` : "")
    + `</span><span class="muted">${esc(T("{n} asemaa kartalla", {n: covNum.sta}))}${covNum.net ? " · " + esc(T("verkosta {n}", {n: covNum.net})) : ""}</span>`
    + (filt ? `<div class="muted">${esc(T("Suodatin on päällä: asemista, sääasemista ja objekteista näkyvät vain ne, jotka radiosi on kuullut."))}</div>` : "");
  const el = $("covStaLegend"); if (el._h !== h) { el._h = h; el.innerHTML = h; }
}
async function covLoadSummary() {
  let j; try { j = await (await fetchT(`/api/aprsrx/summary?period=${$("covPeriod").value}&radio=${encodeURIComponent(covRadioId())}`, 30000)).json(); } catch (e) { return; }
  covSum = j; renderCov();
}
async function covLoadCells() {
  if (!covMap) return;
  if (!covMap.hasLayer(covCells)) { $("covLegend").innerHTML = ""; return; }
  covRes = covResFor(covMap.getZoom());
  const run = ++covRun.cells;
  let j; try { j = await (await fetchT("/api/aprsrx/cells?" + covQuery({res: covRes}), 30000)).json(); } catch (e) { return; }
  if (run !== covRun.cells) return;
  const max = Math.max(1, ...j.cells.map(c => c[2])), on = covCells._rects || (covCells._rects = new Map()), seen = new Set(), edge = col("--bg"), fill = covColors();
  j.cells.forEach(([la, lo, n, st, d]) => {          // jo näkyvästä ruudusta vaihdetaan vain väri ja luvut
    const k = Math.min(4, Math.floor(Math.log(n) / Math.log(max + 1e-9) * 4.999)), id = [la, lo, j.dlat, j.dlon].join(), style = {color: edge, fillColor: fill[Math.max(0, k)]};
    let r = on.get(id);
    if (!r) {
      r = L.rectangle([[la, lo], [la + j.dlat, lo + j.dlon]], {stroke: true, weight: 1, fillOpacity: .62, ...style})
        .bindTooltip(() => T("{n} pakettia · {s} asemaa · suoraan {d}", r._cell), {className: "covtip", sticky: true}).addTo(covCells);
      on.set(id, r);
    } else if (r.options.color !== style.color || r.options.fillColor !== style.fillColor) r.setStyle(style);
    r._cell = {n, s: st, d}; seen.add(id);
  });
  on.forEach((r, id) => { if (!seen.has(id)) { covCells.removeLayer(r); on.delete(id); } });
  $("covLegend").innerHTML = j.cells.length ? `<span>${esc(T("vähän"))}</span>` + covColors().map(c => `<i style="background:${c}"></i>`).join("")
    + `<span>${esc(T("paljon"))} (${max})</span><span style="margin-left:auto">${esc(T("ruutu {r}", {r: D(covRes)}))}</span>` : "";
}
function covPick(call) { covVia = covVia === call ? null : call; covLoadCells(); covLoadStations(); covLoadExtra(); renderCov(); }
// radioiden vertailu sivupalkissa: mitä kukin kuuli ja mitkä asemat kuuli vain se. Rivi valitsee radion kartalle.
function renderCovRadios(c) {
  const box = $("covRadios"); if (!c) { box.innerHTML = ""; return; }
  const sel = covRadioId(), any = c.rows.some(r => r.heard);
  box.innerHTML = `<h3>${esc(T("Radioiden vertailu"))}</h3>` + (!any ? `<div class="muted">${esc(T("Vertailu täyttyy, kun radiot kuulevat paketteja."))}</div>`
    : `<table><thead><tr><th>${esc(T("Radio"))}</th><th class="num">${esc(T("Paketit"))}</th><th class="num">${esc(T("Asemat"))}</th><th class="num" title="${esc(T("Asemat, jotka vain tämä radio kuuli"))}">${esc(T("Vain tämä"))}</th></tr></thead><tbody>`
    + c.rows.map(r => `<tr class="clkrow${sel === r.id ? " sel" : ""}" data-covrad="${esc(r.id)}"><td><button type="button" class="covrad" aria-pressed="${sel === r.id}">${esc(r.name)}</button></td><td class="num">${r.packets}</td><td class="num">${r.stations}</td><td class="num">${r.only_n}</td></tr>`).join("")
    + `</tbody></table>` + c.rows.map(r => `<div class="covradt"><b>${esc(r.name)}</b>: ` + esc(!r.heard ? T("ei paketteja vielä") : [r.far ? T("kauimmas suoraan {c}, {km}", {c: r.far.call, km: D(r.far.km, r.far.km < 10 ? 1 : 0)}) : "",
      r.only_n ? T("vain tämä kuuli {c}", {c: r.only_calls.slice(0, 8).join(", ") + (r.only_n > 8 ? " +" + (r.only_n - 8) : "")}) : T("ei asemia, joita muut eivät kuulleet")].filter(Boolean).join(" · ")) + `</div>`).join("")
    + `<div class="muted covradt">${esc(c.since ? T("Vertailu alkaa {t}, josta lähtien kaikilla radioilla on paketteja.", {t: fmtShort(c.since)}) : T("Sama paketti kahdella radiolla lasketaan kummallekin."))}</div>`);
}
$("covRadios").addEventListener("click", e => {
  const b = e.target.closest("[data-covrad]"); if (!b) return;
  const el = $("covRadio"); el.value = el.value === b.dataset.covrad ? "" : b.dataset.covrad; el.dispatchEvent(new Event("change"));
});
function renderCov() {
  const j = covSum; if (!j) return;
  const st = j.status, t = j.totals;
  $("covStatus").innerHTML = !st.enabled ? esc(T("Vastaanotto pois päältä – ota se käyttöön alla Radiot ja TNC:t -osiosta."))
    : st.connected ? `<span class="st-ok">●</span> ${esc(T("Yhdistetty: {n}", {n: ((S.aprsrx && S.aprsrx.radios) || []).filter(r => r.connected).map(r => r.name).join(", ")}))}${st.last ? " · " + esc(T("viimeisin paketti {a}", {a: ago(st.last)})) : ""}`
    : `<span class="st-bad">●</span> ${esc(st.error || T("Ei yhteyttä"))}`;
  $("covCount").textContent = t.packets ? T("{n} pakettia", {n: t.packets}) : "";
  const pct = x => t.packets ? Math.round(100 * x / t.packets) + " %" : "–";
  $("covTotals").innerHTML = [["Paketit", t.packets], ["Eri asemia", t.stations], ["Suoraan kuullut", `${t.direct} (${pct(t.direct)})`],
    ["Digin kautta", `${t.via_digi} (${pct(t.via_digi)})`], ["Sijainnillisia", t.with_pos]]
    .map(([k, v]) => `<span>${esc(T(k))}</span><b>${esc(v)}</b>`).join("");
  renderCovRadios(j.radios);
  $("covChip").innerHTML = covVia ? `<span class="covchip">${esc(T("Vain {c} kautta", {c: covVia}))}<button id="covClear" title="${esc(T("Näytä kaikki"))}">✕</button></span>` : "";
  if (covVia) $("covClear").onclick = () => covPick(covVia);
  const far = covFarOpen ? j.far : j.far.slice(0, 5);
  $("covFar").innerHTML = far.length ? far.map(f => `<tr><td><button type="button" class="linkbtn call" data-stacard="${esc(f.call)}">${esc(f.call)}</button></td><td class="num">${esc(D(f.km))}</td><td class="muted">${esc(ago(f.last))}</td></tr>`).join("")
    : `<tr><td class="muted">${esc(T(j.home ? "Ei vielä." : "Aseta oma sijainti Palvelut-välilehdellä."))}</td></tr>`;
  $("covFarAll").style.display = j.far.length > 5 ? "" : "none"; $("covFarAll").textContent = covFarOpen ? T("Näytä vähemmän") : T("Näytä kaikki {n}", {n: j.far.length});
  // digitaulukko
  const vd = Math.max(1, t.via_digi);
  $("digiCount").textContent = j.digis.length ? `(${j.digis.length})` : "";
  $("digiEmpty").style.display = j.digis.length ? "none" : "";
  $("digiBody").innerHTML = j.digis.map(d => {
    const state = d.silent ? `<span class="st-bad">${esc(T("Hiljaa"))}</span>` : d.alias ? `<span class="muted">${esc(T("yleisnimi (välittäjä ei tiedossa)"))}</span>`
      : d.self ? `<span class="st-ok">${esc(T("Oma asema (tämä ohjelma)"))}</span>`
      : d.watched ? `<span class="st-ok">${esc(T("Seurannassa"))}</span>` : "";
    return `<tr class="clkrow${covVia === d.call ? " sel" : ""}" data-via="${esc(d.call)}"><td><b>${esc(d.call)}</b></td><td class="num">${d.packets}</td><td class="num">${d.stations}</td>
      <td class="num">${d.packets ? Math.round(100 * d.packets / vd) + " %" : ""}</td><td class="muted">${esc(d.last ? ago(d.last) : T("ei kuultu"))}</td>
      <td class="num">${esc(D(d.km))}</td><td>${state}</td></tr>`;
  }).join("");
  $("pathEmpty").style.display = j.paths.length ? "none" : "";
  $("pathBody").innerHTML = j.paths.map(p => `<tr><td><code>${esc(p.path || T("(suoraan, ei polkua)"))}</code></td><td class="num">${p.count}</td></tr>`).join("");
  // kartan merkit
  if (!covMarks) return;
  const digis = j.digis.filter(d => d.lat != null), key = JSON.stringify([j.home, covVia, isLight(), LANG, digis.map(d => [d.call, d.lat, d.lon, d.silent])]);
  if (key !== covMarkKey) {
    covMarkKey = key;
    covMarks.clearLayers(); covDigis.clearLayers();
    if (j.home) L.circleMarker(j.home, {radius: 7, color: col("--bg"), weight: 2, fillColor: col("--live"), fillOpacity: 1})
      .bindTooltip(T("Oma asema"), {className: "covlbl"}).addTo(covMarks);
    digis.forEach(d => {
      const m = L.circleMarker([d.lat, d.lon], {radius: 6, color: col("--bg"), weight: 2, fillOpacity: 1,
        fillColor: d.silent ? col("--bad") : covVia === d.call ? col("--strong") : col("--warn")})
        .bindTooltip(mapLabel(esc(d.call), 6, "covlbl", true)).addTo(covDigis);
      m.on("click", () => covPick(d.call));
    });
  }
  renderStations(); renderExtra();
}
let covFarOpen = false;
$("covFarAll").onclick = () => { covFarOpen = !covFarOpen; renderCov(); };
$("covPeriod").onchange = covRefresh;
$("covMode").onchange = () => { covLoadCells(); covLoadStations(); covLoadExtra(); };
$("covRadio").onchange = () => { covLoadSummary(); covLoadCells(); covLoadStations(); covLoadExtra(); };
rememberSel("covRadio", "bmm.covRadio"); rememberSel("covPeriod", "bmm.covPeriod"); rememberSel("covMode", "bmm.covMode");
$("digiBody").addEventListener("click", e => { const r = e.target.closest("tr[data-via]"); if (r) covPick(r.dataset.via); });
// Radiolista (KISS TCP, KISS sarjaportti, AGWPE, simuloitu). Luonnos säilyy, kunnes tallennetaan.
const RADIO_TYPES = [["dw_audio", "Äänikortti, packet 1200 (ohjelman oma Direwolf)"], ["kiss_tcp", "KISS TCP (Graywolf, Direwolf)"], ["kiss_serial", "KISS TNC sarjaportissa (USB, Bluetooth)"],
  ["kenwood", "Kenwood TM-D710 / TH-D72 (kokeellinen)"], ["kpc3", "Kantronics KPC-3+ (kokeellinen)"],
  ["tnc2", "TNC-2-tekstitila: Kenwood TH-D7, TM-D700, TS-2000 (kokeellinen)"],
  ["yaesu_rx", "Yaesu FTM (vain vastaanotto)"],
  ["agwpe", "AGWPE (Direwolf, soundmodem)"], ["rig", "Vain radion ohjaus (CAT)"], ["sim", "Simuloitu radio (testaukseen)"]];
// ryhmät sen mukaan, mitä käyttäjällä on (malli NeoAPRS:stä); jokaiselle lyhyt "mihin sopii" ja "kun toimii"
const SERIAL_RTYPES = ["kiss_serial", "kenwood", "kpc3", "tnc2", "yaesu_rx"];
const RX_ONLY_RTYPES = ["yaesu_rx"];
const RADIO_GROUPS = [["Radio äänikortin kautta (esim. Yaesu HRI-200, SignaLink, Digirig)", ["dw_audio"]],
  ["Radio tai TNC sarjaportissa (USB, Bluetooth)", SERIAL_RTYPES],
  ["Oma ohjelma verkossa (äänikorttiradio)", ["kiss_tcp", "agwpe"]], ["Radio ilman APRS:ää (esim. HF-radio)", ["rig"]], ["Ilman radiota", ["sim"]]];
const RADIO_HELP = {
  dw_audio: "Radio, jonka ääni on kytketty tietokoneen äänikorttiin (esim. Yaesu HRI-200, SignaLink, Digirig tai radion USB-ääni). Ohjelma käynnistää oman Direwolfinsa: valitse äänikortti ja tapa avata lähetin. Äänikorttia voi käyttää vain yksi ohjelma kerrallaan – sulje NeoAPRS tai Graywolf, jos ne käyttävät samaa korttia. Kun toimii: tila Yhdistetty ja äänitaso näkyy, kun kanavalla on liikennettä (hyvä taso noin 30–70).",
  kiss_serial: "Radio, jossa on KISS-TNC (Kenwood TH-D74/D75, Mobilinkd, NinoTNC, TNC-Pi) tai erillinen TNC, joka on KISS-tilassa käynnistyessään. NinoTNC: 57600. Kun toimii: tila Yhdistetty; KISS-TNC on hiljaa, kunnes kuulee paketin.",
  kenwood: "Kenwoodin TNC komentotilassa: ohjelma kytkee sen KISS-tilaan ja takaisin suljettaessa.",
  kpc3: "Kantronics KPC-3+: ohjelma kytkee sen KISS-tilaan ja takaisin suljettaessa.",
  tnc2: "Vanhempi Kenwood tai muu TNC, jossa ei ole KISS-tilaa: kytke radion TNC packet-tilaan (1200 bd); ohjelma kytkee monitoroinnin päälle ja lukee kuullut paketit tekstiriveinä. Lähetys (valinnainen) tehdään TNC:n UNPROTO- ja CONV-käskyillä, ja TNC:n kutsuksi (MYCALL) asetetaan lähettäjä. Kokeellinen: kerro palautteella, toimiiko radiollasi.",
  yaesu_rx: "Yaesu FTM-100, FTM-300, FTM-310, FTM-400 tai FTM-500 PC-kaapelilla (esim. SCU-20 tai SCU-56) radion takana olevaan DATA-liittimeen. Aseta radion valikossa COM PORT: SPEED 9600 ja OUTPUT: PACKET. Ohjelma lukee radion kuulemat APRS-paketit eikä lähetä radiolle mitään, joten radiolla ei voi lähettää tämän yhteyden kautta. Kun toimii: tila Yhdistetty ja paketit näkyvät kartalla, kun radio kuulee liikennettä.",
  lora_kiss_tcp: "LoRa-APRS-laite verkossa, esim. ESP32-levy, jossa on CA2RXU:n iGate-ohjelma: kytke laitteen asetuksissa (TNC) päälle palvelin ja KISS. Palvelin on laitteen IP-osoite tai igate-KUTSU.local, portti 8001. Laite ohittaa paketit, joissa on sen oma kutsu: anna laitteelle eri SSID kuin ohjelmalle.",
  lora_kiss_serial: "LoRa-APRS-laite USB-kaapelilla, esim. ESP32-levy, jossa on CA2RXU:n iGate-ohjelma: kytke laitteen asetuksissa (TNC) päälle sarjaportti ja KISS, nopeus 115200. Laite ohittaa paketit, joissa on sen oma kutsu: anna laitteelle eri SSID kuin ohjelmalle.",
  kiss_tcp: "Ohjelma, joka tekee äänikortista TNC:n ja tarjoaa KISS-portin: Direwolf (8001), Graywolf, NeoAPRS tai soundmodem (8100). Kun toimii: tila Yhdistetty heti, kun ohjelma vastaa.",
  agwpe: "Direwolfin tai soundmodemin AGWPE-portti (8000).",
  rig: "Radio, jota ohjataan tietokoneelta CAT-kaapelilla tai verkon kautta, mutta jota ei käytetä APRS:ään. Radio näkyy yläpalkin Radiot-valikossa. Kun toimii: Testaa kertoo radion taajuuden.",
  sim: "Keksittyjä asemia kodin ympärillä ohjelman kokeiluun; mitään ei lähetetä."};
const RADIO_PORTS = {kiss_tcp: 8001, agwpe: 8000};
const BAUDS = [1200, 2400, 4800, 9600, 19200, 38400, 57600, 115200];
let radioDraft = [], radioDirty = false, serialPorts = null;
function radioAutosave(delay = 1200) {   // radiorivin muutos, joka piirtää rivin uudelleen tai lisää/poistaa radion → tallennus
  clearTimeout(autoTimers.btnRxSave);
  autoTimers.btnRxSave = setTimeout(() => autoSave("btnRxSave", $("radioList").closest(".agroup")), delay);
}
async function radioSaved(res) {         // ennen Äänitasot / Testaa: tallenna odottavat muutokset heti
  if (!radioDirty) return true;
  clearTimeout(autoTimers.btnRxSave);
  res.textContent = T("Tallennetaan…");
  if (await saveRx()) { res.textContent = ""; return true; }
  res.innerHTML = `<span class="bad">${esc($("rxErr").textContent || T("Tallennus ei onnistunut"))}</span>`;
  return false;
}
// ---------- lähetys kaistoittain: näkyy vain, kun radioita on usealla kaistalla tai satelliittitaajuudella ----------
const BANDS_TX = ["vhf", "uhf", "lora", "hf", "sat"];
const BAND_LONG = {vhf: "VHF (2 m)", uhf: "UHF (70 cm)", lora: "LoRa-APRS (433 MHz)", hf: "HF", sat: "Satelliitti (145,825 MHz)"};
const BAND_NAME = {vhf: "VHF", uhf: "UHF", lora: "LoRa", hf: "HF", sat: "Satelliitti"};
const BAND_PATHS = {ground: [["", "sama kuin yhteinen"], ["none", "ei polkua"], ["WIDE1-1", "WIDE1-1"], ["WIDE2-1", "WIDE2-1"], ["WIDE1-1,WIDE2-1", "WIDE1-1,WIDE2-1"]],
  lora: [["", "enintään WIDE1-1"], ["none", "ei polkua"], ["WIDE2-1", "WIDE2-1"], ["WIDE1-1,WIDE2-1", "WIDE1-1,WIDE2-1"]],
  sat: [["", "ARISS"], ["APRSAT", "APRSAT"], ["RS0ISS", "RS0ISS"]]};
let bandDraft = {bands: {}, main: ""};
const bandDef = b => { const c = bandDraft.bands[b] || {}; return {beacon: c.beacon == null ? null : c.beacon, msg: c.msg == null ? b !== "sat" : c.msg, path: c.path || "", digi_to: c.digi_to || (b === "sat" || b === "lora" ? [] : [b])}; };
function bandInfo() {        // kaistat käytössä olevista radioista: {vhf: {names, tx}}, listan järjestyksessä
  const out = {};
  for (const r of radioDraft) {
    if (r.enabled === false || r.type === "rig" || (r.dw && r.dw.modem === "ais" && r.type === "dw_audio")) continue;
    const o = out[r.band || "vhf"] = out[r.band || "vhf"] || {names: [], tx: false};
    o.names.push(r.name || T(BAND_NAME[r.band || "vhf"]));
    if (r.tx && !RX_ONLY_RTYPES.includes(r.type)) o.tx = true;
  }
  return out;
}
function bandMain(I) {
  const ok = Object.keys(I).filter(b => I[b].tx && b !== "sat");
  return ok.includes(bandDraft.main) ? bandDraft.main : ok[0] || "";
}
function renderBands() {
  const I = bandInfo(), bs = Object.keys(I), show = bs.length > 1 || bs.includes("sat"), box = $("bandList");
  $("bandCard").style.display = show ? "" : "none";
  if (!show) { box.innerHTML = ""; return; }
  const main = bandMain(I), any = bs.some(b => bandDef(b).beacon), targets = bs.filter(b => I[b].tx && b !== "sat"), dg = (S.config.aprsrx || {}).digi || {};
  box.innerHTML = bs.map(b => {
    const c = bandDef(b), sat = b === "sat", bc = c.beacon != null ? c.beacon : !any && b === main;
    const paths = BAND_PATHS[BAND_PATHS[b] ? b : "ground"].map(([v, t]) => `<option value="${v}"${v === c.path ? " selected" : ""}>${esc(T(t))}</option>`).join("");
    const tx = I[b].tx ? `<div class="frow"><div class="fld checks" style="align-self:end"><label><input type="checkbox" data-b="beacon"${bc ? " checked" : ""}> ${esc(T("Majakka"))}</label>
        <label><input type="checkbox" data-b="msg"${c.msg ? " checked" : ""}> ${esc(T("Viestit"))}</label></div>
        <div class="fld"><label>${esc(T("Lähetyspolku"))}</label><select data-b="path">${paths}</select></div></div>
        ${sat ? `<div class="hint">${esc(T("Satelliitti palvelee kerralla laajaa aluetta. Lähetä automaattista majakkaa vain, jos asema on valvottu."))}</div>` : ""}
        ${b === "lora" ? `<div class="hint">${esc(T("LoRa-paketti kestää ilmassa useita sekunteja, ja moni LoRa-laite toistaa paketit itse. Siksi polku on lyhyt eikä digi toista, ellet valitse niin."))}</div>` : ""}`
      : `<div class="hint">${esc(T("Tällä kaistalla vain kuunnellaan."))}</div>`;
    const digi = targets.length ? `<div class="bdigi"><span>${esc(T(sat ? "Digi toistaa satelliitista kuullut paketit:" : "Digi toistaa täällä kuullut paketit:"))}</span>${targets.map(t =>
      `<label><input type="checkbox" data-b="digi" value="${t}"${c.digi_to.includes(t) ? " checked" : ""}> ${esc(T(BAND_NAME[t]))}</label>`).join("")}</div>` : "";
    return `<div class="bandrow" data-band="${b}"><div class="bandh"><b>${esc(T(BAND_NAME[b]))}</b> <span class="muted">${esc(I[b].names.join(", "))}</span></div>${tx}${digi}</div>`;
  }).join("") + (targets.length ? `<div class="hint">${dg.enabled ? "" : esc(T("Digi on nyt pois päältä.")) + " "}<a href="#" data-docgo="aprs-g-igate">${esc(T("iGate ja toisto"))} →</a></div>` : "")
    + (targets.length > 1 ? `<div class="frow"><div class="fld"><label for="bandMain">${esc(T("Pääkaista"))}</label><select id="bandMain"><option value="">${esc(T("ensimmäinen lähettävä radio"))}</option>${
      targets.map(t => `<option value="${t}"${t === bandDraft.main ? " selected" : ""}>${esc(T(BAND_NAME[t]))}</option>`).join("")}</select>
      <div class="hint">${esc(T("Viestit lähtevät kaistalla, jolla vastaanottaja kuului viimeksi. Pääkaistaa käytetään, kun vastaanottajaa ei ole kuultu."))}</div></div></div>` : "");
}
$("bandCard").addEventListener("change", e => {
  const t = e.target, row = t.closest(".bandrow");
  if (t.id === "bandMain") bandDraft.main = t.value;
  else if (row && t.dataset.b) {
    const c = b => bandDraft.bands[b] = {...(bandDraft.bands[b] || {})};
    if (t.dataset.b === "beacon") $("bandList").querySelectorAll('[data-b="beacon"]').forEach(x => { c(x.closest(".bandrow").dataset.band).beacon = x.checked; });
    else if (t.dataset.b === "digi") c(row.dataset.band).digi_to = [...row.querySelectorAll('[data-b="digi"]:checked')].map(x => x.value);
    else c(row.dataset.band)[t.dataset.b] = t.type === "checkbox" ? t.checked : t.value;
  } else return;
  radioDirty = true; radioAutosave();
});
function bandState() {       // radio viritetty satelliittitaajuudelle: automaattiset lähetykset odottavat
  const x = S.aprsrx || {}, ids = ((x.routes || {}).tuned_sat) || [], ns = (x.radios || []).filter(r => ids.includes(r.id)).map(r => r.name);
  const t = ns.length ? T("{n} on nyt satelliittitaajuudella 145,825 MHz: majakka, digi ja iGaten lähetys odottavat. Viestit lähtevät polulla ARISS.", {n: ns.join(", ")}) : "";
  if ($("bandNote").textContent !== t) $("bandNote").textContent = t;
}
function digiRoutes() {      // digin kortille: mihin kuullut toistetaan, kun kaistoja on useita
  const I = bandInfo(), bs = Object.keys(I), ok = bs.filter(b => I[b].tx && b !== "sat");
  if (bs.length < 2 || !ok.length) return "";
  return bs.map(b => { const to = bandDef(b).digi_to.filter(t => ok.includes(t)); return `${T(BAND_NAME[b])} → ${to.map(t => T(BAND_NAME[t])).join(", ") || T("ei toistoa")}`; }).join(" · ");
}
function collectRadios() {
  return [...document.querySelectorAll("#radioList .radio")].map(el => {
    const g = k => el.querySelector(`[data-k="${k}"]`);
    const r = {id: el.dataset.id, type: g("type").value, name: g("name").value, enabled: g("enabled").checked, tx: g("tx").checked, band: g("band") ? g("band").value : "vhf"};
    if (r.type === "rig") r.tx = false;
    if (g("host")) { r.host = g("host").value; r.port = g("port").value; }
    if (g("serial")) { r.serial = g("serial").value; r.baud = g("baud").value; }
    if (g("adev_in")) r.dw = {adev_in: g("adev_in").value, adev_out: g("adev_out").value, modem: g("modem").value === "ais" ? "ais" : +g("modem").value,
      ptt: g("ptt") ? g("ptt").value : "none", ptt_dev: g("ptt_dev") ? g("ptt_dev").value.trim() : "", txdelay: g("txdelay") ? +g("txdelay").value || 300 : 300};
    if (g("rigkind")) {
      const k = g("rigkind").value, prev = (radioDraft.find(x => x.id === r.id) || {}).rig || {};
      r.rig = k === "rigctld" ? {kind: k, addr: g("rigaddr") ? g("rigaddr").value.trim() : (prev.addr || "localhost:4532")}
        : k === "start" ? {kind: k, model: g("rigmodel") ? +g("rigmodel").value || 0 : prev.model || 0,
            port: g("rigport") ? g("rigport").value.trim() : prev.port || "", speed: g("rigspeed") ? +g("rigspeed").value : prev.speed || 0,
            rts: g("rigrts") ? g("rigrts").checked : !!prev.rts}
        : {kind: "none"};
      const own = el.querySelectorAll("[data-rband]");
      r.bands = own.length ? [...own].filter(x => x.checked).map(x => x.dataset.rband) : (radioDraft.find(x => x.id === r.id) || {}).bands || [];
    }
    return r;
  });
}
function renderRadios() {
  const h = radioDraft.map(r => {
    const tn = Object.fromEntries(RADIO_TYPES);
    const opts = RADIO_GROUPS.map(([g, ts]) => `<optgroup label="${esc(T(g))}">${ts.map(v => `<option value="${v}"${v === r.type ? " selected" : ""}>${esc(T(tn[v]))}</option>`).join("")}</optgroup>`).join("");
    let conn = "";
    if (r.type === "kiss_tcp" || r.type === "agwpe")
      conn = `<div class="fld"><label>${esc(T("Palvelin"))}</label><input type="text" class="addr" data-k="host" value="${esc(r.host || "127.0.0.1")}" style="width:150px"></div>
        <div class="fld"><label>${esc(T("Portti"))}</label><input type="number" class="addr" data-k="port" min="1" max="65535" value="${esc(r.port || RADIO_PORTS[r.type])}" style="width:90px"></div>`;
    else if (r.type === "dw_audio") conn = dwFields(r);
    else if (SERIAL_RTYPES.includes(r.type))
      conn = `<div class="fld"><label>${esc(T("Sarjaportti"))}</label><input type="text" data-k="serial" list="serialList" value="${esc(r.serial || "")}" placeholder="COM5 / /dev/tty.usbmodem…" style="width:200px"></div>
        <div class="fld"><label>${esc(T("Nopeus"))}</label><select data-k="baud">${BAUDS.map(b => `<option${b === (+r.baud || 9600) ? " selected" : ""}>${b}</option>`).join("")}</select></div>
        <div class="fld" style="align-self:end"><button data-act="ports" title="${esc(T("Päivitä porttilista"))}">↻</button></div>`;
    return `<div class="radio" data-id="${esc(r.id || "")}">
      <div class="frow">
        <div class="fld"><label>${esc(T("Nimi"))}</label><input type="text" data-k="name" value="${esc(r.name || "")}" maxlength="40" placeholder="${esc(T("esim. Graywolf"))}" style="width:150px"></div>
        <div class="fld"><label>${esc(T("Radion tyyppi"))}</label><select data-k="type">${opts}</select></div>
        ${r.dw && r.dw.modem === "ais" && r.type === "dw_audio" ? "" : `<div class="fld"><label>${esc(T("Käyttö"))}</label><select data-k="band">${BANDS_TX.map(b => `<option value="${b}"${b === (r.band || "vhf") ? " selected" : ""}>${esc(T(BAND_LONG[b]))}</option>`).join("")}</select></div>`}
        ${conn}
        <div class="fld checks" style="align-self:end">
          <label><input type="checkbox" data-k="enabled"${r.enabled !== false ? " checked" : ""}> ${esc(T("Käytössä"))}</label>
          <label${r.type === "rig" ? ' style="display:none"' : ""}${r.type === "tnc2" ? ` title="${esc(T("Kokeellinen: lähetys TNC-2-tekstitilassa UNPROTO- ja CONV-käskyillä"))}"` : ""}><input type="checkbox" data-k="tx"${r.tx && !(r.dw && r.dw.modem === "ais") && !RX_ONLY_RTYPES.includes(r.type) && r.type !== "rig" ? " checked" : ""}${(r.dw && r.dw.modem === "ais") || RX_ONLY_RTYPES.includes(r.type) ? " disabled" : ""}> ${esc(T("Lähetys sallittu"))}${r.type === "tnc2" ? ` <span class="muted">(${esc(T("kokeellinen"))})</span>` : ""}</label></div>
        <div class="fld" style="align-self:end;margin-left:auto"><button data-act="del" title="${esc(T("Poista radio"))}">✕</button></div>
      </div>
      ${r.type === "dw_audio" ? dwPttFields(r) : ""}
      ${r.type !== "sim" && r.band !== "lora" ? rigFields(r) : ""}
      <div class="hint" style="margin:4px 0 0">${esc(T(r.band === "lora" && RADIO_HELP["lora_" + r.type] ? RADIO_HELP["lora_" + r.type] : RADIO_HELP[r.type] || ""))}</div>
      <div class="radiostate" data-st="${esc(r.id || "")}"></div>
    </div>`;
  }).join("") || `<div class="empty">${esc(T("Ei radioita. Lisää radio alta."))}</div>`;
  $("radioList").innerHTML = h;
  radioStates(); renderBands();
  if (radioDraft.some(r => SERIAL_RTYPES.includes(r.type) || (r.type === "dw_audio" && r.dw && ["rts", "dtr"].includes(r.dw.ptt))) && serialPorts === null) loadSerialPorts();
  if (radioDraft.some(r => r.type === "dw_audio") && audioDevs === null) loadAudioDevs(false);
}
// Äänikorttiradio (Direwolf): äänikortit palvelimelta (Windows/macOS: Direwolfin oma lista, samat nimet kuin se avaa)
let audioDevs = null, audioBinary = true;
async function loadAudioDevs(force) {
  audioDevs = audioDevs || [];
  try {
    const j = await (await fetchT("/api/aprsrx/audiodevices" + (force ? "?force=1" : ""), 20000)).json();
    if (j.ok) { audioDevs = j.devices || []; audioBinary = j.binary !== false; }
  } catch (e) { /* lista ei ole välttämätön */ }
  radioDraft = collectRadios(); renderRadios();
}
async function mixerLoad(el) {
  const box = el.querySelector("[data-mixer]"), res = el.querySelector("[data-mixres]");
  res.textContent = T("Luetaan äänikortin säätimiä…");
  let j; try { j = await (await fetchT("/api/aprsrx/mixer?id=" + encodeURIComponent(el.dataset.id), 15000)).json(); } catch (e) { j = {ok: false, error: String(e)}; }
  res.textContent = "";
  if (!j.ok) { box.innerHTML = `<div class="err">${esc(j.error || "")}</div>`; return; }
  if (!j.supported) {
    box.innerHTML = j.system ? `<div class="hint">${esc(T("Säädä äänikortin tallennus- (tulo) ja toistotasoa (lähtö) järjestelmän ääniasetuksista. Hyvä vastaanottotaso on noin 30–70; lähtötaso niin, että toinen asema purkaa paketit (kokeile Testaa lähetys)."))}</div>
      <button data-act="syssound">${esc(T("Avaa järjestelmän ääniasetukset"))}</button>` : `<div class="hint">${esc(j.reason || "")}</div>`;
    return;
  }
  const row = (c, dir) => `<div class="fld"><label>${esc(c.name)} <span class="muted" data-pctv>${c.pct}%</span></label>
    <input type="range" min="0" max="100" value="${c.pct}" data-mix="${esc(c.name)}" data-dir="${dir}" style="width:200px"></div>`;
  box.innerHTML = `<div class="frow" style="margin-top:4px">
    <div class="fld"><b>${esc(T("Tulo (vastaanotto)"))}</b>${j.input.map(c => row(c, "capture")).join("") || `<div class="muted">–</div>`}</div>
    <div class="fld"><b>${esc(T("Lähtö (lähetys)"))}</b>${j.output.map(c => row(c, "playback")).join("") || `<div class="muted">–</div>`}</div>
  </div><div class="hint">${esc(T("Vastaanotto: hyvä taso noin 30–70 (näkyy radion tilassa, kun paketteja kuuluu). Lähtö: säädä niin, että toinen asema purkaa paketit – liian suuri taso säröttää."))}</div>`;
}
$("radioList").addEventListener("change", async e => {
  const t = e.target; if (!t.dataset || !t.dataset.mix) return;
  e.stopPropagation();
  const el = t.closest(".radio");
  const j = await api("/api/aprsrx/mixer", {id: el.dataset.id, name: t.dataset.mix, dir: t.dataset.dir, pct: +t.value});
  const v = t.closest(".fld").querySelector("[data-pctv]");
  if (v) v.textContent = j.ok ? `${t.value}%` : "!";
  if (!j.ok) el.querySelector("[data-mixres]").innerHTML = `<span class="bad">${esc(j.error)}</span>`;
}, true);
$("radioList").addEventListener("input", e => {
  const t = e.target; if (t.dataset && t.dataset.mix) { e.stopPropagation(); const v = t.closest(".fld").querySelector("[data-pctv]"); if (v) v.textContent = `${t.value}%`; }
}, true);
function dwFields(r) {
  const d = r.dw || {}, devs = audioDevs || [];
  const opt = (dir, cur) => {
    const list = devs.filter(x => x[dir]);
    const has = list.some(x => x.id === cur);
    return (dir === "out" ? `<option value="">${esc(T("sama kuin tulo"))}</option>` : `<option value="">${esc(T(audioDevs === null ? "Ladataan…" : "Valitse äänikortti"))}</option>`)
      + list.map(x => `<option value="${esc(x.id)}"${x.id === cur ? " selected" : ""}>${esc(x.name)}${x.name !== x.id && !/^plughw/.test(x.id) ? "" : x.id !== x.name ? " – " + esc(x.id) : ""}</option>`).join("")
      + (cur && !has ? `<option value="${esc(cur)}" selected>${esc(cur)} (${esc(T("ei löydy nyt"))})</option>` : "");
  };
  return `<div class="fld"><label>${esc(T("Äänikortti (tulo)"))}</label><select data-k="adev_in" style="max-width:260px">${opt("in", d.adev_in || "")}</select></div>
    <div class="fld"><label>${esc(T("Lähtö"))}</label><select data-k="adev_out" style="max-width:220px">${opt("out", d.adev_out || "")}</select></div>
    <div class="fld" style="align-self:end"><button data-act="audio" title="${esc(T("Päivitä äänikorttilista"))}">↻</button></div>
    <div class="fld"><label>${esc(T("Nopeus"))}</label><select data-k="modem"><option value="1200"${+d.modem !== 300 && d.modem !== "ais" ? " selected" : ""}>1200 (VHF/UHF)</option><option value="300"${+d.modem === 300 ? " selected" : ""}>300 (HF)</option><option value="ais"${d.modem === "ais" ? " selected" : ""}>${esc(T("AIS (laivat, 9600)"))}</option></select></div>
    ${audioBinary ? "" : `<div class="fld" style="align-self:end"><span class="bad">${esc(T("Direwolf puuttuu tästä asennuksesta"))}</span></div>`}`;
}
const PTT_KINDS = [["rig", "Radion ohjauksella (rigctld)"], ["rts", "Sarjaportin RTS-linjalla (esim. Digirig Mobile)"], ["dtr", "Sarjaportin DTR-linjalla"],
  ["cm108", "Äänikortin GPIO (CM108/CM119, esim. Digirig Lite, AllScan)"], ["none", "VOX / ei avausta (vain kuuntelu tai radion VOX)"]];
function dwPttFields(r) {
  const d = r.dw || {}, p = d.ptt || "none", rigOn = r.rig && r.rig.kind && r.rig.kind !== "none";
  if (+d.modem === 300) return `<div class="hint" style="margin-top:6px">${esc(T("HF-packet 300 bd: radio SSB-tilaan (USB, datatila jos radiossa on), äänet 1600/1800 Hz. Yleisin HF-APRS-taajuus on 10,1476 MHz (30 m). Ohjelma käyttää seitsemää rinnakkaista demodulaattoria, joten pieni virheviritys (±90 Hz) ei haittaa. HF:llä lähetyspolku jätetään yleensä tyhjäksi, ja majakkaväli kannattaa pitää pitkänä."))}</div>`;
  if (d.modem === "ais") return `<div class="hint" style="margin-top:6px">${esc(T("AIS-vastaanotin: kytke radion 9600 bps -datalähtö (ei kaiutinääntä) ja valitse radiosta AIS-kanava 161,975 tai 162,025 MHz. Laivat näkyvät APRS-kartan Laivat-tasolla ja Valvonta-välilehdellä. Radiolla ei lähetetä mitään."))}</div>
  <div class="frow" style="margin-top:6px;align-items:center"><button data-act="mixer">${esc(T("Äänitasot…"))}</button><span class="hint" data-mixres style="margin:0"></span></div>
  <div data-mixer></div>`;
  return `<div class="frow" style="margin-top:6px">
    <div class="fld"><label>${esc(T("Lähettimen avaus (PTT)"))}</label><select data-k="ptt">${PTT_KINDS.map(([v, n]) => `<option value="${v}"${v === p ? " selected" : ""}>${esc(T(n))}</option>`).join("")}</select></div>
    ${["rts", "dtr"].includes(p) ? `<div class="fld"><label>${esc(T("Sarjaportti"))}</label><input type="text" data-k="ptt_dev" list="serialList" value="${esc(d.ptt_dev || "")}" placeholder="COM5 / /dev/ttyUSB0" style="width:180px"></div>`
      : p === "cm108" ? `<div class="fld"><label>${esc(T("CM108-laite (tyhjä = automaattinen)"))}</label><input type="text" data-k="ptt_dev" value="${esc(d.ptt_dev || "")}" style="width:180px"></div>` : ""}
    <div class="fld"><label>${esc(T("Lähetysviive (ms)"))}</label><input type="number" data-k="txdelay" min="50" max="1000" step="10" value="${esc(d.txdelay || 300)}" style="width:90px"></div>
    ${p === "rig" && !rigOn ? `<div class="fld" style="align-self:end"><span class="warn">${esc(T("Valitse alta radion ohjaus (rigctld), jolla lähetin avataan"))}</span></div>` : ""}
  </div>
  <div class="frow" style="margin-top:6px;align-items:center">
    <button data-act="mixer">${esc(T("Äänitasot…"))}</button>
    <button data-act="txtest" title="${esc(T("Lähettää lyhyen tilaviestin radiolla (ilman digipolkua), jotta voit tarkistaa lähettimen avauksen ja lähtötason"))}">${esc(T("Testaa lähetys"))}</button>
    <span class="hint" data-mixres style="margin:0"></span>
  </div>
  <div data-mixer></div>`;
}
async function loadSerialPorts() {
  serialPorts = [];
  try { serialPorts = (await (await fetchT("/api/aprsrx/serialports", 15000)).json()).ports || []; } catch (e) { /* ei listaa */ }
  $("serialList").innerHTML = serialPorts.map(p => `<option value="${esc(p.device)}">${esc(p.desc || p.device)}</option>`).join("");
}
function radioStates() {
  const st = {}; ((S.aprsrx && S.aprsrx.radios) || []).forEach(r => { st[r.id] = r; });
  document.querySelectorAll("#radioList .radiostate").forEach(el => {
    const r = st[el.dataset.st], c = S.config.aprsrx || {};
    let h;
    if (!r) h = `<span class="muted">${esc(T("Tallentamaton"))}</span>`;
    else if (r.type === "rig") h = r.rig && r.rig.ok ? `<span class="ok">● ${esc(T("Radio vastaa: {f} MHz {m}", {f: (r.rig.hz / 1e6).toFixed(4), m: r.rig.mode || ""}))}</span>`
      : r.rig ? `<span class="bad">● ${esc(rdRigErr(r.rig))}</span>` : `<span class="muted">${esc(T("Ei käytössä"))}</span>`;
    else if (!c.enabled) h = `<span class="muted">${esc(T("Vastaanotto pois päältä"))}</span>`;
    else if (!r.active) h = `<span class="muted">${esc(T("Ei käytössä"))}</span>`;
    else if (r.connected && !r.count && (S.config.aprsrx.radios || []).some(c => c.id === r.id && SERIAL_RTYPES.includes(c.type)))
      h = `<span class="ok">● ${esc(T("Yhdistetty"))}</span> <span class="muted">· ${esc(T("ei vielä paketteja – TNC on hiljaa, kunnes se kuulee paketin"))}</span>`;
    else if (r.connected) h = `<span class="ok">● ${esc(T("Yhdistetty"))}</span> <span class="muted">· ${esc(T("{n} pakettia", {n: r.count}))}${r.level ? " · " + esc(T("äänitaso {n}", {n: r.level.last})) + (r.level.n > 1 ? " " + esc(T("(ka. {a}, {k} pakettia)", {a: r.level.avg, k: r.level.n})) : "") + (r.level.n >= 3 && r.level.avg > 90 ? " " + esc(T("(liian suuri – pienennä)")) : r.level.n >= 3 && r.level.avg < 15 ? " " + esc(T("(pieni – suurenna)")) : "") : ""}${r.last ? " · " + esc(T("viimeisin {a}", {a: ago(r.last)})) : ""}${r.tx ? " · " + esc(T("lähetetty {n}", {n: r.tx})) : ""}</span>`;
    else h = `<span class="bad">● ${esc(r.error || T("Ei yhteyttä"))}</span>`;
    if (el.dataset.h !== h) { el.innerHTML = h; el.dataset.h = h; }
  });
}
$("radioList").addEventListener("input", () => { radioDirty = true; });
$("radioList").addEventListener("change", e => {
  radioDirty = true; radioAutosave();      // rivi voidaan piirtää uudelleen, jolloin yleinen tallennus ei näe kohdetta
  if (["band", "tx", "enabled", "name"].includes(e.target.dataset.k)) {
    const was = JSON.stringify(radioDraft.map(r => r.band === "lora")); radioDraft = collectRadios();
    if (JSON.stringify(radioDraft.map(r => r.band === "lora")) !== was) renderRadios(); else renderBands();      // LoRa-laitteella oma ohje
    return;
  }
  if (e.target.dataset.k === "ptt" || e.target.dataset.k === "modem") { radioDraft = collectRadios(); renderRadios(); return; }
  if (e.target.dataset.k === "rigkind") { radioDraft = collectRadios(); renderRadios(); if (radioDraft.some(r => r.rig && r.rig.kind === "start") && serialPorts === null) loadSerialPorts(); return; }
  if (e.target.dataset.k === "type") {
    radioDraft = collectRadios();
    const r = radioDraft.find(x => x.id === e.target.closest(".radio").dataset.id);
    if (r) { r.port = RADIO_PORTS[r.type] || r.port; r.tx = r.type !== "sim" && r.type !== "tnc2" && r.type !== "rig" && !RX_ONLY_RTYPES.includes(r.type); if (r.type === "rig" && !(r.rig && r.rig.kind !== "none")) { r.rig = {kind: "start"}; r.band = "hf"; } if (r.type === "dw_audio" && !r.dw) r.dw = {ptt: "rig", modem: 1200, txdelay: 300}; }
    renderRadios();
  }
});
$("radioList").addEventListener("click", async e => {
  const b = e.target.closest("button[data-act]"); if (!b) return;
  e.preventDefault();
  if (b.dataset.act === "ports") { loadSerialPorts(); return; }
  if (b.dataset.act === "audio") { loadAudioDevs(true); return; }
  if (b.dataset.act === "mixer" || b.dataset.act === "txtest") {
    const el = b.closest(".radio"), res = el.querySelector("[data-mixres]");
    if (!await radioSaved(res)) return;
    if (b.dataset.act === "txtest") {
      res.textContent = T("Lähetetään…");
      api("/api/aprsrx/txtest", {id: el.dataset.id}).then(j => { res.innerHTML = j.ok ? `<span class="ok">${esc(T("Testipaketti lähetetty – kuuntele toisella radiolla tai katso aprs.fi:stä"))}</span>` : `<span class="bad">${esc(j.error)}</span>`; });
      return;
    }
    mixerLoad(el);
    return;
  }
  if (b.dataset.act === "syssound") { api("/api/aprsrx/mixer", {id: b.closest(".radio").dataset.id, system: true}); return; }
  if (b.dataset.act === "rigtest") {
    const el = b.closest(".radio"), res = el.querySelector("[data-rigres]");
    if (!await radioSaved(res)) return;
    res.textContent = T("Kysytään radiolta…");
    api("/api/aprsrx/rig/test", {id: el.dataset.id}).then(j => { res.innerHTML = j.ok ? `<span class="ok">${esc(j.message)}</span>` : `<span class="bad">${esc(j.error)}</span>`; });
    return;
  }
  if (b.dataset.act === "del") {
    radioDraft = collectRadios().filter(x => x.id !== b.closest(".radio").dataset.id);
    radioDirty = true; renderRadios(); radioAutosave(300);
  }
});
const rigRtsAuto = r => !!(r.type === "dw_audio" && r.dw && r.dw.ptt === "rts" && r.dw.ptt_dev && r.rig && r.rig.kind === "start" && r.dw.ptt_dev === r.rig.port);
const RIG_BANDS = [["hf", "HF (160–10 m)"], ["6m", "6 m"], ["4m", "4 m"], ["2m", "2 m"], ["70cm", "70 cm"], ["23cm", "23 cm"]];
function rigFields(r) {
  const g = r.rig || {kind: "none"};
  let f = "", more = "";
  if (g.kind === "rigctld") f = `<div class="fld"><label>${esc(T("rigctld:n osoite"))}</label><input type="text" class="addr" data-k="rigaddr" value="${esc(g.addr || "localhost:4532")}" style="width:160px"></div>`;
  else if (g.kind === "start") {
    const ms = wlModels || [], groups = {}; ms.forEach(m => { (groups[m.mfg] = groups[m.mfg] || []).push(m); });
    const opts = wlModels === null ? `<option value="${esc(g.model || "")}">${esc(g.model ? "#" + g.model : T("Ladataan…"))}</option>`
      : `<option value="">${esc(T("Valitse radiomalli"))}</option>` + Object.keys(groups).map(k => `<optgroup label="${esc(k)}">${groups[k].map(m =>
        `<option value="${m.id}"${m.id === +g.model ? " selected" : ""}>${esc(k + " " + m.model)}${m.status && !/stable/i.test(m.status) ? " (" + esc(T("ei vielä kokeiltu")) + ")" : ""}</option>`).join("")}</optgroup>`).join("");
    f = `<div class="fld"><label>${esc(T("Radiomalli"))}</label><select data-k="rigmodel" style="max-width:240px">${opts}</select></div>
      <div class="fld"><label>${esc(T("CAT-portti"))}</label><input type="text" data-k="rigport" list="serialList" value="${esc(g.port || "")}" placeholder="COM4 / /dev/ttyUSB0" style="width:170px"></div>
      <div class="fld"><label>${esc(T("Nopeus"))}</label><select data-k="rigspeed">${[0, ...BAUDS].map(b => `<option value="${b}"${b === +(g.speed || 0) ? " selected" : ""}>${b ? b : esc(T("(mallin oma)"))}</option>`).join("")}</select></div>`;
    if (rigRtsAuto(r)) more = `<div class="hint" style="margin-top:4px">${esc(T("CAT ja lähettimen avaus ovat samassa portissa: ohjelma avaa lähettimen RTS-linjalla radion ohjauksen kautta."))}</div>`;
    else more = `<div class="fld checks" style="margin-top:4px"><label><input type="checkbox" data-k="rigrts"${g.rts ? " checked" : ""}> ${esc(T("Kaapelin RTS-linja avaa lähettimen (esim. Digirig Mobile)"))}</label></div>
      <div class="hint">${esc(T("Valitse tämä, jos lähetin menee päälle heti, kun ohjaus käynnistyy."))}</div>`;
    if (wlModels === null) setTimeout(() => wlLoadModels().then(() => { radioDraft = collectRadios(); renderRadios(); }), 0);
  }
  return `<div class="frow" style="margin-top:6px">
    <div class="fld"><label>${esc(T("Radion ohjaus"))}</label><select data-k="rigkind">
      <option value="none"${g.kind === "none" ? " selected" : ""}>${esc(T("ei ohjausta"))}</option>
      <option value="rigctld"${g.kind === "rigctld" ? " selected" : ""}>${esc(T("Oma rigctld (osoite)"))}</option>
      <option value="start"${g.kind === "start" ? " selected" : ""}>${esc(T("BM Monitor käynnistää rigctld:n"))}</option></select></div>
    ${f}${g.kind !== "none" ? `<div class="fld" style="align-self:end"><button data-act="rigtest">${esc(T("Testaa"))}</button></div><div class="fld" style="align-self:end"><span data-rigres class="hint"></span></div>` : ""}</div>${more}${g.kind !== "none" ? `<div class="fld checks" style="margin-top:8px"><span class="lbl">${esc(T("Bandit, joilla radio toimii"))}</span><div class="rbands">${RIG_BANDS.map(([k, t]) =>
      `<label><input type="checkbox" data-rband="${k}"${(r.bands || []).includes(k) ? " checked" : ""}> ${esc(T(t))}</label>`).join("")}</div>
      <div class="hint">${esc(T("Jätä tyhjäksi, niin ohjelma käyttää radion omaa ilmoitusta. Valitse bandit, jos ohjelma tarjoaa radiolle bandeja, joita siinä ei ole."))}</div></div>` : ""}`;
}
$("btnRadioFind").onclick = async () => {
  const box = $("radioFind"), btn = $("btnRadioFind");
  btn.disabled = true;
  box.innerHTML = `<div class="hint">${esc(T("Kuunnellaan sarjaportteja (muutama sekunti porttia kohti, ei lähetetä mitään)…"))}</div>`;
  let j;
  try { j = await (await fetchT("/api/aprsrx/findradio", 180000, {method: "POST", headers: {"Content-Type": "application/json"}, body: "{}"})).json(); } catch (e) { j = {ok: false, error: T("Haku keskeytyi")}; }
  btn.disabled = false;
  if (!j.ok) { box.innerHTML = `<div class="err">${esc(j.error || "")}</div>`; return; }
  if (!j.ports.length) { box.innerHTML = `<div class="hint">${esc(T("Sarjaportteja ei löytynyt. Kytke radio tai TNC ja yritä uudelleen."))}</div>`; return; }
  const what = p => p.result === "kiss" ? `<span class="ok">${esc(T("KISS-paketteja, {b} bit/s", {b: p.baud}))}</span>`
    : p.result === "yaesu" ? `<span class="ok">${esc(T("Yaesu FTM:n pakettituloste, {b} bit/s", {b: p.baud}))}</span>`
    : p.result === "text" ? `<span class="warn">${esc(T("tekstiä, {b} bit/s – TNC komentotilassa (valitse Kenwood tai Kantronics) tai radion tekstitulostus", {b: p.baud}))}</span>`
    : p.result === "silent" ? `<span class="muted">${esc(T("hiljaa – KISS-TNC on hiljaa, kunnes se kuulee paketin; kokeile uudelleen, kun kanavalla on liikennettä"))}</span>`
    : p.result === "noise" ? `<span class="muted">${esc(T("tavuja, mutta ei paketteja millään nopeudella"))}</span>`
    : p.result === "inuse" ? `<span class="muted">${esc(T("jo käytössä"))}</span>` : `<span class="bad">${esc(p.error || "")}</span>`;
  box.innerHTML = `<div class="wlpick" style="margin-bottom:8px"><table><tbody>${j.ports.map(p => `<tr><td><b>${esc(p.device)}</b> <span class="muted">${esc(p.desc || "")}</span></td><td>${what(p)}</td>
    <td>${p.result === "kiss" || p.result === "silent" || p.result === "yaesu" ? `<button data-find="${esc(p.device)}" data-baud="${p.baud || 9600}" data-type="${p.result === "yaesu" ? "yaesu_rx" : "kiss_serial"}">${esc(T("Lisää radioksi"))}</button>` : ""}</td></tr>`).join("")}</tbody></table></div>`;
};
$("radioFind").addEventListener("click", e => {
  const b = e.target.closest("button[data-find]"); if (!b) return;
  radioDraft = collectRadios();
  radioDraft.push({id: Math.random().toString(36).slice(2, 10).replace(/[^a-z0-9]/g, "x"), type: b.dataset.type || "kiss_serial", name: "", enabled: true, tx: false,
    serial: b.dataset.find, baud: +b.dataset.baud});
  radioDirty = true; renderRadios(); $("radioFind").innerHTML = ""; radioAutosave();
});
$("btnRadioAdd").onclick = () => {
  radioDraft = collectRadios();
  radioDraft.push({id: Math.random().toString(36).slice(2, 10).replace(/[^a-z0-9]/g, "x"), type: "kiss_tcp", name: "", enabled: true, tx: true, host: "127.0.0.1", port: 8001, baud: 9600});
  radioDirty = true; renderRadios();
};
function fillRx() {
  const c = S.config.aprsrx || {};
  $("rxEnabled").checked = !!c.enabled; $("rxEnabledTxt").textContent = T(c.enabled ? "Päällä" : "Pois");
  if (!radioDirty) { bandDraft = {bands: JSON.parse(JSON.stringify(c.bands || {})), main: c.main_band || ""}; radioDraft = (c.radios || []).map(r => ({...r})); renderRadios(); }
  const em = c.emergency || {};
  $("emOn").checked = em.enabled !== false; $("emQuiet").checked = em.quiet !== false; $("emSms").checked = !!em.sms; $("flSms").checked = !!c.follow_sms;
  $("rxAlerts").checked = !!c.alerts; $("rxAuto").checked = !!c.auto_digis; $("rxSms").checked = !!c.sms;
  $("rxSilence").value = c.silence_min; $("rxIsKm").value = c.is_km || 0; $("rxMinHeard").value = c.min_heard; $("rxWatch").value = (c.watch || []).join(" ");
  $("rxTiles").value = S.config.map_tiles || ""; $("rxTilesAttr").value = S.config.map_tiles_attr || "";
  const ks = c.kiss_server || {};
  $("ksEnabled").checked = !!ks.enabled; $("ksRxOnly").checked = !!ks.rx_only; $("ksLan").checked = !!ks.lan; $("ksPort").value = ks.port || 8002;
  $("ksLanWarn").style.display = ks.lan ? "" : "none";
  fillStation();
}
try { $("covSymOn").checked = covSymOn(); } catch (e) { /* */ }
$("covSymOn").addEventListener("change", () => {
  try { localStorage.setItem("bmm.covSym", $("covSymOn").checked ? "1" : "0"); } catch (e) { /* */ }
  if (covMap) { symLoad().then(() => { renderStations(); renderExtra(); }); }
});
$("ksLan").addEventListener("change", () => { $("ksLanWarn").style.display = $("ksLan").checked ? "" : "none"; });
function renderKissState() {
  const k = (S.aprsrx && S.aprsrx.kiss) || {}, c = ((S.config.aprsrx || {}).kiss_server) || {};
  const h = !c.enabled ? esc(T("Pois päältä")) : k.error ? `<span class="bad">${esc(k.error)}</span>`
    : k.listening ? `<span class="ok">● ${esc(T("Kuuntelee {a}", {a: k.addr}))}</span> <span class="muted">· ${esc(T("asiakkaita {n}", {n: k.clients}))} · ${esc(T("lähetetty radiolla {n}, hylätty {d}", {n: k.tx, d: k.dropped}))}</span>`
    : esc(T("Käynnistyy, kun vastaanotto on päällä"));
  if ($("ksState").dataset.h !== h) { $("ksState").innerHTML = h; $("ksState").dataset.h = h; }
}
// ---------------- APRS-symbolit (aprs.fi-symbolisarja, hessu/aprs-symbols) ----------------
// Koodi on kaksi merkkiä: taulukko (/ = perus, \ = vaihtoehtoinen, A–Z tai 0–9 = vaihtoehtoinen + kirjain/numero päällä) ja symboli.
let SYM = null, symLoading = null;
const SYM_COMMON = ["/-", "/y", "\\-", "/>", "/k", "/v", "/u", "/<", "/b", "/[", "/s", "/Y", "/R", "/j", "/#", "\\&", "/r", "/_", "/;", "/X"];
const SYM_OVL_HINT = {"\\&": "I = iGate, R = vain vastaanottava iGate, T = iGate lähettää myös radioon (1 hyppy)",
  "\\#": "1 = täyttödigi (WIDE1-1), I = digi ja iGate, S = SSn-N-digi, W = WIDEn-N-digi",
  "\\0": "E = EchoLink, I = IRLP, W = WIRES, S = asema", "\\_": "Kirjain tai numero sääaseman tunnisteeksi"};
function symLoad() {
  if (SYM) return Promise.resolve(SYM);
  if (!symLoading) symLoading = fetchT("/static/aprs-symbols/symbols.json", 15000).then(r => r.json())
    .then(j => { SYM = j; return j; }).catch(() => { symLoading = null; SYM = {langs: ["en"], names: {}}; return SYM; });
  return symLoading;
}
function symParse(code) {         // → {base: "\\&", ovl: "R"} tai null
  if (typeof code !== "string" || code.length !== 2) return null;
  const t = code[0], c = code[1], i = c.charCodeAt(0) - 33;
  if (i < 0 || i > 93) return null;
  if (t === "/" || t === "\\") return {base: code, ovl: ""};
  if (/^[A-Z0-9]$/.test(t)) return {base: "\\" + c, ovl: t};
  return null;
}
function symName(code) {
  const p = symParse(code); if (!p || !SYM) return "";
  const row = SYM.names[p.base]; if (!row) return "";
  const li = SYM.langs.indexOf(window.LANG || "fi");
  return row[li >= 0 ? li : 0] || row[0];
}
function symPos(ch, px) { const i = ch.charCodeAt(0) - 33; return `-${(i % 16) * px}px -${Math.floor(i / 16) * px}px`; }
function symHtml(code, px) {      // tyhjä, jos koodi on tuntematon
  const p = symParse(code); if (!p) return "";
  const sheet = p.base[0] === "/" ? 0 : 1, bs = `${16 * px}px ${6 * px}px`;
  const ovl = p.ovl ? `<i style="background-image:url(/static/aprs-symbols/symbols-2.png);background-size:${bs};background-position:${symPos(p.ovl, px)}"></i>` : "";
  return `<span class="aprssym" style="width:${px}px;height:${px}px;background-image:url(/static/aprs-symbols/symbols-${sheet}.png);background-size:${bs};background-position:${symPos(p.base[1], px)}">${ovl}</span>`;
}
// --- oma asema: symbolikenttä ---
function symFieldSet(code) {
  const p = symParse(code) || symParse("/-");
  $("bcSymbol").dataset.base = p.base; $("bcOverlay").value = p.ovl;
  symFieldShow();
}
function symFieldValue() {
  const base = $("bcSymbol").dataset.base || "/-", o = ($("bcOverlay").value || "").trim().toUpperCase();
  return base[0] === "\\" && /^[A-Z0-9]$/.test(o) ? o + base[1] : base;
}
function symFieldShow() {
  const base = $("bcSymbol").dataset.base || "/-", alt = base[0] === "\\", v = symFieldValue();
  $("bcSymbol").value = v;
  $("bcSymIco").innerHTML = symHtml(v, 24);
  $("bcSymName").textContent = (symName(v) || v) + " (" + v + ")";
  $("bcOvlFld").style.display = alt ? "" : "none";
  $("bcOvlHint").textContent = alt ? T(SYM_OVL_HINT[base] || "Vapaaehtoinen: 0–9 tai A–Z") : "";
  if (!SYM) symLoad().then(() => symFieldShow());
}
$("bcOverlay").addEventListener("input", () => {
  const o = $("bcOverlay").value.toUpperCase().replace(/[^A-Z0-9]/g, "").slice(0, 1);
  if ($("bcOverlay").value !== o) $("bcOverlay").value = o;
  symFieldShow();
});
// --- valintaikkuna ---
let symTab = "/", symTo = null;          // symTo: {get, set} = valinta muualle kuin oman aseman symboliksi
function symBtn(code, named) {
  const sel = (symTo ? symTo.get() : $("bcSymbol").dataset.base || "/-") === code ? " sel" : "", nm = symName(code);
  return `<button type="button" class="${sel.trim()}" data-sym="${esc(code)}" title="${esc(nm + " (" + code + ")")}">${symHtml(code, named ? 32 : 28)}${named ? `<span>${esc(nm)}</span>` : ""}</button>`;
}
function symRender() {
  const q = $("symSearch").value.trim().toLowerCase();
  const codes = Object.keys((SYM && SYM.names) || {});
  const match = c => !q || c.toLowerCase() === q || (SYM.names[c] || []).some(n => n.toLowerCase().includes(q));
  $("symCommonWrap").style.display = q ? "none" : "";
  $("symCommon").innerHTML = SYM_COMMON.filter(c => SYM && SYM.names[c]).map(c => symBtn(c, true)).join("");
  const list = q ? codes.filter(match) : codes.filter(c => c[0] === symTab);
  list.sort((a, b) => (a[0] === b[0] ? a.charCodeAt(1) - b.charCodeAt(1) : a[0] === "/" ? -1 : 1));
  $("symAll").className = "symgrid" + (q ? " named" : "");
  $("symAll").innerHTML = list.map(c => symBtn(c, !!q)).join("") || `<div class="muted">${esc(T("Ei osumia."))}</div>`;
  document.querySelectorAll("[data-symtab]").forEach(b => { b.classList.toggle("on", b.dataset.symtab === symTab); b.disabled = !!q; });
}
async function symOpen(to) {
  symTo = to && to.set ? to : null;
  await symLoad();
  const base = symTo ? symTo.get() : $("bcSymbol").dataset.base || "/-"; (fsSec || document.body).append($("symBg")); symTab = base[0] === "\\" ? "\\" : "/";
  $("symSearch").value = ""; symRender();
  $("symBg").classList.add("open"); $("symBg").scrollTop = 0;
  setTimeout(() => $("symSearch").focus(), 50);
}
const symClose = () => $("symBg").classList.remove("open");
$("bcSymBtn").onclick = symOpen;
$("symClose").onclick = symClose;
$("symBg").addEventListener("click", e => {
  if (e.target === $("symBg")) { symClose(); return; }
  const t = e.target.closest("[data-symtab]"); if (t) { symTab = t.dataset.symtab; symRender(); return; }
  const b = e.target.closest("[data-sym]"); if (!b) return;
  if (symTo) { symTo.set(b.dataset.sym); symClose(); return; }
  const keepOvl = b.dataset.sym[0] === "\\" ? $("bcOverlay").value : "";
  $("bcSymbol").dataset.base = b.dataset.sym; $("bcOverlay").value = keepOvl;
  symFieldShow(); symClose();
  $("bcSymbol").dispatchEvent(new Event("change", {bubbles: true}));
  if (b.dataset.sym[0] === "\\") $("bcOverlay").focus();
});
$("symBg").addEventListener("mouseover", e => {
  const b = e.target.closest("[data-sym]"); const h = b ? (symName(b.dataset.sym) + " (" + b.dataset.sym + ")") : "";
  if ($("symHover").textContent !== h) $("symHover").textContent = h;
});
$("symSearch").addEventListener("input", symRender);
document.addEventListener("keydown", e => { if (e.key === "Escape") symClose(); });
function fillStation() {
  const b = (S.config.aprsrx || {}).beacon || {}, g = (S.config.aprsrx || {}).igate || {};
  if (document.activeElement && document.activeElement.closest && document.activeElement.closest('[data-sg="aprs-g-pos"], [data-sg="aprs-g-igate"], #bcPath')) return;
  $("bcEnabled").checked = !!b.enabled; $("bcCall").value = b.call || ""; symFieldSet(b.symbol || "/-");
  $("bcComment").value = b.comment || ""; $("bcInterval").value = b.interval || 30; txPathSet(b.enabled || (S.config.messaging || {}).rf_path == null ? (b.path ?? "WIDE2-1") : S.config.messaging.rf_path);
  $("bcRoute").value = b.route || "rf"; $("bcPrecision").value = b.precision || "exact"; $("igEnabled").checked = !!g.enabled;
  $("igIsRf").checked = !!g.is_rf; $("igIsRfBox").style.display = g.is_rf ? "" : "none";
  $("igHeardMin").value = String(g.heard_min || 30); $("igHeardVia").value = g.heard_via || "direct";
  $("igRfPath").value = g.rf_path || ""; $("igMax").value = String(g.max_per_min || 6);
  $("igSenderPos").checked = g.sender_pos !== false;
  $("igBlock").value = (g.block || []).join(", "); $("igAllow").value = (g.allow || []).join(", ");
  $("igAllowRfIs").checked = !!g.allow_rf_is; $("igAllowIsRf").checked = !!g.allow_is_rf;
  const dg = (S.config.aprsrx || {}).digi || {};
  $("dgEnabled").checked = !!dg.enabled; $("dgDelay").value = String(dg.delay ?? 5); $("dgMax").value = String(dg.max_per_min || 20);
  bcFreqFill(b); $("bcPosSrc").value = b.pos_source || "home"; $("bcSmart").checked = !!b.smart;
  sbSpeedOpts(); $("bcSbFastRate").value = String(b.sb_fast_rate || 120);
  $("bcSbFastSpeed").value = String(b.sb_fast_speed || 90); $("bcSbSlowSpeed").value = String(b.sb_slow_speed || 5);
  const gp = S.config.gps || {};
  $("gpsEnabled").checked = !!gp.enabled; $("gpsSource").value = gp.source || "serial"; $("gpsPort").value = gp.port || "";
  $("gpsBaud").value = String(gp.baud || 0); $("gpsHost").value = gp.host || "127.0.0.1"; $("gpsTcpPort").value = gp.tcp_port || 2947;
  $("gpsHome").checked = !!gp.update_home; $("gpsHomeKm").value = String(gp.home_km || 2);
  gpsVis();
  $("bcStatus").value = b.status || "off"; $("bcStatusInt").value = String(b.status_interval || 30);
  $("bcStatusText").value = b.status_text ?? "QRV {freq} {mode}"; statusPreview();
  $("bcStatusOn").checked = $("bcStatus").value !== "off"; scardSync();
  $("bcCall").placeholder = (S.config.messaging && S.config.messaging.login) || "OH2ABC-10";
}
// Majakka odottaa, kun radio ei ole APRS-taajuudella. Sama ilmoitus majakan kortissa ja Kuulunko minä? -osiossa.
const BW = {busy: "", err: {}};
const bcnMhz = hz => dec((hz / 1e6).toFixed(Math.round(hz) % 1000 ? 4 : 3));
const bcnWaitText = w => T(w.sat ? "Majakka odottaa: {n} on satelliittitaajuudella {f} MHz." : "Majakka odottaa: {n} on taajuudella {f} MHz, joka ei ole sen APRS-taajuus.", {n: w.name, f: bcnMhz(w.hz)});
function bcnWait() {
  const ws = (S.station || {}).beacon_wait || [];
  for (const id of Object.keys(BW.err)) if (!ws.some(w => w.id === id)) delete BW.err[id];
  return ws.map(w => `<div class="bwait"><div><b>${esc(bcnWaitText(w))}</b> ${esc(T(w.to ? "Majakka lähtee itsestään, kun radio on taas APRS-taajuudella." : "Vaihda taajuus radiosta. Majakka lähtee itsestään, kun radio on taas APRS-taajuudella."))}</div>
    ${w.to && !document.body.classList.contains("viewonly") ? `<button type="button" data-aprsback="${esc(w.id)}"${BW.busy === w.id ? " disabled" : ""}>${esc(T("Palauta APRS-taajuudelle ({f} MHz)", {f: bcnMhz(w.to.hz)}))}</button>` : ""}
    ${BW.err[w.id] ? `<span class="bad" role="alert">${esc(BW.err[w.id])}</span>` : ""}</div>`).join("");
}
function bcnWaitDraw() {
  const h = bcnWait(), el = $("bcWait");
  if (el.dataset.h !== h) { el.dataset.h = h; el.innerHTML = h; }
  hmRender();
}
document.addEventListener("click", async e => {
  const b = e.target.closest("[data-aprsback]"); if (!b || BW.busy) return;
  const id = b.dataset.aprsback;
  BW.busy = id; delete BW.err[id]; bcnWaitDraw();
  const j = await api("/api/rig/set", {id, op: "aprs"});
  BW.busy = "";
  if (!j.ok) BW.err[id] = j.error || T("Radio ei vastannut");
  else if (S.station) S.station.beacon_wait = (S.station.beacon_wait || []).filter(w => w.id !== id);      // seuraava tilaviesti vahvistaa
  bcnWaitDraw();
});
function renderStation() {
  const st = S.station; if (!st) return;
  const b = (S.config.aprsrx || {}).beacon || {}, g = (S.config.aprsrx || {}).igate || {};
  const bh = !b.enabled ? T("Majakka pois päältä")
    : [st.beacon_at ? T("Viimeksi lähetetty {a} ({c})", {a: ago(st.beacon_at), c: st.beacon_call}) : T("Ei vielä lähetetty"),
       st.beacon_next ? T("seuraava {t}", {t: new Date(st.beacon_next * 1000).toLocaleTimeString(LOC(), {hour: "2-digit", minute: "2-digit"})}) : ""].filter(Boolean).join(" · ");
  const bhtml = esc(bh) + (b.enabled && st.smart_rate ? " · " + esc(T("SmartBeaconing: väli nyt {t}", {t: dur(st.smart_rate)})) : "")
    + (st.beacon_error ? ` <span class="bad">${esc(st.beacon_error)}</span>` : "");
  if ($("bcState").dataset.h !== bhtml) { $("bcState").innerHTML = bhtml; $("bcState").dataset.h = bhtml; }
  const wh = bcnWait(); if ($("bcWait").dataset.h !== wh) { $("bcWait").innerHTML = wh; $("bcWait").dataset.h = wh; }
  const sk = b.status || "off";
  const sh = sk === "off" ? esc(T("Tilaviesti pois päältä"))
    : [st.status_at ? esc(T("Viimeksi lähetetty {a}", {a: ago(st.status_at)})) + (st.status_sent ? `: <code>&gt;${esc(st.status_sent)}</code>` : "") : esc(T("Ei vielä lähetetty")),
       st.status_next ? esc(T("seuraava {t}", {t: new Date(st.status_next * 1000).toLocaleTimeString(LOC(), {hour: "2-digit", minute: "2-digit"})})) : ""].filter(Boolean).join(" · ")
      + (st.status_error ? ` <span class="bad">${esc(st.status_error)}</span>` : "");
  if ($("bcStatusState").dataset.h !== sh) { $("bcStatusState").innerHTML = sh; $("bcStatusState").dataset.h = sh; }
  if (document.activeElement !== $("bcStatusText")) statusPreview();
  const ih = !g.enabled && !g.is_rf ? esc(T("iGate pois päältä")) : !g.enabled ? esc(T("Radio → verkko pois päältä"))
    : st.gate_error ? `<span class="bad">${esc(st.gate_error)}</span>`
    : esc(T("Radio → verkko: välitetty {n} pakettia, ohitettu {k}", {n: st.gated, k: st.skipped}) + (st.gate_at ? " · " + T("viimeisin {a}", {a: ago(st.gate_at)}) : "") + ` · ${st.igate_login}`)
      + (g.is_rf ? "<br>" + (st.is_rf_error ? `<span class="bad">${esc(T("Verkko → radio"))}: ${esc(st.is_rf_error)}</span>`
          : esc(T("Verkko → radio: välitetty {n} viestiä, ohitettu {k}", {n: st.is_rf || 0, k: st.is_rf_skipped || 0})
            + (st.is_rf_pos ? " · " + T("lähettäjän sijainteja {n}", {n: st.is_rf_pos}) : "")
            + (st.is_rf_at ? " · " + T("viimeisin {a}", {a: ago(st.is_rf_at)}) : "")))
        + ((st.is_rf_log || []).length ? ` <details class="igrej" data-k="isrf"><summary>${esc(T("Radioon välitetyt"))}</summary>`
          + st.is_rf_log.map(r => r.pos ? `<div>${esc(ago(r.t))}: <b>${esc(r.from)}</b> · ${esc(T("sijainti"))}</div>`
            : `<div>${esc(ago(r.t))}: <b>${esc(r.from)}</b> → <b>${esc(r.to)}</b> ${esc(r.text)}</div>`).join("") + "</details>" : "") : "")
      + (st.rejected ? ` <details class="igrej" data-k="rej"><summary>${esc(T("Hylätty {n} pakettia (ei radioamatöörikutsu tai rajattu)", {n: st.rejected}))}</summary>`
        + (st.rejected_calls || []).map(r => `<div><b>${esc(r.call)}</b> ${r.way === "is_rf" ? "↓" : r.way === "digi" ? "⟳" : "↑"} – ${esc(r.why)} · ${esc(T("{n} kertaa", {n: r.n}))} · ${esc(ago(r.last))}</div>`).join("")
        + "</details>" : "");
  if ($("igState").dataset.h !== ih) { setHtmlKeepOpen($("igState"), ih); $("igState").dataset.h = ih; }
  const dc = (S.config.aprsrx || {}).digi || {}, ds = st.digi || {};
  const dh = !dc.enabled ? esc(T("Täydentävä toisto pois päältä"))
    : (ds.error ? `<span class="bad">${esc(ds.error)}</span> · ` : "")
      + esc(T("Toistettu {n} pakettia, toinen digi ehti {c}, ohitettu {k}, hylätty {r}", {n: ds.digied || 0, c: ds.cancelled || 0, k: ds.skipped || 0, r: ds.rejected || 0})
        + (ds.at ? " · " + T("viimeisin {a}", {a: ago(ds.at)}) : "") + (st.beacon_call ? ` · ${st.beacon_call}` : ""))
      + ((ds.log || []).length ? ` <details class="igrej" data-k="dlog"><summary>${esc(T("Toistetut"))}</summary>`
        + ds.log.map(r => `<div>${esc(ago(r.t))}: <b>${esc(r.src)}</b> ${esc(r.path)}${r.radio ? ` <span class="muted">${esc(r.radio)}</span>` : ""}</div>`).join("") + "</details>" : "");
  const dr = digiRoutes(); if ($("dgBandsTxt").textContent !== dr) { $("dgBandsTxt").textContent = dr; $("dgBands").style.display = dr ? "" : "none"; }
  bandState();
  if ($("dgState").dataset.h !== dh) { setHtmlKeepOpen($("dgState"), dh); $("dgState").dataset.h = dh; }
}
// Tilarivi päivittyy sekunnin välein ("viimeisin 3 s sitten"): avatut <details data-k> -listat pysyvät auki, ja
// listan vierityskohta säilyy
function setHtmlKeepOpen(el, html) {
  const open = {};
  el.querySelectorAll("details[data-k]").forEach(d => { if (d.open) open[d.dataset.k] = d.scrollTop; });
  el.innerHTML = html;
  el.querySelectorAll("details[data-k]").forEach(d => { if (d.dataset.k in open) { d.open = true; d.scrollTop = open[d.dataset.k]; } });
}
$("igIsRf").addEventListener("change", () => { $("igIsRfBox").style.display = $("igIsRf").checked ? "" : "none"; });
// ---------- GPS ja SmartBeaconing ----------
function KMH(v, dp = 0) {   // km/h valitussa yksikössä
  if (v == null || isNaN(v)) return "";
  return `${(IMPERIAL() ? v / KM_PER_MI : v).toLocaleString(LOC(), {maximumFractionDigits: dp})} ${IMPERIAL() ? "mph" : "km/h"}`;
}
function sbSpeedOpts() {
  const opt = (id, vals) => { const el = $(id), cur = el.value; el.innerHTML = vals.map(v => `<option value="${v}">${esc(KMH(v))}</option>`).join(""); if (cur) el.value = cur; };
  opt("bcSbFastSpeed", [30, 50, 70, 90, 110, 130]); opt("bcSbSlowSpeed", [2, 3, 5, 8, 10, 15]);
}
function gpsVis() {
  const src = $("gpsSource").value;
  document.querySelectorAll("[data-gpsrc]").forEach(el => { el.style.display = (el.dataset.gpsrc === "serial") === (src === "serial") ? "" : "none"; });
  const gps = $("bcPosSrc").value === "gps";
  document.querySelectorAll("[data-bcgps]").forEach(el => { el.style.display = gps ? "" : "none"; });
  document.querySelectorAll("[data-bcsmart]").forEach(el => { el.style.display = gps && $("bcSmart").checked ? "" : "none"; });
}
$("gpsSource").addEventListener("change", () => {
  const p = $("gpsTcpPort");
  if ($("gpsSource").value === "gpsd" && (+p.value === 10110 || !p.value)) p.value = 2947;
  if ($("gpsSource").value === "tcp" && (+p.value === 2947 || !p.value)) p.value = 10110;
  gpsVis();
});
["bcPosSrc", "bcSmart"].forEach(id => $(id).addEventListener("change", gpsVis));
$("gpsPort").addEventListener("focus", () => { if (!serialPorts.length) loadSerialPorts(); });
function gpsPos() {          // voimassa oleva GPS-sijainti [lat, lon] tai null
  const g = S && S.gps; return g && g.enabled && g.fix >= 2 && g.lat != null ? [g.lat, g.lon] : null;
}
function myPos() { return gpsPos() || covHome(); }     // etäisyyksien ja suuntien lähtöpiste
function gpsLine(g) {
  if (!g || !g.enabled) return esc(T("GPS pois päältä"));
  if (g.error) return `<span class="bad">${esc(g.error)}</span>`;
  if (!g.connected) return esc(T("Yhdistetään…"));
  const sat = g.view != null || g.sats != null ? T("satelliitteja {u}/{v}", {u: g.sats ?? "–", v: g.view ?? "–"}) : "";
  if (!(g.fix >= 2)) return `<span class="warn">${esc(T("Ei sijaintia – GPS etsii satelliitteja (tarvitsee näkymän taivaalle)"))}</span>`
    + (sat ? " · " + esc(sat) : "") + (g.data ? "" : " · " + esc(T("ei dataa")));
  const parts = [`<span class="ok">● ${esc(g.fix === 3 ? T("Sijainti 3D") : T("Sijainti 2D"))}</span>`, esc(sat),
    g.db != null ? esc(T("signaali {n} dB", {n: g.db})) : "", g.hdop != null ? "HDOP " + esc(dec(g.hdop.toFixed(1))) : "",
    `${esc(dec(g.lat.toFixed(5)))}, ${esc(dec(g.lon.toFixed(5)))} (${esc(g.locator)})`,
    g.alt != null ? esc(T("korkeus {m} m", {m: Math.round(g.alt)})) : "",
    g.speed != null ? esc(KMH(g.speed)) + (g.course != null && g.speed >= 2 ? ` · ${esc(String(g.course))}° ${esc(DIRS8()[Math.round(g.course / 45) % 8])}` : "") : "",
    g.baud ? esc(`${g.baud} bit/s`) : ""];
  return parts.filter(Boolean).join(" · ");
}
function renderGps() {
  const h = gpsLine(S.gps);
  if ($("gpsState").dataset.h !== h) { $("gpsState").innerHTML = h; $("gpsState").dataset.h = h; }
}
$("btnStationSave").onclick = async () => {
  $("stErr").textContent = "";
  const j = await saveCfg({aprsrx: {beacon: {enabled: $("bcEnabled").checked, call: $("bcCall").value.trim(), symbol: symFieldValue(),
    comment: $("bcComment").value, interval: +$("bcInterval").value, path: BEACON_PATHS.includes($("bcPath").value) ? $("bcPath").value : "WIDE2-1", route: $("bcRoute").value, status: $("bcStatus").value, status_interval: +$("bcStatusInt").value, status_text: $("bcStatusText").value, precision: $("bcPrecision").value, ...bcFreqGet(),
    pos_source: $("bcPosSrc").value, smart: $("bcSmart").checked, sb_fast_rate: +$("bcSbFastRate").value,
    sb_fast_speed: +$("bcSbFastSpeed").value, sb_slow_speed: +$("bcSbSlowSpeed").value},
    igate: {enabled: $("igEnabled").checked, is_rf: $("igIsRf").checked, heard_min: +$("igHeardMin").value, heard_via: $("igHeardVia").value,
            rf_path: $("igRfPath").value, max_per_min: +$("igMax").value, sender_pos: $("igSenderPos").checked, block: $("igBlock").value, allow: $("igAllow").value,
            allow_rf_is: $("igAllowRfIs").checked, allow_is_rf: $("igAllowIsRf").checked},
    digi: {enabled: $("dgEnabled").checked, delay: +$("dgDelay").value, max_per_min: +$("dgMax").value}},
    gps: {enabled: $("gpsEnabled").checked, source: $("gpsSource").value, port: $("gpsPort").value.trim(), baud: +$("gpsBaud").value,
          host: $("gpsHost").value.trim() || "127.0.0.1", tcp_port: +$("gpsTcpPort").value || 2947,
          update_home: $("gpsHome").checked, home_km: +$("gpsHomeKm").value}});
  if (!j.ok) { $("stErr").textContent = j.error; return; }
  S.config = j.config; fillStation(); $("stErr").innerHTML = `<span class="ok">${esc(T("Tallennettu"))}</span>`;
};
function rigNow() {         // radion taajuus ja moodi (lähetysradio ensin), kuten palvelimen tilaviestissä
  const cfgR = ((S.config.aprsrx || {}).radios || []).slice().sort((x, y) => (y.tx ? 1 : 0) - (x.tx ? 1 : 0));
  const st = {}; ((S.aprsrx && S.aprsrx.radios) || []).forEach(r => { st[r.id] = r; });
  for (const c of cfgR) { const g = st[c.id] && st[c.id].rig; if (g && g.ok && g.hz) return g; }
  return null;
}
function statusPreview() {
  const kind = $("bcStatus").value, g = rigNow();
  const call = $("bcCall").value.trim().toUpperCase() || ((S.config.messaging || {}).login || "");
  const t = ($("bcStatusText").value || "").replace(/\{freq\}/g, g ? (g.hz / 1e6).toFixed(3) + "MHz" : (kind === "freq" ? "144.800MHz" : ""))
    .replace(/\{mode\}/g, g ? (g.mode || "") : (kind === "freq" ? "FM" : "")).replace(/\{call\}/g, call).replace(/\s+/g, " ").trim();
  const left = 62 - t.length;
  $("bcStatusLeft").textContent = T("{n} jäljellä", {n: left});
  $("bcStatusLeft").className = "hint" + (left < 0 ? " bad" : "");
  $("bcStatusLeft").title = t ? ">" + t : "";
  ["bcStatusInt", "bcStatusText", "btnStatusNow"].forEach(id => { $(id).disabled = kind === "off"; });
}
$("bcStatusText").addEventListener("input", statusPreview);
$("bcStatus").addEventListener("change", statusPreview);
$("btnStatusNow").onclick = async () => {
  $("stErr").textContent = T("Lähetetään…");
  const j = await api("/api/station/beacon", {what: "status"});
  $("stErr").innerHTML = j.ok ? `<span class="ok">${esc(T("Lähetetty: {r}", {r: j.route}))}</span>` : esc(j.error);
  if (j.station) { S.station = j.station; renderStation(); }
};
$("btnBeaconNow").onclick = async () => {
  $("stErr").textContent = T("Lähetetään…");
  const j = await api("/api/station/beacon", {});
  $("stErr").innerHTML = j.ok ? `<span class="ok">${esc(T("Majakka lähetetty: {r}", {r: j.route}))}</span>` : `<span class="bad">${esc(j.error)}</span>`;
};
function collectRx() {
  return {aprsrx: {enabled: $("rxEnabled").checked, radios: collectRadios(), bands: bandDraft.bands, main_band: bandDraft.main, alerts: $("rxAlerts").checked,
    auto_digis: $("rxAuto").checked, sms: $("rxSms").checked, silence_min: $("rxSilence").value, is_km: $("rxIsKm").value, min_heard: $("rxMinHeard").value,
    watch: $("rxWatch").value, follow_sms: $("flSms").checked, emergency: {enabled: $("emOn").checked, quiet: $("emQuiet").checked, sms: $("emSms").checked},
    kiss_server: {enabled: $("ksEnabled").checked, rx_only: $("ksRxOnly").checked, lan: $("ksLan").checked, port: +$("ksPort").value || 8002}}, map_tiles: $("rxTiles").value, map_tiles_attr: $("rxTilesAttr").value};
}
async function saveRx() {
  $("rxErr").textContent = "";
  const old = S.config.map_tiles;
  let j; try { j = await saveCfg(collectRx()); } catch (e) { $("rxErr").textContent = String(e); return false; }
  if (!j.ok) { $("rxErr").textContent = j.error; unfold("aprs-g-conn"); return false; }
  radioDirty = false; S.config = j.config; fillRx(); $("rxErr").innerHTML = `<span class="ok">${esc(T("Tallennettu"))}</span>`;
  if (S.config.map_tiles !== old) baseCheck();
  setTimeout(covRefresh, 1500);
  return true;
}
$("btnRxSave").onclick = saveRx;
$("btnMapSave").onclick = async () => { $("mapErr").textContent = ""; const ok = await saveRx();
  $("mapErr").innerHTML = ok ? `<span class="ok">${esc(T("Tallennettu"))}</span>` : esc($("rxErr").textContent); $("rxErr").textContent = ""; };

// ---------------- laivat (AIS) ----------------
const AIS_GROUPS = {cargo: ["Rahtialukset", "#43a047"], tanker: ["Säiliöalukset", "#e53935"], passenger: ["Matkustaja-alukset ja lautat", "#1e88e5"],
  special: ["Hinaajat, luotsit ja erikoisalukset", "#fb8c00"], fishing: ["Kalastusalukset", "#a1887f"],
  pleasure: ["Huviveneet ja purjeveneet", "#ab47bc"], other: ["Muut ja tuntemattomat", "#9e9e9e"],
  sar: ["Pelastusilma-alukset", "#ffd54f"], sart: ["Hätälähettimet", "#ff1744"]};
const AIS_ALWAYS = ["sar", "sart"];          // näkyvät alustyyppien suodattimesta riippumatta
const AIS_ATON_COLOR = "#26a69a";
const AIS_ATON = {0: "tyyppi ei tiedossa", 1: "vertailupiste", 2: "tutkamajakka", 3: "kiinteä merirakenne", 4: "hylyn hätämerkki", 5: "loisto", 6: "sektoriloisto",
  7: "linjaloisto", 8: "linjaloisto", 9: "pohjoismerkki", 10: "itämerkki", 11: "etelämerkki", 12: "länsimerkki", 13: "vasemman puolen merkki",
  14: "oikean puolen merkki", 15: "väylän haaran merkki", 16: "väylän haaran merkki", 17: "karimerkki", 18: "turvavesimerkki", 19: "erikoismerkki",
  20: "pohjoismerkki", 21: "itämerkki", 22: "etelämerkki", 23: "länsimerkki", 24: "vasemman puolen merkki", 25: "oikean puolen merkki", 26: "väylän haaran merkki",
  27: "väylän haaran merkki", 28: "karimerkki", 29: "turvavesimerkki", 30: "erikoismerkki", 31: "majakkalaiva tai suurpoiju"};
const aisAtonType = a => T(AIS_ATON[a.aid] || AIS_ATON[0]) + (a.virtual ? " · " + T("virtuaalinen") : "");
function aisAtonState(a) {
  const bad = [a.off ? T("pois paikaltaan") : "", a.light === 3 ? T("valossa vika") : "", a.racon === 3 ? T("tutkamajakassa vika") : "", a.alarm ? T("laite ilmoittaa viasta") : ""].filter(Boolean);
  const ok = [a.off === false ? T("paikallaan") : "", a.light === 1 ? T("valo palaa") : a.light === 2 ? T("valo ei pala") : ""].filter(Boolean);
  return bad.map(x => `<b class="bad">${esc(x)}</b>`).concat(ok.map(esc)).join("<br>") || `<span class="muted">${esc(T("ei tilatietoa"))}</span>`;
}
function aisAtonIcon(a) {
  const c = a.bad ? col("--bad") : AIS_ATON_COLOR;
  return L.divIcon({className: "stamark", iconSize: [16, 16], iconAnchor: [8, 8], html: `<svg width="16" height="16" viewBox="0 0 16 16"><path d="M8 1 L15 8 L8 15 L1 8 Z" fill="${c}" fill-opacity=".25" stroke="${c}" stroke-width="1.8"${a.virtual ? ' stroke-dasharray="3 2"' : ""}/><path d="M8 5 V11 M5 8 H11" stroke="${c}" stroke-width="1.8"/></svg>`});
}
const aisAtonPopup = a => [`<b>${esc(aisWho(a.mmsi, a.name))}</b> <span class="muted">${esc(T("Turvalaite"))}</span>`, esc(aisAtonType(a)), aisAtonState(a),
  `<span class="muted">MMSI ${esc(a.mmsi)} · ${esc(T("kuultu {a}", {a: ago(a.time)}))} · ${esc(T("oma vastaanotin"))}</span>`].join("<br>");
const AIS_NAV = {0: "kulussa konevoimalla", 1: "ankkurissa", 2: "ei ohjailtavissa", 3: "rajoitettu ohjailukyky", 4: "syväyksen rajoittama",
  5: "laiturissa", 6: "karilla", 7: "kalastamassa", 8: "kulussa purjein", 14: "hätälähetys käynnissä"};
// ---------- tieliikennetiedotteet kartalle (Digitraffic; sama haku kuin Palvelut-välilehdellä) ----------
let covTrf = null, trfLoadedFor = null, trfAt = 0;
const TRF_STYLE = {TRAFFIC_ANNOUNCEMENT: ["#e65100", "!"], ROAD_WORK: ["#f9a825", "⚒"], WEIGHT_RESTRICTION: ["#6a1b9a", "t"], EXEMPTED_TRANSPORT: ["#1565c0", "⇄"]};
function trfColor(i) { return i.severe ? "#c62828" : (TRF_STYLE[i.type] || TRF_STYLE.TRAFFIC_ANNOUNCEMENT)[0]; }
function trfIcon(i, big) {
  const c = trfColor(i), g = (TRF_STYLE[i.type] || TRF_STYLE.TRAFFIC_ANNOUNCEMENT)[1], px = big ? 30 : 22;
  return L.divIcon({className: "stamark", iconSize: [px, px], iconAnchor: [px / 2, px - 2],
    html: `<svg width="${px}" height="${px}" viewBox="0 0 24 24"><path d="M12 2 L23 21 H1 Z" fill="${c}" stroke="${col("--bg")}" stroke-width="1.4" stroke-linejoin="round"/>`
      + `<text x="12" y="18" text-anchor="middle" font-size="10" font-weight="700" fill="#fff" font-family="system-ui,sans-serif">${esc(g)}</text></svg>`});
}
function trfPopup(i) {
  const fmt = t => {                                                            // vuosi näkyviin, jos se ei ole kuluva vuosi
    if (!t) return "";
    const d = new Date(t * 1000), y = d.getFullYear() !== new Date().getFullYear() ? {year: "numeric"} : {};
    return d.toLocaleString(LOC(), {day: "numeric", month: "numeric", ...y, hour: "2-digit", minute: "2-digit"});
  };
  const r = [`<b>${esc(i.short || i.title)}</b>`];
  if (i.where) r.push(esc(i.where));
  if (i.what && i.what !== i.short) r.push(`<span class="muted">${esc(i.what)}</span>`);
  if (i.start || i.end) r.push(`${esc(T("Voimassa"))}: ${esc(fmt(i.start))}${i.end ? " – " + esc(fmt(i.end)) : ""}`);
  if (i.comment) r.push(`<span class="muted">${esc(i.comment.slice(0, 200))}</span>`);
  r.push(`<span class="muted">${esc(T("Tiedote {a}", {a: ago(i.time)}))} · ${esc(i.src || "Fintraffic")}</span>`);
  return `<div style="max-width:300px">${r.join("<br>")}</div>`;
}
function trfDraw(layer, items, big) {
  layer.clearLayers();
  items.forEach(i => {
    const lines = (i.geo || []).filter(l => l.length);
    if (!lines.length) return;
    lines.filter(l => l.length > 1).forEach(l => L.polyline(l, {color: trfColor(i), weight: big ? 6 : 4, opacity: .8}).bindPopup(trfPopup(i)).addTo(layer));
    const mk = L.marker(lines[0][0], {icon: trfIcon(i, big), keyboard: false}).bindPopup(trfPopup(i)).addTo(layer);
    mk._trfRef = i.id;
  });
}
async function trfLoad() {
  if (!covMap || !covTrf || !covMap.hasLayer(covTrf)) { trfState(""); return; }
  let j; try { j = await (await fetchT("/api/traffic/map", 20000)).json(); } catch (e) { return; }
  trfAt = Date.now(); trfLoadedFor = j.state && j.state.checked;
  trfDraw(covTrf, j.items || [], false);
  trfState(!j.enabled ? T("Ota tieliikennetiedotteet käyttöön Palvelut-välilehdellä.")
    : j.state && j.state.error ? T("Tiedotteiden haku epäonnistui: {e}", {e: j.state.error})
    : !(j.items || []).length ? T("Ei tieliikennetiedotteita valitulla alueella (Palvelut → Tieliikennetiedotteet).") : "");
}
function trfState(t) { const el = $("covTrfState"); if (el && el.textContent !== t) { el.textContent = t; el.style.display = t ? "" : "none"; } }
function trfMaybeLoad() {     // haetaan, kun palvelu on päivittänyt tiedotteet (tai 3 min välein)
  if (!covMap || !covTrf || !covMap.hasLayer(covTrf)) return;
  const u = S && S.services && S.services.traffic && S.services.traffic.checked;
  if ((u && u !== trfLoadedFor) || Date.now() - trfAt > 180000) trfLoad();
}
// ---------- säävaroitusten alueet (lähde Palvelut → Säävaroitukset) ----------
let covWarn = null, warnData = null, warnAt = 0, warnKey = "", warnBusy = false, warnRend = null;
const WARN_COL = {yellow: ["#f2c200", "Keltainen"], orange: ["#ff8a00", "Oranssi"], red: ["#e01f3d", "Punainen"]};
function warnCfgKey() { const w = (S.config.services || {}).warnings || {}; return [w.source, w.country, w.traffic_weather, LANG].join("|"); }
async function warnLoad() {
  if (!covMap || !covWarn) return;
  if (!covMap.hasLayer(covWarn)) { covWarn.clearLayers(); warnData = null; warnAt = 0; warnLegend(); return; }
  if (warnBusy) return;
  warnBusy = true; warnAt = Date.now(); warnKey = warnCfgKey();
  const b = covMap.getBounds().pad(.25), f = x => x.toFixed(2);
  const bbox = [Math.max(-540, b.getWest()), Math.max(-90, b.getSouth()), Math.min(540, b.getEast()), Math.min(90, b.getNorth())].map(f).join(",");
  try {
    if (!warnData) $("covWarnState").textContent = T("Haetaan varoitusalueita…"), $("covWarnState").style.display = "";
    const j = await (await fetchT("/api/warnareas?bbox=" + bbox, 90000)).json();
    if (covMap.hasLayer(covWarn)) { if (j.ok || !warnData) warnData = j; warnDraw(); }
  } catch (e) { if (!warnData) warnData = {ok: false, error: T("Ei yhteyttä")}; warnLegend(); }
  finally { warnBusy = false; }
}
function warnMaybeLoad() {     // 5 min välein, asetusten muuttuessa ja kun näkymä siirtyy haetun alueen ulkopuolelle
  if (!covMap || !covWarn || !covMap.hasLayer(covWarn) || warnBusy) return;
  const age = Date.now() - warnAt, d = warnData;
  if (warnKey !== warnCfgKey()) { warnData = null; covWarn.clearLayers(); return warnLoad(); }
  if (age > 300000 || (age > 10000 && d && (d.busy || (d.note && !d.bbox)))) return warnLoad();
  if (d && d.bbox && age > 2000) {
    const b = covMap.getBounds();
    if (b.getWest() < d.bbox[0] || b.getSouth() < d.bbox[1] || b.getEast() > d.bbox[2] || b.getNorth() > d.bbox[3]) warnLoad();
  }
}
function warnTop(a) { return warnData.warnings[a.w[0]].c; }       // varoitukset ovat vakavuusjärjestyksessä
function warnDraw() {
  covWarn.clearLayers();
  if (!covMap.getPane("warnPane")) { covMap.createPane("warnPane").style.zIndex = 350; warnRend = L.canvas({pane: "warnPane", padding: .3}); }
  const d = warnData, rank = {yellow: 1, orange: 2, red: 3};
  [...(d.areas || [])].sort((a, b) => rank[warnTop(a)] - rank[warnTop(b)]).forEach(a => {
    const c = warnTop(a), later = a.w.every(i => d.warnings[i].later);
    L.polygon(a.p, {pane: "warnPane", renderer: warnRend, color: WARN_COL[c][0], weight: rank[c], opacity: .9, fillColor: WARN_COL[c][0],
      fillOpacity: later ? .12 : .28, dashArray: later ? "6 5" : null}).on("click", e => {
      if (covMeasure && covMeasure.active) return;                // mittaus käyttää klikkauksen itse
      L.DomEvent.stopPropagation(e); warnPopup(e.latlng);
    }).addTo(covWarn);
  });
  warnLegend();
}
function warnInside(ll, polys) {
  return polys.some(rings => { let c = false; rings.forEach(r => { for (let i = 0, j = r.length - 1; i < r.length; j = i++)
    if ((r[i][0] > ll.lat) !== (r[j][0] > ll.lat) && ll.lng < (r[j][1] - r[i][1]) * (ll.lat - r[i][0]) / (r[j][0] - r[i][0]) + r[i][1]) c = !c; }); return c; });
}
function warnTime(ts) { return new Date(ts * 1000).toLocaleString(LOC(), {day: "numeric", month: "numeric", hour: "2-digit", minute: "2-digit"}); }
function warnSource(d) { return d.url ? `<a href="${esc(d.url)}" target="_blank" rel="noopener">${esc(d.name)}</a>` : esc(d.name || ""); }
function warnPopup(ll) {       // kaikki pisteeseen osuvat varoitukset, vakavin ensin
  const d = warnData, at = new Map();
  d.areas.forEach(a => { if (warnInside(ll, a.p)) a.w.forEach(i => { if (!at.has(i)) at.set(i, a.n); }); });
  if (!at.size) return;
  const all = [...at.keys()].sort((x, y) => x - y), rows = all.slice(0, 8).map(i => {
    const w = d.warnings[i], c = WARN_COL[w.c];
    return `<div class="warnrow"><i style="background:${c[0]}"></i><div><b>${esc(T(c[1]))}: ${esc(w.e)}</b>${w.prob ? ` (${esc(w.prob)} %)` : ""}<br>`
      + `${esc([w.t, at.get(i)].filter(Boolean).join(" · "))}${w.d ? `<br>${esc(w.d)}` : ""}${w.sent ? `<br><span class="muted">${esc(T("Annettu {t}", {t: warnTime(w.sent)}))}</span>` : ""}</div></div>`;
  });
  if (all.length > 8) rows.push(`<div class="muted">+ ${all.length - 8}</div>`);
  L.popup({maxWidth: 320, maxHeight: 300}).setLatLng(ll).setContent(`<div class="warnpop">${rows.join("")}<div class="muted">${warnSource(d)}</div></div>`).openOn(covMap);
}
function warnLegend() {
  const d = warnData, st = $("covWarnState"), lg = $("covWarnLegend");
  if (!d) { lg.innerHTML = ""; st.style.display = "none"; return; }
  const n = c => (d.warnings || []).filter(w => w.c === c).length;
  lg.innerHTML = Object.entries(WARN_COL).filter(([k]) => n(k)).map(([k, c]) => `<span><i style="background:${c[0]}"></i> ${esc(T(c[1]))} ${n(k)}</span>`).join("")
    + ((d.warnings || []).some(w => w.later) ? `<span><i class="later"></i> ${esc(T("alkaa myöhemmin"))}</span>` : "");
  const land = d.country ? ` (${esc(d.country)})` : "";
  const msg = !d.ok ? esc(T("Varoitusalueiden haku epäonnistui: {e}", {e: d.error || "?"})) : d.note ? esc(d.note)
    : !(d.warnings || []).length ? esc(d.bbox ? T("Ei voimassa olevia säävaroituksia tällä alueella.") : T("Ei voimassa olevia säävaroituksia.")) : "";
  st.innerHTML = [msg, d.name ? `${esc(T("Säävaroitukset"))}: ${warnSource(d)}${land}. ${esc(T("Lähteen voi vaihtaa Palvelut-välilehdellä."))}` : "",
    d.source === "meteoalarm" ? esc(T("Tiedot voivat viivästyä: ajantasaisin tieto on osoitteessa meteoalarm.org.")) : ""].filter(Boolean).join("<br>");
  st.style.display = "";
}
let aisDirways = [], aisShown = 0;
let covAis = null, aisData = [], aisAtonData = [], aisTimer = null, aisAttr = "", aisLoadedFor = null, aisBusy = false, aisRfFor = null, aisAt = 0;
// Laivat haetaan, kun palvelimen tieto on päivittynyt (S.ais.updated muuttuu) – ei odoteta seuraavaa kierrosta.
function aisMaybeLoad() {
  if (!covMap || !covAis || !covMap.hasLayer(covAis) || aisBusy) return;
  const u = (S && S.ais && S.ais.updated) || 0, rf = ((S && S.ais && S.ais.rf) || {}).last || 0;
  if ((u && u !== aisLoadedFor) || (rf && rf !== aisRfFor && Date.now() - aisAt > 5000)) aisLoad();      // oman vastaanottimen laivat liikkuvat heti
  else aisStatus();
}
function aisStatus() {        // tila kartan selitteeseen: haetaan / virhe / ei laivoja suodattimilla
  const a = (S && S.ais) || {}, on = covMap && covAis && covMap.hasLayer(covAis);
  let t = "";
  if (on) {
    if (!a.home) t = T("Aseta kotisijainti Palvelut-välilehdellä.");
    else if (a.ok === false) t = T("Laivojen haku epäonnistui: {e}", {e: a.error || "?"});
    else if (!a.updated) t = T("Haetaan laivoja…");
    else if (!aisShown && aisCfg().own_only) t = T("Oma vastaanotin ei kuule nyt laivoja. Kartalla näytetään vain sen kuulemat laivat (Laivat ▾).");
    else if (!aisShown) t = aisData.length ? T("Ei laivoja valituilla suodattimilla (Laivat ▾).") : T("Ei laivoja alueella.");
  }
  const el = $("covAisState"); if (el && el.textContent !== t) { el.textContent = t; el.style.display = t ? "" : "none"; }
}
function aisCfg() { return (S.config && S.config.ais) || {}; }
function aisIcon(s) {
  const c = (AIS_GROUPS[s.group] || AIS_GROUPS.other)[1];
  if (s.group === "sar") return L.divIcon({className: "stamark", iconSize: [26, 26], iconAnchor: [13, 13], html: acSvg("heli", c, 26, s.cog != null ? s.cog : 0)});
  if (s.group === "sart") return L.divIcon({className: "stamark", iconSize: [20, 20], iconAnchor: [10, 10],
    html: `<svg width="20" height="20" viewBox="0 0 20 20"><circle cx="10" cy="10" r="8" fill="${col("--bg")}" fill-opacity=".6" stroke="${c}" stroke-width="2.4"/><path d="M4.5 4.5 L15.5 15.5 M15.5 4.5 L4.5 15.5" stroke="${c}" stroke-width="2.4"/></svg>`});
  const dir = s.heading != null ? s.heading : s.cog;
  const moving = (s.sog || 0) >= 0.5 && dir != null;
  const svg = moving
    ? `<svg width="18" height="18" viewBox="0 0 18 18" style="transform:rotate(${Math.round(dir)}deg)"><path d="M9 1 L15 16 L9 12.5 L3 16 Z" fill="${c}" stroke="${col("--bg")}" stroke-width="1.2"/></svg>`
    : `<svg width="12" height="12" viewBox="0 0 12 12"><rect x="2" y="2" width="8" height="8" rx="2" transform="rotate(45 6 6)" fill="${c}" stroke="${col("--bg")}" stroke-width="1.2"/></svg>`;
  return L.divIcon({className: "stamark", iconSize: moving ? [18, 18] : [12, 12], iconAnchor: moving ? [9, 9] : [6, 6], html: svg});
}
const AIS_ICE = {LED: "johtaa alusta", TOW: "hinaa alusta", ESC: "saattaa alusta", ASSIST: "avustaa", MOVE: "siirtymässä",
  STOP: "pysähtynyt", TRANS: "siirtymässä toiselle alueelle", WAIT: "odottaa"};
function aisPopup(s) {
  const r = [];
  const g = AIS_GROUPS[s.group] || AIS_GROUPS.other;
  r.push(`<b>${esc(s.name || "MMSI " + s.mmsi)}</b> <span class="muted">${esc(T(g[0]))}${s.type ? " (" + esc(s.type) + ")" : ""}</span>`);
  r.push(`MMSI ${esc(s.mmsi)}${s.call ? " · " + esc(T("Kutsu")) + " " + esc(s.call) : ""}${s.imo ? " · IMO " + esc(s.imo) : ""}`);
  if (s.sog != null) r.push(`${esc(T("Nopeus"))}: ${esc(dec(s.sog.toFixed(1)))} kn${s.cog != null ? " · " + esc(T("Suunta")) + " " + Math.round(s.cog) + "°" : ""}`);
  if (s.alt != null) r.push(`${esc(T("Korkeus"))}: ${esc(IMPERIAL() ? Math.round(s.alt * 3.28084) + " ft" : Math.round(s.alt) + " m")}`);
  if (s.nav != null && AIS_NAV[s.nav]) r.push(esc(T(AIS_NAV[s.nav])));
  const dims = [s.length ? `${esc(T("Pituus"))} ${esc(s.length)} m` : "", s.draught ? `${esc(T("Syväys"))} ${esc(dec(String(s.draught)))} m` : ""].filter(Boolean);
  if (dims.length) r.push(dims.join(" · "));
  if (s.dest) r.push(`${esc(T("Määränpää"))}: ${esc(s.dest)}`);
  const p = s.port;
  if (p && p.status === "in") r.push(`⚓ ${esc(T("Satamassa: {p}", {p: p.port + (p.berth ? ", " + p.berth : "")}))}`
    + (p.etd ? ` · ${esc(T("lähtö {t}", {t: fmtShort(p.etd)}))}` : "") + (p.next ? ` → ${esc(p.next)}` : ""));
  else if (p) r.push(`⚓ ${esc(T("Saapuu: {p}", {p: p.port + (p.berth ? ", " + p.berth : "")}))}${p.eta ? " " + esc(fmtShort(p.eta)) : ""}`);
  const ic = s.ice;
  if (ic && ic.icebreaker) r.push(`❄ <b>${esc(T("Jäänmurtaja"))}</b>${ic.act ? " · " + esc(T(AIS_ICE[ic.act] || ic.act)) : ""}${ic.assist ? " · " + esc(T("avustaa: {n}", {n: ic.assist})) : ""}${ic.comment ? `<br><span class="muted">${esc(ic.comment)}</span>` : ""}`);
  else if (ic && ic.by) r.push(`❄ ${esc(T("Jäänmurtaja {n} avustaa", {n: ic.by}))}`);
  r.push(`<span class="muted">${esc(T("Sijainti {a}", {a: ago(s.ts)}))}${s.rf ? " · " + esc(T("oma vastaanotin")) : ""}</span>`);
  return r.join("<br>");
}
function renderAis() {
  if (!covAis) return;
  const c = aisCfg(), types = new Set(c.types || []);
  const shown = aisData.filter(s => (types.has(s.group) || AIS_ALWAYS.includes(s.group)) && (!c.own_only || s.rf) && !(c.hide_moored && (s.nav === 1 || s.nav === 5)));
  aisShown = shown.length;
  const lines = [];
  (aisDirways || []).forEach((f, i) => {       // talvimerenkulun avustusreitit
    const g = f.geometry || {}, name = (f.properties && f.properties.name) || T("Avustusreitti");
    (g.type === "LineString" ? [g.coordinates] : g.coordinates || []).forEach((l, k) => lines.push({id: `dw${i}.${k}`, sig: name + JSON.stringify(l),
      make: () => L.polyline(l.map(c => [c[1], c[0]]), {color: "#29b6f6", weight: 2, dashArray: "6 5", opacity: 0.85, interactive: true}).bindTooltip(esc(name), {sticky: true})}));
  });
  shown.forEach(s => { if (s.trail && s.trail.length) lines.push(markTrail(s.mmsi, [...s.trail, [s.lat, s.lon]], (AIS_GROUPS[s.group] || AIS_GROUPS.other)[1])); });
  const atons = c.atons === false ? [] : aisAtonData.filter(a => a.lat != null);
  markSync(covMap, covAis, shown.map(s => ({id: s.mmsi, at: [s.lat, s.lon], icon: () => aisIcon(s), off: 8, cls: "covlbl", z: AIS_ALWAYS.includes(s.group) ? 1000 : 0,
    label: esc(s.name || String(s.mmsi)), perm: covLabels, popup: () => aisPopup(s)})).concat(atons.map(a => ({id: "a" + a.mmsi, at: [a.lat, a.lon],
    icon: () => aisAtonIcon(a), off: 8, cls: "covlbl", label: esc(aisWho(a.mmsi, a.name)), perm: covLabels && a.bad, popup: () => aisAtonPopup(a)}))), lines);
  const on = covMap && covMap.hasLayer(covAis);
  $("covAisLegend").innerHTML = on ? `<span class="stalegend">` + Object.entries(AIS_GROUPS).filter(([k]) => types.has(k) || (AIS_ALWAYS.includes(k) && shown.some(s => s.group === k)))
    .concat(atons.length ? [["aton", ["Turvalaitteet", AIS_ATON_COLOR]]] : []).map(([k, v]) =>
    `<span><svg width="12" height="12" viewBox="0 0 12 12"><rect x="2" y="2" width="8" height="8" rx="2" transform="rotate(45 6 6)" fill="${v[1]}"/></svg> ${esc(T(v[0]))}</span>`).join("") + `</span>` : "";
  aisStatus();
}
async function aisLoad() {
  if (!covMap || !covMap.hasLayer(covAis)) return;
  aisBusy = true; aisAt = Date.now();
  let j; try { j = await (await fetchT("/api/ais" + (trailMin("ships") ? "?trail=" + trailMin("ships") : ""), 20000)).json(); } catch (e) { aisBusy = false; return; } finally { aisBusy = false; }
  aisData = j.ships || []; aisDirways = j.dirways || []; aisAtonData = j.atons || [];
  aisLoadedFor = (j.state && j.state.updated) || aisLoadedFor; aisRfFor = ((j.state && j.state.rf) || {}).last || aisRfFor;
  renderAis(); aisStatus();
}
function aisSetAttr() {
  if (!covMap) return;
  if (aisAttr) covMap.attributionControl.removeAttribution(aisAttr);
  aisAttr = "";
  if (covMap.hasLayer(covAis) && aisCfg().source !== "none" && !aisCfg().own_only) {
    aisAttr = aisCfg().source === "aisstream" ? 'AIS: <a href="https://aisstream.io/" target="_blank" rel="noopener">aisstream.io</a>'
      : T("AIS: Fintraffic / digitraffic.fi, lisenssi") + ' <a href="https://creativecommons.org/licenses/by/4.0/" target="_blank" rel="noopener">CC 4.0 BY</a>';
    covMap.attributionControl.addAttribution(aisAttr);
  }
}
function aisLayerChanged() {
  const on = covMap.hasLayer(covAis);
  $("aisFilt").style.display = on ? "" : "none";
  if (!on) $("aisPanel").hidden = true;
  aisSetAttr();
  clearInterval(aisTimer);
  aisLoadedFor = null;
  if (on) { aisLoad(); aisTimer = setInterval(() => { if (TAB === "aprs") aisLoad(); }, 60000); }   // varalla; yleensä tilan päivitys hakee
  else { aisData = []; aisAtonData = []; renderAis(); }
  aisStatus();
  if (!!aisCfg().enabled !== on) saveCfg({ais: {enabled: on}}).then(j => { if (j.ok) { S.config = j.config; aisLoad(); } });
}
function fillAisFilter() {
  const c = aisCfg(), t = new Set(c.types || []);
  document.querySelectorAll("[data-aisg]").forEach(cb => { cb.checked = t.has(cb.dataset.aisg); });
  $("aisMoored").checked = !!c.hide_moored; $("aisAtons").checked = c.atons !== false; $("aisOwn").checked = !!c.own_only;
}
async function saveAisFilter() {
  const types = [...document.querySelectorAll("[data-aisg]")].filter(cb => cb.checked).map(cb => cb.dataset.aisg);
  const j = await saveCfg({ais: {types, hide_moored: $("aisMoored").checked, atons: $("aisAtons").checked, own_only: $("aisOwn").checked}});
  if (j.ok) { S.config = j.config; aisSetAttr(); renderAis(); aisStatus(); }
}
document.querySelectorAll("[data-aisg]").forEach(cb => { cb.onchange = saveAisFilter; });
$("aisMoored").onchange = $("aisOwn").onchange = $("aisAtons").onchange = saveAisFilter;
const mapPanelClose = k => { $(k + "Panel").hidden = true; $(k + "FiltBtn").setAttribute("aria-expanded", "false"); };      // valikot eivät jää auki päällekkäin
$("aisFiltBtn").onclick = e => { e.stopPropagation(); mapPanelClose("adsb"); fillAisFilter(); $("aisPanel").hidden = !$("aisPanel").hidden;
  $("aisFiltBtn").setAttribute("aria-expanded", String(!$("aisPanel").hidden)); };
document.addEventListener("click", e => { if (!$("aisPanel").hidden && !e.target.closest("#aisFilt")) { $("aisPanel").hidden = true; $("aisFiltBtn").setAttribute("aria-expanded", "false"); } });
// ---------------- lentokoneet (ADS-B) ----------------
const ADSB_EMG = {emergency: "hätätilanne", hijack: "kaappaus", radio: "radioyhteys poikki"};
const ADSB_ATTR = {adsbfi: '<a href="https://adsb.fi/" target="_blank" rel="noopener">adsb.fi</a>',
  adsblol: '<a href="https://adsb.lol/" target="_blank" rel="noopener">adsb.lol</a>'};
let covAdsb = null, adsbData = [], adsbTimer = null, adsbAttr = "", adsbLoadedFor = null, adsbBusy = false, adsbFollow = "";
function adsbCfg() { return (S.config && S.config.adsb) || {}; }
function adsbMaybeLoad() {
  if (!covMap || !covAdsb || !covMap.hasLayer(covAdsb) || adsbBusy) return;
  const u = (S && S.adsb && S.adsb.updated) || 0;
  if (u && u !== adsbLoadedFor) adsbLoad();
  else adsbStatus();
}
async function adsbLoad() {
  if (!covMap || !covMap.hasLayer(covAdsb)) return;
  adsbBusy = true;
  let j; try { j = await (await fetchT("/api/adsb" + (trailMin("planes") ? "?trail=" + trailMin("planes") : ""), 20000)).json(); } catch (e) { adsbBusy = false; return; } finally { adsbBusy = false; }
  adsbData = j.planes || [];
  if (j.now) adsbSkew = Date.now() / 1000 - j.now;
  adsbLoadedFor = (j.state && j.state.updated) || adsbLoadedFor;
  renderAdsb();
}
function adsbStatus() {
  const a = (S && S.adsb) || {}, on = covMap && covAdsb && covMap.hasLayer(covAdsb);
  let t = "";
  if (on) {
    if (!a.home) t = T("Aseta kotisijainti Palvelut-välilehdellä.");
    else if (adsbMsgN && !adsbData.length && adsbCfg().source === "sdr") t = msgPlanesText(adsbMsgN);
    else if (a.ok === false) t = T("Lentokoneiden haku epäonnistui: {e}", {e: a.error || "?"});
    else if (!a.updated) t = T("Haetaan lentokoneita…");
    else if (a.note) t = a.note;
    else if (!adsbData.length && !a.count && adsbMsgN) t = msgPlanesText(adsbMsgN);
    else if (!adsbData.length && !a.count && adsbIsOwn(adsbCfg()) && !a.both) t = T("Oma vastaanotin ei kuule nyt lentokoneita. Kartalla näytetään vain sen kuulemat koneet (Lentokoneet ▾).");
    else if (!adsbData.length) t = a.count ? T("Ei koneita valituilla suodattimilla (Lentokoneet ▾).") : T("Ei lentokoneita alueella.");
  }
  const el = $("covAdsbState"); if (el && el.textContent !== t) { el.textContent = t; el.style.display = t ? "" : "none"; }
}
function adsbAlt(a, short) {          // korkeus käyttäjän yksiköillä
  if (a.ground) return T("maassa");
  if (a.alt_m == null) return "";
  if (IMPERIAL()) return a.fl >= 180 ? "FL" + String(a.fl).padStart(3, "0") : Math.round(a.alt_m / 0.3048).toLocaleString(LOC()) + " ft";
  return a.alt_m >= 1000 && short ? dec((a.alt_m / 1000).toFixed(1)) + " km" : a.alt_m.toLocaleString(LOC()) + " m";
}
function adsbColor(a) { return a.msg ? "#7e57c2" : a.emergency ? "#c62828" : a.ground ? "#9e9e9e" : "#0277bd"; }
// Kuvakkeet konetyypin mukaan (ylöspäin = pohjoinen, käännetään lentosuunnan mukaan) ja peruskoko pikseleinä
const AC_JET = "M12 2c.8 0 1.3.7 1.3 1.6v5.6l7.7 4.6v2l-7.7-2.3v4.6l2.3 1.7v1.6L12 20.4l-3.6 1v-1.6l2.3-1.7v-4.6L3 15.8v-2l7.7-4.6V3.6C10.7 2.7 11.2 2 12 2z";
const AC_SHAPE = {
  heavy: [AC_JET + "M6.6 12.6h1.6v2.6H6.6zM15.8 12.6h1.6v2.6h-1.6z", 30],
  jet: [AC_JET, 22],
  turboprop: ["M12 2c.7 0 1.2.6 1.2 1.4V9h8.3v2.2l-8.3 1.3v5l2.6 1.6v1.5L12 20l-3.8.6v-1.5l2.6-1.6v-5L2.5 11.2V9h8.3V3.4C10.8 2.6 11.3 2 12 2zM5.6 6.6h1.8v3.6H5.6zM16.6 6.6h1.8v3.6h-1.8z", 22],
  heli: ["M12 6.5a3.6 4.6 0 1 1 0 9.2a3.6 4.6 0 1 1 0-9.2zM11.2 15h1.6v6h2.6v1.4H8.6V21h2.6zM2.6 3.6l1-1 17.8 17.8-1 1zM20.4 2.6l1 1L3.6 21.4l-1-1z", 22],
  light: ["M12 3c.6 0 1 .5 1 1.2V8h8v2.2h-8v6.3l3 1.2V19.4H8v-1.7l3-1.2v-6.3H3V8h8V4.2C11 3.5 11.4 3 12 3z", 17],
  glider: ["M12 4c.5 0 .8.4.8 1V10H23v1.4l-10.2.6v6.5l2.4.8V20H8.8v-.7l2.4-.8V12L1 11.4V10h10.2V5c0-.6.3-1 .8-1z", 18],
  other: ["M12 5l7 7-7 7-7-7z", 14],
};
const AC_SCALE = {small: 0.8, normal: 1, large: 1.3};
const acSvg = (kind, c, px, rot) => `<svg width="${px}" height="${px}" viewBox="0 0 24 24"${rot != null ? ` style="transform:rotate(${Math.round(rot)}deg)"` : ""}>`
  + `<path d="${(AC_SHAPE[kind] || AC_SHAPE.other)[0]}" fill="${c}" stroke="${col("--bg")}" stroke-width="1.1" fill-rule="nonzero"/></svg>`;
function adsbIcon(a) {
  const k = AC_SHAPE[a.kind] ? a.kind : "other";
  const px = Math.round(AC_SHAPE[k][1] * (AC_SCALE[adsbCfg().icon] || 1));
  return L.divIcon({className: "stamark", iconSize: [px, px], iconAnchor: [px / 2, px / 2],
    html: (a.msg && now() - a.ts > 600 ? '<span style="opacity:.6">' : a.gps === "worse" ? '<span class="acgps">' : "<span>") + acSvg(k, adsbColor(a), px, k === "other" ? null : (a.track != null ? a.track : 0)) + "</span>"});
}
function adsbLabel(a) {
  const id = a.call || a.reg || a.hex.toUpperCase();
  if (a.emergency) return `${a.squawk} ${T(ADSB_EMG[a.emergency]).toUpperCase()} · ${id}`;
  const arrow = a.vr_ms > 1 ? " ↑" : a.vr_ms < -1 ? " ↓" : "";
  // merkissä korkeus aina lentopintana (ilmailun tapa), kortissa käyttäjän yksiköillä
  const fl = a.ground ? "GND" : a.fl != null ? "FL" + String(Math.max(0, a.fl)).padStart(3, "0") : "";
  if (a.msg) return [id, fl, heardAgo(a.ts)].filter(Boolean).join(" · ");          // paikka viestistä: ikä aina näkyviin
  return [id, a.type].filter(Boolean).join(" ") + (fl ? " · " + fl + arrow : "");
}
function adsbPopup(a) {
  if (a.msg) return msgPopup(a);
  const inf = airInfo(a.hex), id = a.call || a.reg || a.hex.toUpperCase();
  const tile = (t, v, sub) => `<div><small>${esc(T(t))}</small><b>${esc(v || "–")}</b>${sub ? `<small>${esc(sub)}</small>` : ""}</div>`;
  const altSub = a.ground ? "" : a.fl != null ? (IMPERIAL() ? a.alt_m.toLocaleString(LOC()) + " m" : "FL" + String(a.fl).padStart(3, "0")) : "";
  const spd = a.kmh == null ? "" : IMPERIAL() ? Math.round(a.kmh / 1.609).toLocaleString(LOC()) + " mph" : a.kmh.toLocaleString(LOC()) + " km/h";
  const vr = a.vr_ms == null || a.ground ? "" : Math.abs(a.vr_ms) < 0.3 ? T("tasalento") : (a.vr_ms > 0 ? "+" : "") + (IMPERIAL() ? `${a.vr_fpm.toLocaleString(LOC())} ft/min`
    : `${dec(a.vr_ms.toFixed(1))} m/s (${a.vr_fpm.toLocaleString(LOC())} ft/min)`);
  const rows = [["Nousu / lasku", vr], ["Squawk", a.squawk], ["Etäisyys kotoa", `${D(a.km, a.km < 10 ? 1 : 0)} · ${DIRS8()[Math.round(a.brg / 45) % 8]}`],
    ["Määränpää", inf.dst ? tkPlace(inf.dst) : ""], ["Paikan tarkkuus", a.nacp == null || a.ground ? "" : gpsAcc(a.nacp) + (a.gps === "worse" ? " ⚠ " + T("heikkeni äsken") : "")], ["ICAO-tunnus", a.hex.toUpperCase()], ["Havaittu", T("{a} · {s}", {a: ago(a.ts), s: a.rf ? T("oma vastaanotin") : adsbNetName(adsbIsOwn(adsbCfg()) ? adsbCfg().net : adsbCfg().source)})]]
    .filter(r => r[1]);
  return `<div class="accard"><div class="h">${acSvg(AC_SHAPE[a.kind] ? a.kind : "other", adsbColor(a), 24)}`
    + `<div><b>${esc(id)}</b><br><span class="muted">${esc([a.reg !== id ? a.reg : "", a.desc || a.type].filter(Boolean).join(" · "))}</span></div></div>`
    + (a.emergency ? `<div class="emg">⚠ Squawk ${esc(a.squawk)} · ${esc(T(ADSB_EMG[a.emergency]))}</div>` : "")
    + `<div class="tiles">${tile("Korkeus", adsbAlt(a) + (a.vr_ms > 1 ? " ↑" : a.vr_ms < -1 ? " ↓" : ""), altSub)}`
    + tile("Nopeus", spd, a.kt != null ? a.kt + " kn" : "")
    + tile("Suunta", a.track != null ? a.track + "°" : "", a.track != null ? DIRS8()[Math.round(a.track / 45) % 8] : "") + `</div>`
    + `<table>${rows.map(r => `<tr><td class="muted">${esc(T(r[0]))}</td><td>${esc(r[1])}</td></tr>`).join("")}</table>`
    + acarsFor(a).map(m => `<div class="acmsg"><span class="muted">${esc(fmtTime(m.t))} · ${esc(m.kind)} ${esc(m.label)}</span> ${esc(tkShort(m).slice(0, 160))}</div>`).join("")
    + `<div class="foot">${a.link ? `<a href="${esc(a.link)}" target="_blank" rel="noopener">${esc(T("Avaa lähteessä"))} ↗</a>` : "<span></span>"}`
    + `<a href="#" data-follow="${esc(a.hex)}">${esc(T(adsbFollow === a.hex ? "Lopeta seuranta" : "Seuraa konetta"))}</a></div></div>`;
}
const adsbMarkers = new Map();     // hex -> marker: päivitetään paikallaan, jotta avoin kortti ei sulkeudu
// Sujuva liike: kone siirtyy viimeisimmän nopeuden ja suunnan mukaan havainnon iästä laskien (enintään 60 s);
// uusi havainto korjaa sijainnin pehmeästi 2 s:ssa. Ei maassa oleville eikä alle 50 kn nopeuksilla.
let adsbSkew = 0, adsbTick = null, adsbMsgN = 0;          // adsbMsgN: koneet, joiden paikka on viestistä
const adsbOff = new Map(), adsbTrails = new Map();
const adsbPredictOn = () => { try { return localStorage.getItem("bmm.adsbPredict") !== "0"; } catch (e) { return true; } };
function adsbPredict(a, nowS) {
  if (!adsbPredictOn() || a.ground || a.track == null || !(a.kt >= 50)) return [a.lat, a.lon];
  const age = Math.max(0, Math.min(60, nowS - adsbSkew - a.ts));
  const d = a.kt * 1.852 / 3600 * age, r = a.track * Math.PI / 180;
  return [a.lat + Math.cos(r) * d / 111.0, a.lon + Math.sin(r) * d / (111.0 * Math.max(0.2, Math.cos(a.lat * Math.PI / 180)))];
}
function adsbPos(a, nowMs) {
  const p = adsbPredict(a, nowMs / 1000), o = adsbOff.get(a.hex);
  if (!o) return p;
  const f = Math.max(0, 1 - (nowMs - o.t0) / 2000);
  if (!f) { adsbOff.delete(a.hex); return p; }
  return [p[0] + o.dlat * f, p[1] + o.dlon * f];
}
function adsbStep() {
  if (!covMap || !covMap.hasLayer(covAdsb) || !adsbPredictOn()) return;
  const now = Date.now();
  let follow = null;
  adsbData.forEach(a => {
    const m = adsbMarkers.get(a.hex); if (!m) return;
    const p = adsbPos(a, now);
    m.setLatLng(p);
    const tl = adsbTrails.get(a.hex); if (tl && a.trail) tl.setLatLngs([...a.trail, p]);
    if (a.hex === adsbFollow) follow = p;
  });
  if (follow) covMap.panTo(follow, {animate: false});
}
function renderAdsb() {
  if (!covAdsb) return;
  if (!adsbTick) adsbTick = setInterval(adsbStep, 1000);
  const c = adsbCfg(), lbl = c.labels !== false && covMap.getZoom() >= 8;
  const seen = new Set(), now = Date.now();
  let follow = null;
  for (const [, tl] of adsbTrails) covAdsb.removeLayer(tl);
  adsbTrails.clear();
  const extra = covMap.hasLayer(covAdsb) ? msgPlanes(adsbData) : [];
  adsbMsgN = extra.length;
  adsbData.concat(extra).forEach(a => {
    seen.add(a.hex);
    if (a.trail && a.trail.length) { const tl = trailLine([...a.trail, [a.lat, a.lon]], adsbColor(a), covAdsb); if (tl) adsbTrails.set(a.hex, tl); }
    const perm = !!(a.emergency || lbl), cls = "aclbl" + (a.emergency ? " emg" : ""), txt = esc(adsbLabel(a));
    let m = adsbMarkers.get(a.hex);
    if (m && (m.getTooltip().options.permanent !== perm || m.getTooltip().options.className !== cls)) {
      covAdsb.removeLayer(m); adsbMarkers.delete(a.hex); m = null;
    }
    if (!m) {
      m = L.marker([a.lat, a.lon], {icon: adsbIcon(a), keyboard: false, zIndexOffset: a.emergency ? 900 : 300})
        .bindTooltip(mapLabel(txt, 11, cls, perm));
      m._ac = a; m._icKey = iconKey(m.options.icon); { const k = m; m.bindPopup(() => adsbPopup(k._ac) + distLine(k.getLatLng()), {minWidth: 300, maxWidth: 320}); }
      adsbMarkers.set(a.hex, m.addTo(covAdsb));
    } else {
      const old = m.getLatLng(), np = adsbPredict(a, now / 1000);
      if (adsbPredictOn() && !a.msg) adsbOff.set(a.hex, {dlat: old.lat - np[0], dlon: old.lng - np[1], t0: now});
      const ic = adsbIcon(a), key = iconKey(ic);
      m._ac = a; m.setLatLng(adsbPos(a, now));
      if (key !== m._icKey) { m._icKey = key; m.setIcon(ic); }
      if (m.getTooltip().getContent() !== txt) m.setTooltipContent(txt);
      popupRefresh(m);
    }
    if (a.hex === adsbFollow) follow = a;
  });
  for (const [hx, m] of adsbMarkers) if (!seen.has(hx)) { covAdsb.removeLayer(m); adsbMarkers.delete(hx); }
  if (adsbFollow) {
    if (follow) covMap.panTo(adsbPos(follow, now), {animate: true});
    else adsbFollow = "";
  }
  const on = covMap && covMap.hasLayer(covAdsb);
  const sw = cc => `<svg width="12" height="12" viewBox="0 0 24 24"><path d="M12 2c.8 0 1.3.7 1.3 1.6v5.6l7.7 4.6v2l-7.7-2.3v4.6l2.3 1.7v1.6L12 20.4l-3.6 1v-1.6l2.3-1.7v-4.6L3 15.8v-2l7.7-4.6V3.6C10.7 2.7 11.2 2 12 2z" fill="${cc}"/></svg>`;
  const lk = (k, t) => `<span>${acSvg(k, "#0277bd", 14)} ${esc(T(t))}</span>`;
  $("covAdsbLegend").innerHTML = on ? `<span class="stalegend">${lk("heavy", "Laajarunko")}${lk("jet", "Suihkukone")}${lk("turboprop", "Potkuriturbiini")}`
    + `${lk("heli", "Helikopteri")}${lk("light", "Pienkone")}${lk("glider", "Purjekone")}`
    + (adsbMsgN ? `<span>${sw("#7e57c2")} ${esc(T("Paikka viestistä (ACARS/VDL2)"))}</span>` : "") + `<span>${sw("#9e9e9e")} ${esc(T("Maassa"))}</span><span>${sw("#c62828")} ${esc(T("Hätäkoodi (7500, 7600, 7700)"))}</span></span>` : "";
  adsbStatus(); acBar();
}
document.addEventListener("click", e => {
  const f = e.target.closest("[data-follow]"); if (!f) return;
  e.preventDefault();
  adsbFollow = adsbFollow === f.dataset.follow ? "" : f.dataset.follow;
  covMap.closePopup(); renderAdsb();
});
function adsbSetAttr() {
  if (!covMap) return;
  if (adsbAttr) covMap.attributionControl.removeAttribution(adsbAttr);
  adsbAttr = "";
  const c = adsbCfg(), src = adsbIsOwn(c) && c.own_only === false ? c.net || "adsbfi" : c.source;
  if (covMap.hasLayer(covAdsb) && ADSB_ATTR[src]) { adsbAttr = T("Lentokoneet:") + " " + ADSB_ATTR[src]; covMap.attributionControl.addAttribution(adsbAttr); }
}
function adsbLayerChanged() {
  const on = covMap.hasLayer(covAdsb);
  $("adsbFilt").style.display = on ? "" : "none";
  if (!on) $("adsbPanel").hidden = true;
  adsbSetAttr();
  clearInterval(adsbTimer);
  adsbLoadedFor = null;
  if (on) { adsbLoad(); adsbTimer = setInterval(() => { if (TAB === "aprs") adsbLoad(); }, 30000); }
  else { adsbData = []; adsbFollow = ""; adsbMarkers.clear(); covAdsb.clearLayers(); renderAdsb(); }
  adsbStatus();
  if (!!adsbCfg().enabled !== on) saveCfg({adsb: {enabled: on}}).then(j => { if (j.ok) { S.config = j.config; adsbLoad(); } });
}
function fillAdsbFilter() {
  const c = adsbCfg();
  document.querySelectorAll('[name="adsbAlt"]').forEach(r => { r.checked = r.value === (c.alt || "all"); });
  document.querySelectorAll('[name="adsbIcon"]').forEach(r => { r.checked = r.value === (c.icon || "normal"); });
  const own = adsbIsOwn(c);
  $("adsbOwn").checked = own && c.own_only !== false; $("adsbOwn").disabled = !own; $("adsbOwnL").classList.toggle("muted", !own);
  $("adsbOwnHint").textContent = own ? "" : T("Koneet tulevat nyt vain verkosta. Valitse tikun käytöksi Lentokoneet kohdassa Ohjelma → SDR-tikku.");
  $("adsbOwnHint").style.display = own ? "none" : "";
  $("adsbMsgRows").value = String(+c.msg_rows || 0); $("adsbMsgHint").style.display = S.acars && S.acars.enabled ? "none" : "";
  $("adsbMsg").checked = c.msg_pos !== false; $("adsbGround").checked = c.hide_ground !== false; $("adsbLabels").checked = c.labels !== false;
}
async function adsbSaveOwn(only) {          // vain oma vastaanotin / myös verkon koneet
  const j = await saveCfg({adsb: {own_only: only}});
  if (!j.ok) return;
  S.config = j.config; adsbSetAttr(); fillAdsb(); renderValv();
  setTimeout(() => { adsbLoad(); if (TAB === "valvonta") valvLoad(); }, 1500);
}
$("adsbOwn").onchange = () => adsbSaveOwn($("adsbOwn").checked);
async function saveAdsbFilter() {
  const alt = (document.querySelector('[name="adsbAlt"]:checked') || {}).value || "all";
  const icon = (document.querySelector('[name="adsbIcon"]:checked') || {}).value || "normal";
  const j = await saveCfg({adsb: {alt, icon, hide_ground: $("adsbGround").checked, msg_pos: $("adsbMsg").checked, labels: $("adsbLabels").checked}});
  if (j.ok) { S.config = j.config; adsbMarkers.forEach(m => covAdsb.removeLayer(m)); adsbMarkers.clear(); adsbLoad(); }
}
document.querySelectorAll('[name="adsbAlt"], [name="adsbIcon"]').forEach(r => { r.onchange = saveAdsbFilter; });
$("adsbGround").onchange = saveAdsbFilter; $("adsbMsg").onchange = saveAdsbFilter; $("adsbLabels").onchange = saveAdsbFilter;
$("adsbPredict").checked = adsbPredictOn();
$("adsbPredict").onchange = () => { try { localStorage.setItem("bmm.adsbPredict", $("adsbPredict").checked ? "1" : "0"); } catch (e) { /* */ } adsbOff.clear(); renderAdsb(); };
$("adsbFiltBtn").onclick = e => { e.stopPropagation(); mapPanelClose("ais"); fillAdsbFilter(); $("adsbPanel").hidden = !$("adsbPanel").hidden;
  $("adsbFiltBtn").setAttribute("aria-expanded", String(!$("adsbPanel").hidden)); };
document.addEventListener("click", e => { if (!$("adsbPanel").hidden && !e.target.closest("#adsbFilt")) { $("adsbPanel").hidden = true; $("adsbFiltBtn").setAttribute("aria-expanded", "false"); } });
function fillAdsb() {
  const c = adsbCfg();
  $("adsbSource").value = c.source || "adsbfi"; $("adsbKm").value = String(c.km || 100); $("adsbUrl").value = c.url || "";
  $("adsbNet").value = c.own_only === false ? c.net || "adsbfi" : "";
  $("adsbAlert").checked = !!c.alert; $("adsbAlert7600").checked = !!c.alert_7600; $("adsbSms").checked = !!c.sms;
  adsbSrcUi(); renderAdsbState();
}
function adsbSrcUi() {
  const v = $("adsbSource").value, local = v === "radarcape" || v === "local";
  $("adsbUrlFld").style.display = local ? "" : "none"; $("adsbNetFld").style.display = local || v === "sdr" ? "" : "none";
  $("adsbUrl").placeholder = v === "radarcape" ? "http://radarcape.local/aircraftlist.json" : "http://192.168.1.20:8080/data/aircraft.json";
  $("adsbSrcHint").textContent = T({
    adsbfi: "adsb.fi: vapaaehtoisten vastaanottimien verkko. Avoin rajapinta henkilökohtaiseen, ei-kaupalliseen käyttöön; enintään 250 merimailin (noin 460 km) säde.",
    adsblol: "adsb.lol: vapaaehtoisten vastaanottimien avoin verkko; enintään 250 merimailin (noin 460 km) säde.",
    radarcape: "Radarcape lähiverkossa: anna laitteen nimi tai IP-osoite (ohjelma lisää polun /aircraftlist.json). Kokeellinen.",
    sdr: "RTL-SDR-tikku USB-portissa: ohjelma purkaa lentokoneiden signaalit itse. Valitse tikun käytöksi Lentokoneet kohdassa Ohjelma → SDR-tikku.",
    local: "Toinen laite tai ohjelma: dump1090-fa, readsb tai tar1090 lähiverkossa, esim. http://192.168.1.20:8080/data/aircraft.json. Jos tikku on kiinni tässä tietokoneessa, valitse lähteeksi SDR-tikku."}[v]);
}
$("adsbSource").onchange = adsbSrcUi;
function renderAdsbState() {
  const a = (S && S.adsb) || {};
  let h = "";
  if (!a.home) h = `<span class="warn">${esc(T("Aseta kotisijainti Palvelut-välilehdellä."))}</span>`;
  else if (!a.enabled) h = esc(T("Lentokonetaso ei ole päällä – kytke se kartan oikeasta yläkulmasta."));
  else if (a.ok === false) h = `<span class="bad">${esc(T("Virhe: {e}", {e: a.error || "?"}))}</span>`;
  else if (a.ok) h = `<span class="ok">${esc(T("{n} lentokonetta", {n: a.count}))}</span>` + (a.updated ? " · " + esc(T("päivitetty {ago}", {ago: ago(a.updated)})) : "")
    + (a.both ? " · " + esc(T("oma vastaanotin kuulee {n}", {n: a.own || 0})) : "") + (a.note ? ` · <span class="warn">${esc(a.note)}</span>` : "")
    + (a.emergencies ? ` · <span class="bad">${esc(T("hätäkoodi: {n}", {n: a.emergencies}))}</span>` : "");
  if (adsbCfg().source !== "sdr" && ((S.sdr || {}).sticks || []).some(r => r.here && (r.use === "adsb" || r.use === "both")))
    h += `<br><span class="warn">${esc(T("SDR-tikku kuuntelee lentokoneita, mutta lähteeksi on valittu muu."))}</span> <button type="button" id="adsbUseSdr">${esc(T("Käytä tikkua"))}</button>`;
  if ($("adsbState").dataset.html !== h) { $("adsbState").innerHTML = h; $("adsbState").dataset.html = h; }
}
$("adsbState").onclick = async e => {
  if (e.target.id !== "adsbUseSdr") return;
  const j = await saveCfg({adsb: {source: "sdr", enabled: true}});
  if (j.ok) { S.config = j.config; fillAdsb(); adsbSetAttr(); setTimeout(adsbLoad, 3000); }
};
$("btnAdsbSave").onclick = async () => {
  $("adsbErr").textContent = "";
  const j = await saveCfg({adsb: {source: $("adsbSource").value, km: +$("adsbKm").value, url: $("adsbUrl").value.trim(),
    own_only: !$("adsbNet").value, ...($("adsbNet").value ? {net: $("adsbNet").value} : {}),
    alert: $("adsbAlert").checked, alert_7600: $("adsbAlert7600").checked, sms: $("adsbSms").checked}});
  if (!j.ok) { $("adsbErr").textContent = j.error; return; }
  S.config = j.config; fillAdsb(); adsbSetAttr(); $("adsbErr").innerHTML = `<span class="ok">${esc(T("Tallennettu"))}</span>`;
  setTimeout(adsbLoad, 3000);
};
function fillAis() {
  const c = aisCfg();
  $("aisSource").value = c.source || "digitraffic"; $("aisKm").value = String(c.km || 100); $("aisKey").value = c.key || "";
  aisSrcUi(); renderAisState();
}
function aisSrcUi() {
  const st = $("aisSource").value === "aisstream";
  $("aisKeyFld").style.display = st ? "" : "none";
  const none = $("aisSource").value === "none";
  $("aisSrcHint").textContent = T(st ? "aisstream.io on ilmainen beta-palvelu ilman käytettävyystakuuta. Avain pysyy ohjelman taustaosassa."
    : none ? "Laivoja ei haeta verkosta; vain oma AIS-vastaanotin (radio, jonka nopeudeksi on valittu AIS). Oman vastaanottimen laivat näkyvät myös verkkolähteiden rinnalla."
    : "Lähde: Fintraffic / digitraffic.fi, lisenssi CC 4.0 BY. Kattaa Suomen ja Itämeren.");
}
$("aisSource").onchange = aisSrcUi;
function renderAisState() {
  const a = (S && S.ais) || {};
  let h = "";
  if (!a.home) h = `<span class="warn">${esc(T("Aseta kotisijainti Palvelut-välilehdellä."))}</span>`;
  else if (!a.enabled) h = esc(T("Laivataso ei ole päällä – kytke se kartan oikeasta yläkulmasta."));
  else if (a.ok === false) h = `<span class="bad">${esc(T("Virhe: {e}", {e: a.error || "?"}))}</span>`;
  else if (a.ok) h = `<span class="ok">${esc(T("{n} laivaa", {n: a.count}))}</span>` + (a.updated ? " · " + esc(T("päivitetty {ago}", {ago: ago(a.updated)})) : "");
  const rf = a.rf || {};
  if (rf.msgs) h += ` · ${esc(T("oma vastaanotin: {n} laivaa, viimeisin {a}", {n: rf.ships, a: ago(rf.last)}))}`;
  if ($("aisState").dataset.html !== h) { $("aisState").innerHTML = h; $("aisState").dataset.html = h; }
}
$("btnAisSave").onclick = async () => {
  $("aisErr").textContent = "";
  const j = await saveCfg({ais: {source: $("aisSource").value, km: +$("aisKm").value, key: $("aisKey").value}});
  if (!j.ok) { $("aisErr").textContent = j.error; return; }
  S.config = j.config; fillAis(); aisSetAttr(); $("aisErr").innerHTML = `<span class="ok">${esc(T("Tallennettu"))}</span>`;
  setTimeout(aisLoad, 3000);
};
$("rxEnabled").onchange = async () => { $("rxEnabledTxt").textContent = T($("rxEnabled").checked ? "Päällä" : "Pois"); if (!await saveRx()) { $("rxEnabled").checked = !$("rxEnabled").checked; } };

