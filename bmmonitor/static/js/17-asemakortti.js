// Asemakortti, seurattavat asemat ja APRS-hätäviestit (0.52). Tiedot: GET /api/aprsrx/station; seurattavat ja hätätilat tilaviestissä.
const SC = {call: "", data: null, map: null, layer: null, run: 0, draft: null, saveT: null, back: null};
const folItems = () => ((S && S.config && S.config.aprsrx) || {}).follow || [];
const folGet = call => folItems().find(f => f.call === call);
const emgList = () => (S && S.aprsrx && S.aprsrx.emg) || [];
const emgGet = call => emgList().find(e => e.call === call);
const cardBtn = call => `<div class="popbtns"><button type="button" class="linkbtn" data-stacard="${esc(call)}">${esc(T("Asemakortti"))}</button></div>`;
const emgLine = call => emgGet(call) ? `<b class="bad">⚠ ${esc(T("Lähettää hätätilaa"))}</b><br>` : "";
// kartan nimilappu: seurattava tähdellä ja aina näkyvissä, hätätila punaisella
function staMark(call, cls, z, lora) {
  const e = emgGet(call), f = folGet(call);
  return {label: (e ? "⚠ " : f ? "★ " : "") + esc(call) + (lora ? ` <small class="lorab">LoRa</small>` : ""), perm: covLabels || !!e || !!f, cls: cls + (e ? " emg" : ""), z: e ? 1500 : f ? 600 : z};
}
let covFol = null;          // seurattavat ja hätätilassa olevat, joita mikään muu taso ei nyt näytä
function renderFolMarks(shown) {
  if (!covMap) return;
  if (!covFol) covFol = L.layerGroup().addTo(covMap);
  const list = [...((S.aprsrx && S.aprsrx.follow) || []), ...emgList()].filter((s, i, a) => s.lat != null && !shown.has(s.call) && a.findIndex(x => x.call === s.call) === i);
  markSync(covMap, covFol, list.map(s => ({id: s.call, at: [s.lat, s.lon], icon: () => staIcon("fixed", false, s.src === "rf" ? false : "net", s.sym), ...staMark(s.call, covLbl(s.src === "rf" ? "" : "net"), 0),
    popup: () => `<b>${esc(s.call)}</b><br>` + emgLine(s.call) + `<span class="muted">${esc(T("Viimeksi kuultu"))}: ${esc(ago(s.last))} · ${esc(folSrc(s.src))}</span>` + cardBtn(s.call)})));
}
const folSrc = src => src === "rf" ? T("radiolla") : T("APRS-IS");

