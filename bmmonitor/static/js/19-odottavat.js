// Odottavat viestit, kuuntelutaajuudelle viritys ja kyselyt asemalle (0.52.0b3). Tila: S.messaging.waiting; POST /api/aprs/wait {id, action: send|remove}.
const waitList = () => (S && S.messaging && S.messaging.waiting) || [];
const waitBtns = o => document.body.classList.contains("viewonly") ? "" : `${o.state === "sent" ? "" : `<button type="button" data-waitsend="${o.id}">${esc(T("Lähetä nyt"))}</button> `}<button type="button" data-waitdel="${o.id}">${esc(T("Peruuta"))}</button>`;
function waitWhen(o) {
  return [o.state === "sent" ? T("lähetetty, odottaa kuittausta") : o.state === "due" ? T("asema kuuluu, lähtee hetken päästä") : T("odottaa, että asema kuuluu"),
    o.last ? T("kuultu viimeksi {a}", {a: ago(o.last)}) : T("ei kuultu vielä"), T("voimassa {t} asti", {t: fmtShort(o.until)}), o.rounds ? T("yrityksiä: {n}", {n: o.rounds}) : ""].filter(Boolean).join(" · ");
}
function renderWaiting() {
  if (TAB !== "aprs") return;
  const l = waitList(), h = l.length ? `<b>${esc(T("Odottavat viestit"))}</b>` + l.map(o => `<div class="waitrow"><span><button type="button" class="linkbtn call" data-stacard="${esc(o.to)}">${esc(o.to)}</button> ${esc(o.text)}<br><span class="muted">${esc(waitWhen(o))}</span></span><span class="waitb">${waitBtns(o)}</span></div>`).join("") : "";
  if ($("rWait").dataset.h !== h) { $("rWait").dataset.h = h; $("rWait").innerHTML = h; $("rWait").hidden = !h; }
}
document.addEventListener("click", async e => {
  const b = e.target.closest && e.target.closest("[data-waitsend], [data-waitdel]"); if (!b) return;
  b.disabled = true;
  const j = await api("/api/aprs/wait", b.dataset.waitdel ? {action: "remove", id: +b.dataset.waitdel} : {action: "send", id: +b.dataset.waitsend});
  b.disabled = false;
  if (!j.ok && TAB === "aprs") $("rMsg").innerHTML = `<span class="bad">${esc(j.error || "?")}</span>`;
});

// ---------- asemakortti: kuuntelutaajuus ----------
const MHZ = hz => { const x = hz % 1000 ? 4 : 3; return (hz / 1e6).toLocaleString(LOC(), {minimumFractionDigits: x, maximumFractionDigits: x, useGrouping: false}) + " MHz"; };
const freqExtra = f => [f.tone ? "CTCSS " + (f.tone / 10).toLocaleString(LOC(), {minimumFractionDigits: 1}) + " Hz" : f.dcs ? "DCS " + f.dcs : "",
  f.sh && f.of ? (f.sh === "-" ? "−" : "+") + (f.of / 1e6).toLocaleString(LOC(), {maximumFractionDigits: 3}) + " MHz" : ""].filter(Boolean).join(" · ");
let qsyAsk = "";             // radio, jonka APRS-kuuntelu loppuisi: toinen painallus vahvistaa
function scQsyDraw() {
  const j = SC.data, el = $("scQsy"), f = j && j.freq;
  const rigs = f && !document.body.classList.contains("viewonly") ? rdConf().filter(r => r.live) : [];
  const st = {}, type = {}; ((S.aprsrx && S.aprsrx.radios) || []).forEach(r => { st[r.id] = r; });
  ((S.config.aprsrx || {}).radios || []).forEach(r => { type[r.id] = r.type; });
  const h = rigs.filter(r => !(st[r.id].rig || {}).no_set).map(r => {
    const aprs = type[r.id] !== "rig" && st[r.id].aprs !== false;          // radio kuuntelee nyt APRS:ää
    if (qsyAsk === r.id) return `<div class="scqask">${esc(T("{r} lopettaa APRS-kuuntelun, kunnes palautat sen APRS-taajuudelle.", {r: r.name}))} <button type="button" class="primary" data-qsygo="${esc(r.id)}">${esc(T("Viritä silti"))}</button> <button type="button" data-qsyno="1">${esc(T("Peruuta"))}</button></div>`;
    return `<button type="button" data-qsy="${esc(r.id)}" data-aprs="${aprs ? 1 : ""}">${esc(T("Viritä {r}", {r: r.name}))}</button>`;
  }).join(" ");
  if (el.dataset.h !== h) { el.dataset.h = h; el.innerHTML = h; }
  el.hidden = !h;
}
$("scQsy").addEventListener("click", async e => {
  const b = e.target.closest("button"); if (!b || !SC.data || !SC.data.freq) return;
  if (b.dataset.qsyno) { qsyAsk = ""; scQsyDraw(); return; }
  const id = b.dataset.qsygo || b.dataset.qsy;
  if (b.dataset.qsy && b.dataset.aprs) { qsyAsk = id; scQsyDraw(); return; }
  qsyAsk = ""; b.disabled = true; $("scAct").textContent = T("Viritetään…");
  const f = SC.data.freq, j = await api("/api/rig/set", {id, op: "chan", v: {hz: f.hz, tone: f.tone, sh: f.sh, of: f.of}});
  b.disabled = false; $("scAct").innerHTML = j.ok ? `<span class="ok">${esc(T("Radio on taajuudella {f}", {f: MHZ(f.hz)}))}</span>` : `<span class="bad">${esc(j.error || T("Radio ei vastannut"))}</span>`;
  scQsyDraw();
});

