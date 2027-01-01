// ---------- Koneiden viestejä, joita purkukirjasto ei tunne: sijaintiraportit, matkalentoraportti, GE:n moottoriraportit ja matkustajien avustuskoodit ----------
// Kentät on päätelty oikeista viesteistä (1/2027) ja tarkistettu laskemalla: kahden sijainnin väli ja aika antavat järkevän nopeuden, ja lämpötilat sopivat Mach-lukuun.
const TK_LB = .45359237;
const tkFuelLb = v => `${dec((v * TK_LB / 1000).toFixed(1))} t (${tkNum(v)} lb)`;
const tkDeg = (h, v) => { const n = v.includes(".") ? +v : +v / 100; return /[SW]/.test(h) ? -n : n; };          // "58.730" tai asteen sadasosina "5928"
const tkLatLon = p => `${dec(Math.abs(p.lat).toFixed(3))} ${p.lat < 0 ? "S" : "N"}, ${dec(Math.abs(p.lon).toFixed(3))} ${p.lon < 0 ? "W" : "E"}`;
// Air China (label 10): "POS011345,N58.730,E027.053,2213,  970931,36998,129752" = päivä ja aika, paikka, arvioitu saapuminen, tuntematon, korkeus (ft), polttoaine (lb)
// China Eastern (label 11): "POS⏎CAS 265,LAT N058.78,LON E027.31,ALT 39005,FOB 119982,UTC 133140,PD 58.71,WD -152,WS 79,TAT -58"
function tkAirPos(t) {
  t = String(t || "").trim(); let o = null;
  const a = t.match(/^POS\d\d(\d{4}), *([NS]) *(\d\d\.?\d{2,3}), *([EW]) *(\d{2,3}\.?\d{2,3}), *(\d{4}|-*), *([\d.-]*), *(\d{3,5}), *(\d{4,6}|-*)$/);
  const b = t.match(/^POS\s+CAS\s*(\d+|-+),LAT ([NS]) ?(\d+\.\d+),LON ([EW]) ?(\d+\.\d+),ALT\s*(\d+),FOB\s*(\d+|-+),UTC (\d{6}),PD\s*([\d.-]+),WD\s*(-?\d+|-+),WS\s*(\d+|-+),TAT\s*(- ?)?(\d+|-+)$/);
  if (a) { const at = tkMin(a[1]); if (at == null) return null; o = {lat: tkDeg(a[2], a[3]), lon: tkDeg(a[4], a[5]), alt: +a[8], at: at * 60, eta: tkMin(a[6]), fuel: +a[9] || 0, other: a[7] ? [["Unknown field", a[7]]] : []}; }
  else if (b) { const wd = parseInt(b[10], 10), ws = parseInt(b[11], 10), c = parseInt(b[13], 10);
    o = {lat: tkDeg(b[2], b[3]), lon: tkDeg(b[4], b[5]), alt: +b[6], at: b[8].slice(0, 2) * 3600 + b[8].slice(2, 4) * 60 + +b[8].slice(4), eta: null, cas: +b[1] || 0, fuel: +b[7] || 0, wind: isNaN(wd) || isNaN(ws) ? null : [(wd + 360) % 360, ws], temp: isNaN(c) ? null : b[12] ? -c : c, other: /\d/.test(b[9]) ? [["PD", b[9]]] : []}; }
  return o && Math.abs(o.lat) <= 90 && Math.abs(o.lon) <= 180 && o.alt <= 50000 && (o.lat || o.lon) ? o : null;
}
function tkAirPosText(t) {
  const o = tkAirPos(t); if (!o) return null;
  const alt = tkNum(o.alt) + " ft", eta = o.eta == null ? "" : tkClock(o.eta * 60);
  return {title: T("Sijaintiraportti"), sum: [eta && T("Arvioitu saapuminen") + " " + eta, alt, covHome() ? tkFar(o) : ""].filter(Boolean), eng: [], more: o.other,
    rows: [["Aika viestissä", tkClock(o.at)], ["Sijainti", tkLatLon(o)], ["Korkeus", alt], ["Arvioitu saapuminen", eta], ["Mittarinopeus", o.cas ? o.cas + " kt" : ""], ["Tuuli", o.wind ? `${o.wind[0]}° / ${o.wind[1]} kt` : ""],
      ["Lämpötila", o.temp == null ? "" : tkNum(o.temp) + " °C"], ["Polttoainetta jäljellä", o.fuel ? tkFuelLb(o.fuel) : ""]].filter(r => r[1]).map(r => [T(r[0]), r[1]])};
}
// Boeing 737:n moottoriraportit kolmessa muodossa. Ulkoilman ja anturin lämpötilan pitää sopia Mach-lukuun, muuten viestiä ei tulkita.
// 1) "CRZ…IME FHK 010113001788 -29.2-55.8 390070.781 602188⏎… 88.6 88.6 91.6 91.6642633 1093 1070 …": kenttien tunnuksista puuttuu ensimmäinen kirjain, lopussa paino (kg)
function tkEngCrz(t) {
  const a = t.match(/^\s*CRZ\d+([A-Z]{3}) +([A-Z]{3}) +\d{4}(\d{4})\d+ +(-?\d+\.\d) *(-?\d+\.\d) +(\d{5})(0\.\d{3})(?: (\d{5})\d)?\s/), e = a && t.match(/ (\d{2,3}\.\d) +(\d{2,3}\.\d) +(\d{2,3}\.\d) +(\d{2,3}\.\d) *(\d{3}) *(\d{3}) +(\d{3,4}) +(\d{3,4})(?= |$)/m); if (!e) return null;
  const full = c => { const l = Object.keys(tkPlaces.icao).filter(x => x.length === 4 && x.slice(1) === c); return l.length === 1 ? l[0] : ""; };
  return {ph: "CR", at: tkMin(a[3]), tat: +a[4], sat: +a[5], alt: +a[6], m: +a[7], gw: +a[8] || 0, n1: [+e[1], +e[2]], n2: [+e[3], +e[4]], egt: [+e[5], +e[6]], ff: [+e[7], +e[8]], from: full(a[1]), to: full(a[2])};
}
// 2) Kiinteät sarakkeet, puuttuva arvo on tyhjää: "00058|010127|1300|03|0602|241|-55|-29|2|781|3900|642|633" = laskuri, päivä, aika, vaihe (02 lentoonlähtö, 03 matkalento), paino (100 kg),
// mittarinopeus, ulkolämpötila, anturin lämpötila, ?, Mach, korkeus (10 ft), EGT 1 ja 2. Toinen rivi: kulutus, N1 ja N2 pareittain.
function tkEngCols(t) {
  const [h, g = ""] = t.split(/\r?\n/); if (!/^\d{11}([01]\d|2[0-3])[0-5]\d0\d[\d +-]{27}/.test(h)) return null;
  const c = (l, a, b) => { const x = l.slice(a, b).trim(); return /^[+-]?\d+$/.test(x) ? +x : null; }, two = (l, a, n, k) => { const x = [c(l, a, a + n), c(l, a + n, a + 2 * n)]; return x.includes(null) ? null : x.map(v => v / k); };
  return {ph: {2: "TO", 3: "CR"}[c(h, 15, 17)] || "", at: tkMin(h.slice(11, 15)), gw: (c(h, 17, 21) || 0) * 100, cas: c(h, 21, 24), sat: c(h, 24, 27), tat: c(h, 27, 30), m: (c(h, 31, 34) || 0) / 1000, alt: (c(h, 34, 38) || 0) * 10,
    egt: two(h, 38, 3, 1), ff: two(g, 0, 4, 1), n1: two(g, 16, 5, 100), n2: two(g, 36, 4, 10)};
}
// 3) "41102A6-FEYB737-800010127JX0066EDDFEFHK…⏎120217CR615038992244790-569-298N56567E019325…⏎08723087210916 0915619623…⏎23192322…": tunnus on koneen järjestelmästä, ja se voi olla entisen omistajan ajalta.
// Aika, vaihe, paino (10 kg), korkeus, mittarinopeus, Mach, ulko- ja anturilämpötila, paikka (asteet ja minuutit), N1, N2, EGT ja kulutus (paunaa tunnissa)
function tkEngB737(t) {
  const a = t.match(/^\s*\d{5}([A-Z0-9]{1,2}-?[A-Z0-9]{2,4})B7\d\d-[0-9A-Z]{3}\d{6}\S{6}([A-Z]{4})([A-Z]{4})\S*\s+(\d{4})\d\d([A-Z]{2})(\d{4})(\d{5})(\d{3})(\d{3})([-+ ]\d{3})([-+ ]\d{3})([NS])(\d\d)(\d{3})([EW])(\d{3})(\d{3})\S*\s+(\d{5})(\d{5})(\d{4})(\d{4})(\d{3})(\d{3})\d*\s+(\d{4})(\d{4})/); if (!a) return null;
  const min = (h, d, m) => (/[SW]/.test(h) ? -1 : 1) * (+d + m / 600), v = i => a[i].trim() * 1;
  return {tail: a[1], from: a[2], to: a[3], at: tkMin(a[4]), ph: a[5], gw: a[6] * 10, alt: +a[7], cas: +a[8], m: a[9] / 1000, sat: v(10) / 10, tat: v(11) / 10, pos: {lat: min(a[12], a[13], a[14]), lon: min(a[15], a[16], a[17])},
    n1: [a[18] / 100, a[19] / 100], n2: [a[20] / 10, a[21] / 10], egt: [+a[22], +a[23]], ff: [+a[24], +a[25]], lb: true};
}
function tkCruise(t, reg) {
  t = String(t || ""); const v = tkEngCrz(t) || tkEngCols(t) || tkEngB737(t);
  if (!v || v.at == null || v.sat == null || v.tat == null || !(v.m > .1 && v.m < 1) || Math.abs((v.sat + 273.15) * (1 + .2 * v.m * v.m) - 273.15 - v.tat) > 2 || !v.n1 || v.n1.some(x => x < 15 || x > 120)) return null;
  const f = (x, n, u) => dec(x.toFixed(n)) + " " + u, row = (c, x, g) => x && [T(TK_ENGINE[c]), g(x[0]), g(x[1])], ff = x => v.lb ? `${tkNum(Math.round(x * TK_LB))} kg/h (${tkNum(x)} lb/h)` : tkNum(x) + " kg/h", p = v.from && v.to, alt = v.alt ? tkNum(v.alt) + " ft" : "";
  return {title: T({TO: "Moottorien lentoonlähtöraportti", CR: "Moottorien matkalentoraportti"}[v.ph] || "Moottoriraportti"), maybe: true, sum: [p ? tkCity(v.from) + " → " + tkCity(v.to) : "", "N1 " + v.n1.map(x => dec(x.toFixed(1))).join(" / ") + " %", alt].filter(Boolean), more: [],
    rows: [["Tunnus viestissä", v.tail && v.tail.replace("-", "") !== String(reg || "").replace("-", "") ? v.tail : ""], ["Lähtöpaikka", p && tkPlace(v.from)], ["Määränpää", p && tkPlace(v.to)], ["Mittausaika", tkClock(v.at * 60)], ["Sijainti", v.pos ? tkLatLon(v.pos) : ""], ["Korkeus", alt],
      ["Mittarinopeus", v.cas ? v.cas + " kt" : ""], ["Mach-luku", dec(v.m.toFixed(3))], ["Ulkolämpötila", tkNum(v.sat) + " °C"], ["Lämpötila anturissa", tkNum(v.tat) + " °C"], ["Koneen paino", v.gw ? f(v.gw / 1000, 1, "t") : ""]].filter(r => r[1]).map(r => [T(r[0]), r[1]]),
    eng: [row("N1", v.n1, x => f(x, 1, "%")), row("N2", v.n2, x => f(x, 1, "%")), row("EGT", v.egt, x => f(x, 0, "°C")), row("FF", v.ff, ff)].filter(Boolean)};
}
// Airbus A350:n tilatiedot pakatusta viestistä (MA): "…/PRM;DS1,1,124300;PAALT,9020;PALAT,6.022387E+01;PALONG,…;PAFOB,7065;PAWS,…;PAFMSAWID,HK891;…;PAGWTFQMS,161665;:"
function tkPrm(t) {
  if (!/\/PRM;DS\d/.test(String(t || ""))) return null;
  const v = {}; for (const x of t.split(";")) { const m = x.match(/^PA([A-Z]+),([^,;]*)$/); if (m && !(m[1] in v)) v[m[1]] = m[2].trim(); }
  const n = k => v[k] === undefined || v[k] === "" || isNaN(v[k]) ? null : +v[k], d = t.match(/;DS\d+,\d+,(\d\d)(\d\d)(\d\d);/), lat = n("LAT"), lon = n("LONG"), dir = x => x == null ? null : Math.round((x + 360) % 360);
  const ok = lat != null && lon != null && Math.abs(lat) <= 90 && Math.abs(lon) <= 180 && (lat || lon);
  return {at: d ? d[1] * 3600 + d[2] * 60 + +d[3] : null, pos: ok ? {lat, lon} : null, alt: n("ALT"), hdg: dir(n("THDG")), mach: n("MN"), sat: n("SAT"), ws: n("WS"), wd: dir(n("WD")), fuel: n("FOB"), gw: n("GWTFQMS"), cg: n("CG"), next: v.FMSAWID || ""};
}
function tkPrmText(t) {
  const o = tkPrm(t); if (!o) return null;
  const alt = o.alt != null ? tkNum(Math.round(o.alt)) + " ft" : "", ton = x => x > 0 ? dec((x / 1000).toFixed(1)) + " t" : "", one = (x, k, u) => x == null ? "" : dec(x.toFixed(k)) + u;
  return {title: T("Sijaintiraportti"), sum: [alt, o.pos && covHome() ? tkFar(o.pos) : "", o.next ? "→ " + o.next : ""].filter(Boolean), eng: [], more: [],
    rows: [["Mittausaika", o.at == null ? "" : tkClock(o.at)], ["Sijainti", o.pos ? tkLatLon(o.pos) : ""], ["Korkeus", alt], ["Suunta", o.hdg == null ? "" : o.hdg + "°"], ["Mach-luku", one(o.mach, 3, "")], ["Seuraava reittipiste", o.next], ["Ulkolämpötila", one(o.sat, 0, " °C")],
      ["Tuuli", o.ws == null || o.wd == null ? "" : `${o.wd}° / ${Math.round(o.ws)} kt`], ["Polttoainetta jäljellä", ton(o.fuel)], ["Koneen paino", ton(o.gw)], ["Painopiste", one(o.cg, 1, " % MAC")]].filter(r => r[1]).map(r => [T(r[0]), r[1]])};
}
// REQPWI: ohjaajien tuulitietojen pyyntö reittipisteille, "/WQ340:IRBEX.VABER…" = lentopinnat ja pisteet
function tkWindReq(t) {
  const m = String(t || "").match(/^REQPWI\/(?:[^/]*\/)*?WQ([\d.]+):([A-Z0-9.]+)/); if (!m) return null;
  const p = m[2].split(".").filter(Boolean), fl = m[1].split(".").filter(Boolean).join(", ");
  return {sum: [T("lentopinta {n}", {n: fl}), T("reittipisteitä {n}", {n: p.length}) + (p.length > 1 ? `: ${p[0]} → ${p[p.length - 1]}` : "")], rows: [[T("Lentopinta"), fl]]};
}
// Boeing 787:n GEnx-moottorien raportti moottorivalmistajalle (osoite ILNGE7X): otsikossa kone, lento, reitti ja aika, riveillä L ja R moottorien sarjanumerot. Muita lukuja ei tunneta.
// Toisessa raportissa on venttiilien tiloja kahden sekunnin välein: RGLT (säätää) ja CLSD (kiinni). Toimii myös vajaasta viestistä, josta otsikko on kuultu.
function tkGenx(t) {
  t = String(t || ""); const valve = /(?:RGLT|CLSD){2}/.test(t), ge = /^\s*\/ILNGE7X\.</.test(t); if (!valve && !ge) return null;
  const h = t.match(/(?:^|[\n ])\.?[A-Z0-9]{1,2}-?[A-Z0-9]{2,5}([A-Z]{3}\d[0-9A-Z]{0,4}) +([A-Z]{4})([A-Z]{4}) *(?:\d{3}[A-Z]{2})?\d{6}([01]\d|2[0-3])([0-5]\d)([0-5]\d)(?!\d)/), s = k => (t.match(new RegExp("^" + k + "(\\d{6}) ", "m")) || [])[1] || "";
  const l = s("L"), r = s("R"), at = h ? tkClock(h[4] * 3600 + h[5] * 60 + +h[6]) : "", states = [["RGLT", "säätää"], ["CLSD", "kiinni"]].filter(x => t.includes(x[0])).map(x => `${x[0]} = ${T(x[1])}`).join(", ");
  return {title: T("Moottoriraportti"), maybe: true, sum: [h ? tkCity(h[2]) + " → " + tkCity(h[3]) : "", at, valve ? T("venttiilien tilat") : ""].filter(Boolean), more: [],
    rows: [["Lento", h && h[1]], ["Lähtöpaikka", h && tkPlace(h[2])], ["Määränpää", h && tkPlace(h[3])], ["Mittausaika", at], ["Vastaanottaja", ge ? "GE Aerospace (ILNGE7X)" : ""], ["Venttiilien tilat", valve ? states : ""]].filter(x => x[1]).map(x => [T(x[0]), x[1]]),
    eng: l || r ? [[T(TK_ENGINE.ESN), l, r]] : []};
}
// Matkustajien avustuskoodit (IATA) ja kenttäpalvelun sanat vapaassa tekstissä: "1 WCH S", "REQ AMBULIFT"
const TK_SSR = {WCHR: "pyörätuoliapu pitkille matkoille kentällä", WCHS: "pyörätuoliapu, ei kulje portaita", WCHC: "pyörätuoliapu koneen paikalle asti", UMNR: "yksin matkustava lapsi", BLND: "näkövammainen matkustaja", DEAF: "kuulovammainen matkustaja", STCR: "paaripotilas", AMBULIFT: "nostoauto liikuntarajoitteisille"};
function tkSsr(t) {
  const out = new Map(); for (const m of String(t || "").toUpperCase().matchAll(/(?:\b(\d{1,2}) ?X? ?)?\b(WCH ?[RSC]|UMNR|BLND|DEAF|STCR|AMBULIFT)\b/g)) { const k = m[2].replace(" ", ""); if (!out.has(k)) out.set(k, m[1] || ""); }
  return [...out].map(([k, n]) => [k, (n ? n + " × " : "") + T(TK_SSR[k])]);
}
const tkFree = t => String(t || "").split(/\r?\n/).slice(1).map(x => x.trim()).filter(x => x && !x.startsWith("/")).join(" · ");          // label 80: otsikkorivin ja /-kenttien jälkeen ohjaajien kirjoittama teksti