// ---------- seurattavien lista ja hätäpalkki ----------
function folState(f) {
  return f.silent ? ["muted", T("hiljaa")] : !f.last ? ["muted", T("ei kuultu vielä")] : f.moving ? ["ok", T("liikkeellä")] : ["ok", T("kuuluu")];
}
let folSig = "";
function renderFollow() {
  const R = (S.aprsrx || {}), list = R.follow || [], me = myPos(), emg = emgList();
  const eh = emg.map(e => `<div><b>⚠ ${esc(T("APRS-HÄTÄVIESTI: {call}", {call: e.call}))}</b> ${esc([ago(e.last), folSrc(e.src), me && e.lat != null ? distBear(me, [e.lat, e.lon]) : ""].filter(Boolean).join(" · "))}
    <button type="button" data-stacard="${esc(e.call)}">${esc(T("Asemakortti"))}</button></div>`).join("")
    + (emg.length ? `<div class="emgh">${esc(T("Voi olla myös vahinko: ota asemaan ensin yhteyttä. Jos hätä on todellinen, soita hätänumeroon."))}</div>` : "");
  if ($("emgBar").dataset.h !== eh) { $("emgBar").dataset.h = eh; $("emgBar").innerHTML = eh; $("emgBar").hidden = !eh; }
  if (TAB !== "aprs") return;
  $("folSec").style.display = list.length ? "" : "none"; $("folCount").textContent = list.length ? `(${list.length})` : "";
  const h = list.map(f => { const [c, t] = folState(f);
    return `<tr><td><button type="button" class="linkbtn call" data-stacard="${esc(f.call)}">${esc(f.call)}</button></td><td class="${c}">${emgGet(f.call) ? `<b class="bad">⚠ ${esc(T("hätätila"))}</b>` : esc(t)}${f.inside ? ` <span class="muted">· ${esc(T("alueella"))}</span>` : ""}</td>
      <td class="muted">${f.last ? esc(ago(f.last)) + " · " + esc(folSrc(f.src)) : "–"}</td><td>${me && f.lat != null ? esc(distBear(me, [f.lat, f.lon])) : "–"}</td>
      <td class="num"><button type="button" data-unfollow="${esc(f.call)}">${esc(T("Lopeta seuranta"))}</button></td></tr>`; }).join("");
  if ($("folBody").dataset.h !== h) { $("folBody").dataset.h = h; $("folBody").innerHTML = h; }
  const l = folItems().map(f => `<span class="folchip"><button type="button" class="linkbtn call" data-stacard="${esc(f.call)}">${esc(f.call)}</button> <span class="muted">${esc(folOnText(f))}</span><button type="button" data-unfollow="${esc(f.call)}" aria-label="${esc(T("Lopeta seuranta"))}: ${esc(f.call)}">✕</button></span>`).join("");
  if ($("folList").dataset.h !== l) { $("folList").dataset.h = l; $("folList").innerHTML = l; }
  const sig = JSON.stringify([folItems().map(f => f.call), list.map(f => [f.call, f.lat, f.lon, f.src]), emg.map(e => [e.call, e.lat, e.lon])]);
  if (sig !== folSig && covMap) { folSig = sig; renderStations(); renderExtra(); }
}
const FOL_ON = {heard: "kuuluminen", move: "liike", area: "alue", silent: "hiljeneminen"};
const folOnText = f => f.on.map(k => T(FOL_ON[k])).join(", ") || T("ei ilmoituksia");
async function folSave(items) {
  const j = await saveCfg({aprsrx: {follow: items}});
  if (j.ok) { S.config = j.config; folSig = ""; renderFollow(); }
  return j;
}
const folNew = call => ({call, on: ["heard", "move"], silent_min: 60, area: {km: 5, name: "", lat: null, lon: null}});
$("folAddBtn").onclick = async () => {
  const c = $("folAdd").value.trim().toUpperCase(); if (!c) return;
  $("folErr").textContent = "";
  const j = folGet(c) ? {ok: true} : await folSave([...folItems(), folNew(c)]);
  if (j.ok) $("folAdd").value = ""; else $("folErr").textContent = j.error || "?";
};
$("folAdd").addEventListener("keydown", e => { if (e.key === "Enter") { e.preventDefault(); $("folAddBtn").click(); } });
document.addEventListener("click", e => {
  const b = e.target.closest && e.target.closest("[data-stacard], [data-unfollow]"); if (!b) return;
  e.preventDefault();
  if (b.dataset.stacard) staCard(b.dataset.stacard);
  else folSave(folItems().filter(f => f.call !== b.dataset.unfollow));
});

// ---------- autonäkymä: hätäviesti näkyviin ja kerran puheena ----------
const EMG_SAID = new Set();
function carEmg(pr) {
  const l = emgList(), p = carPos(), h = l.map(e => `<div>⚠ <b>${esc(T("APRS-HÄTÄVIESTI: {call}", {call: e.call}))}</b> ${p && e.lat != null ? esc(distBear(p, [e.lat, e.lon])) : ""}</div>`).join("");
  const b = $("carEmg"); if (b.dataset.h !== h) { b.dataset.h = h; b.innerHTML = h; b.hidden = !h; }
  l.forEach(e => { const k = e.call + e.since; if (EMG_SAID.has(k)) return; EMG_SAID.add(k);
    if (pr.speak && Date.now() / 1000 - e.last < 300) carSay(T("APRS-hätäviesti asemalta {c}", {c: carSpell(e.call)})); });
}

