// ---------------- Valvonta: laivat ja lentokoneet listoina ----------------
let valvShips = [], valvAtons = [], valvOther = [], valvPlanes = [], valvTimer = null, valvBusy = false;
function kmFrom(home, lat, lon) {
  const r = Math.PI / 180, dLa = (lat - home[0]) * r, dLo = (lon - home[1]) * r;
  const h = Math.sin(dLa / 2) ** 2 + Math.cos(home[0] * r) * Math.cos(lat * r) * Math.sin(dLo / 2) ** 2;
  return 6371 * 2 * Math.asin(Math.min(1, Math.sqrt(h)));
}
try { $("vaRfOnly").checked = localStorage.getItem("bmm.vaRfOnly") === "1"; $("vlEmergOnly").checked = localStorage.getItem("bmm.vlEmerg") === "1"; } catch (e) { /* */ }
$("vaRfOnly").onchange = () => { try { localStorage.setItem("bmm.vaRfOnly", $("vaRfOnly").checked ? "1" : "0"); } catch (e) { /* */ } renderValv(); };
$("vlOwn").onchange = () => adsbSaveOwn($("vlOwn").checked);
$("vlEmergOnly").onchange = () => { try { localStorage.setItem("bmm.vlEmerg", $("vlEmergOnly").checked ? "1" : "0"); } catch (e) { /* */ } renderValv(); };
let vaView = "";                                      // laivaosion näkymä: "" = kaikki, ships, texts, atons, other
try { const v = localStorage.getItem("bmm.vaView"); if (["ships", "texts", "atons", "other"].includes(v)) vaView = v; } catch (e) { /* */ }
$("vaView").onclick = e => {
  const b = e.target.closest("[data-va]"); if (!b) return;
  vaView = b.dataset.va;
  try { localStorage.setItem("bmm.vaView", vaView); } catch (err) { /* */ }
  renderValv();
};
const AIS_KINDS = {pos: "sijainti {n}", sar: "pelastusilma-alukset {n}", static: "alustiedot {n}", text: "tekstiviestit {n}", base: "tukiasemat {n}", aton: "turvalaitteet {n}", other: "muut {n}"};
const AIS_SENDERS = {coast: "rannikkoasema", sar: "pelastusilma-alus", sart: "hätälähetin", aton: "turvalaite"};
const aisWho = (mmsi, name) => name || "MMSI " + String(mmsi).padStart(9, "0");
// muiden viestien lajit (ais.py: rf_other, aisasm.py)
const AIS_OTHER = {met: "Sää", shipwx: "Aluksen säähavainto", area: "Aluetiedote", signal: "Liikennevalo", berth: "Laituripaikka", clearance: "Tuloaika satamaan",
  fairway: "Väylä suljettu", tide: "Vuorovesi", route: "Reittitieto", cargo: "Vaarallinen lasti", persons: "Henkilöitä aluksella", shipinfo: "Aluksen lisätiedot",
  vts: "Meriliikenteen ohjauksen kohde", inland: "Sisävesiliikenteen tieto", atonmon: "Turvalaitteen valvontatieto", binary: "Binääriviesti", base: "Tukiasema",
  dgnss: "Satelliittipaikannuksen korjaus", channel: "Kanavien ohjaus", assign: "Lähetysvälin ohjaus", query: "Tietopyyntö", time_q: "Kellonajan kysely",
  time_a: "Vastaus kellonajan kyselyyn", ack: "Kuittaus", slots: "Lähetysaikojen varaus"};
const AIS_SIGNAL = {1: "hätätilanne: pysähdy tai väistä", 2: "kulku kielletty", 3: "kulku sallittu, yksi suunta kerrallaan", 4: "kulku sallittu molempiin suuntiin",
  5: "kulku vain luvalla", 6: "kulku kielletty, paitsi pääväylän ulkopuolella", 7: "kulku vain luvalla, paitsi pääväylän ulkopuolella"};
