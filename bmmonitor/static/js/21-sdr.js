// SDR-tikut (0.54, Airspy 0.55): Ohjelma → SDR-tikku. Tikun käyttö valitaan tässä; tila tulee S.sdr:stä, asetukset tallentuvat sdr-osaan (sdr.py).
const SDR = {sig: "", busy: false, test: "", open: new Set(), rep: {}, err: ""};
const SDR_USE = {off: "Ei käytössä", aprs: "APRS-asemat", adsb: "Lentokoneet (ADS-B)", vdl2: "Lentokoneiden viestit (VDL2)", both: "Lentokoneet ja viestit vuorotellen", ais: "Laivat (AIS)", hf: "HF-kuuntelu (puhe, CW, FT8)"};
const SDR_CHIP = {aprs: "APRS", adsb: "Lentokoneet", vdl2: "VDL2", both: "Lentokoneet", ais: "Laivat", hf: "HF"};
const SDR_GAINS = [0, 8.7, 16.6, 20.7, 25.4, 29.7, 33.8, 38.6, 42.1, 44.5, 49.6];
const SDR_AIR_GAINS = [21, 20, 19, 18, 17, 16, 15, 14, 13, 12, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1, 0];      // Airspyn portaat, ei desibelejä
const sdrView = () => document.body.classList.contains("viewonly");
const sdrConf = id => (((S.config || {}).sdr || {}).sticks || []).find(s => s.id === id) || {};
const sdrOn = (...use) => (((S.config || {}).sdr || {}).sticks || []).some(s => use.includes(s.use));
const sdrVisible = () => { const g = $("sdrSec"); return !!S && TAB === "asetukset" && g.classList.contains("on") && g.offsetParent !== null; };

function sdrStatus(r) {      // [luokka, teksti]
  if (r.busy || SDR.test === r.id) return ["warn", T("Testataan…")];
  if (!r.here && r.use === "off") return ["muted", T("Ei kiinni")];
  if (!r.open && r.here) return ["bad", r.why];
  if (r.use === "off") return ["muted", T("Valitse, mitä tikku kuuntelee.")];
  if (r.use === "aprs" && r.rx_off) return ["warn", T("APRS-vastaanotto on pois päältä.")];
  if (r.st === "bad") return ["bad", r.error];
  if (r.st !== "ok") return ["warn", T("Käynnistyy…")];
  if ((r.far || []).includes(r.use) && !r.count && !r.msgs) return ["warn", T("Viritin {t} ei yllä tälle taajuudelle, joten mitään ei todennäköisesti kuulu. Valitse tikulle toinen käyttö tai taajuus.", {t: r.tuner})];
  if (r.use === "aprs") {
    const f = MHZ(sdrConf(r.id).hz || 144800000);
    return ["ok", r.count ? T("Kuuntelee {f}: {n} pakettia, viimeksi {a}", {f, n: r.count, a: ago(r.last)}) : T("Kuuntelee {f}, ei vielä paketteja", {f})];
  }
  if (r.use === "hf") { const h = S.sdr.hf || {}, f = `${MHZ(h.hz || 0)} ${h.m === "DIGI" ? T("Digi") : h.m || ""}`; return ["ok", r.count ? T("Kuuntelee {f}: {n} viestiä, viimeksi {a}", {f, n: r.count, a: ago(r.last)}) : T("Kuuntelee {f}", {f})]; }
  if (r.use === "ais") {
    if (!((S.config || {}).ais || {}).enabled) return ["warn", T("Laivat ovat pois päältä Valvonta-välilehdellä.")];
    return ["ok", r.msgs ? T("{m} laivaa kuuluu, {n} viestiä, viimeisin {a}", {m: r.ships, n: r.msgs, a: ago(r.last)}) : T("Kuuntelee 162 MHz:n AIS-kanavia, ei vielä laivoja")];
  }
  const air = r.count ? T("{n} lentokonetta kuuluu, {m} kartalla", {n: r.count, m: r.planes}) + (r.rate && r.now === "adsb" ? " · " + T("{n} viestiä/s", {n: Math.round(r.rate).toLocaleString(LOC())}) : "") : T("Kuuntelee 1090 MHz, ei vielä lentokoneita");
  const msg = r.msgs ? T("{n} viestiä, viimeisin {a}", {n: r.msgs, a: ago(r.last)}) : r.frames ? T("Kanavilla on liikennettä, mutta ei vielä viestejä") : T("Kuuntelee 137 MHz:n aluetta, ei vielä viestejä");
  if (r.use !== "adsb" && !((S.config || {}).acars || {}).enabled) return ["warn", T("Lentokoneiden viestit ovat pois päältä Valvonta-välilehdellä.")];
  return ["ok", r.use === "adsb" ? air : r.use === "vdl2" ? msg : `${air} · ${msg} · ${T(r.now === "vdl2" ? "nyt viestien vuoro" : "nyt lentokoneiden vuoro")}`];
}
function sdrTestLine(t) {
  if (!t) return "";
  return t.ok ? `<span class="ok">${esc(T("Tikku toimii. Viritin: {t}.", {t: t.tuner || "–"}))}</span>` : `<span class="bad">${esc(t.error)}</span>`;
}
const sdrUseOpts = (r, use) => Object.keys(SDR_USE).map(k => `<option value="${k}"${k === use ? " selected" : ""}>${esc(T(SDR_USE[k]) + ((r.far || []).includes(k) ? " – " + T("viritin ei yllä") : ""))}</option>`).join("");
// lentokoneita on kuunneltu yli 5 minuuttia kuulematta yhtään: todennäköisin syy on antenni; pienennetty vahvistus kerrotaan ensin
const sdrLowGain = r => { const g = sdrConf(r.id).gain, a = r.gains || SDR_GAINS; return r.family !== "airspy" && g != null && a.length > 1 && g < Math.max(...a) ? g : null; };
const sdrQuiet = r => (r.use === "adsb" || r.use === "both") && r.st === "ok" && r.quiet >= 5
  ? (sdrLowGain(r) == null ? "" : T("Vahvistus on {g} dB. Valitse Vahvistus: Automaattinen, niin lentokoneille käytetään suurinta vahvistusta.", {g: dec(sdrLowGain(r))}) + " ")
    + T("Yhtään lentokonetta ei ole kuulunut {n} minuuttiin. Lentokoneet lähettävät 1090 MHz:llä, jota VHF-antenni ja pitkä kaapeli vaimentavat. Kokeile noin 7 cm:n piiska-antennia ikkunan ääressä.", {n: r.quiet}) : "";
