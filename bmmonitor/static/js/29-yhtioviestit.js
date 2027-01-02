// ---------- Yhtiöiden omat viestit: Turkish ja AJet (labelit 16, 23–33), Pegasus, SF Airlines, kiinalaisten yhtiöiden sijaintiraportit, Boeing 787:n vikaluettelo ja maa-aseman tunnistelähetys ----------
// Kentät on päätelty 1–2.1.2027 kuulluista viesteistä. Esimerkit ovat keksittyjä, rakenne kuten oikeissa. Jos merkitystä ei tiedetä, kenttä näytetään sellaisenaan kohdassa Muut tiedot.
const tkOut = (title, sum, rows, more, x) => ({title: T(title), maybe: true, sum: sum.filter(Boolean), rows: rows.filter(r => r[1]).map(r => [T(r[0]), r[1]]), eng: [], more: (more || []).filter(r => r[1]), ...x});
const tkT = (n, d) => dec((n / 1000).toFixed(d == null ? 1 : d)) + " t", tkKilo = s => +s * (s.length < 5 ? 100 : 1);          // "08000" = kiloja, "210" = satoja kiloja
const tkHm = s => tkClock(s.slice(0, 2) * 3600 + s.slice(2, 4) * 60), TK_HM = "((?:[01]\\d|2[0-3])[0-5]\\d)";
const tkTurk = m => /^(TK|VF|THY|TKJ)/.test(m.flight || "") || /^TC-/.test(m.reg || "");