const aisSignal = n => AIS_SIGNAL[n] ? T(AIS_SIGNAL[n]) : T("koodi {n}", {n});
function aisDay(d) {          // viestin päivä (kk-pp, UTC) käyttäjän muodossa; vuosi ei kulje viestissä
  return d ? new Date(`2024-${d}T12:00:00Z`).toLocaleDateString(LOC(), {day: "numeric", month: "numeric", timeZone: "UTC"}) : "";
}
function aisOtherText(x) {
  const d = x.data || {}, r = [], ms = k => k * 0.514444, C = t => IMPERIAL() ? Math.round(t * 9 / 5 + 32) + " °F" : dec(t.toFixed(1)) + " °C";
  if (d.station) r.push(d.station);
  if (x.what === "met") {
    const sp = v => IMPERIAL() ? Math.round(v * 1.15078) + " mph" : dec(ms(v).toFixed(1)) + " m/s";
    if (d.wind != null) r.push(T("tuuli {v}", {v: sp(d.wind)}) + (d.wdir != null ? ` (${d.wdir}°)` : "") + (d.gust != null ? ", " + T("puuskat {g}", {g: sp(d.gust)}) : ""));
    if (d.temp != null) r.push(T("ilma {t}", {t: C(d.temp)}));
    if (d.water != null) r.push(T("vesi {t}", {t: C(d.water)}));
    if (d.wave != null) r.push(T("aallot {n} m", {n: dec(d.wave.toFixed(1))}) + (d.wavedir != null ? ` (${d.wavedir}°)` : ""));
    if (d.level != null) r.push(T("vedenkorkeus {n} m", {n: dec(d.level.toFixed(2))}));
    if (d.vis != null) r.push(T("näkyvyys {d}", {d: D(d.vis * 1.852, 1)}));
    if (d.press != null) r.push(dec(String(d.press)) + " hPa");
    if (d.at) r.push(d.at + " UTC");
  } else if (x.what === "signal") {
    if (d.signal) r.push(aisSignal(d.signal));
    if (d.next) r.push(T("klo {t} UTC: {s}", {t: d.at, s: aisSignal(d.next)}));
  } else if (x.what === "berth") {
    if (d.length) r.push(T("Pituus") + " " + d.length + " m");
    if (d.depth) r.push(T("syvyys {n} m", {n: dec(String(d.depth))}));
    if (d.date) r.push(aisDay(d.date) + (d.at ? " " + d.at + " UTC" : ""));
  } else if (x.what === "area") {
    if (d.text) r.push(d.text);
    if (d.date) r.push(T("alkaen {t}", {t: aisDay(d.date) + (d.at ? " " + d.at + " UTC" : "")}));
    if (d.minutes) r.push(T("kesto {n} min", {n: d.minutes}));
  } else if (x.what === "slots") r.push(T("{n} lähetysaikaa {m} minuutiksi", {n: d.count, m: d.minutes}));
  else if (x.what === "persons") { if (d.count) r.push(String(d.count)); }
  else if (x.what === "base") { if (d.at) r.push(T("kello {t} UTC", {t: d.at})); }
  else if (x.what === "binary" && d.dac != null) r.push(`DAC ${d.dac}, FI ${d.fi}`);
  return r.join(" · ");
}
for (const id of ["vlTextOnly"]) {                    // vain tekstiviestejä lähettäneet koneet
  try { $(id).checked = localStorage.getItem("bmm." + id) === "1"; } catch (e) { /* */ }
  $(id).onchange = () => { try { localStorage.setItem("bmm." + id, $(id).checked ? "1" : "0"); } catch (e) { /* */ } renderValv(); };
}
$("wlGwGuide").onclick = e => { e.currentTarget.href = "https://github.com/hannulma/monitor-for-amateur-radio/blob/main/docs/WINLINK-GATEWAY" + ((window.LANG || "fi") === "fi" ? ".fi" : "") + ".md"; };
const valvMsgLine = (t, text) => `<div class="muted wrap" style="font-size:.9em;max-width:20em;white-space:normal;overflow-wrap:anywhere">${esc(fmtTime(t))} · ${esc(String(text || "").slice(0, 120))}</div>`;
async function valvLoad() {
  if (valvBusy || TAB !== "valvonta") return;
  valvBusy = true;
  try {
    const [a, p] = await Promise.all([fetchT("/api/ais", 20000).then(r => r.json()).catch(() => null),
      fetchT("/api/adsb", 20000).then(r => r.json()).catch(() => null)]);
    if (a) { valvShips = a.ships || []; valvAtons = a.atons || []; valvOther = a.other || []; }
    if (p) valvPlanes = p.planes || [];
  } finally { valvBusy = false; }
  renderValv();
}
function valvStart() { valvLoad(); clearInterval(valvTimer); valvTimer = setInterval(() => { if (TAB === "valvonta") valvLoad(); }, 15000); }
function covLayerSync(kind) {          // sama asetus kuin APRS-kartan tasovalinnassa
  const l = covMap && (kind === "ais" ? covAis : covAdsb), on = !!((S.config || {})[kind] || {}).enabled;
  if (l && on && !covMap.hasLayer(l)) l.addTo(covMap);
  if (l && !on && covMap.hasLayer(l)) covMap.removeLayer(l);
}
async function valvToggle(kind, on) {
  const j = await saveCfg({[kind]: {enabled: on}});
  if (!j.ok) { alert(j.error); return; }
  S.config = j.config;
  covLayerSync(kind);
  setTimeout(valvLoad, 2500); renderValv();
}
$("vaOn").onchange = () => valvToggle("ais", $("vaOn").checked);
$("vlOn").onchange = () => valvToggle("adsb", $("vlOn").checked);
$("vaCfg").onclick = e => { e.preventDefault(); showTab("aprs"); unfold("aprs-g-map"); };
$("vlCfg").onclick = e => { e.preventDefault(); showTab("aprs"); unfold("aprs-g-map"); };
// ---------- ACARS/VDL2 (oma vastaanotin; vain paikallisesti) ----------
let ACARS = [], ACAIR = [], ACGS = [], acNews = -1, acCount = -1,          // ACAIR ja ACGS: koneet ja maa-asemat VDL2-yhteyskehyksistä
  acBusy = false, acAt = 0;
