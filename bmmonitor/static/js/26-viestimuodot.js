// ---------- Koneiden viestejä, joita purkukirjasto ei tunne: sijaintiraportit, matkalentoraportti, GE:n moottoriraportit ja matkustajien avustuskoodit ----------
// Kentät on päätelty oikeista viesteistä (1/2027) ja tarkistettu laskemalla: kahden sijainnin väli ja aika antavat järkevän nopeuden, ja lämpötilat sopivat Mach-lukuun.
const TK_LB = .45359237;
const tkFuelLb = v => `${dec((v * TK_LB / 1000).toFixed(1))} t (${tkNum(v)} lb)`;
const tkDeg = (h, v) => { const n = v.includes(".") ? +v : +v / 100; return /[SW]/.test(h) ? -n : n; };          // "58.730" tai asteen sadasosina "5928"
const tkLatLon = p => `${dec(Math.abs(p.lat).toFixed(3))} ${p.lat < 0 ? "S" : "N"}, ${dec(Math.abs(p.lon).toFixed(3))} ${p.lon < 0 ? "W" : "E"}`;
// Air China (label 10): "POS011345,N58.730,E027.053,2213,  970931,36998,129752" = päivä ja aika, paikka, arvioitu saapuminen, tuntematon, korkeus (ft), polttoaine (lb)
// China Eastern (label 11): "POS⏎CAS 265,LAT N058.78,LON E027.31,ALT 39005,FOB 119982,UTC 133140,PD 58.71,WD -152,WS 79,TAT -58"
// Air Chinan toinen muoto: "POS012015, N 5950,E 2550,---,280,20515,  65,35000, 480,-286,-574,7" = …, arvioitu saapuminen, mittarinopeus, tuulen suunta (asteen sadasosina) ja nopeus, korkeus, polttoaine (100 kg),
// lämpötila anturissa ja ulkona (0,1 °C), tuntematon. Merkitys varmistui: tuuli ja lämpötila ovat samat kuin koneen säähavainnossa kahta minuuttia myöhemmin, ja nopeus, korkeus ja lämpötilat antavat saman Mach-luvun.
function tkMach(cas, alt) {          // Mach-luku mittarinopeudesta (kt) ja korkeudesta (ft), standardi-ilmakehä
  const p = alt < 36089 ? Math.pow(1 - 6.87559e-6 * alt, 5.25588) : .22336 * Math.exp((36089 - alt) / 20806), q = Math.pow(1 + .2 * (cas / 661.47) ** 2, 3.5) - 1;
  return Math.sqrt(5 * (Math.pow(q / p + 1, 2 / 7) - 1));
}
function tkAirPosCas(t) {
  const a = t.match(/^POS\d\d(\d{4}), *([NS]) *(\d{4}), *([EW]) *(\d{4,5}), *(\d{4}|-+), *(\d{2,3}), *(\d{1,5}|-+), *(\d{1,3}|-+), *(\d{3,5}), *(\d{1,4}|-+), *(-?\d{1,3}), *(-?\d{1,3}), *([^,]*)$/), at = a && tkMin(a[1]); if (at == null) return null;
  const [, , ns, lat, ew, lon, eta, cas, wd, ws, alt, fob, t1, t2, x] = a, tat = t1 / 10, sat = t2 / 10, mach = tkMach(+cas, +alt);
  if (Math.abs((sat + 273.15) * (1 + .2 * mach * mach) - 273.15 - tat) > 3) return null;
  return {lat: tkDeg(ns, lat), lon: tkDeg(ew, lon), alt: +alt, at: at * 60, eta: tkMin(eta), cas: +cas, wind: isNaN(wd) || isNaN(ws) || wd > 36000 ? null : [Math.round(wd / 100) % 360, +ws], tat, sat, kg: (+fob || 0) * 100, other: x ? [["Unknown field", x]] : [], likely: true};
}
function tkAirPos(t) {
  t = String(t || "").trim(); let o = tkAirPosCas(t) || tkAirPosMore(t);
  const a = t.match(/^POS\d\d(\d{4}), *([NS]) *(\d\d\.?\d{2,3}), *([EW]) *(\d{2,3}\.?\d{2,3}), *(\d{4}|-*), *([\d.-]*), *(\d{3,5}), *(\d{4,6}|-*)$/);
  const b = t.match(/^POS\s+CAS\s*(\d+|-+),LAT ([NS]) ?(\d+\.\d+),LON ([EW]) ?(\d+\.\d+),ALT\s*(\d+),FOB\s*(\d+|-+),UTC (\d{6}),PD\s*([\d.-]+),WD\s*(-?\d+(?:\.\d+)?|-+),WS\s*(\d+(?:\.\d+)?|-+),TAT\s*(- ?)?(\d+(?:\.\d+)?|-+)$/);
  if (a) { const at = tkMin(a[1]); if (at == null) return null; o = {lat: tkDeg(a[2], a[3]), lon: tkDeg(a[4], a[5]), alt: +a[8], at: at * 60, eta: tkMin(a[6]), fuel: +a[9] || 0, other: a[7] ? [["Unknown field", a[7]]] : []}; }
  else if (b) { const wd = Math.round(parseFloat(b[10])), ws = Math.round(parseFloat(b[11])), c = parseFloat(b[13]);
    o = {lat: tkDeg(b[2], b[3]), lon: tkDeg(b[4], b[5]), alt: +b[6], at: b[8].slice(0, 2) * 3600 + b[8].slice(2, 4) * 60 + +b[8].slice(4), eta: null, cas: +b[1] || 0, fuel: +b[7] || 0, wind: isNaN(wd) || isNaN(ws) ? null : [(wd + 360) % 360, ws], temp: isNaN(c) ? null : b[12] ? -c : c, other: /\d/.test(b[9]) ? [["PD", b[9]]] : []}; }
  o = o || tkAirPos14(t);
  return o && Math.abs(o.lat) <= 90 && Math.abs(o.lon) <= 180 && o.alt <= 50000 && (o.lat || o.lon) ? o : null;
}
// Label 14, Beijing Capital: "POS⏎01JAN,1624,257,37998,N 59.017,E 26.094,20255,  74,209" = päivä, aika, mittarinopeus, korkeus, paikka, tuulen suunta (asteen sadasosina) ja nopeus, polttoaine (100 kg)
// Label 14, Shenzhen: "POS⏎UTC 163116,DEP ZGSZ,DES EGLL,N 59114E 26423,CAS 259,WD 20431,WS   73,GS   411,ALT 37998,FOB 233,FF1 02574,FF2 02647,TAS ----"
// Kenttien merkitys varmistui vertaamalla: kaksi eri yhtiön konetta samalla alueella seitsemän minuutin välein antoi saman tuulen (203°/74 kt ja 204°/73 kt). Jälkimmäisen paikka voi olla
// asteina (59,114) tai asteina ja minuutteina (59° 11,4'), joten se näytetään pyöristettynä eikä konetta viedä kartalle.
function tkAirPos14(t) {
  const n = x => { const v = parseFloat(x); return isNaN(v) ? null : v; }, wind = (d, s) => n(d) == null || n(s) == null || n(d) > 36000 ? null : [Math.round(n(d) / 100) % 360, n(s)];
  const a = t.match(/^POS\s+\d\d[A-Z]{3},(\d{4}),\s*(\d+|-+),\s*(\d+),([NS]) *(\d+\.\d+),([EW]) *(\d+\.\d+),\s*(\d+|-+),\s*(\d+|-+),\s*(\d+|-+)$/);
  if (a) { const at = tkMin(a[1]); return at == null ? null : {lat: tkDeg(a[4], a[5]), lon: tkDeg(a[6], a[7]), alt: +a[3], at: at * 60, eta: null, cas: n(a[2]), wind: wind(a[8], a[9]), kg: (n(a[10]) || 0) * 100, other: [], likely: true}; }
  const g = k => (t.match(new RegExp("(?:^|[,\\s])" + k + " *(\\d+)(?=,|$)")) || [])[1], p = t.match(/,([NS]) *(\d\d)(\d{3}) *([EW]) *(\d{2,3})(\d{3}),/), u = t.match(/^POS\s+UTC ([01]\d|2[0-3])([0-5]\d)([0-5]\d),/), r = t.match(/,DEP ([A-Z]{4}),DES ([A-Z]{4}),/);
  if (!p || !u || !g("ALT")) return null;
  return {lat: tkDeg(p[1], p[2] + "." + p[3]), lon: tkDeg(p[4], p[5] + "." + p[6]), alt: +g("ALT"), at: u[1] * 3600 + u[2] * 60 + +u[3], eta: null, cas: +g("CAS") || 0, gs: +g("GS") || 0, wind: wind(g("WD"), g("WS")), kg: (+g("FOB") || 0) * 100,
    ff: [+g("FF1") || 0, +g("FF2") || 0], from: r ? r[1] : "", to: r ? r[2] : "", other: [], likely: true, rough: true};
}
function tkAirPosText(t, m) {
  const o = tkAirPos(t); if (!o) return null;
  const off = m ? tkClockOff(m) : null, alt = tkNum(o.alt) + " ft", eta = o.left ? tkClock((m && m.t ? m.t % 86400 : o.at) + o.left) : o.eta == null ? "" : tkClock(o.eta * 60);          // "lentoaikaa jäljellä" lasketaan vastaanotosta, koska koneen kello voi olla väärässä
  const late = m && m.t && off == null ? tkLate(m, o) : "", two = o.ff && o.ff[0] && o.ff[1], km = covHome() && !o.rough ? tkFar(o) : "", where = o.rough ? `≈ ${dec(Math.abs(o.lat).toFixed(1))} ${o.lat < 0 ? "S" : "N"}, ${dec(Math.abs(o.lon).toFixed(1))} ${o.lon < 0 ? "W" : "E"}` : tkLatLon(o);
  return {title: T("Sijaintiraportti"), maybe: !!o.likely, sum: [o.from ? tkCity(o.from) + " → " + tkCity(o.to) : "", late, eta && T("Arvioitu saapuminen") + " " + eta, alt, km, off == null ? "" : T("koneen kello väärässä")].filter(Boolean), more: o.other,
    eng: two ? [[T(TK_ENGINE.FF), ...o.ff.map(x => tkNum(x) + " kg/h")]] : [],
    rows: [...(off == null ? [] : [tkOffRow(off)]), ...[["Aika viestissä", o.at == null || off != null ? "" : tkClock(o.at)], ["Lähtöpaikka", o.from && tkPlace(o.from)], ["Määränpää", o.to && tkPlace(o.to)], ["Sijainti", where], ["Korkeus", alt], ["Arvioitu saapuminen", eta], ["Edellinen reittipiste", o.past], ["Seuraava reittipiste", o.next], ["Mittarinopeus", o.cas ? o.cas + " kt" : ""], ["Mach-luku", o.mach && !o.cas ? dec(String(o.mach)) : ""], ["Maanopeus", o.gs ? o.gs + " kt" : ""], ["Tuuli", o.wind ? `${o.wind[0]}° / ${o.wind[1]} kt` : o.wkt ? o.wkt + " kt" : ""],
      ["Lämpötila", o.temp == null ? "" : tkNum(o.temp) + " °C"], ["Ulkolämpötila", o.sat == null ? "" : tkNum(+o.sat.toFixed(1)) + " °C"], ["Lämpötila anturissa", o.tat == null ? "" : tkNum(o.tat) + " °C"], ["Polttoainetta jäljellä", o.fuel ? tkFuelLb(o.fuel) : o.kg ? dec((o.kg / 1000).toFixed(1)) + " t" : ""]].filter(r => r[1]).map(r => [T(r[0]), r[1]])]};
}
// Boeing 737:n moottoriraportit kolmessa muodossa. Ulkoilman ja anturin lämpötilan pitää sopia Mach-lukuun, muuten viestiä ei tulkita.
// 0) "TKO000058 6473197FHK GKK 010116131438   7.3   2.5  16980.294 68456⏎85006TOFFA02 …": sama muoto lentoonlähdöstä. Laite katkaisee rivin 69 merkin jälkeen, joten rivit yhdistetään ensin.
// 1) "CRZ…IME FHK 010113001788 -29.2-55.8 390070.781 602188⏎… 88.6 88.6 91.6 91.6642633 1093 1070 …": kenttien tunnuksista puuttuu ensimmäinen kirjain, lopussa paino (kg)
function tkEngCrz(t) {
  t = t.replace(/\r?\n/g, "");
  const a = t.match(/^\s*(?:CRZ|TKO)(?:[A-Z]{2} ?[A-Z]{3})?[\d ]{6,20}([A-Z]{3}(?= )|[A-Z]{4}) *([A-Z]{3,4}) *\d{4}(\d{4})\d+ +(-?\d+\.\d) *(-?\d+\.\d) *([ \d]{5})(0\.\d{3})(?: +(\d{5})(?=[\dA-Z]))?/), e = a && t.match(/ (\d{2,3}\.\d) +(\d{2,3}\.\d) +(\d{2,3}\.\d) +(\d{2,3}\.\d) *(\d{3}) *(\d{3}) +(\d{3,4}) +(\d{3,4})(?= |$)/m); if (!e) return null;
  const full = c => { if (tkPlaces.icao[c]) return c; const l = Object.keys(tkPlaces.icao).filter(x => x.length === 4 && x.slice(1) === c), eu = l.filter(x => /^[EL]/.test(x)); return l.length === 1 ? l[0] : eu.length === 1 ? eu[0] : ""; };          // useasta vaihtoehdosta Euroopan kenttä: B737:n lennot
  return {ph: /^\s*TKO/.test(t) ? "TO" : "CR", at: tkMin(a[3]), tat: +a[4], sat: +a[5], alt: +a[6], m: +a[7], gw: +a[8] || 0, n1: [+e[1], +e[2]], n2: [+e[3], +e[4]], egt: [+e[5], +e[6]], ff: [+e[7], +e[8]], from: full(a[1]), to: full(a[2])};
}
// 2) Kiinteät sarakkeet, puuttuva arvo on tyhjää: "00058|010127|1300|03|0602|241|-55|-29|2|781|3900|642|633" = laskuri, päivä, aika, vaihe (02 lentoonlähtö, 03 matkalento), paino (100 kg),
// mittarinopeus, ulkolämpötila, anturin lämpötila, ?, Mach, korkeus (10 ft), EGT 1 ja 2. Toinen rivi: kulutus, N1 ja N2 pareittain.
function tkEngCols(t) {
  const [h, g = ""] = t.split(/\r?\n/); if (!/^\d{11}([01]\d|2[0-3])[0-5]\d0\d[\d +-]{27}/.test(h)) return null;
  const c = (l, a, b) => { const x = l.slice(a, b).trim(); return /^[+-]?\d+$/.test(x) ? +x : null; }, two = (l, a, n, k) => { const x = [c(l, a, a + n), c(l, a + n, a + 2 * n)]; return x.includes(null) ? null : x.map(v => v / k); };
  const to = c(h, 15, 17) === 2;          // lentoonlähdössä paino, mittarinopeus ja ulkolämpötila puuttuvat: lämpötilan paikalla on 0, vaikka saman lennon TKO-raportissa oli 2,5 °C
  return {ph: to ? "TO" : c(h, 15, 17) === 3 ? "CR" : "", at: tkMin(h.slice(11, 15)), gw: (c(h, 17, 21) || 0) * 100, cas: c(h, 21, 24), sat: to && c(h, 21, 24) == null ? null : c(h, 24, 27), tat: c(h, 27, 30), m: (c(h, 31, 34) || 0) / 1000, alt: (c(h, 34, 38) || 0) * 10,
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
// 4) "TKO106X-XXXX010110200025N03003500320480029000000900090009400941720710120130310030806565…" lentoonlähdön jälkeen, yhtenä rivinä: raportin numero, tunnus (voi olla entisen omistajan ajalta), päivä, aika, anturin ja ulkoilman
// lämpötila (0,1 °C), korkeus, Mach, paino (10 kg), painopiste, N1, N2, EGT, kaksi tuntematonta lukua ja kulutus (kg/h). Lämpötilat sopivat Mach-lukuun 0,1 asteen tarkkuudella, ja kulutus on samalla suoralla kuin muodossa 0.
function tkEngTko(t) {
  const a = t.match(/^TKO\d{3}([A-Z0-9]{1,2}-(?:[A-Z]{3,4}|\d{4}|\d{3}[A-Z]))([01]\d[0-3]\d)((?:[01]\d|2[0-3])[0-5]\d)([N\d]\d{3})([N\d]\d{3})(\d{5})(\d{3})(\d{4})\d{7}(\d{4})(\d{4})(\d{4})(\d{4})(\d{3})(\d{3})\d{6}(\d{4})(\d{4})/); if (!a) return null;
  const c = x => (x[0] === "N" ? -x.slice(1) : +x) / 10;
  return {ph: "TO", tail: a[1], at: tkMin(a[3]), tat: c(a[4]), sat: c(a[5]), alt: +a[6], m: a[7] / 1000, gw: a[8] * 10, n1: [a[9] / 10, a[10] / 10], n2: [a[11] / 10, a[12] / 10], egt: [+a[13], +a[14]], ff: [+a[15], +a[16]]};
}
function tkCruise(t, reg) {
  t = String(t || ""); const v = tkEngCrz(t) || tkEngCols(t) || tkEngB737(t) || tkEngTko(t) || tkEngTc(t) || tkEngVal(t);
  if (!v || v.at == null || v.tat == null || !(v.m > .1 && v.m < 1) || !v.n1 || v.n1.some(x => x < 15 || x > 120)) return null;
  if (v.sat == null ? v.ph !== "TO" || Math.abs(v.tat) > 60 || Math.abs(v.n1[0] - v.n1[1]) > 5 || !v.egt || v.egt.some(x => x < 400 || x > 1100) : Math.abs((v.sat + 273.15) * (1 + .2 * v.m * v.m) - 273.15 - v.tat) > 2) return null;
  const f = (x, n, u) => dec(x.toFixed(n)) + " " + u, row = (c, x, g) => x && [T(TK_ENGINE[c]), g(x[0]), g(x[1])], ff = x => v.lb ? `${tkNum(Math.round(x * TK_LB))} kg/h (${tkNum(x)} lb/h)` : tkNum(x) + " kg/h", p = v.from && v.to, alt = v.alt ? tkNum(v.alt) + " ft" : "";
  return {title: T({TO: "Moottorien lentoonlähtöraportti", CR: "Moottorien matkalentoraportti"}[v.ph] || "Moottoriraportti"), maybe: true, sum: [p ? tkCity(v.from) + " → " + tkCity(v.to) : "", "N1 " + v.n1.map(x => dec(x.toFixed(1))).join(" / ") + " %", alt].filter(Boolean), more: [],
    rows: [["Tunnus viestissä", v.tail && v.tail.replace("-", "") !== String(reg || "").replace("-", "") ? v.tail : ""], ["Lähtöpaikka", p && tkPlace(v.from)], ["Määränpää", p && tkPlace(v.to)], ["Mittausaika", tkClock(v.at * 60)], ["Sijainti", v.pos ? tkLatLon(v.pos) : ""], ["Korkeus", alt],
      ["Mittarinopeus", v.cas ? v.cas + " kt" : ""], ["Mach-luku", dec(v.m.toFixed(3))], ["Ulkolämpötila", v.sat == null ? "" : tkNum(v.sat) + " °C"], ["Lämpötila anturissa", tkNum(v.tat) + " °C"], ["Koneen paino", v.gw ? f(v.gw / 1000, 1, "t") : ""]].filter(r => r[1]).map(r => [T(r[0]), r[1]]),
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
  if (o.next === "X") return {title: T("Sijaintiraportti"), sum: [T("ei tietoja")], eng: [], more: [], rows: []};          // kaikki kentät X: kone ei saanut mittauksia mukaan
  const alt = o.alt != null ? tkNum(Math.round(o.alt)) + " ft" : "", ton = x => x > 0 ? dec((x / 1000).toFixed(1)) + " t" : "", one = (x, k, u) => x == null ? "" : dec(x.toFixed(k)) + u;
  return {title: T("Sijaintiraportti"), sum: [alt, o.pos && covHome() ? tkFar(o.pos) : "", o.next ? "→ " + o.next : ""].filter(Boolean), eng: [], more: [],
    rows: [["Mittausaika", o.at == null ? "" : tkClock(o.at)], ["Sijainti", o.pos ? tkLatLon(o.pos) : ""], ["Korkeus", alt], ["Suunta", o.hdg == null ? "" : o.hdg + "°"], ["Mach-luku", one(o.mach, 3, "")], ["Seuraava reittipiste", o.next], ["Ulkolämpötila", one(o.sat, 0, " °C")],
      ["Tuuli", o.ws == null || o.wd == null ? "" : `${o.wd}° / ${Math.round(o.ws)} kt`], ["Polttoainetta jäljellä", ton(o.fuel)], ["Koneen paino", ton(o.gw)], ["Painopiste", one(o.cg, 1, " % MAC")]].filter(r => r[1]).map(r => [T(r[0]), r[1]])};
}
// REQPWI: ohjaajien tuulitietojen pyyntö reittipisteille, "/WQ340:IRBEX.VABER…" = lentopinnat ja pisteet
function tkWindReq(t) {
  const s = String(t || ""), m = s.match(/^REQPWI\/(?:[^/]*\/)*?WQ([\d.]+):([A-Z0-9.]+)/), only = !m && s.match(/^REQPWI\/(?:TS\d{6},\d{6}\/)?WQ(\d{3}(?:\.\d{3})*)[0-9A-F]{4}$/);          // ilman pisteitä: lopussa tarkiste
  if (only) { const fl = only[1].split(".").join(", "); return {sum: [T("lentopinta {n}", {n: fl})], rows: [[T("Lentopinta"), fl]]}; } if (!m) return null;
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
// Boeing 737 MAX (LOT, 1/2027): paikkaluettelo, rivi kolmen minuutin välein: "N6036.4,E02419.5,171607,38986,-58.5,200,045,ER,00000,0," = paikka (asteet ja minuutit), päivä, tunti ja minuutti, korkeus (ft),
// lämpötila, tuuli. Päivä voi olla väärä (koneen kello), joten kellonaikaa verrataan vastaanottohetkeen. Alku jää usein kuulematta, mutta jokainen rivi kertoo paikan yksinkin.
function tkTrack(m) {
  const out = []; for (const x of String(m.text || "").matchAll(/^([NS])(\d\d)([0-5]\d\.\d),([EW])(\d{3})([0-5]\d\.\d),\d\d([01]\d|2[0-3])([0-5]\d),(\d{3,5}),(-?\d{1,2}\.\d),(\d{3}),(\d{3}),/gm)) {
    const min = (h, d, v) => (/[SW]/.test(h) ? -1 : 1) * (+d + v / 60), s = x[7] * 3600 + x[8] * 60; let ago = (((m.t - s) % 86400) + 86400) % 86400; if (ago > 86100) ago -= 86400;
    if (ago > 7200) return null; out.push({lat: min(x[1], x[2], x[3]), lon: min(x[4], x[5], x[6]), alt: +x[9], t: m.t - ago, at: s, sat: +x[10], wind: [x[11] % 360, +x[12]]});
  }
  return out.length ? out.sort((a, b) => a.t - b.t) : null;
}
function tkTrackText(m) {
  const l = tkTrack(m); if (!l) return null; const o = l[l.length - 1], alt = tkNum(o.alt) + " ft";
  return {title: T("Sijaintiraportti"), sum: [tkClock(o.at), alt, covHome() ? tkFar(o) : ""].filter(Boolean), eng: [], more: [],
    rows: [["Aika viestissä", tkClock(o.at)], ["Sijainti", tkLatLon(o)], ["Korkeus", alt], ["Tuuli", `${o.wind[0]}° / ${o.wind[1]} kt`], ["Ulkolämpötila", tkNum(o.sat) + " °C"]].map(r => [T(r[0]), r[1]]).concat(l.length > 1 ? [[T("Paikkoja viestissä"), `${l.length} (${tkClock(l[0].at)}–${tkClock(o.at)})`]] : [])};
}
// Airbusin huoltojärjestelmän vika: ".1/FLR/FR4608171648  34363106ATC1   1,ATC2,,,,,,MMR1X2(40RT1X2)/ATC1(1SH1),HARD" = koneen kellon päivä ja aika, ATA-numero, vian huomannut laite,
// muut huomanneet, epäilty laite ja pysyvyys. Koneen päivämäärä voi olla 1024 viikkoa edellä (GPS-viikkolaskuri), joten siitä näytetään vain kellonaika.
const TK_LRU = [[/^GPS ANTENNA/, "GPS-antenni"], [/^MMR|^MULTI-MODE RECEIVER/, "GPS- ja ILS-vastaanotin"], [/^ATC\d/, "transponderi"], [/^ICE DET/, "jäänilmaisin"]];
const tkLru = x => { const f = TK_LRU.find(l => l[0].test(x)); return f ? T(f[1]) : ""; };
// Ohjaamon varoitustekstit (ECAM): "MAINTENANCE STATUS EEC 2B" ei ole varoitus ohjaajille vaan huoltotieto
function tkEcam(t) {
  const m = t.match(/^(?:MAINTENANCE STATUS (.+)|NAV GPS (\d) FAULT|NAV ADS-B RPTG (\d) FAULT)$/); if (!m) return null;
  return m[1] ? {info: true, text: T("huoltotarve: {n}", {n: m[1]})} : m[2] ? {text: T("GPS-vastaanotin {n} ei toimi", {n: m[2]})} : {text: T(m[3] === "1" ? "ADS-B-lähetys 1 ei toimi" : "ADS-B-lähetys 2 ei toimi")};
}
function tkFlr(t) {
  const m = String(t || "").match(/(?:^|\/)FLR\/FR\d{6}([01]\d|2[0-3])([0-5]\d) +(\d\d)(\d\d)(\d\d)\d\d([A-Z0-9][A-Z0-9 /()-]{6})(?:X?\d)?,([A-Z0-9 ,/()-]*),([A-Z0-9][^,]{2,80}),(HARD|INTERMITTENT)\b/); if (!m) return null;
  const sys = +m[3] >= 70 && +m[3] <= 80 ? "Moottorit" : TK_ATA[+m[3]], at = tkClock(m[1] * 3600 + m[2] * 60), who = [m[6].trim(), ...m[7].split(",").map(x => x.trim())].filter(Boolean).join(", "), dev = m[8].replace(/ *\/ */g, " / ").replace(/\d( \/ \d)+/g, x => x.replace(/ /g, "")).trim(), lru = tkLru(dev);
  return {title: T("Vikailmoitus"), sum: [sys ? T(sys) : "ATA " + m[3], lru ? `${lru} (${dev.split("(")[0]})` : dev, at], eng: [], more: [],
    rows: [["Järjestelmä", (sys ? T(sys) + " " : "") + `(ATA ${m[3]}-${m[4]}-${m[5]})`], ["Epäilty laite", dev + (lru ? " · " + lru : "")], ["Vian huomasi", who], ["Vian laatu", T(m[9] === "HARD" ? "pysyvä" : "ajoittainen")], ["Vika havaittu", at]].map(r => [T(r[0]), r[1]])};
}
// Koneen vastaus maa-aseman lähettämään tietoon: "RESREQ/AK,1158AF6", "RESPWI/AC,085/TS160724,…", "RESPWI/RJ,…": AK = vastaanotettu, AC = hyväksytty, RJ = hylätty
const TK_RES = {AK: "vastaanotettu", AC: "hyväksytty", RJ: "hylätty"}, TK_RES_OF = {REQ: "Pyyntö", PWI: "Tuulitiedot reitille", FPN: "Lentosuunnitelma", LDI: "Kuormaustiedot", PER: "Suoritusarvotiedot"};
function tkRes(t) {
  if (/^ACK\/[A-Z]\d{5},[\s\S]*REPORT REQUEST ACKNOWLEDGE/.test(String(t || ""))) return {title: T("Koneen kuittaus"), ack: true, sum: [T("Raporttipyyntö") + ": " + T("vastaanotettu")], rows: [], eng: [], more: []};          // A330: "ACK/A33000,1,1⏎…⏎REPORT REQUEST ACKNOWLEDGE"
  const m = String(t || "").match(/^RES([A-Z]{3})\/(AK|AC|RJ),(\d{3})/); if (!m || !TK_RES_OF[m[1]]) return null;
  return {title: T("Koneen kuittaus"), ack: true, sum: [T(TK_RES_OF[m[1]]) + ": " + T(TK_RES[m[2]])], rows: [], eng: [], more: [["Uplink reference", m[3]]]};
}
// Vajaa viesti, jonka alku on kuultu: otsikko ja kuullut kentät tulkitaan samoin kuin kokonaisesta. Viimeinen kenttä voi olla poikki, joten se jätetään pois (pakatussa viestissä ei voi).
// Koneen raportit, joista kirjasto antaa vain otsikon: Embraerin tilannekuva (ACMF), ohjaamon ilmoitukset (FDE) ja Airbus A350:n REP004. Viimeisen D10-rivin kuudes kenttä on lentoonlähtöpaino (kg):
// Soulin lennolla 274 t, Bangkokin lennolla 266 t (1/2027). Numero 004 on muissakin Airbuseissa lentoonlähtöraportti.
function tkReport(mt, w, open) {
  const at = w.message_timestamp ? tkClock(w.message_timestamp) : "";
  if (mt.family === "acmf_snapshot") return {sum: [TK_PHASE[mt.phase] ? T(TK_PHASE[mt.phase]) : "", at], rows: [["Lennon vaihe", TK_PHASE[mt.phase] ? T(TK_PHASE[mt.phase]) : ""]]};
  if (mt.family === "fde" && mt.faults && mt.faults.length) return {sum: [mt.faults.length === 1 ? T("1 ilmoitus") : T("{n} ilmoitusta", {n: mt.faults.length}), at], rows: []};
  if (mt.family === "airbus_acms" && mt.report === "REP004" && mt.aircraft_type === "A350") {
    const g = (String(open || "").match(/\/D10,(?:[^,/]*,){5}(\d{6}),/) || [])[1], kg = g > 130000 && g < 325000 ? dec((g / 1000).toFixed(1)) + " t" : "";
    return {title: T("Lentoonlähtöraportti"), maybe: true, sum: [kg, at], rows: [["Koneen paino", kg]]};
  }
  return {sum: mt.family === "airbus_acms" && mt.name && !TK_TITLE[mt.name] && !/^Airbus ACMS/.test(mt.name) ? [mt.name] : [], rows: []};          // raportin oma nimi, esim. REP054 "Traffic Policing Failure"
}
const tkHead = m => { const s = String(m.text || ""); if (!s || s[0] === "…") return ""; const c = s.split(" … ")[0]; if (m.label === "MA") return c; const i = Math.max(c.lastIndexOf("/"), c.lastIndexOf("\n")); return i > 20 ? c.slice(0, i) : c; };
// Airbusin suoritusarvojen (A02) viimeinen rivi "/X70700,E0240,N600,030,225,N170,…": suunta, paikka 0,1 asteen tarkkuudella, tuulen nopeus ja suunta. Raportin paikka ja tuuli löytyvät vain sieltä.
function tkA02Pos(t) {
  const a = String(t || "").replace(/\r?\n/g, "").match(/\/X[67]\d{4},([EW])(\d{4}),([NS])(\d{3}),(\d{3}),([0-3]\d\d),/); if (!a || a[2] > 1800 || a[4] > 900) return null;
  return {where: `≈ ${dec((a[4] / 10).toFixed(1))} ${a[3]}, ${dec((a[2] / 10).toFixed(1))} ${a[1]}`, wind: `${a[6] % 360}° / ${+a[5]} kt`};
}
function tkTail(t) {
  const p = /^[^/]*\/X[67]|\/X5[^/]*\/X6/.test(t || "") ? tkA02Pos(t) : null;
  return p && {title: T("Lennon suoritusarvot"), maybe: true, sum: [p.where, p.wind], rows: [[T("Sijainti"), p.where], [T("Tuuli"), p.wind]], eng: [], more: []};
}
function tkPart(m) {          // alku kuultu: kirjasto osaa lukea sen; lopuista riveistä saadaan lisää (moottorit, paikka, tuuli)
  const own = tkPartial(m) || tkGenx(m.text) || tkTrackText(m) || tkTail(m.text) || tkSfRep(m.text) || tkRte(m.text), tail = tkTail(m.text), text = tkState !== 2 ? "" : tkHead(m), x = text.length < 20 ? null : tulkkaa({...m, part: false, text}), head = x && (x.sum.length || x.rows.length) ? x : null;
  const add = own && tail && tail.title !== own.title ? {...own, rows: [...own.rows, ...tail.rows]} : own; if (!own || !head) return add || head;
  const has = new Set(head.rows.map(r => r[0])); return {...head, maybe: head.maybe || own.maybe, sum: [...head.sum, ...(head.sum.length > 1 ? [] : own.sum)].slice(0, 4), rows: [...head.rows, ...add.rows.filter(r => !has.has(r[0]))], eng: head.eng.length ? head.eng : own.eng};
}
// Kirjaston antamat arvot luettavaan muotoon: tuuli "197.27 degrees at 23 knots", säähavainto "N63469E025324(63.782 N, 25.540 E)@16:33:00 at FL370: 194° at 43kt, -61.5°C at FL370" ja reitti "HK902@17:06:55 > (60.1 N, 24.5 E) > OBUPU"
function tkObs(v, one) {          // säähavainto "58.841 N, 27.530 E, 21:50:00, 33003 feet, -56 C, wind 194 degrees at 73 knots"; ainoasta havainnosta paikka, korkeus ja aika ovat jo omilla riveillään
  const a = String(v || "").match(/^([\d.]+ [NS]), ([\d.]+ [EW]), (\d\d):(\d\d):\d\d, (\d+) feet, (-?\d+(?:\.\d+)?) C, wind (\d+) degrees at (\d+) knots$/); if (!a) return null;
  const wind = `${a[7] % 360}° / ${a[8]} kt`, temp = tkNum(a[6]) + " °C";
  return one ? {sum: wind + " · " + temp, rows: [[T("Tuuli"), wind], [T("Ulkolämpötila"), temp]]} : {rows: [[T("Tuuli"), [tkClock(a[3] * 3600 + a[4] * 60), tkNum(a[5]) + " ft", `${dec(a[1])}, ${dec(a[2])}`, wind, temp].join(" · ")]]};
}
function tkNice(c, v) {
  const hm = (h, m) => tkClock(h * 3600 + m * 60), ll = (a, b) => `${dec(a)}, ${dec(b)}`; let m;
  if (m = v.match(/^(\d{3,}) pounds$/)) return tkFuelLb(+m[1]);
  if (c === "WIND" && (m = v.match(/^(\d+(?:\.\d+)?) degrees at (\d+) knots$/))) return `${Math.round(m[1])}° / ${m[2]} kt`;
  if (c === "WIND" && (m = v.match(/^\S*?\(([\d.]+ [NS]), ([\d.]+ [EW])\)@(\d\d):(\d\d):\d\d at (FL\d+): (\d+)° at (\d+)kt(?:, (-?\d+(?:\.\d+)?)°C)?/))) return [hm(m[3], m[4]), m[5], ll(m[1], m[2]), `${m[6]}° / ${m[7]} kt`, m[8] ? tkNum(m[8]) + " °C" : ""].filter(Boolean).join(" · ");
  if (c === "ROUTE" && /[@>]/.test(v)) return v.split(" > ").map(p => p.replace(/^\(([\d.]+ [NS]), ([\d.]+ [EW])\)/, (a, x, y) => `(${ll(x, y)})`).replace(/@(\d\d):(\d\d):\d\d/, (a, h, n) => " " + hm(h, n)).trim()).join(" → ");
  return "";
}
// Polttoaine kirjaston sijaintiraporteista. H1 "POSN…" ja "PRG/…": sadat paunat. Tarkistettu 1.–2.1.2027 kaikista yhtiöistä, joilta oli vertailtavaa: Finnair (yhdeksän
// viestiparia kiloina lähetetyn raportin kanssa), China Southern (sama kuin kiloina label 18 -viestissä), SAS ja Norwegian (paino paunoina samassa viestissä, polttoaine + tyhjäpaino = paino), flydubai (kilot eivät mahtuisi tankkeihin), Turkish ja AJet (kulutus). Label 38 "/AY0999/010127/E 25.000/N 60.000/6800/ABCDE  /…/- 7/19700/ 20/30/": seuraava reittipiste ja viimeisenä polttoaine (100 kg).
const tkJettime = m => /^JP/.test(m.flight || "") || /^OY-J/.test(m.reg || "");
function tkFuel(m, rows) {
  const t = String(m.text || ""), f = rows.find(x => x[0] === T(TK_ITEM.FOB)), n = f && /^POS[NS]\d/.test(t) ? +f[1].replace(/\D/g, "") : 0, out = [];
  if (n && /^\D*$/.test(f[1].replace(/[\d\s]/g, ""))) f[1] = tkFuelLb(n);
  const a = m.label === "38" && t.replace(/\r?\n/g, "").match(/^\/[A-Z0-9]+\/\d{6}\/[EW] *[\d.]+\/[NS] *[\d.]+\/\d+\/([A-Z0-9 -]+)\/[^/]*\/[^/]*\/[^/]*\/ *\d+\/ *(\d{1,4})\/? *$/);
  // Turkish (label 16): "/N 59.500/E 24.500/14000/0101/1200/210/1510/" = …, aika, polttoaine, saapuminen. Kilot päätelty: A330 kolmen tunnin päässä kotoa, 210 = 21,0 t. Viisi numeroa on kiloina.
  // Jettime (label 16): "120000,14000,1330, 100,…" = aika, korkeus, saapuminen, polttoaine (100 lb): siirtolennon lentoonlähtöraportissa koko koneen paino oli niin pieni, ettei siihen mahdu sama luku kiloina. PRG-viestissä sama yksikkö.
  const u = m.label === "16" && t.trim().match(/^\/[NS] *[\d.]+\/[EW] *[\d.]+\/\d+\/\d{4}\/\d{4}\/(\d{2,3}|\d{5})\/\d{4}\/?$/), jt = tkJettime(m), j = m.label === "16" && t.trim().match(/^\d{6},\d+,\d{4}, *(\d{1,3}),([^,]*)$/);
  if (u) { const q = +u[1] * (u[1].length < 5 ? 100 : 1); out.push([T(TK_ITEM.FOB), /^(TK|THY)/.test(m.flight || "") || /^TC-/.test(m.reg || "") ? dec((q / 1000).toFixed(1)) + " t" : `${tkNum(q)} (${T("yksikkö ei tiedossa")})`]); }
  if (j) { out.push([T(TK_ITEM.FOB), jt ? tkFuelLb(j[1] * 100) : `${tkNum(j[1] * 100)} (${T("yksikkö ei tiedossa")})`]); if (/^M+\.M/.test(j[2])) out.push([T(TK_ITEM.POS), T("kone ei ilmoittanut")]); }
  const d = /^(?:PRG\/|POS[NS]\d)/.test(t) && rows.find(x => x[0] === T(TK_ITEM.DEST_FUEL)), dn = d ? +d[1].replace(/\D/g, "") : 0; if (dn) d[1] = /,[A-Z0-9]*, \d/.test(t) ? `${tkNum(dn / 100)} (${T("yksikkö ei tiedossa")})` : tkFuelLb(dn);          // välilyönti edessä (" 22", Boeing 767): kolmen numeron kenttä, jonka yksikköä ei tiedetä
  if (a) { if (/[A-Z]/.test(a[1])) out.push([T("Seuraava reittipiste"), a[1].trim()]); out.push([T(TK_ITEM.FOB), dec((a[2] / 10).toFixed(1)) + " t"]); }
  return out;
}
// Boeing 787:n ja 777:n matkalentoraportin kolmas rivi "28035000816-2862001053000BCG00A00A" = mittarinopeus, korkeus, Mach, lämpötila anturissa (0,1 °C), kuusi tuntematonta numeroa ja ohjelmiston osanumero (3000-BCG-00A-00A).
// Nopeuden, korkeuden ja Mach-luvun pitää sopia yhteen. Kuusi numeroa ei ole paino: yhdellä 787:llä se olisi suurempi kuin suurin sallittu lentoonlähtöpaino.
function tkSs(t) {
  const a = String(t || "").match(/^SS03\d\d[^]*?[A-Z]{2}\r?\n(\d{3})(\d{5})(\d{3})([ -]\d{3})\d{6}\d{4}[A-Z]/); if (!a || Math.abs(tkMach(+a[1], +a[2]) - a[3] / 1000) > .02) return null;
  const alt = tkNum(+a[2]) + " ft";
  return {alt, rows: [["Korkeus", alt], ["Mittarinopeus", +a[1] + " kt"], ["Mach-luku", dec("0." + a[3])], ["Lämpötila anturissa", tkNum(a[4] / 10) + " °C"]].map(r => [T(r[0]), r[1]])};
}
// Tietoyhteyden tila (label SA): "0LS170440V" = versio, E avattu / L katkennut, yhteys, kellonaika ja käytettävissä olevat yhteydet
const TK_MEDIA = {V: "VHF (ACARS)", 2: "VHF (VDL2)", S: "satelliitti", H: "HF", G: "Globalstar", C: "ICO", X: "Inmarsat", I: "Iridium"};
function tkLinkState(t) {
  const m = String(t || "").match(/^0([EL])([VSHGC2XI])([01]\d|2[0-3])([0-5]\d)[0-5]\d([VSHGC2XI]*)(?:\/.*)?\s*$/); if (!m) return null;
  const n = k => k === "S" ? T(TK_MEDIA.S) : TK_MEDIA[k], at = tkClock(m[3] * 3600 + m[4] * 60), now = [...m[5]].map(n).join(", ");
  return {title: T("Tietoyhteyden tila"), sum: [n(m[2]) + ": " + T(m[1] === "L" ? "yhteys katkesi" : "yhteys avattu"), at, now ? T("käytössä {n}", {n: now}) : ""].filter(Boolean), eng: [], more: [], rows: []};
}
// Embraer E190: ohjaamon ilmoitukset "FDE1702380101ACA⏎17003814301   0   0" = kellonaika, 1 tuli / 0 poistui, lennon vaihe (päätelty) ja kolminumeroinen koodi; huoltoviestit "MM…⏎17060215 1282826" samoin, koodina
// kaksi numeroa. Muoto päätelty 1/2027: jokaisella koodilla tila vaihtuu vuorotellen. Koodien nimiä ei tunneta. Vajaan viestin viimeinen rivi voi olla poikki, joten vain täydet rivit luetaan.
function tkFde(t) {
  const h = String(t || "").match(/^(FDE|MM)([01]\d|2[0-3])([0-5]\d)[0-5]\d\d{4}[A-Z]{3}\r?\n/); if (!h) return null;
  const by = new Map(); for (const x of t.slice(h[0].length).matchAll(h[1] === "MM" ? /^(\d\d)(\d\d)\d\d([0-2])\d([ \d]{3}\d)([ \d]{3}\d)[^\S\n]*$/gm : /^(\d\d)(\d\d)\d\d([0-2])\d(\d{3})( .*)$/gm)) {
    const k = h[1] === "MM" ? x[4].trim() + "-" + x[5].trim() : x[4], o = by.get(k) || {on: 0, off: null, n: 0, last: ""}; by.set(k, o); const at = x[1] * 3600 + x[2] * 60;
    if (x[3] !== "0") { if (!o.n) o.on = at; if (o.last !== "on") o.n++; o.last = "on"; } else { if (!o.n) o.on = null; o.off = at; o.last = "off"; }
  }
  if (!by.size) return null; const live = [...by.values()].filter(o => o.last === "on").length, mm = h[1] === "MM";
  return {title: T(mm ? "Vikaluettelo" : "Ohjaamon ilmoitukset"), maybe: true, eng: [], more: [], sum: [by.size === 1 ? T("1 ilmoitus") : T("{n} ilmoitusta", {n: by.size}), mm ? "" : live ? T("voimassa {n}", {n: live}) : T("kaikki poistuneet"), tkClock(h[2] * 3600 + h[3] * 60)].filter(Boolean),
    rows: [...by].map(([k, o]) => o.on == null && o.last === "off" ? [T("Koodi {n}", {n: k}), T("poistui {t}", {t: tkClock(o.off)})] : [T("Koodi {n}", {n: k}), (o.on == null ? "" : tkClock(o.on)) + (o.last === "off" ? tkClock(o.off) === (o.on == null ? "" : tkClock(o.on)) ? "" : "–" + tkClock(o.off) : mm ? "" : "–") + (o.n > 1 ? ` · ${o.n} ×` : "")])};
}
// Airbus A330:n säähavainto (Turkish): "…R81/A33081,1,1⏎/WX02EN01EFHKLTFM⏎N60179E02450817280397M0352070170XXXX2400ZOA-P" = paikka, aika, korkeus (10 ft), lämpötila (0,1 °C), tuulen suunta ja nopeus.
// Tarkistettu muiden koneiden raporteista samalla alueella ja korkeudella.
function tkWx81(t) {
  const h = String(t || "").match(/\/WX\d\d[A-Z]\w\d\d([A-Z]{4})([A-Z]{4})\s/); if (!h) return null;
  const l = [...t.matchAll(/^([NS])(\d\d)([0-5]\d\d)([EW])(\d{3})([0-5]\d\d)([01]\d|2[0-3])([0-5]\d)(\d{4})([MP])(\d{3})([0-3]\d\d)(\d{3})/gm)].map(x => ({lat: (x[1] === "S" ? -1 : 1) * (+x[2] + x[3] / 600), lon: (x[4] === "W" ? -1 : 1) * (+x[5] + x[6] / 600), at: x[7] * 3600 + x[8] * 60, alt: x[9] * 10, temp: (x[10] === "M" ? -1 : 1) * x[11] / 10, wind: `${x[12] % 360}° / ${+x[13]} kt`}));
  if (!l.length) return null; const o = l[l.length - 1];
  return {title: T("Säätiedot"), maybe: true, pos: {lat: o.lat, lon: o.lon, alt: o.alt, track: null, at: o.at}, sum: [tkCity(h[1]) + " → " + tkCity(h[2]), l.length === 1 ? T("1 havainto") : T("{n} havaintoa", {n: l.length})], eng: [], more: [],
    rows: [[T("Lähtöpaikka"), tkPlace(h[1])], [T("Määränpää"), tkPlace(h[2])], ...l.map(p => [T("Tuuli"), [tkClock(p.at), tkNum(p.alt) + " ft", tkLatLon(p), p.wind, tkNum(p.temp) + " °C"].join(" · ")])]};
}
