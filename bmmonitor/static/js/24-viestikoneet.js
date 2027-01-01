// ---------- Lentokoneet kartalle viesteistä: sijaintiraportit ja VDL2-yhteydenavaukset ----------
// Kone kertoo paikkansa vain silloin tällöin, joten merkissä näkyy aina paikan ikä. ADS-B:llä kuuluva kone voittaa: se on tarkempi.
const MSG_POS_S = 1800;          // tätä vanhempaa paikkaa ei näytetä
const airInfo = hx => ACAIR.find(x => x.hex === String(hx || "").toUpperCase()) || {};
const gsName = id => { const g = ACGS.find(x => x.id === id); return g && g.apt ? tkPlace(g.apt) : ""; };
function msgPlanes(known) {          // koneet, joita ei ole listassa `known`, samassa muodossa kuin ADS-B-koneet; msg = true
  const c = adsbCfg(); if (!S.acars || !S.acars.enabled || c.msg_pos === false) return [];
  const home = covHome(), t0 = now(), trail = trailMin("planes") * 60, by = new Map();
  const has = new Set(known.flatMap(a => [(a.hex || "").toUpperCase(), (a.reg || "").toUpperCase()]).filter(Boolean));
  const add = (hx, reg, call, p, far) => {
    const k = hx || reg; if (!k || has.has(hx) || has.has(reg) || p.t < t0 - Math.max(MSG_POS_S, trail)) return;
    if (home && !far && kmFrom(home, p.lat, p.lon) > 600) return;          // VDL2 ja ACARS eivät kanna näin kauas: paikka on luettu väärin
    if (!by.has(k)) by.set(k, {hex: hx, reg: "", call: "", pts: []});
    const o = by.get(k); o.reg = o.reg || reg; o.call = o.call || call; o.pts.push(p);
  };
  for (const m of ACARS) {
    const l = tkState === 2 && !m.up && m.text && !m.link ? tkTrack(m) : null; if (l) { l.forEach(p => add(m.hex, m.reg, m.flight, {lat: p.lat, lon: p.lon, alt: p.alt, track: null, t: p.t}, m.kind === "HFDL")); continue; }
    const p = tkPos(m); if (p) add(m.hex, m.reg, m.flight, {...p, t: tkPosTime(m, p)}, m.kind === "HFDL");
  }
  for (const a of ACAIR) if (a.pt) add(a.hex, a.reg, a.flight, {lat: a.lat, lon: a.lon, alt: a.alt, t: a.pt, rough: true}, false);
  const out = [];
  for (const o of by.values()) {
    o.pts.sort((a, b) => b.t - a.t);
    let p = o.pts[0]; if (p.t < t0 - MSG_POS_S) continue;
    if (p.rough) p = o.pts.find(x => !x.rough && p.t - x.t < 600) || p;          // yhteydenavauksen paikka on 0,1 asteen tarkkuudella
    const inf = airInfo(o.hex), gnd = !!inf.gnd && inf.t >= p.t - 60, alt = p.alt != null && !isNaN(p.alt) ? Math.round(p.alt * 0.3048) : null;
    if (gnd ? c.hide_ground !== false || c.alt === "gt6000" : (c.alt === "lt3000" && !(alt < 3000)) || (c.alt === "lt1000" && !(alt < 1000)) || (c.alt === "gt6000" && !(alt > 6000))) continue;
    const old = o.pts.find(x => !x.rough && !p.rough && x.t < p.t && kmFrom([x.lat, x.lon], p.lat, p.lon) > 3), track = p.track != null ? Math.round(p.track) : old ? msgBearing(old, p) : null;
    out.push({msg: true, rf: true, hex: (o.hex || o.reg).toLowerCase(), icao: o.hex, reg: o.reg, call: o.call || inf.flight || "", kind: track != null ? "jet" : "other", lat: p.lat, lon: p.lon, rough: !!p.rough,
      alt_m: alt, fl: p.alt != null ? Math.round(p.alt / 100) : null, ground: gnd, track, ts: p.t, km: home ? kmFrom(home, p.lat, p.lon) : null, brg: home ? msgBearing({lat: home[0], lon: home[1]}, p) : null,
      trail: trail ? o.pts.filter(x => !x.rough && x.t < p.t && x.t >= t0 - trail).reverse().map(x => [x.lat, x.lon]) : null});
  }
  return out;
}
const msgPlanesText = n => T(n === 1 ? "1 kone kartalla viestien perusteella (ACARS/VDL2)." : "{n} konetta kartalla viestien perusteella (ACARS/VDL2).", {n});
function msgBearing(a, b) {
  const r = Math.PI / 180, d = (b.lon - a.lon) * r, y = Math.sin(d) * Math.cos(b.lat * r), x = Math.cos(a.lat * r) * Math.sin(b.lat * r) - Math.sin(a.lat * r) * Math.cos(b.lat * r) * Math.cos(d);
  return Math.round((Math.atan2(y, x) / r + 360) % 360);
}
function msgPopup(a) {          // kartan kortti koneelle, jonka paikka on viestistä
  const id = a.call || a.reg || a.icao, inf = airInfo(a.icao), tile = (t, v, sub) => `<div><small>${esc(T(t))}</small><b>${esc(v || "–")}</b>${sub ? `<small>${esc(sub)}</small>` : ""}</div>`;
  const rows = [["Etäisyys kotoa", a.km != null ? (a.rough ? "≈ " : "") + D(a.km, a.km < 10 && !a.rough ? 1 : 0) + " · " + DIRS8()[Math.round(a.brg / 45) % 8] : ""], ["Lähtöpaikka", inf.dep ? tkPlace(inf.dep) : ""], ["Määränpää", inf.dst ? tkPlace(inf.dst) : ""],
    ["Maa-asema", gsName(inf.gs)], ["ICAO-tunnus", a.icao]].filter(r => r[1]);
  return `<div class="accard"><div class="h">${acSvg(a.kind, adsbColor(a), 24)}<div><b>${esc(id)}</b><br><span class="muted">${esc(a.reg !== id ? a.reg : "")}</span></div></div>`
    + `<div class="tiles" style="grid-template-columns:1fr 1fr">${tile("Korkeus", adsbAlt(a), a.ground || a.fl == null ? "" : "FL" + String(Math.max(0, a.fl)).padStart(3, "0"))}${tile("Paikka kuultu", heardAgo(a.ts), fmtTime(a.ts))}</div>`
    + `<table>${rows.map(r => `<tr><td class="muted">${esc(T(r[0]))}</td><td>${esc(r[1])}</td></tr>`).join("")}</table>`
    + `<div class="hint">${esc(a.rough ? T("Paikka on koneen yhteydenavauksesta maa-asemaan, tarkkuus noin {d}.", {d: D(10, 0)}) : T("Paikka on koneen lähettämästä viestistä. Kone on voinut liikkua sen jälkeen."))}</div>`
    + acarsFor({hex: a.icao, reg: a.reg}).map(m => `<div class="acmsg"><span class="muted">${esc(fmtTime(m.t))} · ${esc(m.kind)} ${esc(m.label)}</span> ${esc(tkShort(m).slice(0, 160))}</div>`).join("") + "</div>";
}
function msgGround() {          // kuullut maa-asemat viestien tilariville: kentän nimi, etäisyys ja milloin viimeksi kuultu
  const home = covHome(), by = new Map(); let rest = 0;
  for (const g of ACGS) { if (!g.apt) { rest++; continue; } if (!by.has(g.apt)) by.set(g.apt, g); }
  if (!by.size && !rest) return "";
  const l = [...by.values()].slice(0, 8).map(g => tkPlace(g.apt) + (home && g.lat != null ? " " + D(kmFrom(home, g.lat, g.lon), 0) : "") + aisAge(g.t));
  if (rest) l.push(T(rest === 1 ? "1 ilman nimeä" : "{n} ilman nimeä", {n: rest}));
  return T("Kuullut maa-asemat: {l}", {l: l.join(" · ")});
}
