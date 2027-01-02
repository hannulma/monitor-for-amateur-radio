// HF (0.53): "Kuka kuuluu nyt" -lista, radion viritys spotista (myös aktivoinneista), taajuus radiosta lokiin ja oma spotti DX-klusteriin.
// Tiedot: GET /api/hf (palvelin suodattaa), POST /api/rig/set {op: "spot", v: {hz, m, tx}}, POST /api/hf/spot.
const HF = {data: null, rev: -1, t: 0, busy: false, again: false, bands: new Set(), cls: "", touch: 0, timer: null};
const hfCfg = () => (S && S.config && S.config.hf) || {};
const HF_KEY = "bmm.hfView";
const HF_CLS = {PH: "Puhe", CW: "CW", DG: "Digi"};
const HF_NEED = {dxcc: "Uusi maa", band: "Uusi bandi", mode: "Uusi laji"};
const hfView = () => document.body.classList.contains("viewonly");
(() => {
  let v = {}; try { v = JSON.parse(localStorage.getItem(HF_KEY) || "{}") || {}; } catch (e) { v = {}; }
  HF.cls = ["PH", "CW", "DG"].includes(v.cls) ? v.cls : ""; (Array.isArray(v.bands) ? v.bands : []).forEach(b => HF.bands.add(String(b)));
  $("hfNear").checked = v.near !== false; $("hfNeed").checked = !!v.need;
})();
rememberSel("hfMins", "bmm.hfMins");
function hfKeep() { try { localStorage.setItem(HF_KEY, JSON.stringify({cls: HF.cls, bands: [...HF.bands], near: $("hfNear").checked, need: $("hfNeed").checked})); } catch (e) { /* */ } }

// ---------- radiot, joita voi virittää ----------
function tuneRigs(band) {     // {id, name, hz, mode, aprs} – vain vastaavat radiot, joiden taajuuden voi vaihtaa ja jotka kattavat bandin
  if (!S || hfView()) return [];
  const st = {}, conf = {}; ((S.aprsrx && S.aprsrx.radios) || []).forEach(r => { st[r.id] = r; });
  ((S.config.aprsrx || {}).radios || []).forEach(r => { conf[r.id] = r; });
  return rdConf().filter(r => r.live && !(st[r.id].rig || {}).no_set && (!band || (st[r.id].covers || []).includes(band)))
    .map(r => ({id: r.id, name: r.name, hz: r.hz, mode: (st[r.id].rig || {}).mode || "", aprs: conf[r.id].type !== "rig" && st[r.id].aprs !== false, only: conf[r.id].type === "rig"}))
    .sort((a, b) => (a.aprs ? 1 : 0) - (b.aprs ? 1 : 0) || (b.only ? 1 : 0) - (a.only ? 1 : 0));
}
const hfRigs = () => tuneRigs("").filter(r => HF_BANDS_UI.some(b => tuneRigs(b).some(x => x.id === r.id)));
const HF_BANDS_UI = ["160m", "80m", "60m", "40m", "30m", "20m", "17m", "15m", "12m", "10m", "6m"];
function hfRig(band) {        // valittu radio, jos se kattaa bandin; muuten ensimmäinen, joka kattaa
  const l = tuneRigs(band); let id = ""; try { id = localStorage.getItem("bmm.hfRig") || ""; } catch (e) { id = ""; }
  return l.find(r => r.id === id) || l[0] || null;
}
// HF-listan valittu laite: radio tai HF:ää kuunteleva SDR-tikku (vain vastaanotto). Lokiin ja aktivointeihin käytetään vain radioita (hfRig).
const hfStick = () => !hfView() && hrHf() ? {id: "sdr", name: T("{n} (vain vastaanotto)", {n: hrRow().name || T("SDR-tikku")}), hz: hrCur().hz, mode: hrCur().m, rx: true} : null;
function hfSel() {
  const l = hfRigs(), st = hfStick(); let id = ""; try { id = localStorage.getItem("bmm.hfRig") || ""; } catch (e) { id = ""; }
  return st && (id === "sdr" || !l.length) ? st : l.find(r => r.id === id) || l[0] || null;
}
const rigLogMode = m => /^PKT/.test(m) ? "" : /^RTTY/.test(m) ? "RTTY" : m === "USB" || m === "LSB" ? "SSB" : m === "CWR" ? "CW" : m === "FMN" ? "FM" : m;
const hzBand = hz => { const m = hz / 1e6; const r = [["160m", 1.8, 2], ["80m", 3.5, 4], ["60m", 5.25, 5.45], ["40m", 7, 7.3], ["30m", 10.1, 10.15], ["20m", 14, 14.35], ["17m", 18.068, 18.168], ["15m", 21, 21.45], ["12m", 24.89, 24.99],
  ["10m", 28, 29.7], ["6m", 50, 54], ["4m", 70, 71], ["2m", 144, 148], ["70cm", 420, 450], ["23cm", 1240, 1300]].find(x => m >= x[1] && m <= x[2]); return r ? r[0] : ""; };
