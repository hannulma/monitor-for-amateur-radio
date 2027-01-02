// ---------------- GPS-häiriöt: merkit siitä, että satelliittipaikannus ei toimi lähialueella (Valvonta) ----------------
const GPS_ACC = {11: 3, 10: 10, 9: 30, 8: 93, 7: 185, 6: 556, 5: 926, 4: 1852, 3: 3704, 2: 7408, 1: 18520};          // NACp → paikan virhe enintään (m)
function gpsAcc(n) {
  const m = GPS_ACC[n]; if (!m) return T("ei tiedossa");
  return T("alle {d}", {d: m >= 1000 ? D(m / 1000, m < 10000 ? 1 : 0) : IMPERIAL() ? Math.round(m * 3.281).toLocaleString(LOC()) + " ft" : m + " m"});
}
const GW_LEVEL = {ok: ["ok", "Ei merkkejä häiriöistä viime tunnin aikana"], some: ["warn", "Yksittäisiä havaintoja viime tunnin aikana"], many: ["bad", "Useita havaintoja viime tunnin aikana: häiriö on mahdollinen"], none: ["muted", "Ei vielä tietoa"]};
let GW = null, gwAt = 0, gwBusy = false;
function gwWhat(e) {
  const off = s => Math.abs(s) >= 2 * 86400 ? T("{n} päivää", {n: Math.round(Math.abs(s) / 86400)}) : T("{n} h", {n: dec((Math.abs(s) / 3600).toFixed(Math.abs(s) < 36000 ? 1 : 0))});
  if (e.kind === "fault") return T("Koneen vikailmoitus: {x}", {x: (e.texts || []).join(", ")});
  if (e.kind === "clock") return T("Koneen kello on väärässä ({d})", {d: off(e.off)});
  if (e.kind === "jump") return T("Laivan paikka hyppäsi {d}", {d: D(e.jump)});
  if (e.src === "own") return e.kind === "lost" ? T("Sijainti katosi") : T("Signaali heikkeni {n} dB", {n: e.drop});
  return e.src === "sea" ? T("Laivan paikannus ei toimi") : T("Paikannuksen tarkkuus heikkeni ({d})", {d: gpsAcc(e.nacp)});
}
function gwRows(g) {
  const air = (S.config.adsb || {}).enabled, sea = (S.config.ais || {}).enabled, ms = (S.config.acars || {}).enabled;
  return [["Lentokoneet (ADS-B)", g.air ? T("{n} konetta, heikko tarkkuus {p}", {n: g.air, p: g.poor}) + (g.pct != null ? ` (${dec(g.pct)} %)` : "") : T(air ? "ei tietoa koneiden tarkkuudesta" : "taso ei ole käytössä")],
    ["Laivat (AIS)", g.sea ? T("{n} laivaa, paikannus poikki {p}", {n: g.sea, p: g.lost}) : T(sea ? "ei laivoja" : "taso ei ole käytössä")],
    ["Lentokoneiden viestit", ms || g.msgs ? T("{n} viestiä, vikailmoituksia {p} koneelta", {n: g.msgs, p: g.faults}) : T("ei käytössä")],
    ["Oma GPS", !g.own ? T("ei käytössä") : g.own_ok ? T("sijainti kunnossa") + (g.own_db ? ` · ${g.own_db} dB` : "") : T("ei sijaintia")]];
}
function renderGpsWatch() {
  const g = GW || (S && S.gpswatch); if (!g || !$("gwState")) return;
  const [c, t] = GW_LEVEL[g.level] || GW_LEVEL.none; gchip("gwChip", [[c, (c === "muted" ? "" : "● ") + T(t)]]);
  const r = gwRows(g).map(([a, b]) => `<tr><td class="muted">${esc(T(a))}</td><td>${esc(b)}</td></tr>`).join("");
  if ($("gwState").dataset.h !== r) { $("gwState").dataset.h = r; $("gwState").innerHTML = r; }
  const ev = (GW && GW.events) || [], h = ev.slice(0, 100).map(e => `<tr><td>${esc(fmtTime(e.t))}</td><td><b>${esc(e.src === "own" ? T("Oma GPS") : e.who)}</b></td><td>${esc(gwWhat(e))}${e.n > 1 ? ` <span class="muted">×${e.n}</span>` : ""}</td>`
    + `<td>${e.km != null ? esc(D(e.km) + " " + DIRS8()[Math.round(e.brg / 45) % 8]) : ""}</td></tr>`).join("");
  if ($("gwBody").dataset.h !== h) { $("gwBody").dataset.h = h; $("gwBody").innerHTML = h; } $("gwTbl").hidden = !ev.length;
  if (document.activeElement !== $("gwAlert")) $("gwAlert").checked = !!(S.config.gpswatch || {}).alert;
}
async function gwLoad() {
  if (gwBusy) return; gwBusy = true;
  try { const j = await (await fetchT("/api/gpswatch", 15000)).json(); if (j.ok) { GW = j; renderGpsWatch(); } } catch (e) { /* seuraava kierros */ } finally { gwAt = Date.now(); gwBusy = false; }
}
function gwTick() { renderGpsWatch(); if ($("gwState").offsetParent && Date.now() - gwAt > 15000) gwLoad(); }
$("gwAlert").onchange = async () => { const j = await saveCfg({gpswatch: {alert: $("gwAlert").checked}}); if (j.ok) S.config = j.config; else { $("gwAlert").checked = !$("gwAlert").checked; alert(j.error); } };