// ---------- asemakortti ----------
// koko ruudun kartalla näkyvät vain osion sisällä olevat elementit
function scPlace() { const to = fsSec || document.body; if ($("scBg").parentElement !== to) to.append($("scBg")); }
function scClose() { $("scBg").classList.remove("open"); SC.call = ""; if (SC.back && document.contains(SC.back)) SC.back.focus(); }
$("scClose").onclick = scClose;
$("scBg").addEventListener("mousedown", e => { if (e.target === $("scBg")) scClose(); });
document.addEventListener("keydown", e => { if (e.key === "Escape" && SC.call && !document.querySelector("#modalBg.open")) { e.stopPropagation(); scClose(); } }, true);
$("scPeriod").onchange = () => scLoad();
async function staCard(call) {
  call = String(call || "").toUpperCase(); if (!call) return;
  if (!SC.call) SC.back = document.activeElement;
  SC.call = call; SC.data = null; SC.fit = true;
  const f = folGet(call); SC.draft = f ? JSON.parse(JSON.stringify(f)) : null;
  $("scTitle").textContent = call; $("scSub").textContent = T("Haetaan…"); $("scSym").innerHTML = "";
  ["scTiles", "scText", "scHow", "scMsgs", "scHeard", "scLinks", "scTrack"].forEach(i => { $(i).innerHTML = ""; }); $("scEmg").hidden = $("scQsy").hidden = true; $("scErr").textContent = $("scAct").textContent = ""; qsyAsk = "";
  scPlace(); $("scBg").classList.add("open"); $("scBg").scrollTop = 0; $("scBg").firstElementChild.focus({preventScroll: true});
  scFollowDraw();
  if (SC.layer) SC.layer.clearLayers();
  await symLoad(); await scLoad();
}
async function scLoad() {
  const call = SC.call, run = ++SC.run; if (!call) return;
  let j; try { j = await (await fetchT(`/api/aprsrx/station?call=${encodeURIComponent(call)}&period=${$("scPeriod").value}`, 30000)).json(); } catch (e) { j = {ok: false, error: T("Ohjelma ei vastannut ajoissa – yritä uudelleen")}; }
  if (run !== SC.run || call !== SC.call) return;
  if (!j.ok) { $("scSub").textContent = j.error || "?"; return; }
  SC.data = j; scDraw();
}
setInterval(() => {          // avoin kortti pysyy ajan tasalla
  const a = document.activeElement; if (SC.call && SC.data && !document.hidden && !(a && a.closest("#scText, #scMsgs, #scLinks"))) scLoad();
}, 30000);
const DEV_CLS = {wx: "sääasema", tracker: "paikannin", gadget: "pieni laite", rig: "mobiili- tai kotiradio", ht: "käsiradio", app: "puhelinsovellus", software: "tietokoneohjelma", daemon: "taustaohjelma",
  service: "verkkopalvelu", network: "verkkolaite", digi: "digipiitteri", igate: "iGate", dstar: "D-STAR", satellite: "satelliitti"};      // luettelo: aprsorg/aprs-deviceid, CC BY-SA 2.0