const SDR_VDL2 = Array.from({length: 16}, (_, i) => 136600000 + i * 25000);          // valittavat kanavat 136,600–136,975 MHz
const sdrMhz = hz => dec((hz / 1e6).toFixed(3));
function sdrChans(r) {      // kanavat, joita viesteille kuunnellaan: määrä ja milloin kanavalla on viimeksi ollut liikennettä
  if (!(r.use === "vdl2" || r.use === "both") || r.st !== "ok" || !(r.chan || []).length) return "";
  return `<div class="hint sdrch">${esc(T("Kanavat (MHz):"))} ${r.chan.map(([hz, msgs, f, t]) => `<span class="${msgs ? "ok" : f ? "" : "muted"}"><b>${esc(sdrMhz(hz))}</b> ${esc(!f ? T("ei vielä mitään") : (msgs === 1 ? T("1 viesti") : msgs ? T("{n} viestiä", {n: msgs}) : T("liikennettä")) + aisAge(t))}</span>`).join(" · ")}</div>`;
}
function sdrChanSet(c, dis) {      // kanavien valinta: automaattinen tai omat
  const auto = (S.sdr.vdl2 || []), own = c.vdl2 || [], all = [...new Set([...SDR_VDL2, ...own])].sort((a, b) => a - b);
  return `<div class="fld sdrvdl"><label>${esc(T("VDL2-kanavat"))}</label><select data-s="vdlm"${dis}><option value="">${esc(T("Automaattinen"))}</option><option value="own"${own.length ? " selected" : ""}>${esc(T("Omat kanavat"))}</option></select>
    ${own.length ? `<div class="checks">${all.map(hz => `<label><input type="checkbox" data-s="vdl" value="${hz}"${own.includes(hz) ? " checked" : ""}${dis}> ${esc(sdrMhz(hz))}</label>`).join("")}</div>` : ""}
    <div class="hint">${esc(own.length ? T("Kaikkia valittuja kuunnellaan yhtä aikaa, enintään 8 kanavaa. {f} MHz on käytössä kaikkialla.", {f: sdrMhz(136975000)}) : T("Kotisijainnin mukaan: {l} MHz. Kaikkia kuunnellaan yhtä aikaa.", {l: auto.map(sdrMhz).join(" · ")}))}</div></div>`;
}
function sdrCard(r) {
  const gains = r.gains || SDR_GAINS, air = r.family === "airspy", c = sdrConf(r.id), use = c.use || "off", pre = S.sdr.aprs || [], hz = c.hz || (pre[0] || {}).hz || 144800000, own = use === "aprs" && !pre.some(p => p.hz === hz);
  const dis = sdrView() ? " disabled" : "", f = (l, x, h) => `<div class="fld"><label>${esc(T(l))}</label>${x}${h ? `<div class="hint">${esc(T(h))}</div>` : ""}</div>`;
  const opt = (v, t, s) => `<option value="${esc(v)}"${s ? " selected" : ""}>${esc(t)}</option>`;
  const set = r.open || c.id ? `<div class="frow">
      ${f("Käyttö", `<select data-s="use"${dis}>${sdrUseOpts(r, use)}</select>`)}
      ${use === "aprs" ? f("Taajuus", `<select data-s="pre"${dis}>${pre.map(p => opt(p.hz, `${MHZ(p.hz)} · ${T(p.n)}`, p.hz === hz)).join("")}${opt("", T("Muu taajuus…"), own)}</select>`) : ""}
      ${own ? f("MHz", `<input type="text" inputmode="decimal" data-s="mhz" value="${esc(dec(hz / 1e6))}" style="width:100px"${dis}>`) : ""}
    </div>
    ${use === "both" ? `<div class="hint">${esc(T("Kaksi minuuttia lentokoneita, minuutti viestejä. Koneet pysyvät kartalla viestien ajan. Kahdella tikulla molempia voi kuunnella koko ajan."))}</div>` : use === "vdl2" ? `<div class="hint">${esc(T("Lentoyhtiöiden ja koneiden tekstiviestit. Viestit näkyvät Valvonta-välilehdellä ja koneen tiedoissa kartalla, vain tässä ohjelmassa."))}</div>`
      : use === "ais" ? `<div class="hint">${esc(T("Laivojen lähettämät sijainnit ja tiedot, molemmat AIS-kanavat. Laivat näkyvät APRS-kartalla ja Valvonta-välilehdellä. Kuuluvuus riippuu antennin korkeudesta ja näkymästä vesialueelle."))}</div>`
      : use === "hf" && air ? `<div class="hint">${esc(T("Taajuus, ääni ja viestit ovat HF-välilehdellä. Alle 24 MHz:n taajuudet tarvitsevat HF-antennin ja SpyVerter-muuntimen, jonka siirto otetaan huomioon itsestään. SpyVerter voi tarvita virtansa syöttöjännitteestä (Lisäasetukset)."))}</div>`
      : use === "hf" ? `<div class="hint">${esc(T("Taajuus, ääni ja viestit ovat HF-välilehdellä. Lyhytaallot tarvitsevat HF-antennin ja tikun, jossa on HF-tulo (esim. RTL-SDR Blog V3 tai V4 tai DX Patrol). Muut tikut kuulevat vain yli 24 MHz:n taajuudet."))}</div>` : ""}
    ${r.edge && (use === "adsb" || use === "both") ? `<div class="hint">${esc(T("Viritin {t} kuulee lentokoneita heikommin kuin R820T2, koska 1090 MHz on sen alueen yläreunalla. Antenni kannattaa sijoittaa avoimelle paikalle.", {t: r.tuner.split(" ").pop()}))}</div>` : ""}
    ${use === "off" ? "" : `<details data-more="${esc(r.id)}"${SDR.open.has(r.id) ? " open" : ""}><summary>${esc(T("Lisäasetukset"))}</summary><div class="frow">
      ${f("Nimi", `<input type="text" data-s="name" maxlength="40" value="${esc(c.name || "")}" placeholder="${esc(r.name)}" style="width:170px"${dis}>`)}
      ${air ? f("Vahvistus", `<select data-s="gain"${dis}>${opt("", T("Automaattinen"), c.gain == null)}${SDR_AIR_GAINS.map(g => opt(g, g === 21 ? T("{n} (suurin)", {n: g}) : g, c.gain === g)).join("")}</select>`, "Pienennä, jos lähellä on vahvoja lähettimiä.")
        + f("Näytenopeus", `<select data-s="rate"${dis}>${opt("low", T("Pienin nopeus"), c.rate !== "high")}${opt("high", T("Suurin nopeus"), c.rate === "high")}</select>`, "Suurin nopeus kuormittaa tietokonetta ja USB-väylää enemmän. Kokeile sitä, jos pienimmällä ei kuulu mitään.")
      : gains.length < 2 ? "" : f("Vahvistus", `<select data-s="gain"${dis}>${opt("", T("Automaattinen"), c.gain == null)}${gains.concat(c.gain != null && !gains.includes(c.gain) ? [c.gain] : []).map(g => opt(g, dec(g) + " dB", c.gain === g)).join("")}</select>`, "Pienennä, jos lähellä on vahvoja lähettimiä.")}
      ${f("Taajuuskorjaus (ppm)", `<input type="number" data-s="ppm" min="-200" max="200" step="1" value="${+c.ppm || 0}" style="width:90px"${dis}>`, "Uusissa tikuissa yleensä 0.")}
      ${use === "vdl2" || use === "both" ? sdrChanSet(c, dis) : ""}
      ${use === "hf" ? (air ? "" : f("HF-vastaanotto", `<select data-s="ds"${dis}>${[["auto", "Automaattinen"], ["q", "Suora näytteenotto (Q)"], ["i", "Suora näytteenotto (I)"], ["tuner", "Viritin"]].map(([k, t]) => opt(k, T(t), ((c.hf || {}).ds || "auto") === k)).join("")}</select>`, "Vaihda, jos lyhytaalloilla ei kuulu mitään."))
        + f("Ylösmuunnin (MHz)", `<input type="text" inputmode="decimal" data-s="up" value="${esc(dec((c.hf || {}).up || 0))}" style="width:90px"${dis}>`, air ? "0 = SpyVerter (120 MHz) automaattisesti alle 24 MHz:n taajuuksilla." : "Erillisen HF-muuntimen siirtotaajuus, esim. 125. Muuten 0.") : ""}
      <div class="fld checks" style="align-self:end"><label><input type="checkbox" data-s="bias"${c.bias ? " checked" : ""}${dis}> ${esc(T("Syöttöjännite antenniin (bias-T)"))}</label>
        <div class="hint">${esc(T("Vain antennivahvistimelle, joka tarvitsee sen. Muuten jätä pois: jännite voi vahingoittaa laitteita."))}</div></div>
    </div></details>`}` : "";
  return `<div class="sdrcard" data-id="${esc(r.id)}"><div class="sdrh"><h3>${esc(r.name)}</h3>${r.serial ? `<span class="muted">${esc(T("sarjanumero {s}", {s: r.serial}))}</span>` : ""}</div>
    <div class="sdrst" data-st role="status"></div>${set}
    <div class="frow sdrb">${r.here && !sdrView() ? `<button type="button" data-act="test">${esc(T("Testaa tikku"))}</button>` : ""}
      ${["aprs", "adsb", "both", "ais"].includes(use) ? `<button type="button" data-act="map">${esc(T("Avaa kartta"))}</button>` : ""}
      ${use === "vdl2" || use === "both" ? `<button type="button" data-act="msgs">${esc(T("Avaa viestit"))}</button>` : ""}
      ${use === "ais" ? `<button type="button" data-act="ships">${esc(T("Avaa laivaluettelo"))}</button>` : ""}
      ${use === "hf" ? `<button type="button" data-act="hf">${esc(T("Avaa HF-kuuntelu"))}</button>` : ""}
      ${!r.here && c.id && !sdrView() ? `<button type="button" data-act="forget">${esc(T("Unohda tikku"))}</button>` : ""}<span data-test></span></div>
    ${SDR.rep[r.id] ? `<details class="sdrrep"><summary>${esc(T("Testin raportti"))}</summary><button type="button" data-act="copy">${esc(T("Kopioi raportti"))}</button><pre>${esc(SDR.rep[r.id])}</pre></details>` : ""}</div>`;
}
const SDR_FIX = {
  win: ["Windows tarvitsee tikulle WinUSB-ajurin. Sen asennus tehdään kerran:", ["Lataa Zadig osoitteesta zadig.akeo.ie ja käynnistä se.", "Valitse Options → List All Devices.",
    "Valitse listasta tikku: Bulk-In, Interface (Interface 0) tai RTL2838UHIDIR.", "Varmista, että oikealla lukee WinUSB, ja paina Replace Driver tai Install Driver.", "Irrota tikku, kytke se takaisin ja paina Etsi tikut."]],
  linux: ["Käyttäjälläsi ei ole oikeutta tikkuun. Jakelusi {p}-paketti antaa sen. Asenna paketti, irrota tikku, kytke se takaisin ja paina Etsi tikut. Debian, Ubuntu ja Raspberry Pi OS:", null],
  mac: ["Irrota tikku ja kytke se takaisin. Jos se ei auta, sulje muut SDR-ohjelmat.", []]};