// ---------- asemakortti: kyselyt ja odottava viesti ----------
const SC_ASK = [["?APRSD", "Mitä asemia kuulet suoraan?"], ["?APRST", "Mitä reittiä kyselyni tuli?"], ["?APRSP", "Lähetä sijaintisi"]];
function scMsgBtns(j) {
  if (j.own || document.body.classList.contains("viewonly")) return "";
  return `<div class="popbtns"><button type="button" id="scSend">${esc(T("Lähetä viesti"))}</button> <button type="button" id="scWait">${esc(T("Lähetä, kun asema kuuluu"))}</button></div>
    <div class="scask"><span class="muted">${esc(T("Kysy asemalta"))}:</span> ${SC_ASK.map(([q, t]) => `<button type="button" class="linkbtn" data-ask="${q}">${esc(T(t))}</button>`).join(" · ")}</div>`;
}
function scToForm(wait) {
  const call = SC.call; scClose(); if (fsSec) fsToggle(fsSec);
  showTab("aprs"); unfold("aprs-msgs"); $("rTo").value = call; $("rVia").value = ""; $("rVia").onchange(); $("rWhen").value = wait ? "24" : "0"; setTimeout(() => $("rText").focus(), 300);
}
$("scMsgs").addEventListener("click", async e => {
  const b = e.target.closest("button"); if (!b) return;
  if (b.id === "scSend" || b.id === "scWait") { scToForm(b.id === "scWait"); return; }
  if (!b.dataset.ask) return;
  b.disabled = true;
  const j = await api("/api/aprs/send", {to: SC.call, text: b.dataset.ask, route: "auto"});
  b.disabled = false;
  $("scAct").innerHTML = j.ok ? `<span class="ok">${esc(T("Kysely lähetetty. Vastaus tulee viesteihin, jos asema osaa vastata."))}</span>` : `<span class="bad">${esc(j.error || "?")}</span>`;
  if (j.ok) setTimeout(() => { if (SC.call) scLoad(); }, 6000);
});

// ---------- majakan kuuntelutaajuus ----------
function bcFreqVis() {
  const k = $("bcFreq").value;
  document.querySelectorAll("[data-bcfreq]").forEach(e => { e.style.display = e.dataset.bcfreq === k ? "" : "none"; });
}
function bcFreqFill(b) {
  const tones = [0, 670, 693, 719, 744, 770, 797, 825, 854, 885, 915, 948, 974, 1000, 1035, 1072, 1109, 1148, 1188, 1230, 1273, 1318, 1365, 1413, 1462, 1514, 1567, 1622, 1679, 1738, 1799, 1862, 1928, 2035, 2107, 2181, 2257, 2336, 2418, 2503];
  $("bcFreqTone").innerHTML = tones.map(t => `<option value="${t}">${t ? (t / 10).toLocaleString(LOC(), {minimumFractionDigits: 1}) + " Hz" : esc(T("ei ääntä"))}</option>`).join("");
  const rigs = ((S.config.aprsrx || {}).radios || []).filter(r => r.rig && r.rig.kind && r.rig.kind !== "none");
  $("bcFreqRig").innerHTML = rigs.map(r => `<option value="${esc(r.id)}">${esc(r.name || r.id)}</option>`).join("") || `<option value="">${esc(T("ei radiota, jolla on radion ohjaus"))}</option>`;
  $("bcFreq").value = b.freq || "off"; $("bcFreqMhz").value = b.freq_mhz || ""; $("bcFreqTone").value = String(b.freq_tone || 0);
  if (rigs.some(r => r.id === b.freq_rig)) $("bcFreqRig").value = b.freq_rig;
  bcFreqVis();
}
const bcFreqGet = () => ({freq: $("bcFreq").value, freq_mhz: $("bcFreqMhz").value.trim(), freq_tone: +$("bcFreqTone").value || 0, freq_rig: $("bcFreqRig").value});
$("bcFreq").addEventListener("change", bcFreqVis);