const scTile = (t, v, s) => v ? `<div><small>${esc(T(t))}</small><b>${esc(v)}</b>${s ? `<small>${esc(s)}</small>` : ""}</div>` : "";
const scHowTxt = h => h.direct ? T("suoraan") : T("digin {d} kautta", {d: h.via});
function scDraw() {
  const j = SC.data; if (!j) return;
  const me = myPos(), i = j.info || {}, last = Math.max(j.last_rf || 0, j.last_is || 0), h0 = j.heard[0];
  $("scSym").innerHTML = symHtml(j.sym, 28); $("scSub").textContent = [T((STA_KIND[j.kind] || STA_KIND.fixed)[0]), symName(j.sym)].filter(Boolean).join(" · ");
  $("scEmg").hidden = !j.emg;
  $("scEmg").innerHTML = j.emg ? `<b>⚠ ${esc(T("Asema lähettää hätätilaa"))}</b> · ${esc(ago(j.emg.last))}<br>${esc(T("Voi olla myös vahinko: ota asemaan ensin yhteyttä. Jos hätä on todellinen, soita hätänumeroon."))}` : "";
  $("scTiles").innerHTML = scTile("Viimeksi kuultu", last ? ago(last) : T("ei tällä jaksolla"), !last ? "" : (j.last_rf || 0) >= (j.last_is || 0) && h0 ? T("radiolla") + " · " + scHowTxt(h0) : T("APRS-IS") + (j.gate ? " · " + T("iGate {r}", {r: j.gate}) : ""))
    + scTile("Etäisyys ja suunta", me && j.lat != null ? distBear(me, [j.lat, j.lon]) : "", gpsPos() ? T("Sinusta (GPS)") : T("Kotisijainnista"))
    + scTile("Kuuntelutaajuus", j.freq ? MHZ(j.freq.hz) : "", j.freq ? freqExtra(j.freq) || T("aseman ilmoittama") : "")
    + scTile("Laite tai ohjelma", j.dev ? j.dev.name === "Experimental" ? T("kokeellinen") : j.dev.name : "", j.dev && DEV_CLS[j.dev.cls] ? T(DEV_CLS[j.dev.cls]) : "")
    + scTile("Paketteja radiolla", String(j.packets), T("suoraan {n}", {n: j.direct}))
    + scTile("Nopeus", i.speed ? KMH(i.speed) : "", i.speed && i.course != null ? i.course + "° " + DIRS8()[Math.round(i.course / 45) % 8] : "")
    + scTile("Korkeus", i.alt != null ? (IMPERIAL() ? Math.round(i.alt / 0.3048).toLocaleString(LOC()) + " ft" : i.alt.toLocaleString(LOC()) + " m") : "");
  $("scText").innerHTML = [i.comment ? `<div class="sccom">”${esc(i.comment)}”</div>` : "", i.status ? `<div class="muted">${esc(T("Tila"))}: ${esc(i.status)}</div>` : "", j.wx ? `<div>${wxText(j.wx).replace(/<br>/g, " · ")}</div>` : "",
    j.others.length ? `<div>${esc(T("Saman kutsun muut asemat"))}: ${j.others.map(c => `<button type="button" class="linkbtn call" data-stacard="${esc(c)}">${esc(c)}</button>`).join(" ")}</div>` : ""].join("");
  const n = j.track.length;
  $("scTrack").textContent = n > 1 ? T("{n} sijaintia, {d}", {n, d: D(j.track_km, j.track_km < 10 ? 1 : 0)}) : n ? T("ei liikettä tällä jaksolla") : T("ei sijaintia");
  $("scMap").hidden = !n;
  const max = Math.max(1, ...j.how.map(h => h.n));
  $("scHow").innerHTML = j.how.map(h => `<div class="scbar"><span>${esc(h.via ? h.via : T("suoraan"))}</span><i style="width:${Math.max(2, Math.round(60 * h.n / max))}%"></i><b>${h.n}</b></div>`).join("") || `<div class="muted">${esc(T("Oma radio ei ole kuullut asemaa tällä jaksolla."))}</div>`;
  $("scMsgs").innerHTML = j.msgs.map(m => `<div class="scmsg"><span class="muted">${esc(fmtShort(m.time))} ${m.from === j.call ? "→" : "←"}</span> ${esc(m.text)}</div>`).join("") + waitList().filter(o => o.to === j.call).map(o => `<div class="scmsg">⏳ ${esc(o.text)}<br><span class="muted">${esc(waitWhen(o))}</span> ${waitBtns(o)}</div>`).join("") + scMsgBtns(j);
  scQsyDraw();
  $("scHeard").innerHTML = j.heard.length ? `<table><thead><tr><th>${esc(T("Aika"))}</th><th>${esc(T("Miten"))}</th><th>${esc(T("Polku"))}</th><th class="num">${esc(T("Etäisyys"))}</th></tr></thead><tbody>`
    + j.heard.map(h => `<tr><td>${esc(fmtTime(h.ts))}</td><td>${esc(scHowTxt(h))}${h.radios.length ? ` <span class="muted">${esc(h.radios.join(", "))}</span>` : ""}</td><td><code>${esc(h.path || "–")}</code></td><td class="num">${h.km != null ? esc(D(h.km, h.km < 10 ? 1 : 0)) : ""}</td></tr>`).join("") + "</tbody></table>"
    : `<div class="muted">${esc(T("Ei paketteja tällä jaksolla."))}</div>`;
  const base = j.call.split("-")[0];
  $("scLinks").innerHTML = `<a href="https://aprs.fi/info/a/${encodeURIComponent(j.call)}" target="_blank" rel="noopener">aprs.fi ↗</a> <a href="https://www.qrz.com/db/${encodeURIComponent(base)}" target="_blank" rel="noopener">QRZ ↗</a> <button type="button" class="linkbtn" data-q="${esc(base)}" id="scBm">${esc(T("BrandMeister-tiedot"))}</button>`
    + (j.dev ? ` <span class="muted scsrc">${esc(T("Laitetiedot"))}: <a href="https://github.com/aprsorg/aprs-deviceid" target="_blank" rel="noopener">aprs-deviceid ↗</a> (CC BY-SA 2.0)</span>` : "");
  $("scBm").onclick = () => { if (fsSec) fsToggle(fsSec); openStation(base); };
  scMapDraw();
}
function scMapDraw() {
  const j = SC.data; if (!j || !j.track.length || !window.L) return;
  if (!SC.map) {
    SC.map = L.map("scMap", {worldCopyJump: true}).setView([j.lat, j.lon], 11); baseRegister("stacard", SC.map, {minZoom: 2, maxZoom: 18});
    SC.layer = L.layerGroup().addTo(SC.map);
    SC.map.on("click", e => { if (!SC.draft || !SC.draft.on.includes("area")) return; Object.assign(SC.draft.area, {lat: +e.latlng.lat.toFixed(5), lon: +e.latlng.lng.toFixed(5)}); scArea(); scSaveSoon(); });
  }
  SC.map.invalidateSize(); SC.layer.clearLayers();
  const t = j.track, c = col("--accent"), tip = p => p[0] ? fmtTime(p[0]) + (p[4] - p[0] > 60 ? " – " + fmtTime(p[4]) : "") + " · " + folSrc(p[3]) : "";
  if (t.length > 1) L.polyline(t.map(p => [p[1], p[2]]), {color: c, weight: 3, opacity: .75, interactive: false}).addTo(SC.layer);
  t.slice(-200, -1).forEach(p => L.circleMarker([p[1], p[2]], {radius: 3.5, color: c, weight: 1, fillColor: c, fillOpacity: .9}).bindTooltip(esc(tip(p))).addTo(SC.layer));
  const z = t[t.length - 1];
  L.marker([z[1], z[2]], {icon: staIcon(j.kind, false, false, j.sym), keyboard: false, zIndexOffset: 500}).bindTooltip(mapLabel(esc(j.call), 8, "covlbl", true)).addTo(SC.layer);
  scArea();
  if (SC.fit) { SC.fit = false; if (t.length > 1) SC.map.fitBounds(L.latLngBounds(t.map(p => [p[1], p[2]])).pad(0.15), {maxZoom: 14, animate: false}); else SC.map.setView([z[1], z[2]], 11, {animate: false}); }
}
let scCircle = null;
function scArea() {          // alue kartalla: oma piste tai kotisijainti
  if (scCircle) { scCircle.remove(); scCircle = null; }
  const d = SC.draft, home = covHome(); if (!SC.map || !d || !d.on.includes("area")) return;
  const at = d.area.lat != null ? [d.area.lat, d.area.lon] : home; if (!at) return;
  scCircle = L.circle(at, {radius: d.area.km * 1000, color: col("--live"), weight: 2, dashArray: "6 5", fillOpacity: .07, interactive: false}).addTo(SC.map);
}
// ---------- seurannan valinnat ----------
function scFollowDraw() {
  const f = SC.draft, b = $("scFollow");
  b.textContent = f ? "★ " + T("Seurannassa") : "☆ " + T("Seuraa"); b.setAttribute("aria-pressed", String(!!f)); b.classList.toggle("on", !!f); b.title = f ? T("Lopeta seuranta") : "";
  $("scFolBox").hidden = !f; if (!f) { scArea(); return; }
  document.querySelectorAll("[data-fon]").forEach(c => { c.checked = f.on.includes(c.dataset.fon); });
  $("scSil").value = [...$("scSil").options].some(o => +o.value === f.silent_min) ? String(f.silent_min) : "60";
  $("scArea").hidden = !f.on.includes("area"); $("scAname").value = f.area.name || ""; $("scAkm").value = f.area.km;
  scArea();
}
$("scFollow").onclick = async () => {
  const call = SC.call, on = !SC.draft;
  const j = await folSave(on ? [...folItems(), folNew(call)] : folItems().filter(f => f.call !== call));
  if (!j.ok) { $("scFolBox").hidden = false; $("scErr").textContent = j.error || "?"; return; }
  const f = folGet(call); SC.draft = f ? JSON.parse(JSON.stringify(f)) : null; $("scErr").textContent = ""; scFollowDraw();
};
function scSaveSoon() {
  clearTimeout(SC.saveT); const d = SC.draft;
  SC.saveT = setTimeout(async () => { const j = await folSave(folItems().map(f => f.call === d.call ? d : f)); if (SC.draft === d) $("scErr").textContent = j.ok ? "" : j.error || "?"; }, 500);
}
document.querySelectorAll("[data-fon]").forEach(c => { c.onchange = () => { const s = new Set(SC.draft.on); c.checked ? s.add(c.dataset.fon) : s.delete(c.dataset.fon); SC.draft.on = Object.keys(FOL_ON).filter(k => s.has(k)); scFollowDraw(); scSaveSoon(); }; });
$("scSil").onchange = () => { SC.draft.silent_min = +$("scSil").value; scSaveSoon(); };
$("scAname").oninput = () => { SC.draft.area.name = $("scAname").value; scSaveSoon(); };
$("scAkm").oninput = () => { const v = +$("scAkm").value; if (v >= 0.2 && v <= 500) { SC.draft.area.km = v; scArea(); scSaveSoon(); } };
$("scAhome").onclick = () => { Object.assign(SC.draft.area, {lat: null, lon: null}); scArea(); scSaveSoon(); };