function tuneMsg(el, html, ms) { el.hidden = !html; el.innerHTML = html; clearTimeout(el._t); if (html && ms) el._t = setTimeout(() => { el.hidden = true; }, ms); }
async function tuneSpot(el, band, tune, call, force) {
  const r = hfRig(band); if (!r) return;
  if (r.aprs && !force) {     // APRS-kuuntelu loppuisi: kysytään ensin
    tuneMsg(el, `${esc(T("{r} lopettaa APRS-kuuntelun, kunnes palautat sen APRS-taajuudelle.", {r: r.name}))} <button type="button" class="primary" data-tunego="1">${esc(T("Viritä silti"))}</button> <button type="button" data-tuneno="1">${esc(T("Peruuta"))}</button>`);
    el.querySelector("[data-tunego]").onclick = () => tuneSpot(el, band, tune, call, true); el.querySelector("[data-tuneno]").onclick = () => tuneMsg(el, "");
    return;
  }
  tuneMsg(el, esc(T("Viritetään…")));
  const j = await api("/api/rig/set", {id: r.id, op: "spot", v: tune});
  if (!j.ok) { tuneMsg(el, `<span class="bad">${esc(j.error || T("Radio ei vastannut"))}</span>`, 12000); return; }
  const g = (j.radio && j.radio.rig) || {}, st = ((S.aprsrx && S.aprsrx.radios) || []).find(x => x.id === r.id);
  if (st && st.rig && g.hz) { st.rig.hz = g.hz; st.rig.mode = g.mode; }       // näkyy heti, ei vasta seuraavasta tilaviestistä
  const sp = !tune.tx ? "" : g.split ? " · " + T("lähetys {f} (split)", {f: MHZ(g.tx_hz || tune.tx)}) : " · " + T("aseta split itse: lähetys {f}", {f: MHZ(tune.tx)});
  tuneMsg(el, `<span class="ok">${esc(T("{r}: {c} {f}", {r: r.name, c: call, f: MHZ(tune.hz)}))} ${esc(rdMode(g.mode || ""))}</span>${tune.tx && !g.split ? `<span class="warn">${esc(sp)}</span>` : esc(sp)}`, 15000);
  hfRigNow();
}