const ACARS_LABEL = {"H1": "viesti (FMS/CMU)", "SA": "yhteysilmoitus", "Q0": "yhteyskoe", "_d": "kuittaus", "5Z": "lentoyhtiön viesti", "80": "lentoyhtiön viesti",
  "10": "OOOI", "11": "OOOI", "12": "OOOI", "14": "OOOI", "15": "OOOI", "16": "OOOI", "QQ": "OOOI", "B9": "ATIS-pyyntö", "A9": "ATIS", "B6": "ADS-C", "BA": "CPDLC", "AA": "CPDLC", "CPDLC": "lennonjohdon viesti", "ADS-C": "ADS-C"};
try { $("acTextOnly").checked = localStorage.getItem("bmm.acAll") !== "1"; } catch (e) { $("acTextOnly").checked = true; }
async function acLoad(force) {
  const A = S && S.acars; if (!A || !A.enabled || acBusy) return;
  if (!force && A.count === acCount && A.news === acNews && Date.now() - acAt < 60000) return;
  acBusy = true;
  try { const j = await (await fetchT("/api/acars" + ($("acTextOnly").checked ? "" : "?all=1"), 20000)).json(); if (j.ok) { ACARS = j.msgs || []; ACAIR = j.air || []; ACGS = j.ground || []; acCount = j.count; acNews = j.news; acAt = Date.now(); } }
  catch (e) { /* */ }
  acBusy = false;
  if (TAB === "valvonta") renderAcars();
  if (TAB === "aprs" && (ACARS.length || ACAIR.length)) { tkLoad(); if (covAdsb && covMap && covMap.hasLayer(covAdsb)) renderAdsb(); }
}
function acarsFor(a) {     // ADS-B-kortti: saman koneen viimeisimmät viestit
  if (!ACARS.length) return [];
  const hx = (a.hex || "").toUpperCase(), reg = (a.reg || "").toUpperCase();
  return ACARS.filter(m => m.text && ((hx && m.hex === hx) || (reg && m.reg === reg))).slice(0, 3);
}
// Kone toistaa saman viestin, kunnes se kuitataan: toistot samalle riville. Lentotietoviestissä vaihtuu vain lähetysaika.
// Label SA = tietoyhteyden tila: kone voi avata saman yhteyden muutaman minuutin välein, ja vain kellonaika vaihtuu. Toistuvat pysyvät yhdellä rivillä.
const acSame = m => m.link || m.part || m.atc || !m.text ? "" : [m.label === "SA" ? m.reg || m.hex : m.hex || m.reg, m.label, m.up, m.label === "SA" ? m.text.replace(/^0([EL][A-Z2])\d{6}/, "0$1") : TK_ROUTE.test(m.text) ? m.text.replace(/\d{4}\/?\s*$/, "") : m.text].join("|");
function acFold(list) {          // uusin ensin; sama viesti kymmenen minuutin sisällä yhdeksi riviksi {…, n, t0}
  const by = new Map(), out = [];
  for (const m of list) { const k = acSame(m), o = k && by.get(k); if (o && (m.label === "SA" ? o.t0 : o.t) - m.t < 600) { o.n++; o.t0 = m.t; continue; } const r = {...m, n: 1, t0: m.t}; if (k) by.set(k, r); out.push(r); }
  return out;
}
function renderAcars() {
  const c = S.config.acars || {}, A = S.acars || {};
  $("acOn").checked = !!c.enabled; $("acOnTxt").textContent = T(c.enabled ? "Päällä" : "Pois");
  const own = ((S.sdr && S.sdr.sticks) || []).some(r => ["vdl2", "both", "acars", "msgs"].includes(r.use));      // tikun tila on omalla rivillään
  const srcs = (A.sources || []).filter(x => !own || !x.src.startsWith("sdr:"));
  $("acState").innerHTML = !c.enabled ? esc(T("Pois päältä. Helpoin tapa on SDR-tikku: Ohjelma → SDR-tikku. Myös dekooderi (acarsdec, dumpvdl2, vdlm2dec) tai acars_router voi lähettää viestejä tälle koneelle."))
    : srcs.length ? srcs.map(x => `<span class="${x.error ? "bad" : x.n ? "ok" : "muted"}">${x.error ? "✕" : "●"} ${esc(x.src.startsWith("sdr:") ? T("SDR-tikku") + " " + x.src.slice(4) : x.src)}${x.error ? ": " + esc(x.error)
      : x.n ? " · " + esc(T("{n} viestiä, viimeisin {a}", {n: x.n, a: ago(x.last)})) : " · " + esc(T("odottaa viestejä"))}</span>`).join(" · ")
      : own ? "" : `<span class="warn">${esc(T("Ei lähteitä: valitse SDR-tikku, UDP-portti tai acars_router."))}</span>`;
  if (c.enabled && (ACARS.length || ACGS.length)) tkLoad();
  const gt = c.enabled ? msgGround() : ""; if ($("acGround").textContent !== gt) $("acGround").textContent = gt;
  const q = $("acFind").value.trim().toUpperCase();
  acKindButtons(); const all = ACARS.filter(m => acKindOk("list", m)), list = acFold(all.filter(m => !q || [m.reg, m.flight, m.label, m.hex, m.text, tkAirline(m.flight, m.reg)].some(v => String(v || "").toUpperCase().includes(q)) || (m.link && tkShort(m).toUpperCase().includes(q))));
  $("acCount").textContent = c.enabled && ACARS.length ? `· ${list.length}` : "";
  const html = list.slice(0, 450).map(m => `<tr><td style="white-space:nowrap">${esc(fmtTime(m.t))}${m.n > 1 ? ` <span class="muted" title="${esc(T("Sama viesti {n} kertaa, ensimmäinen {t}", {n: m.n, t: fmtTime(m.t0)}))}">×${m.n}</span>` : ""}</td><td><b>${esc(m.reg || m.hex || "")}</b>${m.reg && m.hex ? ` <span class="muted">${esc(m.hex)}</span>` : ""}</td>`
    + `<td>${tkFlightCell(m)}</td><td title="${esc(T(ACARS_LABEL[m.label] || ""))}">${esc(m.label || "")}${m.up ? ` <span class="muted">↓</span>` : ""}</td>`
    + `<td class="wrap">${tkHtml(m)}</td>`
    + `<td style="white-space:nowrap" class="muted">${esc(m.kind)}${m.freq ? " " + esc(dec(m.freq.toFixed(3))) : ""}</td></tr>`).join("");
  if ($("acBody").dataset.h !== html) { $("acBody").innerHTML = html; $("acBody").dataset.h = html; }
  $("acEmpty").style.display = list.length ? "none" : "";
  $("acEmpty").textContent = c.enabled ? T(ACARS.length && !all.length ? "Ei viestejä valituista lajeista." : "Ei viestejä.") : "";
}
$("acOn").onchange = async () => {
  const j = await saveCfg({acars: {enabled: $("acOn").checked}});
  if (!j.ok) { alert(j.error); return; }
  S.config = j.config; renderAcars(); setTimeout(() => acLoad(true), 2000);
};
$("acTextOnly").onchange = () => { try { localStorage.setItem("bmm.acAll", $("acTextOnly").checked ? "0" : "1"); } catch (e) { /* */ } acLoad(true); };
$("acFind").oninput = () => renderAcars();
$("acCfgLink").onclick = e => {
  e.preventDefault(); const c = S.config.acars || {};
  $("acUdp").value = c.udp || ""; $("acTcp").value = c.tcp || ""; $("acCfg").hidden = !$("acCfg").hidden;
};
$("acSave").onclick = async () => {
  const j = await saveCfg({acars: {udp: $("acUdp").value, tcp: $("acTcp").value}});
  if (!j.ok) { $("acErr").textContent = j.error; return; }
  S.config = j.config; $("acErr").textContent = ""; $("acUdp").value = j.config.acars.udp; $("acTcp").value = j.config.acars.tcp;
  renderAcars(); setTimeout(() => acLoad(true), 2000);
};
const adsbNetName = n => n === "adsblol" ? "adsb.lol" : "adsb.fi";
const adsbSrcName = () => { const c = S.config.adsb || {}, n = adsbSrcOne(c.source || "adsbfi"); return adsbIsOwn(c) && c.own_only === false ? n + " + " + adsbNetName(c.net) : n; };
const adsbIsOwn = c => ["sdr", "local", "radarcape"].includes(c.source);
const adsbSrcOne = s => { return s === "sdr" ? T("SDR-tikku") : s === "radarcape" ? "Radarcape" : s === "local" ? T("oma vastaanotin") : T("{n} (verkko)", {n: adsbNetName(s)}); };
// milloin viestilajia on viimeksi kuultu: alle minuutti = nyt
const heardAgo = (t, lim = 60) => !t ? "" : now() - t < lim ? T("nyt") : ago(t);          // "nyt" tai "3 min sitten"
const aisAge = t => t ? " (" + heardAgo(t) + ")" : "";
const shipHeard = s => (s.rf && s.seen) || s.ts;          // oma vastaanotin: viimeisin viesti; verkko kertoo vain sijainnin ajan
function renderAisRest(home) {           // turvalaitteet ja muut viestit
  const put = (id, rows, view) => {
    const h = rows.join("");
    if ($(id).dataset.h !== h) { $(id).innerHTML = h; $(id).dataset.h = h; }
    $(id + "Wrap").style.display = vaView === view || (!vaView && rows.length) ? "" : "none";
    $(id + "Box").style.maxHeight = vaView === view ? "460px" : "240px";
    $(id + "Empty").style.display = rows.length ? "none" : "";
  };
  const km = o => home && o.lat != null ? kmFrom(home, o.lat, o.lon) : null, dist = k => k != null ? D(k, k < 10 ? 1 : 0) : "";
  const atons = valvAtons.map(a => ({...a, _km: km(a)})).sort((a, b) => (b.bad ? 1 : 0) - (a.bad ? 1 : 0) || (a._km ?? 1e9) - (b._km ?? 1e9));
  put("vaAtons", atons.map(a => `<tr><td><b>${esc(aisWho(a.mmsi, a.name))}</b><div class="muted">${esc(aisAtonType(a))}</div></td><td>${aisAtonState(a)}</td>
    <td class="num">${esc(dist(a._km))}</td><td class="muted">${esc(fmtTime(a.time))}</td></tr>`), "atons");
  put("vaOther", valvOther.map(x => { const k = km(x), txt = aisOtherText(x); return `<tr><td class="muted">${esc(fmtTime(x.time))}${x.n > 1 ? `<div>×${x.n}</div>` : ""}</td>
    <td>${esc(aisWho(x.mmsi, x.name))}${AIS_SENDERS[x.kind] && !x.name ? ` <span class="muted">${esc(T(AIS_SENDERS[x.kind]))}</span>` : ""}<div class="muted">${esc([x.to ? "→ " + aisWho(x.to, x.to_name) : "", dist(k)].filter(Boolean).join(" · "))}</div></td>
    <td><b>${esc(T(AIS_OTHER[x.what] || AIS_OTHER.binary))}</b>${txt ? `<div>${esc(txt)}</div>` : ""}</td></tr>`; }), "other");
}
function renderValv() {
  if (TAB !== "valvonta" || !S) return;
  safe(renderAcars); acLoad();
  const home = covHome(), ac = (S.config.ais || {}), dc = (S.config.adsb || {}), A = S.ais || {}, P = S.adsb || {};
  $("vaOn").checked = !!ac.enabled; $("vaOnTxt").textContent = T(ac.enabled ? "Päällä" : "Pois");
  $("vlOn").checked = !!dc.enabled; $("vlOnTxt").textContent = T(dc.enabled ? "Päällä" : "Pois");
  // laivat
  const rf = A.rf || {};
  const shipTxt = new Map();
  for (const t of (A.rf_texts || [])) if (t.text && !shipTxt.has(String(t.mmsi))) shipTxt.set(String(t.mmsi), t);   // uusin ensin
  let ships = valvShips.filter(s => s.lat != null && (!$("vaRfOnly").checked || s.rf));
  ships.forEach(s => { s._km = home ? kmFrom(home, s.lat, s.lon) : null; });
  ships.sort((a, b) => (a._km ?? 1e9) - (b._km ?? 1e9));
  const vs = [!home ? `<span class="warn">${esc(T("Aseta kotisijainti Palvelut-välilehdellä."))}</span>` : "",
    !ac.enabled ? esc(T("Verkkohaku pois päältä")) : A.ok === false ? `<span class="bad">${esc(A.error || "")}</span>` : "",
    rf.msgs ? `<span class="ok">● ${esc(T("oma vastaanotin: {n} laivaa, viimeisin {a}", {n: rf.ships, a: ago(rf.last)}))}${rf.radio ? " (" + esc(rf.radio) + ")" : ""}</span>`
      : esc(T("Oma AIS-vastaanotin: ei vastaanotettuja viestejä"))].filter(Boolean).join(" · ");
  if ($("vaState").dataset.h !== vs) { $("vaState").innerHTML = vs; $("vaState").dataset.h = vs; }
  const texts = (A.rf_texts || []);
  gchip("vaChip", [["muted", T("{n} laivaa", {n: ships.length})], rf.ships ? ["ok", T("radio {n}", {n: rf.ships})] : null, texts.length ? ["ok", T("tekstiviestit {n}", {n: texts.length})] : null,
    rf.aton_bad ? ["bad", T("viallisia turvalaitteita {n}", {n: rf.aton_bad})] : null]);
  document.querySelectorAll("#vaView button").forEach(b => { b.classList.toggle("on", b.dataset.va === vaView); b.setAttribute("aria-pressed", b.dataset.va === vaView); });
  $("vaRfOnlyL").style.display = $("vaShipsBox").style.display = !vaView || vaView === "ships" ? "" : "none";
  const kd = rf.kinds || {}, ka = rf.kinds_at || {}, ks = !rf.msgs ? "" : T("Vastaanotetut viestit: {l}", {l: Object.keys(AIS_KINDS).filter(k => kd[k] || k === "text").map(k => T(AIS_KINDS[k], {n: kd[k] || 0}) + aisAge(ka[k])).join(" · ")});
  if ($("vaKinds").textContent !== ks) $("vaKinds").textContent = ks;
  const sh = ships.slice(0, 200).map(s => `<tr title="${esc([T("Kuultu") + " " + fmtTime(shipHeard(s)), T("Sijainti {a}", {a: fmtTime(s.ts)})].join(" · "))}"><td><b>${esc(s.name || "MMSI " + s.mmsi)}</b>${s.call ? ` <span class="muted">${esc(s.call)}</span>` : ""}${!vaView && shipTxt.has(String(s.mmsi)) ? valvMsgLine(shipTxt.get(String(s.mmsi)).time, shipTxt.get(String(s.mmsi)).text) : ""}</td>
    <td class="muted wrap">${esc(T((AIS_GROUPS[s.group] || AIS_GROUPS.other)[0]))}</td>
    <td class="num">${s.sog != null ? esc(dec(s.sog.toFixed(1))) + " kn" : ""}</td><td class="num">${s._km != null ? esc(D(s._km, s._km < 10 ? 1 : 0)) : ""}</td>
    <td class="muted">${esc(heardAgo(shipHeard(s)))}</td><td>${s.rf ? `<span class="ok">${esc(T("radio"))}</span>` : `<span class="muted">${esc(T("verkko"))}</span>`}</td></tr>`).join("");
  if ($("vaBody").dataset.h !== sh) { $("vaBody").innerHTML = sh; $("vaBody").dataset.h = sh; }
  $("vaEmpty").style.display = ships.length ? "none" : "";
  $("vaTextsWrap").style.display = vaView === "texts" || (!vaView && texts.length) ? "" : "none";
  $("vaTextsBox").style.maxHeight = vaView === "texts" ? "460px" : "200px";
  $("vaShipsH").style.display = !vaView && (texts.length || valvAtons.length || valvOther.length) ? "" : "none";
  renderAisRest(home);
  $("vaTextsEmpty").style.display = texts.length ? "none" : "";
  const th = texts.map(t => `<tr><td class="muted">${esc(fmtTime(t.time))}</td><td><b>${esc(aisWho(t.mmsi, t.name))}</b>${AIS_SENDERS[t.kind] ? ` <span class="${t.kind === "sart" ? "bad" : "muted"}">${esc(T(AIS_SENDERS[t.kind]))}</span>` : ""}<div class="muted">→ ${esc(t.to ? aisWho(t.to, t.to_name) : T("kaikille"))}</div></td><td>${esc(t.text)}${t.n > 1 ? ` <span class="muted">×${t.n}</span>` : ""}</td></tr>`).join("");
  if ($("vaTexts").dataset.h !== th) { $("vaTexts").innerHTML = th; $("vaTexts").dataset.h = th; }
  // lentokoneet
  const allPlanes = dc.enabled ? valvPlanes.concat(msgPlanes(valvPlanes)) : valvPlanes;          // myös koneet, joiden paikka on viesteistä
  const planeTxt = new Map(allPlanes.map(a => [a, acarsFor(a)[0]]).filter(x => x[1]));
  let planes = allPlanes.filter(a => (!$("vlEmergOnly").checked || a.emergency) && (!$("vlTextOnly").checked || planeTxt.has(a)));
  planes.sort((a, b) => (b.emergency ? 1 : 0) - (a.emergency ? 1 : 0) || (a.km ?? 1e9) - (b.km ?? 1e9));
  $("vlOwnL").style.display = adsbIsOwn(dc) ? "" : "none"; $("vlOwn").checked = dc.own_only !== false;
  const ls = [!home ? `<span class="warn">${esc(T("Aseta kotisijainti Palvelut-välilehdellä."))}</span>` : "",
    !dc.enabled ? esc(T("Haku pois päältä")) : dc.source === "sdr" && !valvPlanes.length && allPlanes.length ? esc(msgPlanesText(allPlanes.length)) : P.ok === false ? `<span class="bad">${esc(P.error || "")}</span>`
      : [esc(T("Lähde: {s}", {s: adsbSrcName()})), P.both ? `<span class="ok">${esc(T("oma vastaanotin kuulee {n}", {n: P.own || 0}))}</span>` : "", P.note ? `<span class="warn">${esc(P.note)}</span>` : "", P.updated ? esc(T("päivitetty {ago}", {ago: ago(P.updated)})) : ""].filter(Boolean).join(" · ")].filter(Boolean).join(" · ");
  if ($("vlState").dataset.h !== ls) { $("vlState").innerHTML = ls; $("vlState").dataset.h = ls; }
  const em = valvPlanes.filter(a => a.emergency).length;
  gchip("vlChip", [["muted", T("{n} lentokonetta", {n: allPlanes.length})], dc.enabled ? ["muted", adsbSrcName()] : null, em ? ["bad", T("hätäkoodi: {n}", {n: em})] : null,
    dc.alert ? ["ok", T("hätäkoodit päällä")] : ["muted", T("hätäkoodit pois")]]);
  const spd = a => a.kmh == null ? "" : IMPERIAL() ? Math.round(a.kmh / 1.609) + " mph" : a.kmh + " km/h";
  const own = adsbIsOwn(dc) && dc.own_only !== false;          // kaikki koneet omalta vastaanottimelta: lähteen tilalla kuulemisaika (lista haetaan 15 s välein)
  $("vlLast").textContent = T(own ? "Kuultu" : "Lähde");
  const ph = planes.slice(0, 200).map(a => `<tr${a.emergency ? ' class="live"' : ""}${own ? ` title="${esc(T("Kuultu") + " " + fmtTime(a.heard || a.ts))}"` : ""}><td><b>${esc(a.call || a.reg || a.hex.toUpperCase())}</b>${a.reg && a.call ? ` <span class="muted">${esc(a.reg)}</span>` : ""}${a.msg ? ` <span class="muted">(${esc(T("paikka viestistä"))})</span>` : ""}${a.gps === "worse" ? ` <span class="warn" title="${esc(T("Paikannuksen tarkkuus heikkeni ({d})", {d: gpsAcc(a.nacp)}))}">⚠ GPS</span>` : ""}${planeTxt.has(a) ? valvMsgLine(planeTxt.get(a).t, tkShort(planeTxt.get(a))) : ""}</td>
    <td class="muted">${esc(a.type || "")}</td><td class="num">${esc(a.ground ? "GND" : a.fl != null ? "FL" + String(Math.max(0, a.fl)).padStart(3, "0") : "")}</td>
    <td class="num">${esc(spd(a))}</td><td class="num">${a.km != null ? esc(D(a.km, a.km < 10 ? 1 : 0)) : ""}</td>
    <td>${a.emergency ? `<span class="bad">${esc(a.squawk + " " + T(ADSB_EMG[a.emergency]))}</span>` : esc(a.squawk || "")}</td>
    ${own ? `<td class="muted">${esc(heardAgo(a.heard || a.ts, a.msg ? 60 : 30))}</td>` : `<td>${a.msg ? `<span class="muted">${esc(heardAgo(a.ts))}</span>` : a.rf ? `<span class="ok">${esc(T("radio"))}</span>` : `<span class="muted">${esc(T("verkko"))}</span>`}</td>`}</tr>`).join("");
  if ($("vlBody").dataset.h !== ph) { $("vlBody").innerHTML = ph; $("vlBody").dataset.h = ph; }
  $("vlEmpty").style.display = planes.length ? "none" : "";
}
