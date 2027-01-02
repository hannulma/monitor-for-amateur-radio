// ---------- Lentokoneviestien tulkki: selkokielinen rivi ja tiedot taulukkona ----------
// Purku: @airframes/acars-decoder (MIT, static/vendor/acars), ladataan vasta, kun viestejä näytetään. Kaikki tapahtuu tässä selaimessa,
// viestejä ei lähetetä minnekään. Tulkinta voi olla väärä, joten alkuperäinen viesti näkyy aina.
let tkState = 0, tkDec = null, tkPlaces = {icao: {}, iata: {}};          // 0 = ei ladattu, 1 = latautuu, 2 = valmis, 3 = ei onnistunut
const tkCache = new Map(), tkOpen = new Set();
const TK_FIR = {EFIN: "Helsinki", EETT: "Tallinn", ESOS: "Stockholm", ESMM: "Malmö", EVRR: "Riga", EYVC: "Vilnius", EYVL: "Vilnius", ENOR: "Oslo", EKDK: "København", EDYY: "Maastricht"};
const TK_TITLE = {"AOC Stand Report": "Seisontapaikkatiedot", 
  "Engine Take-Off Report": "Moottorien lentoonlähtöraportti", "Takeoff Report": "Lentoonlähtö", "Engine Cruise Report": "Moottorien matkalentoraportti", "Cruise Report": "Moottorien matkalentoraportti",
  "Cruise Performance Report": "Matkalennon suoritusarvot", "Engine Start Report": "Moottorien käynnistysraportti", "Engine Report": "Moottoriraportti", "Engine Report On Request": "Moottoriraportti",
  "Engine Gas Path Advisory Report": "Moottorin huomautusraportti", "Engine Mechanical Advisory Report": "Moottorin huomautusraportti", "Engine Divergence Report": "Moottorin huomautusraportti",
  "APU MES/IDLE Report": "Apuvoimalaitteen raportti", "APU Shutdown Report": "Apuvoimalaitteen raportti", "APU Report": "Apuvoimalaitteen raportti", "ECS Report": "Ilmastointiraportti", "Load Report": "Kuormitusraportti",
  "Airbus ACMS Report": "Koneen tekninen raportti", "ACMS Report": "Koneen tekninen raportti", "Maintenance Report": "Huoltoraportti", "Fault List": "Vikaluettelo", "Present Leg Faults": "Vikaluettelo", "Post Flight Report": "Huoltoraportti",
  "Position Report": "Sijaintiraportti", "Airline Defined Position Report": "Sijaintiraportti", "Progress Report": "Sijaintiraportti", "ADS-C Report": "Sijaintiraportti lennonjohdolle", "ADS-C Contract Request": "Lennonjohto tilaa sijaintiraportit",
  "ETA Report": "Arvioitu saapumisaika", "Arrival Estimate": "Arvioitu saapumisaika", "In-Range Report": "Arvioitu saapumisaika",
  "OUT Report": "Lähtö portilta", "Out of Gate Report": "Lähtö portilta", "OFF Report": "Lentoonlähtö", "ON Report": "Laskeutuminen", "Landing Report": "Laskeutuminen", "IN Report": "Saapuminen portille", "In Gate Report": "Saapuminen portille",
  "Departure Report": "Lähtöraportti", "Arrival Report": "Saapumisraportti", "Out/Off/On/In Report": "Lähtö- ja saapumisajat", "OOOI Event Report": "Lähtö- ja saapumisajat",
  "D-ATIS Request": "Lentokentän ATIS-tiedotteen pyyntö", "D-ATIS": "Lentokentän ATIS-tiedote", "Weather Report": "Säätiedot", "Weather Request": "Sääpyyntö", "Pre-Departure Clearance": "Lähtöselvitys",
  "AFN Logon": "Kirjautuminen lennonjohdon tietoyhteyteen", "AFN Logon Acknowledgment": "Lennonjohto hyväksyi kirjautumisen", "AFN Contact Advisory": "Lennonjohto pyytää kirjautumaan toiselle asemalle", "CPDLC Message": "Lennonjohdon viesti",
  "Flight Plan": "Lentosuunnitelma", "Operational Flight Plan": "Lentosuunnitelma", "Load Sheet": "Kuormaustiedot", "Load Distribution Information": "Kuormaustiedot",
  "Gate Assignment": "Porttitieto", "Arrival Gate Change": "Porttitieto", "Arrival Stand": "Porttitieto", "Parking Position": "Porttitieto", "Departure Gate": "Porttitieto", "Connecting Gates": "Jatkolentojen portit", "Connection Information": "Jatkolennot",
  "Free Text": "Vapaa teksti", "Reject for Request": "Pyyntö hylätty", "Media Advisory": "Tietoyhteyden tila", "Media Advisory Message": "Tietoyhteyden tila", "MIAM Acknowledgement": "Kuittaus", "MIAM Message": "Pakattu viesti", "Flight Report": "Lennon tiedot", "Flight Data": "Lennon tiedot", "Flight Summary Report": "Lennon tiedot",
  "OOOI Report": "Lähtö- ja saapumisajat", "Departure/Arrival Report": "Lähtö- ja saapumisajat", "Arrival Gate": "Porttitieto", "Parking Bay": "Porttitieto", "In Range Report": "Arvioitu saapumisaika",
  "Waypoint Report": "Sijaintiraportti", "Flight Progress Report": "Sijaintiraportti", "M-Series Periodic Position Report": "Sijaintiraportti", "Track Report": "Sijaintiraportti",
  "MDC Report": "Vikaluettelo", "Fault Log Report": "Vikaluettelo", "Flight Deck Effects": "Ohjaamon ilmoitukset", "Weather Observations": "Säätiedot", "Position Weather Report": "Säätiedot", "Weather/Position Report": "Säätiedot",
  "AOC Weather Uplink": "Säätiedot", "Load Info": "Kuormaustiedot", "GE Engine Report": "Moottoriraportti", "Engine Run Report": "Moottoriraportti", "APU Start Report": "Apuvoimalaitteen raportti", "APU Off Report": "Apuvoimalaitteen raportti",
  "ACMF Snapshot Report": "Koneen tekninen raportti", "Embraer MM Report": "Vikaluettelo", "Delta 239 Report": "Koneen tekninen raportti", "Hydraulic Report": "Koneen tekninen raportti", "Pneumatic Report": "Koneen tekninen raportti", "OHMA Message": "Koneen tekninen raportti", "Real-Time Parameters": "Koneen tekninen raportti",
  "AOC Acknowledgement": "Kuittaus", "ETA Acknowledgement": "Kuittaus", "Maintenance Command Acknowledged": "Kuittaus", "Arrival Gate Acknowledgement": "Kuittaus", "AOC Uplink Fields": "Yhtiön viesti koneelle", "Maintenance Uplink": "Huoltojärjestelmän viesti",
  "Airline Defined": "Yhtiön oma viesti", "Airline Defined Report": "Yhtiön oma viesti", "Airline Designated Downlink": "Yhtiön oma viesti", "DIS Report": "Yhtiön oma viesti", "ATIS Subscription": "Lentokentän ATIS-tiedotteen pyyntö", "Aircraft Transceiver Frequency Change": "Taajuuden vaihto",
  "Airplane Performance Monitoring": "Matkalennon suoritusarvot", "Performance Report": "Matkalennon suoritusarvot", "Arrival Uplink": "Saapumistiedot", "Cargo Report": "Rahtitiedot", "Crew P/F Report": "Miehistön raportti", "Departure Planning Uplink": "Lähdön suunnittelutiedot", "Door Event": "Ovien tila",
  "Flight Briefing": "Lentosuunnitelma", "Flight Release Uplink": "Lentosuunnitelma", "Initial Report": "Lennon tiedot", "Latest New Format": "Lennon tiedot", "Profile Report": "Lennon tiedot", "Summary Report": "Lennon yhteenveto", "LRU Configuration Report": "Laitekokoonpano", "System Configuration Report": "Laitekokoonpano",
  "Landing Data Request": "Laskeutumistietojen pyyntö", "Passenger Information": "Matkustajatiedot", "Pilot Weather Information": "Tuulitiedot reitille", "Request for Pilot Weather Information": "Tuulitietojen pyyntö", "Reject": "Pyyntö hylätty", "Request": "Pyyntö", "Response": "Vastaus",
  "Slot Change Uplink": "Lähtöaika (slot)", "Slot Uplink": "Lähtöaika (slot)", "Undelivered Uplink Report": "Viesti ei mennyt perille",
  "Normal Landing Gear Extension": "Laskutelineet laskettiin", "Normal Landing Gear Retraction": "Laskutelineet nostettiin"};
const TK_EVENT = new Set(["Arvioitu saapumisaika", "Lähtö portilta", "Lentoonlähtö", "Laskeutuminen", "Saapuminen portille"]);
const TK_ITEM = {TAIL: "Koneen tunnus", FLIGHT: "Lento", CALLSIGN: "Kutsu", ORG: "Lähtöpaikka", DST: "Määränpää", ALT_DST: "Varakenttä", LAND: "Laskeutumiskenttä", DEPRWY: "Lähtökiitotie", ARWY: "Laskukiitotie",
  OUT: "Lähti portilta", OFF: "Nousi ilmaan", ON: "Laskeutui", IN: "Saapui portille", ETA: "Arvioitu saapuminen", ETD: "Arvioitu lähtö", STD: "Aikataulun mukainen lähtö", STA: "Aikataulun mukainen saapuminen",
  TIMESTAMP: "Mittausaika", ALT: "Korkeus", POS: "Sijainti", CAS: "Mittarinopeus", IAS: "Mittarinopeus", ASPD: "Ilmanopeus", GSPD: "Maanopeus", MACH: "Mach-luku", HDG: "Nokan suunta", TRK: "Suunta", OATEMP: "Ulkolämpötila",
  TATEMP: "Lämpötila anturissa", WIND: "Tuuli", FOB: "Polttoainetta jäljellä", FUEL_REM: "Polttoainetta jäljellä", GWT: "Koneen paino", AGATE: "Saapumisportti", DGATE: "Lähtöportti", WYP: "Edellinen reittipiste", NWYP: "Seuraava reittipiste",
  DEST_FUEL: "Polttoainetta perillä", ROUTE: "Lentoreitti", FPN: "Lentosuunnitelma", GND_ADDR: "Maa-asema", ATIS_ARPT: "Lentokenttä", TEXT: "Teksti"};