// ---------- lista ----------
function hfShow() { hfFill(); hfLoad(true); clearInterval(HF.timer); HF.timer = setInterval(() => { if (TAB === "hf" && !document.hidden) hfLoad(); }, 5000); }
const hfHold = () => Date.now() - HF.touch < 6000;      // osoitin listan päällä: rivit eivät hyppää painalluksen alta
async function hfLoad(now) {
  const h = (S && S.hf) || {};
  if (!h.enabled) { HF.data = null; hfDraw(); return; }
  if (HF.busy) { HF.again = HF.again || !!now; return; }
  if (!now && (hfHold() || (h.rev === HF.rev && Date.now() - HF.t < 30000))) return;
  HF.busy = true;
  const q = new URLSearchParams({mins: $("hfMins").value, cls: HF.cls, bands: [...HF.bands].join(","), near: $("hfNear").checked ? "1" : "0", need: $("hfNeed").checked ? "1" : "0", q: $("hfQ").value.trim()});
  try { const j = await (await fetchT("/api/hf?" + q, 15000)).json(); if (j.ok) { HF.data = j; HF.rev = j.state.rev; HF.t = Date.now(); } } catch (e) { /* seuraava yritys pian */ }
  HF.busy = false;
  if (HF.again) { HF.again = false; hfLoad(true); return; }
  hfDraw();
}
const hfKm = (km, az) => km == null ? "" : D(km) + (az == null ? "" : ` · ${az}° ${DIRS8()[Math.round(az / 45) % 8]}`);
function hfBy(r) {
  if (r.own) return T("kuulit itse") + (r.by && r.by.snr != null ? ` · ${r.by.snr} dB` : "");
  if (!r.by) return r.ref ? T("oma ilmoitus") : "";
  const more = r.near > 1 ? " " + T("ja {n} muuta", {n: r.near - 1}) : r.near ? "" : r.n > 1 ? " " + T("ja {n} muuta", {n: r.n - 1}) : "";
  return T("kuulija {c}", {c: r.by.call}) + (r.by.km == null ? "" : " (" + (r.by.km < 50 ? T("lähellä sinua") : D(r.by.km)) + ")") + more + (r.by.snr == null ? "" : ` · ${r.by.snr} dB`);
}
function hfRow(r, i, rig, canTune) {
  const on = rig && rig.hz && Math.abs(rig.hz - r.tune.hz) <= (r.cls === "PH" ? 1000 : 300);
  const tags = [r.cq ? `<span class="hft cq">CQ</span>` : "", r.need ? `<span class="hft need ${r.need}">${esc(T(HF_NEED[r.need]))}</span>` : "", r.dupe ? `<span class="hft">${esc(T("pidetty"))}</span>` : "", r.friend ? `<span class="hft fr">★ ${esc(T("kaveri"))}</span>` : "",
    r.ref ? `<span class="prog ${esc(r.ref.prog)}" title="${esc(r.ref.name || "")}">${esc(r.ref.ref)}</span>` : "", on ? `<span class="hft on">${esc(T(rig.rx ? "kuuntelussa" : "radiossa"))}</span>` : ""].join("");
  return `<div class="hfrow${on ? " on" : ""}" data-i="${i}">
    <div class="c1"><b>${esc(r.call)}</b> <span class="muted">${esc(r.flag || "")} ${esc(r.name)}</span>${tags ? `<span class="tags">${tags}</span>` : ""}</div>
    <div class="c2"><b>${esc(MHZ(Math.round(r.khz * 1000)))}</b> <span class="hfmd ${r.cls}">${esc(r.md)}</span>${r.split ? `<br><span class="warn">${esc(T("kuuntelee {f}", {f: MHZ(Math.round(r.split * 1000))}))}</span>` : ""}</div>
    <div class="c3">${esc(ago(r.t))} · ${esc(hfBy(r))}${r.cmt ? `<br><span class="muted">${esc(r.cmt)}</span>` : ""}</div>
    <div class="c4 muted" title="${esc(r.exact ? "" : T("sijainti maan tarkkuudella"))}">${esc(hfKm(r.km, r.az))}</div>
    <div class="c5">${r.reply && !hfView() ? `<button type="button" class="primary" data-hfreply="${esc(r.call)}">${esc(T("Vastaa"))}</button>` : canTune ? `<button type="button" data-hftune="${i}">${esc(T("Viritä"))}</button>` : ""}${hrHf() && !hfView() && !(rig && rig.rx) ? `<button type="button" class="hfear" data-hrspot="${i}" title="${esc(T("Kuuntele SDR-tikulla"))}" aria-label="${esc(T("Kuuntele SDR-tikulla"))}">${ICON_PLAY}</button>` : ""}${hfView() ? "" : `<button type="button" data-hflog="${i}">${esc(T("Kirjaa"))}</button>`}</div></div>`;
}
function hfDraw() {
  if (TAB !== "hf") return;
  const d = HF.data, h = (S && S.hf) || {}, rows = (d && d.rows) || [], set = (id, x) => { const e = $(id); if (e.dataset.h !== x) { e.dataset.h = x; e.innerHTML = x; } };
  document.querySelectorAll("#hfCls button").forEach(b => { b.classList.toggle("on", b.dataset.hfcls === HF.cls); b.setAttribute("aria-pressed", b.dataset.hfcls === HF.cls); });
  $("hfCount").textContent = d ? `(${d.total})` : "";
  const mx = (d && d.matrix) || {};
  set("hfBands", h.enabled ? HF_BANDS_UI.map(b => {
    const m = mx[b] || {}, n = HF.cls ? m[HF.cls] || 0 : (m.PH || 0) + (m.CW || 0) + (m.DG || 0);
    return `<button type="button" data-hfband="${b}" class="${HF.bands.has(b) ? "on" : ""}${n ? "" : " none"}" aria-pressed="${HF.bands.has(b)}" title="${esc(m.need ? T("tarvitsemiasi: {n}", {n: m.need}) : "")}"><b>${esc(rdBand(b))}</b><span>${n}${m.need ? " ★" : ""}</span></button>`;
  }).join("") + (HF.bands.size ? `<button type="button" class="linkbtn" data-hfband="">${esc(T("Kaikki bandit"))}</button>` : "") : "");
  const rig = hfSel(), rigs = {};
  HF_BANDS_UI.forEach(b => { rigs[b] = !!(rig && rig.rx) || tuneRigs(b).length > 0; });
  set("hfRows", rows.map((r, i) => hfRow(r, i, rig, rigs[r.band])).join("") + (d && d.total > rows.length ? `<div class="hint" style="padding:8px 14px">${esc(T("Näytetään {n} uusinta. Rajaa listaa bandin tai lajin mukaan.", {n: rows.length}))}</div>` : ""));
  let e = "";
  if (!h.enabled) e = `<p>${esc(T("Näet yhdestä listasta, mitkä asemat HF-bandeilla kuuluvat juuri nyt lähialueellasi. Ohjelma kirjautuu DX-klusteriin omalla kutsullasi eikä lähetä sinne mitään itsestään."))}</p>${hfView() ? "" : `<button type="button" class="primary" data-hfon="hf">${esc(T("Ota käyttöön"))}</button>`}`;
  else if (d && !rows.length) e = esc(d.all && $("hfNear").checked ? T("Lähialueella ei ole kuultu asemia näillä valinnoilla. Muualla kuultuja: {n}.", {n: d.all}) : T("Ei asemia näillä valinnoilla. Uusia tulee sitä mukaa, kun joku kuulee niitä."))
    + (d.all && $("hfNear").checked ? ` <button type="button" class="linkbtn" data-hfon="far">${esc(T("Näytä myös muualla kuullut"))}</button>` : "");
  set("hfEmpty", e); $("hfEmpty").style.display = e ? "" : "none";
  hfState(); hfRigNow();
}
function hfState() {
  const h = (S && S.hf) || {}, p = (S && S.prop) || {}, d = HF.data, out = [], btn = (k, t) => hfView() ? "" : ` <button type="button" class="linkbtn" data-hfon="${k}">${esc(T(t))}</button>`;
  const dot = (c, t) => `<span class="hfs"><span class="${c}">●</span> ${t}</span>`;
  if (h.enabled) {
    out.push(h.connected ? dot("ok", esc(T("DX-klusteri {n}", {n: h.node}))) : h.error ? dot("bad", esc(T("DX-klusteri {n}: {e}", {n: h.node, e: h.error})) + btn("cfg", "Vaihda solmua")) : dot("warn", esc(T("DX-klusteri {n}: yhdistetään…", {n: h.node}))));
    if (!p.enabled) out.push(dot("muted", esc(T("CW ja digi (RBN ja PSK Reporter): Radiosää on pois päältä")) + btn("prop", "Ota käyttöön")));
    else { const rb = p.rbn || {}; if ((S.config.propagation || {}).rbn !== false) out.push(dot(rb.connected ? "ok" : rb.ok === false ? "bad" : "warn", "RBN")); out.push(dot(p.connected ? "ok" : p.ok === false ? "bad" : "warn", "PSK Reporter")); }
    out.push(S.act && S.act.enabled ? dot(S.act.error ? "bad" : "ok", "POTA / WWFF") : dot("muted", esc(T("POTA ja WWFF: haku on pois päältä")) + btn("act", "Ota käyttöön")));
  }
  const tip = [];
  if (h.enabled && d && !d.home) tip.push(esc(T("Aseta kotisijainti, niin ohjelma tietää, mikä on lähialuetta.")) + btn("loc", "Kotisijainti"));
  if (h.enabled && d && !d.log) tip.push(esc(T("Uudet maat ja bandit merkitään, kun lokissa on suoria radioyhteyksiä.")) + btn("log", "Tuo loki (ADIF)"));
  const sd = hfView() || hrHf() ? null : hfIdle();
  if (sd) tip.push(sd.use === "off" ? esc(T("SDR-tikku {n} on kiinni.", {n: sd.name})) + btn("sdrhf", "Kuuntele HF:ää tikulla") : esc(T("SDR-tikku {n} on muussa käytössä: {u}.", {n: sd.name, u: T(SDR_USE[sd.use])})) + btn("sdrgo", "Vaihda käyttöä"));
  if (h.enabled && !hfView() && !hfRigs().length && !hrHf()) tip.push(esc(T("Viritä-painike tulee näkyviin, kun lisäät radion, jota voi ohjata tietokoneelta (CAT).")) + btn("rig", "Lisää radio"));
  const x = out.join(" ") + (tip.length ? `<br>${tip.join("<br>")}` : "");
  if ($("hfStatus").dataset.h !== x) { $("hfStatus").dataset.h = x; $("hfStatus").innerHTML = x; }
}
function hfRigNow() {
  const l = [...hfRigs(), hfStick()].filter(Boolean), r = hfSel(), box = $("hfRigBox");
  box.hidden = !l.length; if (!l.length) return;
  const o = l.map(x => `<option value="${esc(x.id)}">${esc(x.name)}</option>`).join("");
  if ($("hfRig").dataset.h !== o) { $("hfRig").dataset.h = o; $("hfRig").innerHTML = o; }
  if (document.activeElement !== $("hfRig")) $("hfRig").value = r ? r.id : l[0].id;
  $("hfRigNow").textContent = r && r.hz ? MHZ(r.hz) + " " + (r.mode === "DIGI" ? T("Digi") : r.rx ? r.mode : rdMode(r.mode)) : "";
}
function renderHf() {
  const h = (S && S.hf) || {};
  $("hfEnabled").checked = !!h.enabled; $("hfEnabledTxt").textContent = T(h.enabled ? "Päällä" : "Pois");
  $("qRig").hidden = !hfRigs().length && !tuneRigs("").length;
  if (TAB !== "hf") return;
  const r = hfSel(), at = r ? r.id + r.hz : "";
  if (!!HF.data !== !!h.enabled) hfLoad(true); else if (at !== HF.at || HF.stick !== !!hrHf()) hfDraw(); else { hfState(); hfRigNow(); }
  HF.at = at; HF.stick = !!hrHf();
}
const hfIdle = () => { const l = ((S && S.sdr && S.sdr.sticks) || []).filter(r => r.here && r.open); return l.find(r => r.use === "off") || l[0] || null; };
async function hfOn(k) {
  if (k === "sdrhf") { const r = hfIdle(); if (r) { await sdrSave(r.id, {use: "hf"}); unfold("hf-rx"); } return; }
  if (k === "sdrgo") { unfold("hf-rx"); return; }
  if (k === "far") { $("hfNear").checked = false; hfKeep(); hfLoad(true); return; }
  if (k === "cfg") { unfold("hf-settings"); sgShow("hf-cfg", true); $("hfNode").focus(); return; }
  if (k === "loc") { showTab("palvelut"); setTimeout(() => { $("locText").scrollIntoView({behavior: "smooth", block: "center"}); $("locText").focus(); }, 80); return; }
  if (k === "log") { showTab("lokit"); setTimeout(() => { $("btnLogImport").scrollIntoView({block: "center"}); $("btnLogImport").focus(); }, 80); return; }
  if (k === "rig") { showTab("aprs"); unfold("aprs-g-conn"); return; }
  const j = await saveCfg(k === "hf" ? {hf: {enabled: true}} : k === "prop" ? {propagation: {enabled: true}} : {activations: {enabled: true}});
  if (j && j.ok === false) tuneMsg($("hfMsg"), `<span class="bad">${esc(j.error || "?")}</span>`, 12000);
}
function hfLog(r) {
  const m = r.md, ml = modeList().includes(m) ? m : r.cls === "PH" ? "SSB" : r.cls === "CW" ? "CW" : undefined, ref = r.ref || {};
  openQso({call: r.call, band: r.band, freq: String(+(r.khz / 1000).toFixed(4)), mode_label: ml, pota_ref: ref.prog === "pota" ? ref.ref : "", wwff_ref: ref.prog === "wwff" ? ref.ref : "", act_name: ref.name});
}
document.querySelector('[data-fold="hf-list"]').addEventListener("click", e => {
  const b = e.target.closest("button"); if (!b) return;
  const rows = (HF.data && HF.data.rows) || [];
  if (b.dataset.hfcls != null) { HF.cls = b.dataset.hfcls; hfKeep(); hfLoad(true); }
  else if (b.dataset.hfband != null) { const k = b.dataset.hfband; if (!k) HF.bands.clear(); else if (!HF.bands.delete(k)) HF.bands.add(k); hfKeep(); hfLoad(true); }
  else if (b.dataset.hfon) hfOn(b.dataset.hfon);
  else if (b.dataset.hftune) { const r = rows[+b.dataset.hftune]; if (r) { const s = hfSel(); if (s && s.rx) hrSpot(r); else tuneSpot($("hfMsg"), r.band, r.tune, r.call).then(hfDraw); } }
  else if (b.dataset.hrspot) { const r = rows[+b.dataset.hrspot]; if (r) hrSpot(r); }
  else if (b.dataset.hfreply) wsReply(b.dataset.hfreply);
  else if (b.dataset.hflog) { const r = rows[+b.dataset.hflog]; if (r) hfLog(r); }
});
["pointermove", "pointerdown", "focusin"].forEach(ev => $("hfRows").addEventListener(ev, () => { HF.touch = Date.now(); }, {passive: true}));
$("hfRows").addEventListener("pointerleave", () => { HF.touch = 0; });
["hfNear", "hfNeed"].forEach(id => $(id).addEventListener("change", () => { hfKeep(); hfLoad(true); }));
$("hfMins").addEventListener("change", () => hfLoad(true));
$("hfQ").addEventListener("input", () => { clearTimeout(HF.qt); HF.qt = setTimeout(() => hfLoad(true), 350); });
$("hfRig").addEventListener("change", () => { try { localStorage.setItem("bmm.hfRig", $("hfRig").value); } catch (e) { /* */ } hfDraw(); });
$("hfEnabled").addEventListener("change", async () => {
  const j = await saveCfg({hf: {enabled: $("hfEnabled").checked}});
  if (j && j.ok === false) { $("hfEnabled").checked = !$("hfEnabled").checked; tuneMsg($("hfMsg"), `<span class="bad">${esc(j.error || "?")}</span>`, 12000); }
});

