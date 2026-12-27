// ---------------- Valvonta: laivat ja lentokoneet listoina ----------------
let valvShips = [], valvPlanes = [], valvTimer = null, valvBusy = false;
function kmFrom(home, lat, lon) {
  const r = Math.PI / 180, dLa = (lat - home[0]) * r, dLo = (lon - home[1]) * r;
  const h = Math.sin(dLa / 2) ** 2 + Math.cos(home[0] * r) * Math.cos(lat * r) * Math.sin(dLo / 2) ** 2;
  return 6371 * 2 * Math.asin(Math.min(1, Math.sqrt(h)));
}
try { $("vaRfOnly").checked = localStorage.getItem("bmm.vaRfOnly") === "1"; $("vlEmergOnly").checked = localStorage.getItem("bmm.vlEmerg") === "1"; } catch (e) { /* */ }
$("vaRfOnly").onchange = () => { try { localStorage.setItem("bmm.vaRfOnly", $("vaRfOnly").checked ? "1" : "0"); } catch (e) { /* */ } renderValv(); };
$("vlEmergOnly").onchange = () => { try { localStorage.setItem("bmm.vlEmerg", $("vlEmergOnly").checked ? "1" : "0"); } catch (e) { /* */ } renderValv(); };
let vaView = "";                                      // laivaosion näkymä: "" = kaikki, ships, texts
try { const v = localStorage.getItem("bmm.vaView"); if (v === "ships" || v === "texts") vaView = v; } catch (e) { /* */ }
$("vaView").onclick = e => {
  const b = e.target.closest("[data-va]"); if (!b) return;
  vaView = b.dataset.va;
  try { localStorage.setItem("bmm.vaView", vaView); } catch (err) { /* */ }
  renderValv();
};
const AIS_KINDS = {pos: "sijainti {n}", static: "alustiedot {n}", text: "tekstiviestit {n}", base: "tukiasemat {n}", aton: "turvalaitteet {n}", other: "muut {n}"};
const AIS_SENDERS = {coast: "rannikkoasema", sar: "pelastusilma-alus", sart: "hätälähetin", aton: "turvalaite"};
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
    if (a) valvShips = a.ships || [];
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
let ACARS = [], acCount = -1, acBusy = false, acAt = 0;
const ACARS_LABEL = {"H1": "viesti (FMS/CMU)", "SA": "yhteysilmoitus", "Q0": "yhteyskoe", "_d": "kuittaus", "5Z": "lentoyhtiön viesti", "80": "lentoyhtiön viesti",
  "10": "OOOI", "11": "OOOI", "12": "OOOI", "14": "OOOI", "15": "OOOI", "16": "OOOI", "QQ": "OOOI", "B9": "ATIS-pyyntö", "A9": "ATIS", "B6": "ADS-C", "BA": "CPDLC", "AA": "CPDLC"};