const TK_ENGINE = {N1: "Puhaltimen kierrosluku (N1)", N2: "Ytimen kierrosluku (N2)", EGT: "Pakokaasun lämpötila", FF: "Polttoaineen kulutus", OIP: "Öljynpaine", OIT: "Öljyn lämpötila", ESN: "Sarjanumero"};
const TK_ALIAS = {TAT: "TATEMP", ALTITUDE: "ALT", GROSS_WEIGHT: "GWT"}, TK_PAIR = {N1: "N1", N2: "N2", EGT: "EGT", FUEL_FLOW: "FF", ENGINE_SERIAL: "ESN"};
const TK_SKIP = new Set(["CHECKSUM", "CRC", "LABEL", "SUBLABEL", "MSG_DAY", "MSG_MON", "MAINT", "IMI", "ATIS_CODE", "AFN_TYPE"]);
const TK_TIMES = new Set(["OUT", "OFF", "ON", "IN", "ETA", "ETD", "STD", "STA", "TIMESTAMP", "ENG_START", "ENG_STOP", "AFN_TIME"]);
// lennonjohdon vakiolauseet: yleisimmät omalla kielellä, muut englanniksi kuten ohjaajakin ne näkee
const TK_ATC = {"CLIMB TO [level]": "Nouse korkeuteen {a}", "DESCEND TO [level]": "Laskeudu korkeuteen {a}", "MAINTAIN [level]": "Säilytä korkeus {a}", "PROCEED DIRECT TO [position]": "Lennä suoraan pisteeseen {a}",
  "CONTACT [unit name] [frequency]": "Ota yhteys: {a}, {b}", "MONITOR [unit name] [frequency]": "Kuuntele: {a}, {b}", "SQUAWK [SSR code]": "Aseta transponderin koodi {a}", "FLY HEADING [degrees]": "Lennä suuntaan {a}",
  "MAINTAIN [speed]": "Säilytä nopeus {a}", "RESUME NORMAL SPEED": "Palaa normaaliin nopeuteen", "RESUME OWN NAVIGATION": "Jatka omaa reittiä", "WILCO": "Ymmärretty, toimin ohjeen mukaan", "ROGER": "Viesti vastaanotettu", "UNABLE": "Ei onnistu",
  "STANDBY": "Odota", "AFFIRM": "Kyllä", "NEGATIVE": "Ei", "REQUEST [level]": "Pyytää korkeutta {a}", "REQUEST CLIMB TO [level]": "Pyytää nousua korkeuteen {a}", "REQUEST DESCENT TO [level]": "Pyytää laskua korkeuteen {a}",
  "REQUEST DIRECT TO [position]": "Pyytää suoraan pisteeseen {a}", "DUE TO WEATHER": "Syynä sää", "[facility designation]": "Lennonjohtoyksikkö: {a}", "CURRENT DATA AUTHORITY": "Tietoyhteys lennonjohtoon on käytössä"};
// Airbus A220:n huoltojärjestelmän rivi "344C12  31Dec2026 22:23:57 CRUISE   0": koodi, aika ja lennon vaihe. Ohjaamon viestin koodissa on ATA-luku ja sen
// alaryhmä, taso (W, C, A, S, N) ja numero; pidempi 3443F0017 on huoltojärjestelmän vikakoodi. Rakenne ja nimet: A220 ISI Index (8/2024) ja A220:n koulutusaineisto.
const TK_ATA = {21: "Ilmastointi ja paineistus", 22: "Automaattiohjaus", 23: "Viestintälaitteet", 24: "Sähköjärjestelmä", 25: "Matkustamon varusteet", 26: "Palonilmaisu ja sammutus", 27: "Ohjainjärjestelmä", 28: "Polttoainejärjestelmä",
  29: "Hydrauliikka", 30: "Jäänesto", 31: "Mittarit ja tallentimet", 32: "Laskutelineet", 33: "Valot", 34: "Suunnistuslaitteet", 35: "Happijärjestelmä", 36: "Paineilmajärjestelmä", 38: "Vesi- ja jätejärjestelmä", 42: "Keskustietokone",
  44: "Matkustamon järjestelmät", 45: "Huoltojärjestelmä", 46: "Tietojärjestelmät", 47: "Polttoainesäiliöiden suojakaasu", 49: "Apuvoimalaite", 52: "Ovet"};
const TK_PHASE = {CRUISE: "matkalennolla", CLIMB: "nousussa", DESCENT: "laskussa", TAKEOFF: "lentoonlähdössä", "TAKE-OFF": "lentoonlähdössä", APPROACH: "lähestymisessä", LANDING: "laskeutumisessa", TAXI: "rullauksessa", GROUND: "maassa"};
const TK_A220 = {"344C12": ["ADS-B 1 OUT FAIL", "ADS-B-lähetys 1 ei toimi"], "344C13": ["ADS-B 2 OUT FAIL", "ADS-B-lähetys 2 ei toimi"], "344C14": ["ADS-B OUT FAIL", "ADS-B-lähetys ei toimi"],
  "340C05": ["GNSS NOT AVAIL", "Satelliittipaikannus ei ole käytettävissä"], "344C01": ["TCAS FAIL", "Törmäysvaroitin (TCAS) ei toimi"], "344A07": ["WXR FAULT", "Säätutkassa on vika"], "301C07": ["WING A/ICE FAIL", "Siipien jäänesto ei toimi"],
  "308A01": ["ICE", "Jäätä havaittu, jäänesto toimii", true]};          // viimeinen on päätelty: ICE on jäänilmaisun (30-8) ainoa huomautus, koodia ei löytynyt luettelosta