// ---------- vastaaminen WSJT-X:n kautta: aina vahvistus, ja lähetyksen voi pysäyttää ----------
function wsReply(call) {
  const el = $("hfMsg");
  tuneMsg(el, `${esc(T("WSJT-X vastaa asemalle {c}. Lähetys voi alkaa heti.", {c: call}))} <button type="button" class="primary" data-wsgo="1">${esc(T("Vastaa asemalle {c}", {c: call}))}</button> <button type="button" data-wsno="1">${esc(T("Peruuta"))}</button>`, 20000);
  el.querySelector("[data-wsno]").onclick = () => tuneMsg(el, "");
  el.querySelector("[data-wsgo]").onclick = async () => {
    tuneMsg(el, esc(T("Pyydetään WSJT-X:ää vastaamaan…")));
    const j = await api("/api/wsjtx/reply", {call, confirm: true});
    if (!j.ok) { tuneMsg(el, `<span class="bad">${esc(j.error || "?")}</span>`, 15000); return; }
    tuneMsg(el, (j.accepted ? `<span class="ok">${esc(j.tx ? T("WSJT-X vastaa asemalle {c}.", {c: call}) : T("WSJT-X valitsi aseman {c}. Käynnistä lähetys WSJT-X:stä (Enable Tx).", {c: call}))}</span>`
      : `<span class="warn">${esc(T("WSJT-X ei vahvistanut pyyntöä. Tarkista, että siinä on valittuna Accept UDP requests ja että CQ näkyy yhä Band Activity -ikkunassa."))}</span>`)
      + ` <button type="button" data-wshalt="1">${esc(T("Pysäytä lähetys"))}</button>`, 60000);
    el.querySelector("[data-wshalt]").onclick = async () => {
      const k = await api("/api/wsjtx/halt", {});
      tuneMsg(el, k.ok ? `<span class="ok">${esc(T("WSJT-X:ää on pyydetty pysäyttämään lähetys."))}</span>` : `<span class="bad">${esc(k.error || "?")}</span>`, 12000);
    };
  };
}