try { $("acTextOnly").checked = localStorage.getItem("bmm.acAll") !== "1"; } catch (e) { $("acTextOnly").checked = true; }
async function acLoad(force) {
  const A = S && S.acars; if (!A || !A.enabled || acBusy) return;
  if (!force && A.count === acCount && Date.now() - acAt < 60000) return;
  acBusy = true;
  try { const j = await (await fetchT("/api/acars" + ($("acTextOnly").checked ? "" : "?all=1"), 20000)).json(); if (j.ok) { ACARS = j.msgs || []; acCount = j.count; acAt = Date.now(); } }
  catch (e) { /* */ }
  acBusy = false;
  if (TAB === "valvonta") renderAcars();
}
function acarsFor(a) {     // ADS-B-kortti: saman koneen viimeisimmät viestit
  if (!ACARS.length) return [];
  const hx = (a.hex || "").toUpperCase(), reg = (a.reg || "").toUpperCase();
  return ACARS.filter(m => m.text && ((hx && m.hex === hx) || (reg && m.reg === reg))).slice(0, 3);
}
function renderAcars() {
  const c = S.config.acars || {}, A = S.acars || {};
  $("acOn").checked = !!c.enabled; $("acOnTxt").textContent = T(c.enabled ? "Päällä" : "Pois");
  const own = ((S.sdr && S.sdr.sticks) || []).some(r => r.use === "vdl2" || r.use === "both");      // tikun tila on omalla rivillään
  const srcs = (A.sources || []).filter(x => !own || !x.src.startsWith("sdr:"));
  $("acState").innerHTML = !c.enabled ? esc(T("Pois päältä. Helpoin tapa on SDR-tikku: Ohjelma → SDR-tikku. Myös dekooderi (acarsdec, dumpvdl2, vdlm2dec) tai acars_router voi lähettää viestejä tälle koneelle."))
    : srcs.length ? srcs.map(x => `<span class="${x.error ? "bad" : x.n ? "ok" : "muted"}">${x.error ? "✕" : "●"} ${esc(x.src.startsWith("sdr:") ? T("SDR-tikku") + " " + x.src.slice(4) : x.src)}${x.error ? ": " + esc(x.error)
      : x.n ? " · " + esc(T("{n} viestiä, viimeisin {a}", {n: x.n, a: ago(x.last)})) : " · " + esc(T("odottaa viestejä"))}</span>`).join(" · ")
      : own ? "" : `<span class="warn">${esc(T("Ei lähteitä: valitse SDR-tikku, UDP-portti tai acars_router."))}</span>`;
  const q = $("acFind").value.trim().toUpperCase();
  const list = ACARS.filter(m => !q || [m.reg, m.flight, m.label, m.hex, m.text].some(v => String(v || "").toUpperCase().includes(q)));
  $("acCount").textContent = c.enabled && ACARS.length ? `· ${list.length}` : "";
  const html = list.slice(0, 300).map(m => `<tr><td style="white-space:nowrap">${esc(fmtTime(m.t))}</td><td><b>${esc(m.reg || m.hex || "")}</b>${m.reg && m.hex ? ` <span class="muted">${esc(m.hex)}</span>` : ""}</td>`
    + `<td>${esc(m.flight || "")}</td><td title="${esc(T(ACARS_LABEL[m.label] || ""))}">${esc(m.label || "")}${m.up ? ` <span class="muted">↓</span>` : ""}</td>`
    + `<td class="wrap"><span style="white-space:pre-wrap;font-family:var(--mono, monospace);font-size:12px">${esc(m.text || "")}</span></td>`
    + `<td style="white-space:nowrap" class="muted">${esc(m.kind)}${m.freq ? " " + esc(dec(m.freq.toFixed(3))) : ""}</td></tr>`).join("");
  if ($("acBody").dataset.h !== html) { $("acBody").innerHTML = html; $("acBody").dataset.h = html; }
  $("acEmpty").style.display = list.length ? "none" : "";
  $("acEmpty").textContent = c.enabled ? T("Ei viestejä.") : "";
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
const adsbSrcName = () => { const s = (S.config.adsb || {}).source || "adsbfi"; return s === "sdr" ? T("SDR-tikku") : s === "radarcape" ? "Radarcape" : s === "local" ? T("oma vastaanotin") : T("{n} (verkko)", {n: s === "adsblol" ? "adsb.lol" : "adsb.fi"}); };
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
  gchip("vaChip", [["muted", T("{n} laivaa", {n: ships.length})], rf.ships ? ["ok", T("radio {n}", {n: rf.ships})] : null, texts.length ? ["ok", T("tekstiviestit {n}", {n: texts.length})] : null]);
  document.querySelectorAll("#vaView button").forEach(b => { b.classList.toggle("on", b.dataset.va === vaView); b.setAttribute("aria-pressed", b.dataset.va === vaView); });
  $("vaRfOnlyL").style.display = $("vaShipsBox").style.display = vaView === "texts" ? "none" : "";
  const kd = rf.kinds || {}, ks = !rf.msgs ? "" : T("Vastaanotetut viestit: {l}", {l: Object.keys(AIS_KINDS).filter(k => kd[k] || k === "text").map(k => T(AIS_KINDS[k], {n: kd[k] || 0})).join(" · ")});
  if ($("vaKinds").textContent !== ks) $("vaKinds").textContent = ks;
  const sh = ships.slice(0, 200).map(s => `<tr title="${esc(s.ts ? T("Sijainti {a}", {a: ago(s.ts)}) : "")}"><td><b>${esc(s.name || "MMSI " + s.mmsi)}</b>${s.call ? ` <span class="muted">${esc(s.call)}</span>` : ""}${!vaView && shipTxt.has(String(s.mmsi)) ? valvMsgLine(shipTxt.get(String(s.mmsi)).time, shipTxt.get(String(s.mmsi)).text) : ""}</td>
    <td class="muted">${esc(T((AIS_GROUPS[s.group] || AIS_GROUPS.other)[0]))}</td>
    <td class="num">${s.sog != null ? esc(dec(s.sog.toFixed(1))) + " kn" : ""}</td><td class="num">${s._km != null ? esc(D(s._km, s._km < 10 ? 1 : 0)) : ""}</td>
    <td>${s.rf ? `<span class="ok">${esc(T("radio"))}</span>` : `<span class="muted">${esc(T("verkko"))}</span>`}</td></tr>`).join("");
  if ($("vaBody").dataset.h !== sh) { $("vaBody").innerHTML = sh; $("vaBody").dataset.h = sh; }
  $("vaEmpty").style.display = ships.length ? "none" : "";
  $("vaTextsWrap").style.display = vaView === "texts" || (!vaView && texts.length) ? "" : "none";
  $("vaTextsBox").style.maxHeight = vaView === "texts" ? "460px" : "200px";
  $("vaShipsH").style.display = !vaView && texts.length ? "" : "none";
  $("vaTextsEmpty").style.display = texts.length ? "none" : "";
  const th = texts.map(t => `<tr><td class="muted">${esc(fmtTime(t.time))}</td><td><b>${esc(t.name || "MMSI " + t.mmsi)}</b>${AIS_SENDERS[t.kind] ? ` <span class="${t.kind === "sart" ? "bad" : "muted"}">${esc(T(AIS_SENDERS[t.kind]))}</span>` : ""}<div class="muted">→ ${esc(t.to ? t.to_name || "MMSI " + t.to : T("kaikille"))}</div></td><td>${esc(t.text)}${t.n > 1 ? ` <span class="muted">×${t.n}</span>` : ""}</td></tr>`).join("");
  if ($("vaTexts").dataset.h !== th) { $("vaTexts").innerHTML = th; $("vaTexts").dataset.h = th; }
  // lentokoneet
  const planeTxt = new Map(valvPlanes.map(a => [a, acarsFor(a)[0]]).filter(x => x[1]));
  let planes = valvPlanes.filter(a => (!$("vlEmergOnly").checked || a.emergency) && (!$("vlTextOnly").checked || planeTxt.has(a)));
  planes.sort((a, b) => (b.emergency ? 1 : 0) - (a.emergency ? 1 : 0) || (a.km ?? 1e9) - (b.km ?? 1e9));
  const ls = [!home ? `<span class="warn">${esc(T("Aseta kotisijainti Palvelut-välilehdellä."))}</span>` : "",
    !dc.enabled ? esc(T("Haku pois päältä")) : P.ok === false ? `<span class="bad">${esc(P.error || "")}</span>`
      : [esc(T("Lähde: {s}", {s: adsbSrcName()})), P.updated ? esc(T("päivitetty {ago}", {ago: ago(P.updated)})) : ""].filter(Boolean).join(" · ")].filter(Boolean).join(" · ");
  if ($("vlState").dataset.h !== ls) { $("vlState").innerHTML = ls; $("vlState").dataset.h = ls; }
  const em = valvPlanes.filter(a => a.emergency).length;
  gchip("vlChip", [["muted", T("{n} lentokonetta", {n: valvPlanes.length})], dc.enabled ? ["muted", adsbSrcName()] : null, em ? ["bad", T("hätäkoodi: {n}", {n: em})] : null,
    dc.alert ? ["ok", T("hätäkoodit päällä")] : ["muted", T("hätäkoodit pois")]]);
  const spd = a => a.kmh == null ? "" : IMPERIAL() ? Math.round(a.kmh / 1.609) + " mph" : a.kmh + " km/h";
  const ph = planes.slice(0, 200).map(a => `<tr${a.emergency ? ' class="live"' : ""}><td><b>${esc(a.call || a.reg || a.hex.toUpperCase())}</b>${a.reg && a.call ? ` <span class="muted">${esc(a.reg)}</span>` : ""}${planeTxt.has(a) ? valvMsgLine(planeTxt.get(a).t, planeTxt.get(a).text) : ""}</td>
    <td class="muted">${esc(a.type || "")}</td><td class="num">${esc(a.ground ? "GND" : a.fl != null ? "FL" + String(Math.max(0, a.fl)).padStart(3, "0") : "")}</td>
    <td class="num">${esc(spd(a))}</td><td class="num">${a.km != null ? esc(D(a.km, a.km < 10 ? 1 : 0)) : ""}</td>
    <td>${a.emergency ? `<span class="bad">${esc(a.squawk + " " + T(ADSB_EMG[a.emergency]))}</span>` : esc(a.squawk || "")}</td></tr>`).join("");
  if ($("vlBody").dataset.h !== ph) { $("vlBody").innerHTML = ph; $("vlBody").dataset.h = ph; }
  $("vlEmpty").style.display = planes.length ? "none" : "";
}