const TK_LEVEL = {W: "Varoitus (punainen)", C: "Huomio (keltainen)", A: "Huomautus", S: "Tilatieto", N: "Lisätieto"};
function tkFault(m) {
  const f = String(m.text || "").match(/^\s*(\d\d)(\d)(?:(\d)(F\d{4})|([WCASN])(\d\d))\s+\d{2}[A-Za-z]{3}\d{4}\s+(\d\d):(\d\d):(\d\d)\s+([A-Z][A-Z-]*(?: [A-Z-]+)*)\s+\d+\s*$/); if (!f) return null;
  const sys = +f[1] >= 70 && +f[1] <= 80 ? "Moottorit" : TK_ATA[+f[1]], at = tkClock(f[7] * 3600 + f[8] * 60 + +f[9]), k = f[10].replace(/ /g, ""), ph = TK_PHASE[k] ? T(TK_PHASE[k]) : f[10].toLowerCase(), lv = f[5], known = lv && TK_A220[f[1] + f[2] + lv + f[6]];
  const rows = [["Viesti ohjaamossa", known ? `${T(known[1])} (${known[0]})` : ""], ["Taso", lv ? T(TK_LEVEL[lv]) : ""], ["Järjestelmä", (sys ? T(sys) + " " : "") + `(ATA ${f[1]}-${f[2]}${f[3] || "0"})`], [lv ? "Viestin koodi" : "Vian koodi", lv ? f[1] + f[2] + lv + f[6] : f[4]], ["Lennon vaihe", ph], ["Kellonaika", at]];
  return {title: T(!lv ? "Vikailmoitus" : lv === "W" || lv === "C" ? "Koneen varoitus" : "Koneen ilmoitus"), maybe: !!(known && known[2]), sum: [known ? T(known[1]) : sys ? T(sys) : `ATA ${f[1]}`, ph, at], rows: rows.filter(r => r[1]).map(r => [T(r[0]), r[1]]), eng: [], more: []};
}
function tkFaults(m) {          // A220: samassa viestissä voi olla monta riviä
  const l = String(m.text || "").split(/\r?\n/).filter(x => x.trim()); if (l.length < 2 || l.length > 40) return tkFault(m);
  const x = l.map(t => tkFault({text: t})); if (x.includes(null)) return null;
  const row = (r, k) => (r.rows.find(c => c[0] === T(k)) || [])[1], warn = x.find(r => r.title === T("Koneen varoitus")) || x.find(r => r.title === T("Vikailmoitus")) || x[0], names = [...new Set(x.map(r => r.sum[0]))];
  return {title: warn.title, maybe: x.some(r => r.maybe), sum: [T("{n} ilmoitusta", {n: x.length}), ...names.slice(0, 2), x[0].sum[2]], eng: [], more: [], rows: x.map(r => [row(r, "Viestin koodi") || row(r, "Vian koodi"), [row(r, "Viesti ohjaamossa") || r.sum[0], row(r, "Taso"), r.sum[1], r.sum[2]].filter(Boolean).join(" · ")])};
}
// Airbusin huoltojärjestelmän viesti (A350) on XML:ää. Pieni lukija riittää: keskeneräisestäkin viestistä saadaan alku, eikä viitteitä avata.
function tkXml(t) {
  const root = {n: "", a: {}, t: "", c: []}, st = [root], ent = {amp: "&", lt: "<", gt: ">", quot: '"', apos: "'"}, un = s => s.replace(/&(amp|lt|gt|quot|apos);/g, (m, k) => ent[k]);
  for (const part of t.slice(0, 30000).split("<").slice(1)) {
    const i = part.indexOf(">"), tag = i < 0 ? "" : part.slice(0, i), name = (tag.match(/^\/?([A-Za-z][\w.-]*)/) || [])[1]; if (!name) continue;
    if (tag[0] === "/") { const k = st.map(x => x.n).lastIndexOf(name); if (k > 0) st.length = k; continue; }
    const el = {n: name, a: {}, t: un(part.slice(i + 1)).trim(), c: []};
    for (const a of tag.matchAll(/([\w:.-]+)="([^"]*)"/g)) el.a[a[1]] = un(a[2]);
    st[st.length - 1].c.push(el); if (!tag.endsWith("/")) st.push(el);
  }
  return root;
}
const tkFind = (el, name) => { for (const c of el.c) { if (c.n === name) return c; const r = tkFind(c, name); if (r) return r; } return null; };
const TK_PRIO = {low: "matala", medium: "keskitaso", high: "korkea"};
function tkCms(t) {
  if (!/^\s*<[A-Za-z]/.test(t) || !t.includes("<IDCMS")) return null;
  const x = tkXml(t), get = (el, ...p) => { for (const n of p) el = el && tkFind(el, n); return el; }, txt = (...a) => (get(...a) || {t: ""}).t, at = s => { const m = String(s || "").match(/(\d\d):(\d\d):(\d\d)$/); return m ? tkClock(m[1] * 3600 + m[2] * 60 + +m[3]) : ""; };
  const type = (get(x, "ACD") || {a: {}}).a.type || "", from = txt(x, "FROM"), to = txt(x, "TO"), rows = [["Lento", txt(x, "FNBR")], ["Koneen tyyppi", type], ["Lähtöpaikka", from ? tkPlace(from) : ""], ["Määränpää", to ? tkPlace(to) : ""]];
  const all = (el, n) => el.c.flatMap(c => c.n === n ? [c] : all(c, n)), f = all(x, "ITD").map(i => {
    const mm = get(i, "MM"), ata = mm ? txt(mm, "ATA") : "", sys = TK_ATA[+ata.slice(0, 2)] || (+ata.slice(0, 2) >= 70 && +ata.slice(0, 2) <= 80 ? "Moottorit" : "");
    return {sys: sys ? T(sys) : ata ? "ATA " + ata.slice(0, 2) : "", ata, fx: txt(i, "NFDE", "MD") || txt(i, "FDE", "MD"), what: mm ? txt(mm, "MD") : "", code: mm ? txt(mm, "MC") : "", t: mm ? at(txt(mm, "DA")) : "", dev: mm ? (get(mm, "SYS") || {a: {}}).a.name || "" : "", prio: mm ? txt(mm, "PRIO").toLowerCase() : ""};
  });
  f.forEach((v, i) => { if (f.length > 1) rows.push(["", T("Vika {n}", {n: i + 1})]);
    rows.push(["Järjestelmä", v.sys + (v.ata.length === 4 ? ` (ATA ${v.ata.slice(0, 2)}-${v.ata.slice(2)})` : "")], ["Laite", v.dev], ["Vaikutus", v.fx], ["Vian kuvaus", v.what], ["Tärkeys", TK_PRIO[v.prio] ? T(TK_PRIO[v.prio]) : v.prio], ["Vian koodi", v.code], ["Vika havaittu", v.t]); });
  const s = f[0], sum = s ? [s.sys, s.fx || s.what] : [type]; if (from && to) sum.push(tkCity(from) + " → " + tkCity(to));
  sum.push(f.length > 1 ? T("yhteensä {n} vikaa", {n: f.length}) : (s && s.t) || at(txt(x, "DA")));
  return {title: T(s ? "Vikailmoitus" : "Huoltojärjestelmän viesti"), sum: sum.filter(Boolean), rows: rows.filter(r => r[1]).map(r => [r[0] ? T(r[0]) : "", r[1]]), eng: [], more: [["XML", t]]};
}
// Vajaa Airbusin moottoriraportti: raportin nimi on kuulematta jääneessä alussa, mutta rivit N1… ja N2… ovat aina samaa muotoa
// (N1-ohjearvo, N1, N2, pakokaasun lämpötila; kymmenesosina). Vain järkevät arvot kelpaavat.
function tkPartial(m) {
  const g = n => { const x = String(m.text || "").match(new RegExp("(?:^|/)N" + n + "(\\d{4}),(\\d{4}),(\\d{4}),(\\d{4}),")); return x && +x[2] <= 1150 && +x[3] >= 100 && +x[3] <= 1250 && +x[4] >= 500 && +x[4] <= 12000 ? x.slice(2, 5).map(v => +v / 10) : null; };
  // lentoonlähtöraportin rivit: "S11380,4900,0835,0885,3800,…" (IAE: EPR, EGT, N1, N2, kulutus) ja "S10840,0840,0940,6700,3250,…" (CFM56: N1, käsketty N1, N2, EGT, kulutus)
  const s = n => { const x = String(m.text || "").match(new RegExp("(?:^|/)S" + n + "(\\d{4}),(\\d{4}),(\\d{4}),(\\d{4}),(\\d{4}),")), v = x && x.slice(1, 6).map(Number); if (!v) return null;
    const r = v[1] >= 2000 ? [v[2], v[3], v[1], v[4]] : Math.abs(v[0] - v[1]) <= 30 ? [v[0], v[2], v[3], v[4]] : null; return r && r[0] >= 300 && r[0] <= 1150 && r[1] >= 400 && r[1] <= 1150 && r[2] >= 2000 && r[2] <= 11000 ? r : null; };
  const s1 = g(1) || g(2) ? null : s(1), s2 = s1 && s(2); if (s1) { const k = [s1, s2].filter(Boolean), e = (i, f) => [f(s1[i]), s2 ? f(s2[i]) : ""], p = x => dec((x / 10).toFixed(1)) + " %", c = x => Math.round(x / 10) + " °C";
    return {title: T("Moottorien lentoonlähtöraportti"), maybe: true, sum: ["N1 " + k.map(x => dec((x[0] / 10).toFixed(1))).join(" / ") + " %", k.map(x => c(x[2])).join(" / ")], rows: [], more: [], eng: [[T(TK_ENGINE.N1), ...e(0, p)], [T(TK_ENGINE.N2), ...e(1, p)], [T(TK_ENGINE.EGT), ...e(2, c)], [T(TK_ENGINE.FF), ...e(3, x => tkNum(x) + " kg/h")]]}; }
  const a = g(1), b = g(2); if (!a && !b) return null;
  const f = (x, i, u) => x ? dec((i === 2 ? Math.round(x[i]) : x[i].toFixed(1)) + "") + " " + u : "", row = (c, i, u) => [T(TK_ENGINE[c]), f(a, i, u), f(b, i, u)];
  return {title: T("Moottoriraportti"), maybe: true, sum: ["N1 " + [f(a, 0, "%"), f(b, 0, "%")].filter(Boolean).join(" / "), [f(a, 2, "°C"), f(b, 2, "°C")].filter(Boolean).join(" / ")], rows: [], eng: [row("N1", 0, "%"), row("N2", 1, "%"), row("EGT", 2, "°C")], more: []};
}
const tkUtc = s => { const m = String(s || "").match(/^(\d\d):(\d\d):(\d\d)$/); return m ? tkClock(m[1] * 3600 + m[2] * 60 + +m[3]) : ""; };
const tkFar = p => { const home = covHome(); if (!home) return ""; const km = kmFrom(home, p.lat, p.lon); return D(km, km < 10 ? 1 : 0) + " " + DIRS8()[Math.round(msgBearing({lat: home[0], lon: home[1]}, p) / 45) % 8]; };
function tkAdsc(m) {          // ADS-C, versio 2: koneen automaattinen sijaintiraportti lennonjohdolle
  const d = m.adsc, r = d.route || [], end = r.length ? r[r.length - 1][0] : "", alt = d.alt != null ? tkNum(Math.round(d.alt)) + " ft" : "", vr = d.vr ? (d.vr > 0 ? "+" : "−") + tkNum(Math.abs(Math.round(d.vr))) + " ft/min" : "";
  const rows = [["Korkeus", alt], ["Sijainti", `${dec(Math.abs(d.lat).toFixed(3))}° ${d.lat >= 0 ? "N" : "S"}, ${dec(Math.abs(d.lon).toFixed(3))}° ${d.lon >= 0 ? "E" : "W"}`], ["Mittausaika", tkUtc(d.at)], ["Suunta", d.trk != null ? Math.round(d.trk) + "°" : ""],
    ["Maanopeus", d.gs != null ? Math.round(d.gs) + " kt" : ""], ["Nousu / lasku", vr], ["Tuuli", d.wdir != null && d.wspd != null ? `${Math.round(d.wdir)}° ${Math.round(d.wspd)} ${d.wunit === "kts" ? "kt" : d.wunit}` : ""],
    ["Ulkolämpötila", d.temp != null ? dec(String(d.temp)).replace("-", "−") + " °C" : ""], ["Lentoreitti", r.map(w => (/^[A-Z]{4}$/.test(w[0]) ? tkPlace(w[0]) : w[0]) + (tkUtc(w[1]) ? " " + tkUtc(w[1]) : "")).join(" → ")], ["Maa-asema", gsName(m.gs)]];
  return {title: T(TK_TITLE["ADS-C Report"]), sum: [alt, tkFar(d), /^[A-Z]{4}$/.test(end) ? "→ " + tkCity(end) : r.length ? "→ " + r[0][0] : ""].filter(Boolean), rows: rows.filter(x => x[1]).map(x => [T(x[0]), x[1]]), eng: [], more: d.event ? [["Reported event", d.event]] : []};
}
// Airbus A220:n raportti R641: jaksot "ITT_#10100(06:58:36),/P,837.2,30.0,/S,…" ja "ITT_#20100(…)…" eli turbiinin lämpötila (ITT) kummastakin moottorista. Jakson lopussa
// ovat samat lämpötilat vierekkäin ja niiden perässä korkeus jalkoina ja Mach-luku. Päätelty viestistä (1/2027): luvun 30.0 ja muiden mittausten merkitystä ei tiedetä.
function tkItt(t) {
  const e = {}; let at = ""; for (const m of String(t || "").matchAll(/ITT_#([12])\d{4}\(([0-2]\d:[0-5]\d:[0-5]\d)\),\/P,(\d{2,4}\.\d),/g)) { e[m[1]] = +m[3]; at = at || tkUtc(m[2]); }
  if (!/^R641V/.test(t) || !e[1] && !e[2]) return null;
  const c = x => x ? dec(x.toFixed(1)) + " °C" : "", s = [...t.matchAll(/,(\d{2,4}\.\d),(\d{2,4}\.\d),(?:[\d.]+,){5}(\d{1,5}),(0\.\d{5}),/g)].find(m => Math.abs(m[1] - (e[1] || m[1])) <= 15 && Math.abs(m[2] - (e[2] || m[2])) <= 15);
  return {sum: [T("turbiinin lämpötila {n}", {n: [1, 2].map(n => e[n] ? Math.round(e[n]) : "").filter(Boolean).join(" / ") + " °C"}), s ? tkNum(s[3]) + " ft" : ""].filter(Boolean), eng: [[T("Turbiinin lämpötila (ITT)"), c(e[1]), c(e[2])]],
    rows: [["Mitattu", at], ["Korkeus", s ? tkNum(s[3]) + " ft" : ""], ["Mach-luku", s ? dec((+s[4]).toFixed(3)) : ""]].filter(r => r[1]).map(r => [T(r[0]), r[1]])};
}
// yhteysliikenne, jossa ei ole tekstiä: näkyy, kun valinta "Vain viestit, joissa on tekstiä" on pois
const TK_LINK = {LE: "Kone avaa yhteyden maa-asemaan", LE_R: "Yhteys hyväksytty", HO: "Yhteys siirtyy toiselle maa-asemalle", LPM: "Yhteyden asetukset vaihtuvat", LCR: "Yhteys hylätty", LOGON: "Kirjautuminen lennonjohdon tietoyhteyteen",
  LOGON_R: "Lennonjohto vastasi kirjautumiseen", CONTACT: "Lennonjohto pyytää kirjautumaan toiselle asemalle", ADSC: "Lennonjohto tilaa sijaintiraportit", GSIF: "Maa-aseman oma lähetys"};
function tkLink(m) {
  const l = m.link, st = l.gs ? gsName(l.gs) || T("Maa-asema") + " " + l.gs : "", sum = [];
  if (l.k !== "LOGON" && st) sum.push(st);
  if (l.k === "GSIF" && l.cover && l.cover.length > 1) sum.push(T("palvelee kenttiä: {l}", {l: l.cover.map(tkCity).join(", ")}));
  if (l.dep || l.dst) sum.push((l.dep ? tkCity(l.dep) + " " : "") + "→ " + (l.dst ? tkCity(l.dst) : "?"));
  if (l.fac) sum.push(tkPlace(l.fac));
  if (l.every) sum.push(T("{t} välein", {t: l.every.replace("sec", "s")}));
  if (l.alt != null) sum.push(tkNum(Math.round(l.alt)) + " ft");
  if (l.lat != null) sum.push((m.up ? "" : "≈ ") + tkFar(l));
  if (l.n > 1) sum.push("×" + l.n);
  return {title: T(TK_LINK[l.k] || l.k), sum: sum.filter(x => x && x !== "≈ "), rows: [], eng: [], more: []};
}
const tkClean = t => t.replace(/^\s*\/\/(?=\d)/, "").replace(/,\s*$/, "");          // sama viesti ilman alun //-merkkejä ja lopun pilkkua
const tkOpened = m => { if (m.label !== "MA" || m.inner || !m.text || tkState !== 2) return ""; const t = m.part ? tkHead(m) : m.text, r = t && tkRaw(m.part ? {...m, text: t} : m); return r && r.open || ""; };          // pakatun viestin avattu sisältö, vajaasta se osa, joka avautuu
function tkPos(m) {          // koneen paikka viestistä: {lat, lon, alt (ft), track} tai null
  if (m.adsc) return {lat: m.adsc.lat, lon: m.adsc.lon, alt: m.adsc.alt != null ? m.adsc.alt : null, track: m.adsc.trk != null ? m.adsc.trk : null, at: tkSec(m.adsc.at)};
  if (m.up || m.part || !m.text || m.atc || tkState !== 2) return null;
  const wx = tkWx81(m.text); if (wx) return wx.pos;
  const off = tkClockOff(m) != null, o = tkAirPos(m.text); if (o && o.rough) return null; if (o) return {lat: o.lat, lon: o.lon, alt: o.alt, track: null, at: off ? null : o.at};
  const tc = tkTurkPos(m); if (tc) return tc.lat == null ? null : {lat: tc.lat, lon: tc.lon, alt: tc.alt, track: null, at: tc.at};
  const op = tkPrm(tkOpened(m)); if (op && op.pos) return {...op.pos, alt: op.alt, track: op.hdg, at: op.at};
  const r = tkRaw(m), w = r ? r.raw : {}, p = w.position; if (!p) return null;
  if (w.report_time) return null;          // matkalennon suoritusarvot: paikka 0,1 asteen tarkkuudella ja mitattu jopa puoli tuntia ennen lähetystä
  const lat = Number(p.latitude), lon = Number(p.longitude); if (!(Math.abs(lat) <= 90 && Math.abs(lon) <= 180) || (!lat && !lon)) return null;
  return {lat, lon, alt: w.altitude > 0 ? Number(w.altitude) : null, track: w.track != null && !isNaN(w.track) ? Number(w.track) : null,
    at: off ? null : w.message_timestamp > 0 ? w.message_timestamp % 86400 : /^POS[NS]\d/.test(m.text) && w.route && w.route.waypoints && w.route.waypoints[0] ? w.route.waypoints[0].time : null};
}
// Kone voi lähettää raportin vasta tuntien päästä, kun se ei ole saanut yhteyttä maahan: paikan ikä lasketaan viestin omasta kellonajasta, ei vastaanotosta
const tkSec = s => { const m = String(s || "").match(/^(\d\d):(\d\d):(\d\d)$/); return m ? m[1] * 3600 + m[2] * 60 + +m[3] : null; };
function tkPosTime(m, p) { if (!p || p.at == null || isNaN(p.at)) return m.t; const d = ((m.t % 86400) - p.at + 86400) % 86400; return d > 60 && d < 43200 ? m.t - d : m.t; }
const tkLate = (m, p) => m.t && m.t - tkPosTime(m, p) > 600 ? T("mitattu {t}", {t: tkClock(p.at)}) : "";
// Airbusin varoitus (WRN) tai vika (FLR) heti, kun kone sen havaitsee: järjestelmä, teksti ja lennon vaihe (FWC:n vaiheet 1–10)
const TK_FWC = ["", "maassa", "maassa", "lentoonlähdössä", "lentoonlähdössä", "lentoonlähdössä", "ilmassa", "laskeutumisessa", "laskeutumisessa", "laskeutumisessa", "maassa"];
function tkCfds(w) {
  const ch = +w.ata_chapter, sys = ch >= 70 && ch <= 80 ? "Moottorit" : TK_ATA[ch], at = w.message_timestamp ? tkClock(w.message_timestamp) : "", ph = TK_FWC[+w.flight_phase] ? T(TK_FWC[+w.flight_phase]) : "";
  const warn = !!w.warning_message, [what, who = ""] = String(w.warning_message || w.fault_message).split("/WN")[0].split("/ID"), line = x => x.replace(/[\s,]+/g, " ").replace(/ ?\/ ?/g, " / ").trim();          // "…/IDECAM 2,ECAM 1": ID:n perässä ovat vian huomanneet laitteet
  const txt = line(what), ecam = warn ? tkEcam(txt) : null, lru = warn ? "" : tkLru(txt), head = ecam ? ecam.text : lru ? `${lru} (${txt.split(/[ (]*\(| \/ /)[0]})` : txt;
  return {title: T(ecam && ecam.info ? "Koneen ilmoitus" : warn ? "Koneen varoitus" : "Vikailmoitus"), sum: [sys ? T(sys) : "ATA " + w.ata_chapter, head, at].filter(Boolean), eng: [], more: [],
    rows: [["Järjestelmä", (sys ? T(sys) + " " : "") + `(ATA ${String(w.ata || w.ata_chapter).slice(0, 5)})`], [ecam && ecam.info ? "Viesti ohjaamossa" : warn ? "Varoitus" : "Vian kuvaus", ecam ? `${ecam.text} (${txt})` : txt + (lru ? " · " + lru : "")], ["Vian huomasi", who.split(",").map(line).filter(Boolean).join(", ")], ["Lennon vaihe", ph], ["Vika havaittu", at]].filter(r => r[1]).map(r => [T(r[0]), r[1]])};
}
// Finnairin lentotietoviesti "/AY0145/ALL01/311226/EFHK/VTBS/VTBU/2JKO⏎2243/" (label 16, A350 12/2026): lento, päivä, lähtöpaikka, määränpää, varakenttä ja
// lähetysaika. Kohtien ALL01 ja 2JKO merkitystä ei löytynyt, joten ne näytetään sellaisinaan.
const TK_ROUTE = /^\s*\/([A-Z0-9]{2}\d{1,4}[A-Z]?)\/([A-Z]{3}\d\d)\/(\d\d)(\d\d)(\d\d)\/([A-Z]{4})\/([A-Z]{4})\/([A-Z]{4})?\/([^/\s]*)\s+([01]\d|2[0-3])([0-5]\d)\/?\s*$/;
function tkRoute(t) {
  const m = t.match(TK_ROUTE); if (!m || +m[4] < 1 || +m[4] > 12 || +m[3] < 1 || +m[3] > 31) return null;
  const at = tkClock(m[10] * 3600 + m[11] * 60), day = new Date(Date.UTC(2000 + +m[5], m[4] - 1, +m[3])).toLocaleDateString(LOC(), {timeZone: "UTC"});
  return {title: T("Lennon tiedot"), sum: [tkCity(m[6]) + " → " + tkCity(m[7]), m[8] ? T("varakenttä {n}", {n: tkCity(m[8])}) : "", at].filter(Boolean), eng: [],
    rows: [["Lento", m[1]], ["Päivämäärä", day], ["Lähtöpaikka", tkPlace(m[6])], ["Määränpää", tkPlace(m[7])], ["Varakenttä", m[8] ? tkPlace(m[8]) : ""], ["Lähetetty", at]].filter(r => r[1]).map(r => [T(r[0]), r[1]]), more: [["Message type", m[2]], ["Code", m[9]]].filter(r => r[1])};
}
// Royal Air Marocin Boeing 737:n lähtö- ja saapumisviestit (1/2027): "OT,lähtö,määränpää,lento,päivä,lähti,arvioitu saapuminen,polttoaine,", "ON,…,laskeutui,
// polttoaine,DLY…", "IN,…,laskeutui,portilla,polttoaine,", ovet "CLS,lähtö,määränpää,hhmmss" ja "OPN,…" sekä lennon yhteenveto "M,31DEC26,lento,…". Kentät on
// päätelty yhden koneen peräkkäisistä viesteistä, joissa samat ajat ja polttoaineet toistuvat. Polttoaine on satoja kiloja (muilla yhtiöillä yksikkö voi olla toinen,
// joten se näytetään vain RAM-lennoista). Päivä "0101" jätetään pois, koska järjestystä ei tiedetä. Yhteenvedon miehistöstä kerrotaan vain lukumäärä, ei nimiä.
const TK_MOVE = {OT: "Lähtö portilta", ON: "Laskeutuminen", IN: "Saapuminen portille", CLS: "Ovet suljettu", OPN: "Ovet avattu"};
const tkMin = s => /^([01]\d|2[0-3])[0-5]\d$/.test(s || "") ? +s.slice(0, 2) * 60 + +s.slice(2) : null;
const tkSpan = n => `${Math.floor(n / 60)} h ${n % 60} min`;
function tkMove(t) {
  const h = t.match(/^\s*(?:(OT|ON|IN|CLS|OPN)|M,(\d\d)([A-Z]{3})(\d\d),([A-Z]{3}\d{1,4}[A-Z]?) *),([A-Z]{4}),([A-Z]{4}),/); if (!h) return null;
  const f = t.trim().split(",").map(x => x.trim()), k = h[1], dep = h[6], arr = h[7], clk = n => n == null ? "" : tkClock(n * 60), route = dep === arr ? tkCity(dep) : tkCity(dep) + " → " + tkCity(arr);
  const ends = dep === arr ? [["Lentokenttä", tkPlace(dep)]] : [["Lähtöpaikka", tkPlace(dep)], ["Määränpää", tkPlace(arr)]];
  const out = (title, sum, rows) => ({title: T(title), sum: [route, ...sum].filter(Boolean), rows: rows.filter(r => r[1]).map(r => [T(r[0]), r[1]]), eng: [], more: []});
  if (k === "CLS" || k === "OPN") {
    const c = (f[3] || "").match(/^([01]\d|2[0-3])([0-5]\d)([0-5]\d)$/); if (!c || f.length > 4) return null;
    const at = tkClock(c[1] * 3600 + c[2] * 60 + +c[3]); return out(TK_MOVE[k], [at], [...ends, [TK_MOVE[k], at]]);
  }
  const flt = k ? f[3] : h[5], ton = v => /^RAM/.test(flt) && /^\d{1,4}$/.test(v || "") ? dec((v / 10).toFixed(1)) + " t" : "";
  if (k) {
    const a = tkMin(f[5]), b = k === "ON" ? null : tkMin(f[6]), fuel = ton(f[k === "ON" ? 6 : 7]); if (!/^[A-Z]{3}\d{1,4}[A-Z]?$/.test(flt) || !/^\d{4}$/.test(f[4]) || a == null || k === "IN" && b == null) return null;
    const rows = k === "OT" ? [["Lähti portilta", clk(a)], ["Arvioitu saapuminen", clk(b)]] : [["Laskeutui", clk(a)], ["Saapui portille", clk(b)]];
    return out(TK_MOVE[k], [clk(k === "IN" ? b : a), k === "OT" && b != null ? T("arvioitu saapuminen {t}", {t: clk(b)}) : "", fuel && T("polttoainetta {n}", {n: fuel})], [["Lento", flt], ...ends, ...rows, ["Polttoainetta jäljellä", fuel]]);
  }
  const [o, u, d, i, air, blk] = f.slice(5, 11).map(tkMin), gap = (x, y) => (y - x + 1440) % 1440;
  if ([o, u, d, i, air, blk].includes(null) || Math.abs(gap(u, d) - air) > 1 || Math.abs(gap(o, i) - blk) > 1) return null;          // lento- ja porttiaika ovat viestissä valmiina: niistä näkee, että kentät ovat oikein
  let pil = 0, cab = 0; for (const m of t.matchAll(/,\s*[^,\s][^,]*,\s*\d+,(PF|PM|ARA|DUA|MMA|NNA)(?=,)/g)) if (/^(MMA|NNA)$/.test(m[1])) cab++; else pil++;
  // polttoaineet miehistön jälkeen: [tankatut litrat, tiheys,] portilla, ilmaan noustessa, laskeutuessa, perillä, kulutus. Kulutuksen pitää täsmätä, muuten kohtia ei näytetä
  const q = (t.split("SUP:")[1] || "").split(",").map(x => x.trim()).filter(Boolean), at = q.findIndex((x, n) => { const v = q.slice(n, n + 5); return v.length === 5 && v.every(y => /^\d{1,4}$/.test(y)) && +v[0] >= +v[1] && +v[1] > +v[2] && +v[2] >= +v[3] && Math.abs(v[0] - v[2] - v[4]) <= 2; });
  const fu = at < 0 ? [] : q.slice(at, at + 5), [lit, den] = at > 1 ? q.slice(at - 2, at) : [], up = ton(fu[0]) && /^\d{3,6}$/.test(lit || "") && /^0?[78]\d\d$/.test(den || "") && lit * den / 1e5 <= +fu[0] ? +lit : 0, mon = "JANFEBMARAPRMAYJUNJULAUGSEPOCTNOVDEC".indexOf(h[3]);
  const day = mon < 0 || mon % 3 ? "" : new Date(Date.UTC(2000 + +h[4], mon / 3, +h[2], 0, o)).toLocaleDateString(LOC());          // lähtöpäivä omassa ajassa kuten kellonajatkin
  return out("Lennon yhteenveto", [T("lentoaika {t}", {t: tkSpan(air)}), ton(fu[4]) ? T("polttoainetta kului {n}", {n: ton(fu[4])}) : ""], [["Lento", flt], ["Päivämäärä", day], ...ends, ["Lähti portilta", clk(o)], ["Nousi ilmaan", clk(u)], ["Laskeutui", clk(d)], ["Saapui portille", clk(i)],
    ["Lentoaika", tkSpan(air)], ["Portilta portille", tkSpan(blk)], ["Tankattu (päätelty)", up ? tkNum(up) + " l" : ""], ["Polttoaine lähtiessä", ton(fu[0])], ["Polttoaine perillä", ton(fu[3])], ["Polttoainetta kului", ton(fu[4])],
    ["Miehistö", pil ? T("ohjaajia {a}, matkustamossa {b}", {a: pil, b: cab}) : ""]]);
}
// ATR 42/72:n raportti "A24/ATR7250024,1,1/A1…/B1DATE,GMT,FLT/B2DEC31,2212,1045/C1…": otsikossa raportin numero ja konetyyppi, riveillä kirjain ja
// järjestysnumero, välilyöntien tilalla pilkut. Raportit 22 (lennon viat), 23 (maakoe) ja 24 (heti hälytyksestä lennolla) ovat ATR:n MPC-asiakirjan nimiä;
// kentät on päätelty viestistä: hälytyksen kellonaika, MC tai MW, varoituspaneelin valo, hälytyksen nimi, tietokone ja selitys.
const TK_CAP = {"ANTI ICING": 30, "DE ICING": 30, AIR: 21, ELEC: 24, "FLT CTL": 27, FUEL: 28, HYD: 29, WHEELS: 32, DOORS: 52};
const TK_ATR = {22: "Lennon vikaraportti", 23: "Maakokeen vikaraportti", 24: "Koneen varoitus"};
const TK_ATR_TXT = {MC: "Master Caution (keltainen huomiovalo)", MW: "Master Warning (punainen varoitusvalo)", "ICE DETECTED": "Jäätä havaittu", "ICE DETECTED WHILE D.ICE SYSTEM IS OFF": "Jäätä havaittu, kun jäänpoisto on pois päältä"};
function tkAtrEng(t) {          // ATR:n moottoriraportti: otsikkorivit "E1IAS,ALT,TAT" ja niiden alla arvot "E2230,.09000,-003"; kahdesta moottorista kaksi riviä
  const h = String(t || "").match(/^\s*A\d\d\/ATR(42|72)(\d)\d{4},[^/]*\//); if (!h || !/\/[A-Z]1TORQ,/.test(t)) return null;
  const g = {}, v = {}; for (const l of t.slice(h[0].length).split("/")) { const m = l.trim().match(/^([A-Z])(\d)(.*)$/); if (m) (g[m[1]] = g[m[1]] || [])[m[2]] = m[3].split(",").map(x => x.trim()); }
  for (const r of Object.values(g)) (r[1] || []).forEach((n, i) => { v[n] = r.slice(2).map(x => x[i]); });
  const n = (k, i) => { const x = parseFloat(String((v[k] || [])[i || 0] || "").replace(/^\./, "")); return isNaN(x) ? null : x; }, two = k => n(k, 0) == null || n(k, 1) == null ? null : [n(k, 0), n(k, 1)], row = (name, k, f) => { const x = two(k); return x && [T(name), f(x[0]), f(x[1])]; }, pc = x => dec(x.toFixed(1)) + " %", tq = two("TORQ"); if (!tq) return null;
  const gmt = String((v.GMT || [])[0] || "").match(/^([01]\d|2[0-3])([0-5]\d)$/), at = gmt ? tkClock(gmt[1] * 3600 + gmt[2] * 60) : "", alt = n("ALT") != null ? tkNum(n("ALT")) + " ft" : "";
  return {title: T("Moottoriraportti"), maybe: false, sum: [T("Vääntömomentti") + " " + tq.map(x => dec(x.toFixed(1))).join(" / ") + " %", alt].filter(Boolean), more: [],
    rows: [["Koneen tyyppi", `ATR ${h[1]}-${h[2]}00`], ["Lento", (v.FLT || [])[0]], ["Mittausaika", at], ["Korkeus", alt], ["Mittarinopeus", n("IAS") != null ? n("IAS") + " kt" : ""], ["Lämpötila anturissa", n("TAT") != null ? tkNum(n("TAT")) + " °C" : ""], ["Koneen paino", n("WGT") ? dec(n("WGT").toFixed(1)) + " t" : ""]].filter(r => r[1]).map(r => [T(r[0]), r[1]]),
    eng: [row("Vääntömomentti", "TORQ", pc), row("Potkurin kierrosluku (NP)", "NP", pc), row("Turbiinin lämpötila (ITT)", "ITT", x => Math.round(x) + " °C"), row(TK_ENGINE.FF, "FF", x => tkNum(x) + " kg/h")].filter(Boolean)};
}
function tkAtr(t, rx) {
  const h = t.match(/^\s*A(\d\d)\/ATR(42|72)(\d)\d{4},[^/]*\//); if (!h) return null;
  const type = `ATR ${h[2]}-${h[3]}00`, ev = [], tr = (s, src) => TK_ATR_TXT[s] ? T(TK_ATR_TXT[s]) + (src ? ` (${s})` : "") : s; let a = "", n = 0, head = "", when = "", flt = "", old = "";
  for (const raw of t.slice(h[0].length).split("/")) {
    const l = raw.trim(), next = a + (n + 1), m = l.match(/^([A-Z])(\d)/); if (!m) continue;
    const seq = a && l.startsWith(next), s = l.slice(seq ? next.length : 2).split(",").map(x => x.trim()).filter(Boolean).join(" ").replace(/\s+/g, " "); [a, n] = seq ? [a, n + 1] : [m[1], +m[2]];
    if (a === "A") head += " " + s;
    const b = a === "B" && s.match(/^([A-Z]{3})(\d\d) (\d\d)(\d\d)(?: (\w+))?$/); if (b) { when = tkClock(b[3] * 3600 + b[4] * 60); flt = b[5] || ""; old = rx ? tkOldDay(rx, TK_MON.indexOf(b[1]), +b[2], b[3] * 3600 + b[4] * 60) : ""; }
    if (a < "C" || !s) continue;
    const c = s.match(/^([01]\d|2[0-3])\.([0-5]\d)\.([0-5]\d) (.+)$/); let e = ev[ev.length - 1];
    if (c) { if (!e || e.txt.length || e.mfc) ev.push(e = {at: tkClock(c[1] * 3600 + c[2] * 60 + +c[3]), lamp: "", cap: "", mfc: "", txt: [], why: []}); if (c[4] === "MC" || c[4] === "MW") e.lamp = c[4]; else e.cap = e.cap || c[4]; continue; }
    if (!e) continue;
    const p = s.match(/^MFC((?:[12][AB]\.?)+)/); if (p) e.mfc = "MFC " + p[1].match(/[12][AB]/g).join(", "); else (e.mfc ? e.why : e.txt).push(s);
  }
  if (!/ CMC /.test(head + " ")) return {title: T("Koneen tekninen raportti"), sum: [type], rows: [], eng: [], more: []};
  const rows = [["Koneen tyyppi", type], ["Lento", flt]], sys = e => { const k = TK_CAP[e.cap] ? TK_ATA[TK_CAP[e.cap]] : /^ENG\b/.test(e.cap) ? "Moottorit" : ""; return k ? T(k) : e.cap; };
  ev.forEach((e, i) => { if (ev.length > 1) rows.push(["", T("Vika {n}", {n: i + 1})]);
    rows.push(["Hälytyksen aika", e.at && old + e.at], ["Varoitusvalo", tr(e.lamp)], ["Järjestelmä", sys(e) + (e.cap && sys(e) !== e.cap ? ` (${e.cap})` : "")], ["Varoitus", tr(e.txt.join(" "), true)], ["Selitys", tr(e.why.join(" "), true)], ["Ilmoittava tietokone", e.mfc]); });
  rows.push(["Raportin aika", when && old + when]);
  const e = ev[0], sum = e ? [sys(e), tr(e.why.join(" ") || e.txt.join(" ")), ev.length > 1 ? T("yhteensä {n} vikaa", {n: ev.length}) : e.at && old + e.at] : [type, when && old + when];
  return {title: T(TK_ATR[h[1]] || "Vikailmoitus"), sum: sum.filter(Boolean), rows: rows.filter(r => r[1]).map(r => [r[0] ? T(r[0]) : "", r[1]]), eng: [], more: []};
}
// pitkä viesti näytetään lyhennettynä: koneelle tarkoitettu data kahtena rivinä, luettava teksti (sää, ATIS, miehistön viestit) pidempään
function tkReadable(t) {
  const w = t.split(/[\s/]+/).filter(Boolean), a = w.filter(x => /^[A-Za-zÅÄÖåäö][A-Za-zÅÄÖåäö'-]{1,15}[.,:;]?$/.test(x));
  return a.length >= 5 && a.join("").length > .4 * w.join("").length;
}
function tkCut(t) {          // lyhennetty teksti tai null, kun viesti mahtuu näkyviin kokonaan
  const [n, rows] = tkReadable(t) ? [900, 14] : [200, 2], lines = t.split(/\r?\n/);
  if (t.length <= n * 1.25 && lines.length <= rows + 1) return null;
  return lines.slice(0, rows).join("\n").slice(0, n).trimEnd() + " …";
}
function tkLoad() {
  if (tkState) return;
  tkState = 1;
  const v = "?v=" + encodeURIComponent((S && S.version) || ""), s = document.createElement("script");
  s.src = "/static/vendor/acars/acars-decoder.js" + v; s.async = true;
  s.onerror = () => { tkState = 3; };
  s.onload = async () => {
    try { tkDec = new window.AcarsDecoder.MessageDecoder(); } catch (e) { tkState = 3; return; }
    try { tkPlaces = await (await fetchT("/static/vendor/acars/airports.json" + v, 20000)).json(); } catch (e) { /* nimet puuttuvat: tunnukset riittävät */ }
    try { tkAirl = await (await fetchT("/static/vendor/acars/airlines.json" + v, 20000)).json(); } catch (e) { /* yhtiön nimi jää pois */ }
    tkState = 2; if (TAB === "valvonta") renderAcars(); else if (covAdsb && covMap && covMap.hasLayer(covAdsb)) renderAdsb();
  };
  document.head.appendChild(s);
}
const tkPlace = c => { c = String(c || "").trim().toUpperCase(); const i = c.length === 3 ? tkPlaces.iata[c] || "" : c, n = tkPlaces.icao[i] || TK_FIR[c] || ""; return n ? n + " (" + c + ")" : c; };
const tkCity = c => { c = String(c || "").trim().toUpperCase(); return tkPlaces.icao[c.length === 3 ? tkPlaces.iata[c] : c] || c; };
function tkClock(v) {          // viestissä on UTC-kellonaika; päivä voi puuttua tai olla väärä, joten näytetään vain kello omassa ajassa
  const s = ((Math.round(Number(v)) % 86400) + 86400) % 86400, d = new Date(now() * 1000);
  d.setUTCHours(Math.floor(s / 3600), Math.floor(s / 60) % 60, s % 60, 0);
  const day = new Date().toDateString(), same = [0, -1, 1].map(k => d.getTime() + k * 864e5).find(x => new Date(x).toDateString() === day);          // illan UTC-aika on Suomessa jo seuraavan päivän puolella: pysytään tässä päivässä, ettei aikaan tule väärää päivämäärää
  return hmTime((same || d.getTime()) / 1000);
}
const tkNum = v => dec(String(v).replace(/^(-?)([1-9]\d{3,})/, (a, s, d) => s + d.replace(/\B(?=(\d{3})+$)/g, " ")));          // tuhannet erotetaan vain kokonaisosasta: 0,4465 ja 461F5A jäävät ennalleen
const TK_UNIT = {feet: "ft", knots: "kt", degrees: "°", mach: "", C: "°C", "% rpm": "%", hours: "h", minutes: "min", pounds: "lb", psia: "psi", "% MAC": "% MAC"};
function tkValue(i, raw) {
  const c = i.code, v = String(i.value == null ? "" : i.value).trim();
  if (["ORG", "DST", "ALT_DST", "LAND", "ATIS_ARPT", "GND_ADDR"].includes(c)) return tkPlace(v);
  if (c === "ARWY" || c === "DEPRWY") return v.replace(/^(\d\d)O$/, "$1");          // Boeing 737: "15O" = kiitotie 15, ei rinnakkaista
  if (TK_TIMES.has(c)) { const m = v.match(/(\d{2}):(\d{2})(?::(\d{2}))?/); return m ? tkClock(m[1] * 3600 + m[2] * 60) : v; }
  const pair = v.split(" / "); if (pair.length === 2 && pair.every(x => /^-?[\d.]/.test(x))) { const a = pair.map(x => tkValue({code: c, value: x}, raw)); return a[0] === a[1] ? a[0] : a.join(" / "); }
  const nice = tkNice(c, v); if (nice) return nice;
  const m = v.match(/^(-?\d+(?:\.\d+)?)(?:\s+(.*))?$/); if (!m || /[NSEW],/.test(v)) return v.split(" ").map(x => /^-?\d+\.\d+$/.test(x) ? dec(x) : x).join(" ");
  if (["FLIGHT", "TAIL", "CALLSIGN", "AGATE", "DGATE"].includes(c)) return v;
  const u = c === "TATEMP" || c === "OATEMP" ? "°C" : c === "HDG" || c === "TRK" ? "°" : (m[2] || "") in TK_UNIT ? TK_UNIT[m[2]] : m[2] || "";
  if (c === "GWT" && u === "kg") return dec((m[1] / 1000).toFixed(1)) + " t";
  return tkNum(m[1]) + (u === "°" ? u : u ? " " + u : "");
}
function tkEngines(p) {          // samat mittaukset kummastakin moottorista vierekkäin
  const out = [], rest = [], by = new Map();
  for (const x of p) { if (TK_ENGINE[x.code]) { if (!by.has(x.code)) by.set(x.code, []); by.get(x.code).push(x); } else rest.push(x); }
  const f = x => x == null ? "" : x.code === "ESN" ? String(x.value) : tkNum(x.value) + (x.unit ? " " + (TK_UNIT[x.unit] || x.unit) : "");
  for (const c of Object.keys(TK_ENGINE)) { const a = by.get(c); if (!a) continue; if (a.length === 2) out.push([T(TK_ENGINE[c]), f(a[0]), f(a[1])]); else rest.push(...a); }
  return [out, rest.map(x => [`${x.name}${x.line ? ` (${x.line} ${x.code})` : ""}`, f(x)])];
}
function tkAtc(m) {          // CPDLC suoraan dumpvdl2:lta
  const line = p => { const t = TK_ATC[p.l]; return t ? T(t, {a: /^[A-Z]{4}$/.test(p.v[0] || "") ? tkPlace(p.v[0]) : dec(p.v[0] || ""), b: dec(p.v[1] || "")}) : null; };
  const own = m.atc.map(line);
  const plain = s => s === "UPLINK TIMESTAMP INDICATES FUTURE TIME" ? T("viestin aikaleima on koneen kellon mukaan tulevaisuudessa") : s.startsWith("ERROR ") ? T("Virheilmoitus") + " (" + s.slice(6) + ")" : s;
  return {title: T(m.up ? "Lennonjohto koneelle" : "Kone lennonjohdolle"), sum: own.map((x, i) => x || plain(String(m.text || "").split("\n")[i] || "")).filter(Boolean), rows: [], eng: [], more: []};
}
function tkRaw(m) {
  const k = m.label + "|" + (m.inner ? m.inner.l : "") + "|" + m.text;
  if (tkCache.has(k)) return tkCache.get(k);
  let r = null, inner = null;          // pakatun viestin (MA) kirjasto avaa ja tulkitsee itse: otetaan avattu teksti talteen, jotta sen voi näyttää
  const dec0 = tkDec.decode; if (m.label === "MA" && !m.inner) tkDec.decode = function (x, o) { if (x && x.text !== m.text) inner = x; return dec0.call(this, x, o); };
  try { r = tkDec.decode(m.inner ? {label: m.inner.l, sublabel: m.inner.s, text: m.text} : {label: m.label, text: m.text}); } catch (e) { r = null; } finally { if (tkDec.decode !== dec0) { delete tkDec.decode; if (tkDec.decode !== dec0) tkDec.decode = dec0; } }
  if (r && !r.decoded && /^\s*\/\/\d/.test(m.text)) try { r = tkDec.decode({label: m.label, text: tkClean(m.text)}); } catch (e) { r = null; }
  const d = r && r.decoded && r.formatted && r.formatted.description;
  if (m.label === "MA" && r && /^Unknown/.test(d || "") && r.remaining && r.remaining.text)          // pakkaus aukesi, mutta sisältöä ei tunneta
    r = {d: "MIAM Message", raw: {text: r.remaining.text}, items: r.formatted.items || []};
  else r = d && !/^Unknown|^Not Decoded/i.test(d) ? {d, raw: r.raw || {}, items: r.formatted.items || []} : null;
  if (r && inner && inner.text) r.open = String(inner.text);
  if (tkCache.size > 800) tkCache.delete(tkCache.keys().next().value);
  tkCache.set(k, r); return r;
}
function tulkkaa(m) {          // viesti → {title, sum, rows, eng, more} tai null, kun viestiä ei tunneta
  if (m.atc) return tkAtc(m);
  if (m.link) return tkLink(m);
  if (m.adsc) return tkAdsc(m);
  if (m.part) return tkPart(m);
  const flt = tkFaults(m) || tkAtrEng(m.text) || tkAtr(m.text || "", m.t); if (flt) return flt;
  if (tkState !== 2 || !m.text) return null;
  const xml = tkRes(m.text) || tkLinkState(m.text) || tkFde(m.text) || tkWx81(m.text) || tkFlr(m.text) || tkTrackText(m) || tkCms(m.text) || tkRoute(m.text) || tkMove(m.text) || tkCompany(m) || tkAirPosText(m.text, m) || tkCruise(m.text, m.reg) || tkPrmText(m.inner ? m.text : tkOpened(m)) || tkGenx(m.text); if (xml) return xml;
  const r = tkRaw(m), ssr = tkReadable(m.text) ? tkSsr(m.text) : []; if (!r && ssr.length) return {title: T("Vapaa teksti"), sum: ssr.slice(0, 1).map(x => x[1]), rows: ssr, eng: [], more: []};
  const s0 = !r && tkSs(m.text); if (s0) { const h = m.text.match(/^SS03\S*(?: +\d+)?\r?\n\S+ +([A-Z]{3}\d{1,4}[A-Z]?)([A-Z]{4})([A-Z]{4})\d/); return {title: T("Koneen tekninen raportti"), maybe: true, sum: [h ? tkCity(h[2]) + " → " + tkCity(h[3]) : "", s0.alt].filter(Boolean), rows: [...(h ? [[T("Lento"), h[1]], [T("Lähtöpaikka"), tkPlace(h[2])], [T("Määränpää"), tkPlace(h[3])]] : []), ...s0.rows], eng: [], more: []}; }
  if (!r) return m.inner ? {title: T(TK_TITLE["MIAM Message"]), sum: [], rows: [], eng: [], more: []} : null;
  const cms = tkCms(r.raw.text || r.open || ""); if (cms) return cms;
  if (r.raw.ata_chapter && (r.raw.warning_message || r.raw.fault_message)) return tkCfds(r.raw);
  const w = r.raw, mt = w.maintenance || {}, name = /^\s*\d\w{3} ETA\s/.test(m.text) ? "ETA Report" : mt.name && TK_TITLE[mt.name] ? mt.name : r.d;
  const code = v => String(v || "").replace(/^([A-Z]{4})[(.].*$/, "$1"), a = code(w.departure_icao || w.departure_iata), b = code(w.arrival_icao || w.arrival_iata), sum = [];          // "GCTS(07)..ABCDE.Z999…": perässä kiitotie ja reitti
  if (a && b) sum.push(tkCity(a) + " → " + tkCity(b)); else if (b) sum.push("→ " + tkCity(b));
  const ev = [["out_time", "OUT"], ["off_time", "OFF"], ["on_time", "ON"], ["in_time", "IN"], ["eta_time", "ETA"]].filter(x => w[x[0]] != null && !isNaN(w[x[0]]));
  for (const [k, c] of ev) sum.push((ev.length === 1 && TK_EVENT.has(TK_TITLE[name]) ? "" : T(TK_ITEM[c]) + " ") + tkClock(w[k]));          // otsikko kertoo jo, mistä ajasta on kyse
  if (w.atis_airport) sum.push(tkPlace(w.atis_airport)); else if (/^[A-Z]{4}$/.test(w.ground_address || "") && /^(AFN|CPDLC|ADS-C)/.test(r.d)) sum.push(tkPlace(w.ground_address));
  if (w.arrival_gate) sum.push(T(TK_ITEM.AGATE) + " " + w.arrival_gate);
  const pos0 = tkPos(m), pos = !a && pos0, late = pos0 ? tkLate(m, pos0) : ""; if (late) sum.unshift(late);
  if (w.altitude && !a) sum.push(tkNum(w.altitude) + " ft");
  if (pos && covHome()) sum.push(tkFar(pos));
  if (w.text && sum.length < 2 && !tkReadable(m.text)) sum.push(String(w.text).replace(/\s+/g, " ").slice(0, 160));
  const rows = [], more = [];
  const eng2 = []; for (const i0 of r.items) {
    const i = TK_ALIAS[i0.code] ? {...i0, code: TK_ALIAS[i0.code]} : i0, two = TK_PAIR[i.code] && String(i.value).split(" / ");          // matkalennon suoritusarvot: moottorien arvot ovat samassa kentässä "83.9 % / 83.9 %"
    if (two && two.length === 2) { eng2.push([T(TK_ENGINE[TK_PAIR[i.code]]), ...two.map(x => i.code === "ENGINE_SERIAL" ? x : tkValue({code: i.code, value: x}, w))]); continue; }
    if (i.code === "TIME" && /^\d\d:\d\d:\d\d$/.test(i.value)) { rows.push([T("Mittausaika"), tkUtc(i.value)]); continue; }
    if (i.code === "WXOBS") { const o = tkObs(i.value, r.items.filter(x => x.code === "WXOBS").length === 1); if (o) { rows.push(...o.rows); if (o.sum) sum.push(o.sum); continue; } }
    if (i.code === "DST" && /^[A-Z]{4}[(.]/.test(i.value)) { rows.push([T(TK_ITEM.ROUTE), i.value.replace(/^[A-Z]{4}(?:\(\w+\))?\.*/, "").split(/\.+/).join(" ")]); if (!rows.some(x => x[0] === T(TK_ITEM.DST))) rows.push([T(TK_ITEM.DST), tkPlace(b)]); continue; }
    if (i.code === "WIND" && i.label === "Cruise Wind") { more.push([i.label, tkValue(i, w)]); continue; }
    if (i.code === "ROUTE" && !/>/.test(i.value) && rows.some(x => x[0] === T(TK_ITEM.ROUTE))) continue;          // lähestymisen alkupiste toistuu omana reittinään
    if (TK_SKIP.has(i.code) || i.code === "PARAM" || i.code === "ALT_DST" && b && i.value === b) continue;          // varakenttä on sama kuin määränpää: sitä ei ole annettu
    if (TK_ITEM[i.code]) { const r = [T(TK_ITEM[i.code]), tkValue(i, w)]; if (!rows.some(x => x[0] === r[0] && x[1] === r[1])) rows.push(r); } else more.push([i.label, /Serial|Trigger|Counter|unscaled|Date/.test(i.label) ? dec(String(i.value)) : tkValue(i, w)]);
  }
  for (const x of tkFuel(m, rows)) rows.push(x);
  const a02 = /^A(?:02|3\d\d)/.test(m.text) && tkA02Pos(m.text), ss = tkSs(m.text), now8 = /\/C1[^,/]*,[^,/]*,8\d{3},/.test(m.text);          // laukaisukoodi 8…: maa-asema pyysi raportin, joten kone voi olla laskussa
  if (a02) rows.push([T("Sijainti"), a02.where], [T("Tuuli"), a02.wind]); if (ss) { rows.push(...ss.rows); sum.push(ss.alt); }
  for (const x of tkOooi(m, rows)) rows.push(x);
  const off = tkClockOff(m); if (off != null) { sum.push(T("koneen kello väärässä")); rows.push(tkOffRow(off)); }
  if (TK_TITLE[name] === "Sääpyyntö" && !sum.length) { const c = (m.text.match(/^\s*[A-Z]{4}(?: [A-Z]{4})*(?=-)/) || [""])[0].trim().split(" ").filter(Boolean); if (c.length) sum.push(c.slice(0, 6).map(tkCity).join(", ")); }
  if (/^PRG\//.test(m.text) && w.flight_number) rows.unshift([T("Lento"), w.flight_number]);
  const obs = r.items.filter(i => i.code === "WIND" && /@/.test(i.value)).length || (x => x > 1 ? x : 0)(r.items.filter(i => i.code === "WXOBS").length); if (obs) sum.push(T(obs === 1 ? "1 havainto" : "{n} havaintoa", {n: obs}));
  const wr = tkWindReq(m.text); if (wr) { sum.push(...wr.sum); rows.push(...wr.rows); }
  if (m.label === "80") {          // ohjaajien teksti kenttien perässä; Norwegianin polttoaine on kymmeninä kiloina (päätelty: 0299 juuri ennen laskeutumista)
    const free = tkFree(m.text), f = rows.find(x => x[0] === T(TK_ITEM.FOB)), n = (m.text.match(/\/FOB (\d{4})\b/) || [])[1]; if (free) rows.push([T("Vapaa teksti"), free]);
    if (f && n && /^(DY|D8|NOZ|NSZ)/.test(m.flight || "")) { f[0] = T("Polttoainetta jäljellä (päätelty)"); f[1] = dec((n / 100).toFixed(1)) + " t"; }
  }
  rows.push(...ssr); if (ssr.length) sum.push(ssr[0][1]);
  const [eng, rest] = tkEngines(mt.parameters || []), n1 = (eng.length ? eng : eng2).find(x => x[0] === T(TK_ENGINE.N1)), itt = tkItt(m.text);
  if (itt) return {title: T("Moottoriraportti"), maybe: true, sum: [...sum.slice(0, 1), ...itt.sum], rows: [...rows.filter(r => r[0] !== T("Mittausaika")), ...itt.rows], eng: itt.eng, more};
  if (n1) { sum.push(`N1 ${n1[1].replace(" %", "")} / ${n1[2]}`); const alt = rows.find(x => x[0] === T(TK_ITEM.ALT)); if (alt) sum.push(alt[1].split(" / ")[0]); }
  const rq = name.match(/^(Request|Response|Reject) for (.+)$/), rep = tkReport(mt, w, r.open || m.text), rj = m.text.match(/^REJ[A-Z]{3},([01]\d|2[0-3])([0-5]\d)([0-5]\d),/);
  sum.push(...rep.sum.filter(Boolean)); rows.push(...rep.rows.filter(x => x[1]).map(x => [T(x[0]), x[1]])); if (rj) sum.push(tkClock(rj[1] * 3600 + rj[2] * 60 + +rj[3]));
  const own = now8 ? {"Matkalennon suoritusarvot": "Lennon suoritusarvot", "Moottorien matkalentoraportti": "Moottoriraportti"}[TK_TITLE[name]] : "";
  return {title: rep.title || (own ? T(own) : TK_TITLE[name] ? T(TK_TITLE[name]) : rq && TK_TITLE[rq[2]] ? T(TK_TITLE[rq[1]]) + ": " + T(TK_TITLE[rq[2]]) : name), maybe: !!rep.maybe || !!ss, sum: sum.slice(0, 4), rows, eng: eng.length ? eng : eng2, more: [...more, ...rest]};
}
const tkKey = m => (m.link ? ["L", m.link.k, m.link.gs, m.hex, m.t, m.link.n] : m.k ? [m.k, m.hex, m.label] : [m.t, m.hex, m.label, m.msgno]).join("|");          // k: palat, joiden rivi täydentyy
const tkMemo = new Map();
function tkHtml(m) {          // lista piirretään uudelleen joka viestistä: valmis solu muistetaan
  const k = tkKey(m), q = [k, m.k ? m.text.length + (m.part ? "p" : "") : "", tkOpen.has(k), tkOpen.has(k + "|+"), tkOpen.has(k + "|t"), tkState, LOC(), covHome(), m.link || m.adsc ? ACGS.length : ""].join("|");
  if (!tkMemo.has(q)) { if (tkMemo.size > 900) tkMemo.clear(); tkMemo.set(q, tkCell(m, k)); }
  return tkMemo.get(q);
}
function tkBlocks(l) {          // kuullut osat: ["B", "C", "E"] → "B–C, E"
  const c = x => /^\d+$/.test(x) ? +x : x.charCodeAt(0), out = [];
  for (const x of l) { const p = out[out.length - 1]; if (p && c(x) === c(p[1]) + 1) p[1] = x; else out.push([x, x]); }
  return out.map(p => p[0] === p[1] ? p[0] : p[0] + "–" + p[1]).join(", ");
}
function tkCell(m, k) {          // viestin solu: selkokielinen rivi, tiedot avattuna ja aina alkuperäinen viesti
  const op = tkOpened(m), raw = op || m.text || "", cut = tkCut(raw), all = tkOpen.has(k + "|t"), x0 = tulkkaa(m), x = op && x0 ? {...x0, more: [...x0.more, [T("Pakattu viesti"), m.text]]} : x0, open = tkOpen.has(k), n = x ? x.rows.length + x.eng.length + x.more.length : 0;
  const tr = r => `<tr><td class="muted">${esc(r[0])}</td>${r.slice(1).map(v => `<td>${esc(v)}</td>`).join("")}</tr>`;
  return (x ? `<div class="tk"><b>${esc(x.title)}</b>${x.sum.length ? " · " + x.sum.map(esc).join(" · ") : ""}${x.maybe ? ` <span class="muted">${esc(T("(todennäköinen tulkinta)"))}</span>` : ""}${n ? ` <button type="button" class="linkbtn" data-tk="${esc(k)}" aria-expanded="${open}">${esc(T(open ? "Piilota tiedot" : "Näytä tiedot"))}</button>` : ""}</div>` : "")
    + (x && open ? `<div class="tkbox">${x.rows.length ? `<table>${x.rows.map(tr).join("")}</table>` : ""}`
      + (x.eng.length ? `<table><tr><th></th><th>${esc(T("Moottori {n}", {n: 1}))}</th><th>${esc(T("Moottori {n}", {n: 2}))}</th></tr>${x.eng.map(tr).join("")}</table>` : "")
      + (x.more.length ? `<div class="tkmore"><button type="button" class="linkbtn" data-tk="${esc(k)}|+" aria-expanded="${tkOpen.has(k + "|+")}">${esc(T("Muut tiedot (englanniksi)"))} ${tkOpen.has(k + "|+") ? "▴" : "▾"}</button></div>${tkOpen.has(k + "|+") ? `<table>${x.more.map(tr).join("")}</table>` : ""}` : "") + "</div>" : "")
    + (raw ? `<span class="tkraw${tkReadable(raw) ? "" : x ? " tkdata muted" : " tkdata"}">${esc(cut && !all ? cut : raw)}</span>` : x ? "" : `<span class="muted">${esc(T(ACARS_LABEL[m.label] ? "{l}, ei tekstiä" : "ei tekstiä", {l: T(ACARS_LABEL[m.label] || "")}))}</span>`) + `${cut ? ` <button type="button" class="linkbtn" data-tk="${esc(k)}|t" aria-expanded="${all}">${esc(all ? T("Lyhennä viesti") : T("Näytä koko viesti ({n} merkkiä)", {n: raw.length.toLocaleString(LOC())}))}</button>` : ""}${op ? ` <span class="muted">${esc(T("(avattu pakatusta viestistä)"))}</span>` : ""}${m.part ? ` <span class="muted">${esc(m.num && m.blk && m.blk.length ? T("(vajaa viesti {n}, osat: {b})", {n: m.num, b: tkBlocks(m.blk)}) : T("(osa viestistä, loput puuttuvat)"))}</span>` : ""}`;
}
const tkShort = m => { const x = tulkkaa(m); return x ? [x.title, ...x.sum].join(" · ") : m.text; };          // yhdelle riville: konetaulukko ja kartan kortti
$("acBody").addEventListener("click", e => {
  const b = e.target.closest("[data-tk]"); if (!b) return;
  const k = b.dataset.tk; if (tkOpen.has(k)) tkOpen.delete(k); else tkOpen.add(k);
  renderAcars(); const n = [...document.querySelectorAll("#acBody [data-tk]")].find(x => x.dataset.tk === k); if (n) n.focus();
});