// ---------- asetukset ----------
function hfOwnVis() { document.querySelectorAll("[data-hfown]").forEach(x => { x.style.display = $("hfNode").value === "own" ? "" : "none"; }); }
function hfFill() {
  const c = hfCfg(), nodes = (HF.data && HF.data.nodes) || HF.nodes || [];
  const auto = nodes.find(n => n.auto);
  $("hfNode").innerHTML = `<option value="">${esc(auto ? T("Automaattinen ({n})", {n: auto.name}) : T("Automaattinen"))}</option>` + nodes.map(n => `<option value="${esc(n.id)}">${esc(n.name)}</option>`).join("") + `<option value="own">${esc(T("Oma osoite…"))}</option>`;
  $("hfNode").value = c.node || ""; $("hfHost").value = c.host || ""; $("hfPort").value = c.port || 7300; $("hfCall").value = c.call || ""; $("hfCall").placeholder = (S.hf && S.hf.call) || "";
  $("hfKm").value = String(c.near_km != null ? c.near_km : 1000); $("hfNeedBy").value = c.need_by || "worked";
  $("hfAlDxcc").checked = !!c.alert_dxcc; $("hfAlBand").checked = !!c.alert_band; $("hfSms").checked = !!c.sms;
  hfOwnVis();
  if (!nodes.length) fetchT("/api/hf?mins=10", 15000).then(r => r.json()).then(j => { if (j.ok && j.nodes.length) { HF.nodes = j.nodes; hfFill(); } }).catch(() => {});
}
$("hfNode").addEventListener("change", hfOwnVis);
$("btnHfSave").onclick = async () => {
  $("hfErr").textContent = "";
  const j = await saveCfg({hf: {node: $("hfNode").value, ...($("hfNode").value === "own" ? {host: $("hfHost").value.trim(), port: +$("hfPort").value || 7300} : {}), call: $("hfCall").value.trim(), near_km: +$("hfKm").value, need_by: $("hfNeedBy").value,
    alert_dxcc: $("hfAlDxcc").checked, alert_band: $("hfAlBand").checked, sms: $("hfSms").checked}});
  if (j && j.ok === false) { $("hfErr").textContent = j.error || "?"; return; }
  hfLoad(true);
};