const SDR_FIX_AIR = "Irrota Airspy, kytke se takaisin ja odota hetki: Windows asentaa sen ajurin itse. Jos se ei auta, sulje muut SDR-ohjelmat ja paina Etsi tikut.";
function sdrHelpHtml() {
  const x = S.sdr, rows = x.sticks || [];
  const shut = [...new Set(rows.filter(r => r.here && !r.open).map(r => r.family))];
  if (shut.length) return shut.map(fam => {
    const air = fam === "airspy", p = air ? "airspy" : "rtl-sdr", [h, steps] = air && x.os === "win" ? [SDR_FIX_AIR, []] : SDR_FIX[x.os] || SDR_FIX.linux;
    return `<div class="note">${esc(T(h, {p}))}${steps ? steps.length ? `<ol>${steps.map(s => `<li>${esc(T(s)).replace("zadig.akeo.ie", '<a href="https://zadig.akeo.ie/" target="_blank" rel="noopener">zadig.akeo.ie</a>')}</li>`).join("")}</ol>` : "" : `<pre>${esc("sudo apt install " + p)}</pre>`}</div>`;
  }).join("");
  if (!x.tools) return `<div class="note warn">${esc(T("SDR-ohjelmat puuttuvat tästä asennuksesta (lähdekoodista ajettaessa asenna rtl-sdr ja dump1090)"))}</div>`;
  if (!rows.length) return `<div class="note">${esc(T("Tikkuja ei löytynyt. Kytke RTL-SDR-tikku USB-porttiin ja paina Etsi tikut. Useimmat edulliset tikut käyvät, kun niiden piiri on RTL2832U. Myös Airspy R2 ja Airspy Mini käyvät."))}</div>`;
  return "";
}
function renderSdr() {
  const x = (S && S.sdr) || {}, rows = x.sticks || [], on = rows.filter(r => r.use !== "off");
  const bad = on.some(r => r.st === "bad") || rows.some(r => r.here && !r.open);
  const cnt = !rows.length ? "" : bad ? T("vaatii huomiota") : on.length ? on.map(r => T(SDR_CHIP[r.use])).join(", ") : T("Tikku löytyi");
  if ($("sdrCount").textContent !== cnt) $("sdrCount").textContent = cnt;
  sdrAtDraw();
  if (!sdrVisible()) return;
  const sig = JSON.stringify([((S.config || {}).sdr || {}).sticks, rows.map(r => [r.id, r.here, r.open, r.name, r.why, r.gains, r.far, r.edge]), SDR.rep, x.tools, LANG, sdrView()]);
  const box = $("sdrList"), typing = box.contains(document.activeElement) && /INPUT/.test(document.activeElement.tagName) && document.activeElement.type !== "checkbox";
  if (sig !== SDR.sig && !typing) { SDR.sig = sig; box.innerHTML = rows.map(sdrCard).join(""); $("sdrHelp").innerHTML = sdrHelpHtml(); }
  rows.forEach(r => {
    const el = box.querySelector(`.sdrcard[data-id="${r.id}"]`); if (!el) return;
    const [k, t] = sdrStatus(r), qt = sdrQuiet(r), h = `<span class="${k}">●</span> ${esc(t)}${sdrChans(r)}${qt ? `<div class="hint warn">${esc(qt)}</div>` : ""}`, s = el.querySelector("[data-st]"), q = el.querySelector("[data-test]"), th = SDR.test === r.id ? esc(T("Testi kestää noin 5 sekuntia.")) : sdrTestLine(r.test);
    if (s.dataset.h !== h) { s.dataset.h = h; s.innerHTML = h; }
    if (q.dataset.h !== th) { q.dataset.h = th; q.innerHTML = th; }
    const b = el.querySelector('[data-act="test"]'); if (b) b.disabled = !!(SDR.test || r.busy);
  });
  $("sdrScan").disabled = SDR.busy;
  const e = SDR.err ? `<span class="bad">${esc(SDR.err)}</span>` : SDR.busy ? esc(T("Etsitään…")) : x.error && x.tools ? `<span class="bad">${esc(x.error)}</span>` : "";
  if ($("sdrErr").innerHTML !== e) $("sdrErr").innerHTML = e;
}
// ---------- tikku HF- ja Valvonta-välilehdillä: tila ja käytön valinta siellä, missä tikkua käytetään ----------
function sdrAtDraw() {
  if (!S || (TAB !== "hf" && TAB !== "valvonta")) return;
  const rows = (S.sdr && S.sdr.sticks) || [];
  document.querySelectorAll(`[data-tab="${TAB}"] [data-sdrat]`).forEach(box => {
    const uses = box.dataset.sdrat.split(","), list = rows.filter(r => r.here || uses.includes(r.use));
    const sig = JSON.stringify([list.map(r => [r.id, r.name, r.use, r.open, r.far]), sdrView(), LANG]);
    if (box.dataset.sig !== sig && !(box.contains(document.activeElement) && document.activeElement.tagName === "SELECT" && !SDR.moved)) {
      box.dataset.sig = sig;
      box.innerHTML = list.map(r => `<div class="sdrat" data-id="${esc(r.id)}"><b>${esc(r.name)}</b><span class="sdrst" role="status"></span>${sdrView() ? "" : `${r.open || r.use !== "off" ? `<label>${esc(T("Käyttö"))} <select data-sdruse>${sdrUseOpts(r, r.use)}</select></label>` : ""}<button type="button" class="linkbtn" data-sdrcfg>${esc(T("Tikun asetukset"))}</button>`}</div>`).join("");
    }
    list.forEach(r => {
      const el = box.querySelector(`.sdrat[data-id="${r.id}"] .sdrst`); if (!el) return;
      const [k, t] = r.use === "off" || uses.includes(r.use) || !r.open ? sdrStatus(r) : ["muted", T("Muussa käytössä")];
      const qt = uses.includes(r.use) ? sdrQuiet(r) : "", h = `<span class="${k}">●</span> ${esc(t)}` + (uses.includes("vdl2") ? sdrChans(r) : "") + (qt ? `<div class="hint warn">${esc(qt)}</div>` : "") + (SDR.err && SDR.errAt === r.id + box.dataset.sdrat ? `<br><span class="bad">${esc(SDR.err)}</span>` : "");
      if (el.dataset.h !== h) { el.dataset.h = h; el.innerHTML = h; }
    });
  });
  SDR.moved = false;
}
document.addEventListener("change", async e => {
  if (e.target.dataset.sdruse == null) return;
  const id = e.target.closest(".sdrat").dataset.id, at = e.target.closest("[data-sdrat]").dataset.sdrat; e.target.disabled = true;
  await sdrSave(id, {use: e.target.value}); SDR.errAt = id + at; SDR.moved = true;
  document.querySelectorAll("[data-sdrat]").forEach(b => { delete b.dataset.sig; }); sdrAtDraw();
  if (TAB === "valvonta") { valvPlanes = []; renderValv(); setTimeout(valvLoad, 3000); }      // edellisen lähteen koneet pois heti
});
document.addEventListener("click", e => { if (e.target.dataset && e.target.dataset.sdrcfg != null) docGo("cfg-sdr"); });
async function sdrPeek() {      // välilehti avattiin: juuri kytketty tikku näkyviin ilman Etsi tikut -painiketta
  if (!S || !S.sdr || !S.sdr.tools || sdrView() || SDR.busy || SDR.test || Date.now() - Math.max(SDR.peek || 0, (S.sdr.scanned || 0) * 1000) < 20000) return;
  SDR.peek = Date.now();
  const j = await api("/api/sdr/scan", {});
  if (j.ok) { S.sdr = j.sdr; renderSdr(); renderHfrx(); }
}
async function sdrSave(id, ch) {      // muutos yhteen tikkuun; muut tikut säilyvät
  const list = (((S.config || {}).sdr || {}).sticks || []).map(s => ({...s})), r = (S.sdr.sticks || []).find(x => x.id === id);
  let s = list.find(x => x.id === id);
  if (!s && r) { s = {id, vendor: r.vendor, product: r.product, serial: r.serial, n: r.n, hz: ((S.sdr.aprs || [])[0] || {}).hz}; list.push(s); }
  if (!s) return;
  Object.assign(s, ch); SDR.err = "";
  const j = await saveCfg({sdr: {sticks: list}});
  if (j.ok) { S.config = j.config; if (ch.use) { fillAdsb(); fillAis(); covLayerSync("adsb"); covLayerSync("ais"); if (TAB === "valvonta") renderAcars(); if (typeof fillRx === "function") fillRx(); } } else SDR.err = j.error || T("Tallennus epäonnistui");
  SDR.sig = ""; renderSdr();
}
$("sdrList").addEventListener("change", e => {
  const el = e.target.closest(".sdrcard"), k = e.target.dataset.s; if (!el || !k) return;
  const v = e.target.value, id = el.dataset.id;
  if (k === "use") sdrSave(id, {use: v});
  else if (k === "pre") { if (v) sdrSave(id, {hz: +v}); else sdrSave(id, {hz: (sdrConf(id).hz || 144800000) + 1}).then(() => { const i = document.querySelector(`.sdrcard[data-id="${id}"] [data-s="mhz"]`); if (i) { i.focus(); i.select(); } }); }
  else if (k === "mhz") { const f = parseFloat(v.replace(",", ".")); e.target.blur(); if (f) sdrSave(id, {hz: Math.round(f * 1e6)}); }
  else if (k === "gain") sdrSave(id, {gain: v === "" ? null : +v});
  else if (k === "rate") sdrSave(id, {rate: v});
  else if (k === "ppm") { e.target.blur(); sdrSave(id, {ppm: +v || 0}); }
  else if (k === "name") { e.target.blur(); sdrSave(id, {name: v.trim()}); }
  else if (k === "ds") sdrSave(id, {hf: {ds: v}});
  else if (k === "up") { e.target.blur(); sdrSave(id, {hf: {up: parseFloat(v.replace(",", ".")) || 0}}); }
  else if (k === "bias") sdrSave(id, {bias: e.target.checked});
  else if (k === "vdlm") sdrSave(id, {vdl2: v ? [...(S.sdr.vdl2 || [])] : []});
  else if (k === "vdl") sdrSave(id, {vdl2: [...el.querySelectorAll('[data-s="vdl"]:checked')].map(x => +x.value)});          // kaikki pois = automaattinen
});
$("sdrList").addEventListener("toggle", e => { const k = e.target.dataset && e.target.dataset.more; if (k) e.target.open ? SDR.open.add(k) : SDR.open.delete(k); }, true);
$("sdrList").addEventListener("click", async e => {
  const b = e.target.closest("[data-act]"); if (!b) return;
  const id = b.closest(".sdrcard").dataset.id, a = b.dataset.act;
  if (a === "map") { showTab("aprs"); helpGo($("covMap").closest("section").querySelector("h2")); return; }
  if (a === "hf") { showTab("hf"); unfold("hf-rx"); return; }
  if (a === "msgs") { docGo("valv-acars"); return; }
  if (a === "ships") { docGo("valv-ais"); return; }
  if (a === "copy") { const ok = await copyText(SDR.rep[id]); b.textContent = T(ok ? "Kopioitu" : "Kopiointi ei onnistunut"); return; }
  if (a === "forget") { const j = await saveCfg({sdr: {sticks: ((S.config.sdr || {}).sticks || []).filter(s => s.id !== id)}}); if (j.ok) S.config = j.config; else SDR.err = j.error; SDR.sig = ""; renderSdr(); return; }
  if (a === "test") {
    SDR.test = id; SDR.err = ""; renderSdr();
    const j = await api("/api/sdr/test", {id}); SDR.test = "";
    if (j.ok) { SDR.rep[id] = j.test.report; S.sdr = j.sdr; } else SDR.err = j.error || T("Testi epäonnistui");
    renderSdr();
  }
});
$("sdrScan").onclick = async () => {
  SDR.busy = true; SDR.err = ""; renderSdr();
  const j = await api("/api/sdr/scan", {}); SDR.busy = false;
  if (j.ok) S.sdr = j.sdr; else SDR.err = j.error || T("Haku epäonnistui");
  SDR.sig = ""; renderSdr();
};