// Turkish ja AJet. Merkitykset varmistuivat saman koneen peräkkäisistä viesteistä kentällä: 27 heti laskeutumisen jälkeen ja ennen lähtöä, 26 sama aika ja polttoaine kuin portille tulon viestissä (QS), 31 ovet, 25 sama minuutti kuin
// moottorien käynnistysraportissa (STR), 28 noin kahdeksan minuuttia siitä ja 10–20 min portille tulon jälkeen (apuvoimalaite pois). 23 tulee, kun kone on noussut matkalentokorkeuteen, ja 24 puoli tuntia ennen laskeutumista.
// Päivä on muodossa vvppkk ("270201" = 2.1.2027).
const TK_DOOR = {CDO: ["Ovet avattu", "matkustamon ovi"], CDC: ["Ovet suljettu", "matkustamon ovi"], LCO: ["Ovet avattu", "ruuman ovi"], LCC: ["Ovet suljettu", "ruuman ovi"]};
function tkTurkPos(m) {          // {lat, lon, alt, at, eta, kg, ph}; paikka puuttuu, kun kone ei tiedä sitä ("V/V")
  const t = String(m.text || "").trim(), P = "(?:([NS]) *(\\d+\\.\\d+)\\/([EW]) *(\\d+\\.\\d+)|V\\/V)";
  const a = /^2[34]$/.test(m.label || "") && t.match(new RegExp("^\\/2\\d[0-3]\\d[01]\\d\\/" + TK_HM + "\\/([A-Z0-9]{2,8})\\/(\\d{3,5})\\/" + P + "\\/(\\d{2,3}|\\d{5})\\/(?:" + TK_HM + "\\/)?$"));
  const b = !a && m.label === "16" && t.match(new RegExp("^\\/V\\/V\\/(\\d{1,5})\\/\\d{4}\\/" + TK_HM + "\\/(\\d{2,3}|\\d{5})\\/" + TK_HM + "\\/?$"));
  if (b) return {alt: +b[1], at: tkMin(b[2]) * 60, kg: b[3], eta: b[4]};
  return a && {flt: a[2], at: tkMin(a[1]) * 60, alt: +a[3], ...(a[4] ? {lat: tkDeg(a[4], a[5]), lon: tkDeg(a[6], a[7])} : {}), kg: a[8], eta: a[9] || "", ph: m.label === "23" ? "nousu päättyi" : "lasku alkoi"};
}
function tkTurkText(m) {
  const t = String(m.text || "").trim(), L = m.label || ""; if (!/^(16|2[3-8]|3[13])$/.test(L) || !t) return null;
  const fuel = s => tkTurk(m) ? tkT(tkKilo(s)) : `${tkNum(tkKilo(s))} (${T("yksikkö ei tiedossa")})`, place = c => tkPlaces && tkPlaces.icao[c] ? tkPlace(c) : c;
  const p = tkTurkPos(m);
  if (p) { const alt = tkNum(p.alt) + " ft", at = tkClock(p.at), eta = p.eta ? tkHm(p.eta) : "", pos = p.lat != null;
    return tkOut("Sijaintiraportti", [p.ph ? T(p.ph) + " " + at : tkLate(m, p), eta && T("Arvioitu saapuminen") + " " + eta, alt, pos && covHome() ? tkFar(p) : ""],
      [["Lento", p.flt], ["Mittausaika", at], ["Sijainti", pos ? tkLatLon(p) : T("kone ei ilmoittanut")], ["Korkeus", alt], ["Arvioitu saapuminen", eta], [TK_ITEM.FOB, fuel(p.kg)]]); }
  const d = L === "31" && t.match(new RegExp("^(CDO|CDC|LCO|LCC)\\/[0-3]\\d[01]\\d\\/" + TK_HM + "$")); if (d) { const [ti, who] = TK_DOOR[d[1]]; return tkOut(ti, [T(who), tkHm(d[2])], [["Ovi", T(who)], ["Kellonaika", tkHm(d[2])]]); }
  const all = L === "31" && t.match(new RegExp("^\\/2\\d[0-3]\\d[01]\\d\\/([A-Z0-9]{2,8})\\/" + TK_HM + "$")); if (all) return tkOut("Ovet suljettu", [T("kaikki ovet"), tkHm(all[2])], [["Lento", all[1]], ["Kellonaika", tkHm(all[2])]]);
  const g = L !== "31" && t.match(new RegExp("^\\/2\\d[0-3]\\d[01]\\d\\/" + TK_HM + "\\/(?:(\\d{2,3}|\\d{5})\\/)?([A-Z]{4})\\/?((?:[ +\\d-]+\\/)*)\\s*$"));
  if (g && /^2[5-8]$/.test(L) && (L === "25" || L === "26" || !g[2])) { const at = tkHm(g[1]), ti = {25: "Moottorit käynnistettiin", 26: "Saapuminen portille", 27: "Apuvoimalaite käynnistettiin", 28: "Apuvoimalaite sammutettiin"}[L];
    return tkOut(ti, [place(g[3]), at], [["Lentokenttä", place(g[3])], ["Kellonaika", at], [TK_ITEM.FOB, g[2] ? fuel(g[2]) : ""]], [["Unknown field", g[4].replace(/\/$/, "").replace(/ /g, "").split("/").join(" / ")]]); }
  const s = L === "33" && t.match(new RegExp("^\\/2\\d[0-3]\\d[01]\\d\\/" + TK_HM + "\\/([A-Z0-9]{2,8})\\/([A-Z]{4})\\/?$")); if (s) return tkOut("Yhtiön oma viesti", [s[2], tkHm(s[1]), T("merkitystä ei tiedetä")], [["Lento", s[2]], ["Kellonaika", tkHm(s[1])], ["Lentokenttä", place(s[3])]]);
  // Lennon jälkeen: miehistön tunnukset ja nimet jätetään tulkinnasta pois. Lopussa lähtö portilta, portille tulo ja polttoaine molemmissa (100 kg).
  const c = L === "33" && t.match(new RegExp("^\\/2\\d[0-3]\\d[01]\\d\\/" + TK_HM + "\\/([A-Z]{4})\\/(\\d{1,4}[A-Z]{0,2})\\/[^]*\\/" + TK_HM + "\\/" + TK_HM + "\\/(\\d{2,3}|\\d{5})\\/(\\d{2,3}|\\d{5}) *\\/"));
  return c ? tkOut("Miehistön raportti", [T("Lento") + " " + c[3], T(TK_ITEM.OUT) + " " + tkHm(c[4]), T(TK_ITEM.IN) + " " + tkHm(c[5])], [["Lento", c[3]], ["Lähtöpaikka", place(c[2])], [TK_ITEM.OUT, tkHm(c[4])], [TK_ITEM.IN, tkHm(c[5])], ["Polttoainetta lähtiessä", fuel(c[6])], ["Polttoainetta perillä", fuel(c[7])]]) : null;
}
// Lähtö- ja saapumisviestit QP, QQ, QR ja QS: kirjasto lukee polttoaineen nelinumeroisesta kentästä, jonka yksikkö vaihtelee. Turkishin viesteissä sama määrä on tarkemmin /-kentissä:
// "ULLILTFM03001200     /270201/0300/THY9XX/12000/70000/" (QP: polttoaine, paino), QQ paino, polttoaine, lähtö portilta ja arvioitu saapuminen, QR polttoaine, paino ja kiitotie, QS paino ja polttoaine.
function tkOooi(m, rows) {
  const t = String(m.text || "").trim(), q = (m.label || "").match(/^Q([PQRS])$/); if (!q) return [];
  const a = t.match(/^[A-Z]{8}[\d ]+\/2\d{5}\/\d{4}\/(?:([A-Z0-9]{2,8})\/(\d{3}|\d{5})\/(\d{3}|\d{5})|MT\/S\/(\d{3}|\d{5}))\/(.*)$/), i = rows.findIndex(x => x[0] === T(TK_ITEM.FOB)), out = [];
  if (!a || !tkTurk(m)) { if (i >= 0) { const n = (t.match(/^[A-Z]{8}\d{4} *(\d{1,4})(?!\d)/) || [])[1]; if (n) rows[i] = [rows[i][0], `${tkNum(+n)} (${T("yksikkö ei tiedossa")})`]; } return out; }
  if (i >= 0) rows.splice(i, 1);
  const wf = q[1] === "Q" || q[1] === "S", w = a[4] ? "" : wf ? a[2] : a[3], f = a[4] || (wf ? a[3] : a[2]), eta = q[1] === "Q" && a[5].match(new RegExp("^OT " + TK_HM + "\\/" + TK_HM + "\\/")), rw = q[1] === "R" && a[5].match(/^(\d\d[LRC]?)\/$/);
  if (a[1]) out.push([T("Lento"), a[1]]); if (eta) out.push([T(TK_ITEM.OUT), tkHm(eta[1])], [T("Arvioitu saapuminen"), tkHm(eta[2])]); if (rw) out.push([T(TK_ITEM.ARWY), rw[1]]);
  out.push([T(TK_ITEM.FOB), tkT(tkKilo(f))]); if (w) out.push([T("Koneen paino"), tkT(tkKilo(w))]);
  return out;
}
// Turkishin ja AJetin Boeing 737:n raportit, yhtenä rivinä tai riveittäin. TKO ja CRZ: tunnus (tai ??????), päivä (kkppvv), aika, lämpötila anturissa ja ulkona (0,1 °C, N = miinus), korkeus, Mach, paino (10 kg), N1, N2, EGT ja kulutus:
// "TKOXX-XXX010227010000680023016002907000504400008800088000940094074074012012003500035000…", "CRZ⏎??????0101271200N300N5603700077560009055000⏎086000860009100910630640021⏎11001100…"
function tkEngTc(t) {
  const s = t.replace(/\r?\n/g, ""), R = "(\\?{6}|[A-Z0-9]{1,2}-(?:[A-Z]{3,4}|\\d{4}))";
  const a = s.match(new RegExp("^(TKO|CRZ)" + R + "[01]\\d[0-3]\\d\\d\\d" + TK_HM + "([N\\d]\\d{3})([N\\d]\\d{3})(\\d{5})(\\d{3})(\\d{4})\\d{7}(\\d{5})(\\d{5})(\\d{4})(\\d{4})(\\d{3})(\\d{3})(\\d{16})")); if (!a) return null;          // perässä kaksi tuntematonta ja kulutus: TKO 3+3+5+5, CRZ 3+4+4 numeroa
  const c = x => (x[0] === "N" ? -x.slice(1) : +x) / 10, to = a[1] === "TKO", ff = a[15].match(to ? /^\d{6}(\d{5})(\d{5})/ : /^\d{3}(\d{4})(\d{4})/);
  return {ph: to ? "TO" : "CR", tail: a[2][0] === "?" ? "" : a[2], at: tkMin(a[3]), tat: c(a[4]), sat: c(a[5]), alt: +a[6], m: a[7] / 1000, gw: a[8] * 10, n1: [a[9] / 100, a[10] / 100], n2: [a[11] / 10, a[12] / 10], egt: [+a[13], +a[14]], ff: [+ff[1], +ff[2]]};
}
// STR = moottorin käynnistys: arvot viiden sekunnin välein ja lopussa suurimmat "MAX0200060045000…" (N1, N2, EGT). FLS = laskeutuminen: aika ja paino samat kuin viesteissä QS ja QR, järjestelmien tila NORM tai FAIL.
function tkEngStart(t) {
  const s = String(t || "").replace(/\r?\n/g, ""), c = x => (x[0] === "N" ? -x.slice(1) : +x) / 10, h = s.match(new RegExp("^(STR|FLS)(?:\\?{6}|[A-Z0-9]{1,2}-(?:[A-Z]{3,4}|\\d{4}))[01]\\d[0-3]\\d" + TK_HM + "([N\\d]\\d{3})([N\\d]\\d{3})(\\d{5})(\\d{3})(\\d{4})")); if (!h || Math.abs(c(h[3]) - c(h[4])) > 5) return null;
  const at = tkHm(h[2]), air = ["Ulkolämpötila", tkNum(c(h[4])) + " °C"];
  if (h[1] === "FLS") { const n = k => (s.match(new RegExp(k, "g")) || []).length; return tkOut("Koneen tekninen raportti", [T("Laskeutuminen") + " " + at, tkT(h[7] * 10)], [["Laskeutui", at], ["Koneen paino", tkT(h[7] * 10)], air], [["Systems", [n("NORM") ? "NORM × " + n("NORM") : "", n("FAIL") ? "FAIL × " + n("FAIL") : ""].filter(Boolean).join(", ")]]); }
  const x = s.match(/MAX(\d{4})(\d{4})(\d{3})/); if (!x) return null; const egt = T("enintään {a}", {a: `${+x[3]} °C`});
  return tkOut("Moottorien käynnistysraportti", [at, egt], [["Mittausaika", at], [TK_ENGINE.EGT, egt], [TK_ENGINE.N1, T("enintään {a}", {a: dec((x[1] / 10).toFixed(1)) + " %"})], [TK_ENGINE.N2, T("enintään {a}", {a: dec((x[2] / 10).toFixed(1)) + " %"})], air]);
}
// Pegasus: "PC0999/01JAN27 12:24:54,1224" labeleilla 23, 24, 26, 28, 30, 31 ja 86, "TOFB PC0999/01JAN27 12:32:06,160/TIFB 280" labelilla 27. Tapahtumia (ovet, moottorit, apuvoimalaite) ei ole voitu erottaa toisistaan.
function tkPegasus(m) {
  const a = String(m.text || "").trim().match(/^(TOFB )?(PC\d{2,4}[A-Z]?)\/\d\d[A-Z]{3}\d\d ([01]\d|2[0-3]):([0-5]\d):[0-5]\d,(.*)$/); if (!a) return null;
  const at = tkHm(a[3] + a[4]), f = a[1] && a[5].match(/^(\d+)\/TIFB (\d+)$/), code = a[5].replace(/\d{4}$/, "");
  return tkOut("Yhtiön oma viesti", [a[2], at, f ? "" : T("merkitystä ei tiedetä")], [["Lento", a[2]], ["Kellonaika", at]], f ? [["TOFB", f[1]], ["TIFB", f[2]]] : [["Code", code]]);
}
// Kiinalaisten yhtiöiden sijaintiraportteja, tkAirPos() kutsuu. Paikka on niissä asteina, ellei toisin sanota.
// Hainan (14): "POS⏎02012704000048.037000 59.20  27.00-150.0045.0 200" = päivä ja aika, polttoaine (t), korkeus, paikka, tuulen suunta (−180…180) ja nopeus, tuntematon
// SF Airlines (17): "POS020400/N 60.000/E 23.500/32000/A32000" = päivä ja aika, paikka, polttoaine (lb: kulutus on sama kuin koneen moottoriraportissa), korkeus
// China Cargo (16): "POSA1N59150E 26500,AAAAA  ,033600,319,BBBBB  ,040400,-57, 41, 280,830" = paikka, edellinen piste ja aika, lentopinta, seuraava piste ja aika, lämpötila, tuulen nopeus, polttoaine (100 kg), Mach
// China Southern (18): "POX,CZ0999,02JAN27,034000,ZGGG,EGKK, 59.200,  26.40,36000, 22800,  .85,-120.0,-150.0,  40.0,-57.00,023300,  120," = …, korkeus, polttoaine (kg), Mach, ?, tuulen suunta ja nopeus, lämpötila, lentoaikaa jäljellä
// Xiamen (H1): "PO70201270150 40000N 5930.0E02730.0 200000400" = päivä ja aika, korkeus, paikka (asteet ja minuutit)
// Air China (10): "POS020300,N 59.500,E 29.500,0510,420000,,,38000,40000": viides kenttä on tuntematon. Paunoina se olisi painon suuruinen, mutta se pieneni viidessätoista minuutissa yli kaksi kertaa niin paljon kuin polttoaine.
// Sichuan (14): "PRESENT POSITION REPORT ⏎DMY 02JAN27,UTC 090000,LAT N 60.000,LON E 25.000,CAS 262,WD 24000,WS⏎   50,ALT 35000,FOB 20000,ETA 1200": tuulen suunta asteen sadasosina, polttoaine kiloina (kulutus 4,6 t/h)
// Longhao (16): "POSGI0999/020800,ALT 33000,ETA ,FOB 400,N 60.000 E 25.000,WS   50,WD 24000,CAS ,HED ------": polttoaine satoina kiloina (Boeing 747:n kulutus); (H1) "ADSB-00000999ZHCCEBLG010127080000⏎…⏎PN60000E 2500008000033000-55240 50 900004000++++"
//   = tunnus, lento, kentät ja päivä; kolmannella rivillä paikka (välilyönti = nolla), aika, korkeus, lämpötila, tuuli, maanopeus (km/h) ja tuntematon luku
const TK_MON = "JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split(" ");
function tkAirPosMore(t) {
  const deg = (h, v) => v.length > 5 || +v.slice(0, 2) > 90 || h === "E" && v.length === 6 ? tkDeg(h, v.slice(0, 3) + "." + v.slice(3)) : tkDeg(h, v.slice(0, 2) + "." + v.slice(2)), sec = s => s.slice(0, 2) * 3600 + s.slice(2, 4) * 60 + (+s.slice(4) || 0), az = d => Math.round((+d + 360) % 360), base = {eta: null, other: [], likely: true}; let a;
  if (a = t.replace(/\r?\n/g, "").match(/^PRESENT POSITION REPORT\s+DMY \d\d[A-Z]{3}\d\d,UTC (\d{6}),LAT ([NS]) ?(\d+\.\d+),LON ([EW]) ?(\d+\.\d+),CAS +(\d+|-+),WD +(\d{3,5}|-+),WS +(\d+|-+),ALT +(\d+),FOB +(\d+),ETA +(\d{4}|-*)/))
    return {...base, at: sec(a[1]), lat: tkDeg(a[2], a[3]), lon: tkDeg(a[4], a[5]), cas: +a[6] || 0, wind: isNaN(a[7]) || isNaN(a[8]) ? null : [Math.round(a[7] / 100) % 360, +a[8]], alt: +a[9], kg: +a[10], eta: tkMin(a[11])};
  if (a = t.match(new RegExp("^POS[A-Z0-9]{2}\\d{1,4}\\/\\d\\d" + TK_HM + ",ALT +(\\d+),ETA *(\\d{4}|),FOB +(\\d+),([NS]) ?(\\d+\\.\\d+) ([EW]) ?(\\d+\\.\\d+),WS +(\\d+),WD +(\\d{3,5}),CAS *(\\d*),HED")))
    return {...base, at: tkMin(a[1]) * 60, alt: +a[2], eta: tkMin(a[3]), kg: a[4] * 100, lat: tkDeg(a[5], a[6]), lon: tkDeg(a[7], a[8]), wind: [Math.round(a[10] / 100) % 360, +a[9]], cas: +a[11] || 0};
  if (a = t.match(/^ADS[A-Z0-9-]{6}\d{3,4}([A-Z]{4})([A-Z]{4})\d{12}\r?\n[^\r\n]*\r?\nP([NS])([ \d]{5})([EW])([ \d]{6})(\d{6})(\d{5})([-+ ]\d{2})(\d{3})([ \d]{3})([ \d]{4})(\d{6})/)) { const z = (s, n) => +(s.replace(/ /g, "0").slice(0, n) + "." + s.replace(/ /g, "0").slice(n));
    return {...base, from: a[1], to: a[2], lat: (a[3] === "S" ? -1 : 1) * z(a[4], 2), lon: (a[5] === "W" ? -1 : 1) * z(a[6], 3), at: sec(a[7]), alt: +a[8], sat: +a[9], wind: [+a[10] % 360, +a[11]], other: [["Unknown field", a[12].trim() + " / " + a[13]]]}; }
  if (a = t.match(/^POS\s+\d{6}((?:[01]\d|2[0-3])[0-5]\d[0-5]\d)(\d{1,3}\.\d)(\d{5}) +(-?\d+\.\d+) +(-?\d+\.\d+) *(-?\d{1,3}\.\d)0?(\d+\.\d+) +(\d+)$/)) return {...base, at: sec(a[1]), kg: a[2] * 1000, alt: +a[3], lat: +a[4], lon: +a[5], wind: [az(a[6]), Math.round(a[7])], other: [["Unknown field", a[8]]]};
  if (a = t.match(new RegExp("^POS\\d\\d" + TK_HM + "\\/([NS]) *(\\d+\\.\\d+)\\/([EW]) *(\\d+\\.\\d+)\\/(\\d{4,6})\\/A(\\d{3,5})$"))) return {...base, at: tkMin(a[1]) * 60, lat: tkDeg(a[2], a[3]), lon: tkDeg(a[4], a[5]), fuel: +a[6], alt: +a[7]};
  if (a = t.match(/^POSA1([NS])(\d{5})([EW]) ?(\d{5,6}),([A-Z0-9]*) *,(\d{6})?,(\d{3}),([A-Z0-9]*) *,(\d{6})?,(-?\d+), *(\d+), *(\d+), *(\d{3})$/)) return {...base, at: null, lat: deg(a[1], a[2]), lon: deg(a[3], a[4]), alt: a[7] * 100, past: [a[5], a[6] && tkClock(sec(a[6]))].filter(Boolean).join(" "), next: [a[8], a[9] && tkClock(sec(a[9]))].filter(Boolean).join(" "), sat: +a[10], wkt: +a[11], kg: a[12] * 100, mach: a[13] / 1000};
  if (a = t.match(/^POX,([A-Z0-9]+) *,(\d\d)([A-Z]{3})(\d\d),(\d{6}),([A-Z]{4}),([A-Z]{4}), *(-?\d+\.\d+), *(-?\d+\.\d+), *(\d{3,5}), *(\d+), *0?\.(\d+), *(-?[\d.]+), *(-?[\d.]+), *([\d.]+), *(-?[\d.]+),(\d{6}), *(\d+),?$/)) {
    return {...base, at: sec(a[5]), from: a[6], to: a[7], lat: +a[8], lon: +a[9], alt: +a[10], kg: +a[11], mach: +("0." + a[12]), wind: [az(a[14]), Math.round(a[15])], sat: +a[16], left: sec(a[17]), other: [["Unknown field", a[13] + " / " + a[18]]]}; }
  if (a = t.match(new RegExp("^PO7\\d{6}" + TK_HM + " *(\\d{3,5})([NS]) ?(\\d\\d)(\\d\\d\\.\\d)([EW]) ?(\\d{3})(\\d\\d\\.\\d) +(\\d+)$"))) return {...base, at: tkMin(a[1]) * 60, alt: +a[2], lat: (a[3] === "S" ? -1 : 1) * (+a[4] + a[5] / 60), lon: (a[6] === "W" ? -1 : 1) * (+a[7] + a[8] / 60), other: [["Unknown field", a[9]]]};
  if (a = t.match(new RegExp("^POS\\d\\d" + TK_HM + ", *([NS]) *(\\d\\d\\.?\\d{2,3}), *([EW]) *(\\d{2,3}\\.?\\d{2,3}), *(\\d{4}|-*), *(\\d{6}), *, *, *(\\d{3,5}), *(\\d{4,6})$"))) return {...base, at: tkMin(a[1]) * 60, lat: tkDeg(a[2], a[3]), lon: tkDeg(a[4], a[5]), eta: tkMin(a[6]), alt: +a[8], fuel: +a[9], likely: false, other: [["Unknown field", a[7]]]};
  return null;
}
// Koneen oma kello voi olla väärässä (satelliittipaikannuksen häirintä siirtää senkin). Päivä ja aika luetaan viesteistä, joissa on molemmat: "/TS120000,310526" ja "POX,CZ0999,31MAY26,120000". → koneen kellon aika (s), kun ero on yli puoli tuntia
function tkClockOff(m) {
  const t = String(m.text || ""), a = t.match(/\/TS(\d\d)(\d\d)(\d\d),(\d\d)(\d\d)(\d\d)/), b = !a && t.match(/^POX,[A-Z0-9 ]+,(\d\d)([A-Z]{3})(\d\d),(\d\d)(\d\d)(\d\d),/); if (!m.t || !a && !b) return null;
  const s = (a ? Date.UTC(2000 + +a[6], a[5] - 1, +a[4], +a[1], +a[2], +a[3]) : Date.UTC(2000 + +b[3], TK_MON.indexOf(b[2]), +b[1], +b[4], +b[5], +b[6])) / 1000; return Math.abs(s - m.t) > 1800 ? s : null;
}
const tkOffRow = s => [T("Koneen kello"), new Date(s * 1000).toLocaleString(LOC(), {dateStyle: "short", timeStyle: "short"})];
// SF Airlinesin (Boeing 767) selväkieliset raportit: otsikko, tietorivi ja taulukko "N1   90.0   90.0". Koneen kello oli niissä väärässä, joten aikaa ei näytetä. Paino ja kulutus paunoina.
function tkSfRep(t) {
  t = String(t || ""); const h = t.match(/^\s*([A-Z][A-Z ]{4,30}) REPORT\r?\n\s*AID:([A-Z0-9-]+)/); if (!h) return null;
  const g = k => { const x = t.match(new RegExp("\\b" + k + ": *(-?\\d+(?:\\.\\d+)?)")); return x ? +x[1] : null; }, two = k => { const x = t.match(new RegExp("^" + k + " +(\\d+(?:\\.\\d+)?) +(\\d+(?:\\.\\d+)?) *\\r?$", "m")); return x && [+x[1], +x[2]]; };
  const why = (t.match(/^REASON: *([^\r\n]+?) *\r?$/m) || [])[1], alt = g("ALT"), n1 = two("N1"), row = (c, x, f) => x && [T(TK_ENGINE[c]), f(x[0]), f(x[1])], u = (x, s) => tkNum(x) + " " + s;
  const r = tkOut(why ? "Koneen ilmoitus" : /CRUISE/.test(h[1]) ? "Moottorien matkalentoraportti" : /TAKE ?OFF/.test(h[1]) ? "Moottorien lentoonlähtöraportti" : "Koneen tekninen raportti", [why || (n1 ? `N1 ${dec(n1[0].toFixed(1))} / ${dec(n1[1].toFixed(1))} %` : ""), alt ? tkNum(alt) + " ft" : ""],
    [["Viesti ohjaamossa", why], ["Korkeus", alt ? tkNum(alt) + " ft" : ""], ["Mach-luku", g("MACH") ? dec(String(g("MACH"))) : ""], ["Ulkolämpötila", g("SAT") != null ? u(g("SAT"), "°C") : ""], ["Lämpötila anturissa", g("TAT") != null ? u(g("TAT"), "°C") : ""], ["Koneen paino", g("GW") ? tkFuelLb(g("GW")) : ""]]);
  r.maybe = false; r.eng = [row("N1", n1, x => dec(x.toFixed(1)) + " %"), row("N2", two("N2"), x => dec(x.toFixed(1)) + " %"), row("EGT", two("EGT"), x => u(x, "°C")), row("FF", two("FF"), x => `${tkNum(Math.round(x * TK_LB))} kg/h (${tkNum(x)} lb/h)`), row("OIT", two("OIT"), x => u(x, "°C"))].filter(Boolean); return r;
}
// Boeing 787:n huoltotietokoneen ilmoitus lennolta: "RTE 1 02JAN27 0218 CZB-9999 CSN999 ZGGG/LFPG …", rivit "FDE 34500000 A 0216 02JAN27" (ohjaamon ilmoitus), "MSG 3450000 A 0205 02JAN27 …" ja laite "DB …", lopussa "EOR".
// Vajaastakin viestistä näkyy laite. Koodin kaksi ensimmäistä numeroa ovat ATA-luku.
function tkRte(t) {
  t = String(t || ""); const h = t.match(/^\s*RTE \d+ \d\d[A-Z]{3}\d\d \d{4} \S+ ([A-Z0-9]+) ([A-Z]{4})\/([A-Z]{4})\b/); if (!h && !/^DB [^\r\n]+\r?\nEOR\s*$/m.test(t)) return null;
  const list = [], dev = [], name = []; for (const l of t.split(/\r?\n/)) {
    const c = l.match(/^(FDE|MSG) (\d{2})(\d{2})(\d{3,4}) [A-Z] ([01]\d|2[0-3])([0-5]\d) /), d = l.match(/^DB (.+?)\s*$/);
    if (c) list.push({k: c[1], ata: +c[2], code: `${c[2]}-${c[3]}${c[4]}`, at: tkHm(c[5] + c[6]), dev: ""}); else if (d) { const n = tkLru(d[1]), p = list[list.length - 1]; dev.push(n ? `${n}: ${d[1]}` : d[1]); name.push(n || d[1]); if (p) p.dev = dev[dev.length - 1]; } }
  const ata = list.length ? list[0].ata : 0, sys = ata >= 70 && ata <= 80 ? "Moottorit" : TK_ATA[ata], uniq = [...new Set(dev)];
  return tkOut("Vikailmoitus", [h ? tkCity(h[2]) + " → " + tkCity(h[3]) : "", sys && T(sys), [...new Set(name)].slice(0, 2).join(", ")], [["Lento", h && h[1]], ["Lähtöpaikka", h && tkPlace(h[2])], ["Määränpää", h && tkPlace(h[3])], ...list.map(x => [x.k === "FDE" ? "Viesti ohjaamossa" : "Vian koodi", [x.code, x.at, x.dev].filter(Boolean).join(" · ")]), ...(list.length ? [] : uniq.map(x => ["Laite", x]))]);
}
// Koneelle tarkoitettu viesti, joka ei mennyt perille (label HX): airBalticin jatkolentojen portit "…AI(⏎BT999,,E,B2,,,1,06:20,⏎RIGA⏎AI)⏎DI(⏎BT998,,B,B16,07:15,⏎BERLIN,⏎…". Ajat ovat kentän paikallista aikaa.
function tkGates(t) {
  t = String(t || ""); const town = s => String(s || "").replace(/[, ]+$/, "").toLowerCase().replace(/(^|[ -])\p{L}/gu, x => x.toUpperCase()); if (!/\bDI\(\r?\n/.test(t)) return null;
  const a = t.match(/AI\(\r?\n([A-Z0-9]{2}\d{1,4}),[^,]*,[^,]*,([A-Z]?\d*[A-Z]?),[^,]*,[^,]*,([^,]*),(\d\d:\d\d),\r?\n([^\r\n]+)/), l = [...t.slice(t.indexOf("DI(")).matchAll(/([A-Z0-9]{2}\d{1,4}),[^,]*,[^,]*,([A-Z]?\d*[A-Z]?),(\d\d:\d\d),\r?\n([A-Z][^\r\n]*)/g)], gate = g => g ? T("portti {a}", {a: g}) : "", hm = s => tkClock(0).includes(":") ? s : s.replace(":", "."); if (!l.length) return null;
  return tkOut("Jatkolentojen portit", [a ? `${a[1]} → ${town(a[5])}` : "", a ? gate(a[2]) : "", l.length === 1 ? T("1 jatkolento") : T("{n} jatkolentoa", {n: l.length})], [["Lento", a && a[1]], ["Määränpää", a && town(a[5])], ["Arvioitu saapuminen", a && hm(a[4])], ["Portti", a && a[2]]].map(r => [r[0], r[1] || ""]), [], {maybe: false, more: l.map(x => [`${x[1]} ${/,\s*$/.test(x[4]) ? town(x[4]) : ""}`.trim(), [hm(x[3]), gate(x[2])].filter(Boolean).join(" · ")])});
}
// Maa-aseman tunnistelähetys (label SQ): "02XSHELEFHK06019N02457EV136975/" = versio, verkko (S = SITA, A = ARINC), IATA, ICAO, paikka asteina ja minuutteina, VDL2-taajuus
function tkSquit(m) {
  const a = m.label === "SQ" && String(m.text || "").match(/^0\dX([A-Z])([A-Z]{3})([A-Z]{4})\d(\d\d)(\d\d)([NS])(\d{3})(\d\d)([EW])(?:V(\d{3})(\d{3}))?/); if (!a) return null;
  const f = a[10] ? dec(a[10] + "." + a[11]) + " MHz" : "", p = {lat: (a[6] === "S" ? -1 : 1) * (+a[4] + a[5] / 60), lon: (a[9] === "W" ? -1 : 1) * (+a[7] + a[8] / 60)};
  return tkOut("Maa-aseman tunnistelähetys", [tkPlace(a[3]), f && "VDL2 " + f], [["Maa-asema", tkPlace(a[3])], ["Sijainti", tkLatLon(p)], ["Taajuus", f]], [["Network", {S: "SITA", A: "ARINC"}[a[1]] || a[1]]], {maybe: false});
}
// Boeing 737:n varakenttien pyyntö: "ALT/WRLTFJ.EETN.EYVI/SP0000" = kentät pisteillä erotettuina
function tkAltn(t) {
  const a = String(t || "").match(/^ALT\/WR([A-Z]{4}(?:\.[A-Z]{4})*)\//); if (!a) return null; const l = a[1].split(".");
  return tkOut("Varakenttien tietojen pyyntö", [l.slice(0, 6).map(tkCity).join(", ")], [["Varakentät", l.map(tkPlace).join(", ")]]);
}
function tkFreeText(m) {          // ohjaajien kirjoittama teksti: "/XXXXXXX.FREE⏎…", "/XXXXXXX.…", "FTR⏎…" ja "TXT⏎…" (labelit 80 ja 81)
  const a = /^8[01]$/.test(m.label || "") && String(m.text || "").match(/^\s*(?:\/[A-Z]{7}\.(?:FREE\r?\n)?|(?:FTR|TXT)\r?\n)([^]+)$/), s = a ? a[1].split(/\r?\n/).map(x => x.trim().replace(/,+$/, "")).filter(Boolean).join(" · ") : ""; return s ? tkOut("Vapaa teksti", [s.slice(0, 160)], [["Vapaa teksti", s]], [], {maybe: false}) : null;
}
// "TC ABC#CRUISE#02-JAN-2027⏎08:00:00#1#1#0#0#0#35000#-27.0#-54.0#265#0.780#1# 60000#⏎ 88.0# 650# 92.0# 1200#…" (Belavian Boeing 737, otsikkorivit tulevat eri viestissä): korkeus, lämpötila anturissa ja ulkona, mittarinopeus, Mach, ?, paino (kg),
// ja kummastakin moottorista 19 kenttää: N1, EGT, N2, kulutus, öljynpaine, öljyn lämpötila…
function tkEngVal(t) {
  if (!/^\*VALUES\r?\n/.test(t)) return null; const f = t.replace(/^\*VALUES\r?\n/, "").replace(/(\d{4})\r?\n(\d\d:)/, "$1 $2").replace(/\r?\n/g, "").split("#").map(x => x.trim()), h = (f[2] || "").match(/ ([01]\d|2[0-3]):([0-5]\d):/); if (!h || f.length < 38) return null;
  const e = i => [+f[15 + i], +f[34 + i]]; return {ph: /^TAKE/.test(f[1]) ? "TO" : f[1] === "CRUISE" ? "CR" : "", tail: f[0].replace(" ", "-"), at: h[1] * 60 + +h[2], alt: +f[8], tat: +f[9], sat: +f[10], cas: +f[11], m: +f[12], gw: +f[14], n1: e(0), egt: e(1), n2: e(2), ff: e(3)};
}
// Boeing 737:n moottoriraporttien alku: "B07A⏎RTM1LOWXX-ABC  10999EYEFHKLIMECL0201101000⏎…" ja "B44C⏎XX-ABC 10000999EFHKGCTSTO020127101500⏎…": tunnus, kentät, lennon vaihe, päivä ja aika. Mittaustaulukoiden sarakkeita ei tunneta.
function tkAcms(t) {
  const a = String(t || "").match(/^[A-Z]\d\d[A-Z]\r?\n(?:RTM\dLOW)?([A-Z]{1,2}-[A-Z]{3,4}) +\w+?([A-Z]{4})([A-Z]{4})(TO|CL|CR|DE|AP)\d{4}(?:\d\d)?((?:[01]\d|2[0-3])[0-5]\d)[0-5]\d\r?\n/); if (!a || !tkPlaces || !tkPlaces.icao[a[2]] || !tkPlaces.icao[a[3]]) return null;
  const ph = T({TO: "lentoonlähdössä", CL: "nousussa", CR: "matkalennolla", DE: "laskussa", AP: "lähestymisessä"}[a[4]]), at = tkHm(a[5]);
  return tkOut("Koneen tekninen raportti", [tkCity(a[2]) + " → " + tkCity(a[3]), ph, at], [["Koneen tunnus", a[1]], ["Lähtöpaikka", tkPlace(a[2])], ["Määränpää", tkPlace(a[3])], ["Lennon vaihe", ph], ["Mittausaika", at]], [], {maybe: false});
}
function tkOldDay(rx, mon, day, sec) {          // "1.1. ", jos viestin oma aika on yli kuusi tuntia ennen vastaanottoa (kone lähettää vanhatkin viat, kun yhteys löytyy)
  if (!rx || mon < 0) return ""; const y = new Date(rx * 1000).getUTCFullYear(); let s = Date.UTC(y, mon, day) / 1000 + sec; if (s - rx > 86400 * 180) s = Date.UTC(y - 1, mon, day) / 1000 + sec;
  return rx - s > 21600 ? new Date(s * 1000).toLocaleDateString(LOC(), {day: "numeric", month: "numeric"}) + " " : "";
}
function tkSmall(m) {          // kuormauslaskelman kuittaus "V09XX000/LSCONF/SK0999/EFHK/ESSA/11111/--/" ja Rossijan lähtöilmoitus "ADC01SDM0999   /01010900ULLIUWPP⏎090000⏎FOB   80⏎LATN 60.000⏎LONE 30.000" (päivä, kentät, aika, polttoaine 100 kg, paikka)
  const t = String(m.text || ""), a = t.match(/^\w*\/LSCONF\/([A-Z0-9]{3,8})\/([A-Z]{4})\/([A-Z]{4})\//); if (a) return tkOut("Kuormauslaskelma vahvistettu", [tkCity(a[2]) + " → " + tkCity(a[3])], [["Lento", a[1]], ["Lähtöpaikka", tkPlace(a[2])], ["Määränpää", tkPlace(a[3])]]);
  const b = t.match(/^ADC\d\d([A-Z]{3}\d{1,4}[A-Z]?) *\/(\d\d)(\d\d)\d{4}([A-Z]{4})([A-Z]{4})\s+(\d\d)(\d\d)\d\d\s+FOB +(\d+)\s+LAT([NS]) *(\d+\.\d+)\s+LON([EW]) *(\d+\.\d+)\s*$/); if (!b) return null;
  const s = b[6] * 3600 + b[7] * 60, at = tkOldDay(m.t, b[3] - 1, +b[2], s) + tkClock(s);
  return tkOut("Sijaintiraportti", [tkCity(b[4]) + " → " + tkCity(b[5]), at], [["Aika viestissä", at], ["Lento", b[1]], ["Lähtöpaikka", tkPlace(b[4])], ["Määränpää", tkPlace(b[5])], ["Sijainti", tkLatLon({lat: tkDeg(b[9], b[10]), lon: tkDeg(b[11], b[12])})], [TK_ITEM.FOB, tkT(b[8] * 100)]]);
}
const tkCompany = m => tkAcms(m.text) || tkSmall(m) || tkTurkText(m) || tkPegasus(m) || tkEngStart(m.text) || tkSfRep(m.text) || tkRte(m.text) || tkGates(m.text) || tkSquit(m) || tkAltn(m.text) || tkFreeText(m);