// ---------- oma spotti ----------
function rigFreqTo(id) { const r = hfSel(); if (r && r.hz) $(id).value = (r.hz / 1e6).toFixed(4).replace(/0$/, ""); return r; }
$("hsRig").onclick = () => { if (!rigFreqTo("hsFreq")) $("hsMsg").innerHTML = `<span class="bad">${esc(T("Radion taajuutta ei saatu (radion ohjaus)"))}</span>`; };
$("hsSend").onclick = async () => {
  const f = parseFloat($("hsFreq").value.trim().replace(",", ".")), out = (c, t) => { $("hsMsg").innerHTML = `<span class="${c}">${esc(t)}</span>`; };
  if (!$("hsCall").value.trim()) { out("bad", T("Anna asema, jonka kuulet")); return; }
  if (!(f > 0)) { out("bad", T("Tarkista taajuus")); return; }
  $("hsSend").disabled = true; out("muted", T("Lähetetään…"));
  const j = await api("/api/hf/spot", {khz: +(f * 1000).toFixed(2), call: $("hsCall").value.trim(), comment: $("hsCmt").value.trim()});
  $("hsSend").disabled = false;
  if (!j.ok) out("bad", j.error || "?");
  else if (j.reply === "OK") { out("ok", T("Ilmoitus on klusterissa.")); $("hsCall").value = ""; $("hsCmt").value = ""; }
  else out("warn", j.reply ? T("Solmun vastaus: {t}", {t: j.reply}) : T("Ilmoitus lähetettiin, mutta solmu ei vahvistanut sitä."));
};

// ---------- taajuus ja tila radiosta lokilomakkeelle ----------
function qsoFromRig() {
  const r = hfRig(""); if (!r || !r.hz) return false;
  const b = hzBand(r.hz), m = rigLogMode(r.mode);
  $("qFreq").value = (r.hz / 1e6).toFixed(4).replace(/0$/, ""); if (b) fillBands($("qBand"), b);
  if (m && modeList().includes(m)) setQsoMode(m, true);
  return true;
}
$("qRig").onclick = () => { if (!qsoFromRig()) $("qErr").textContent = T("Radion taajuutta ei saatu (radion ohjaus)"); };

// ---------- aktivoinnit: viritys samalla tavalla ----------
const actTuneBtn = (x, i) => x.khz && x.band && tuneRigs(x.band).length ? `<button type="button" data-acttune="${i}">${esc(T("Viritä"))}</button>` : "";
$("actBody").addEventListener("click", e => {
  const b = e.target.closest("[data-acttune]"); if (!b) return;
  e.stopImmediatePropagation();
  const x = ((S.act && S.act.spots) || [])[+b.dataset.acttune]; if (x) tuneSpot($("actTune"), x.band, {hz: Math.round(x.khz * 1000), m: (x.mode || "SSB").toUpperCase()}, x.call);
}, true);
