// ---------- Viestilajit: käyttäjä valitsee, mitä lentokoneiden viestejä kartalla ja Valvonta-välilehden luettelossa näytetään ----------
// Kaikki viestit otetaan silti vastaan, koska niistä saadaan koneiden paikat. Laji päätellään tulkin otsikosta; asetuksissa ovat piilotetut lajit, jotta uusi laji näkyisi heti.
const TK_KINDS = {
  pos: ["Sijainti ja reitti", ["Sijaintiraportti", "Sijaintiraportti lennonjohdolle", "Lentosuunnitelma", "Lennon tiedot", "Varakenttien tietojen pyyntö"]],
  time: ["Lähdöt ja saapumiset", ["Lähtö portilta", "Lentoonlähtö", "Laskeutuminen", "Saapuminen portille", "Arvioitu saapumisaika", "Lähtöraportti", "Saapumisraportti", "Lähtö- ja saapumisajat", "Lennon yhteenveto", "Porttitieto", "Jatkolennot", "Jatkolentojen portit",
    "Saapumistiedot", "Lähdön suunnittelutiedot", "Lähtöaika (slot)", "Ovien tila", "Kuormauslaskelma vahvistettu", "Seisontapaikkatiedot", "Moottorit käynnistettiin", "Apuvoimalaite käynnistettiin", "Apuvoimalaite sammutettiin", "Ovet suljettu", "Ovet avattu", "Laskeutumistietojen pyyntö"]],
  tech: ["Tekniikka", ["Moottoriraportti", "Moottorien lentoonlähtöraportti", "Moottorien matkalentoraportti", "Moottorien käynnistysraportti", "Lentoonlähtöraportti", "Apuvoimalaitteen raportti", "Ilmastointiraportti", "Kuormitusraportti", "Koneen tekninen raportti",
    "Huoltoraportti", "Huoltojärjestelmän viesti", "Laitekokoonpano", "Matkalennon suoritusarvot", "Lennon suoritusarvot", "Laskutelineet laskettiin", "Laskutelineet nostettiin"]],
  fault: ["Viat ja varoitukset", ["Vikailmoitus", "Vikaluettelo", "Lennon vikaraportti", "Maakokeen vikaraportti", "Koneen varoitus", "Koneen ilmoitus", "Ohjaamon ilmoitukset", "Moottorin huomautusraportti"]],
  wx: ["Sää ja tuuli", ["Säätiedot", "Sääpyyntö", "Lentokentän ATIS-tiedote", "Lentokentän ATIS-tiedotteen pyyntö", "Tuulitiedot reitille", "Tuulitietojen pyyntö"]],
  atc: ["Lennonjohto", ["Lennonjohto koneelle", "Kone lennonjohdolle", "Lennonjohdon viesti", "Lähtöselvitys", "Kirjautuminen lennonjohdon tietoyhteyteen", "Lennonjohto hyväksyi kirjautumisen", "Lennonjohto pyytää kirjautumaan toiselle asemalle", "Lennonjohto tilaa sijaintiraportit"]],
  text: ["Vapaa teksti ja yhtiön viestit", ["Vapaa teksti", "Yhtiön oma viesti", "Yhtiön viesti koneelle", "Kuormaustiedot", "Rahtitiedot", "Matkustajatiedot", "Miehistön raportti"]],
  ack: ["Kuittaukset ja tietoyhteys", ["Kuittaus", "Koneen kuittaus", "Vastaus", "Pyyntö hylätty", "Tietoyhteyden tila", "Taajuuden vaihto", "Maa-aseman tunnistelähetys", "Viesti ei mennyt perille"]],
  other: ["Tulkitsemattomat", ["Pakattu viesti", "Pyyntö"]]};
let tkKindBy = new Map(), tkKindLoc = ""; const tkKindMemo = new Map();
function tkTitleKind(title) {          // käännetty otsikko → laji; "Pyyntö: säätiedot" kuuluu säähän, "Vastaus: …" kuittauksiin
  if (tkKindLoc !== LOC()) { tkKindLoc = LOC(); tkKindBy = new Map(Object.entries(TK_KINDS).flatMap(([k, v]) => v[1].map(t => [T(t), k]))); }
  if (tkKindBy.has(title)) return tkKindBy.get(title);
  const i = title.indexOf(": "); if (i < 0) return "other";
  return tkKindBy.get(title.slice(0, i)) === "ack" ? "ack" : tkKindBy.get(title.slice(i + 2)) || "other";
}
function tkKind(m) {
  if (m.link || !m.atc && !String(m.text || "").trim()) return "ack";          // yhteydenavaukset ja tyhjät viestit
  if (m.atc) return "atc";
  const k = [tkKey(m), m.text.length, m.part ? "p" : "", tkState, LOC()].join("|"); if (tkKindMemo.has(k)) return tkKindMemo.get(k);
  const x = tulkkaa(m), r = x ? x.ack ? "ack" : tkTitleKind(x.title) : m.part ? "other" : /\b(METAR|SPECI|TAF|SIGMET|ATIS|NOTAM)\b/.test(m.text) ? "wx" : tkReadable(m.text) ? "text" : "other";
  if (tkKindMemo.size > 1500) tkKindMemo.clear(); tkKindMemo.set(k, r); return r;
}
const acHideOwn = {};          // vain tässä istunnossa: katselukäyttäjä ei voi muuttaa asetuksia
const acHidden = where => acHideOwn[where] || (where === "map" ? adsbCfg().msg_hide : (S.config.acars || {}).hide) || [];
const acKindOk = (where, m) => { const h = acHidden(where); return !h.length || !h.includes(tkKind(m)); };
const acKindName = where => { const n = Object.keys(TK_KINDS).length, h = acHidden(where).length; return T("Viestilajit") + ": " + (h ? n - h + "/" + n : T("kaikki")); };
function acKindButtons() { for (const b of document.querySelectorAll("[data-kinds]")) { const t = acKindName(b.dataset.kinds) + " ▾"; if (b.textContent !== t) b.textContent = t; } }
function acKindPanel(where) {          // valintaruudut ja montako kutakin lajia on nyt muistissa
  const el = document.querySelector(`[data-kindpanel="${where}"]`), h = acHidden(where), n = {}; for (const m of ACARS) { if (m.link) continue; const k = tkKind(m); n[k] = (n[k] || 0) + 1; }
  el.innerHTML = Object.entries(TK_KINDS).map(([k, v]) => `<label><input type="checkbox" value="${k}"${h.includes(k) ? "" : " checked"}> ${esc(T(v[0]))} <span class="muted">${n[k] || 0}</span></label>`).join("")
    + `<div class="kindbtns"><button type="button" class="linkbtn" data-kindall="1">${esc(T("Valitse kaikki"))}</button><button type="button" class="linkbtn" data-kindall="0">${esc(T("Poista valinnat"))}</button></div>`;
}
async function acKindSet(where, hide) {
  const before = acHideOwn[where]; acHideOwn[where] = hide; const draw = () => { acKindButtons(); if (where === "map") acBar(); else renderAcars(); }; draw();
  if (document.body.classList.contains("viewonly")) return;
  const j = await saveCfg(where === "map" ? {adsb: {msg_hide: hide}} : {acars: {hide}}); if (acHideOwn[where] !== hide) return;          // käyttäjä ehti jo muuttaa valintaa
  if (j.ok) { S.config = j.config; delete acHideOwn[where]; } else { acHideOwn[where] = before; if (!before) delete acHideOwn[where]; alert(j.error); acKindPanel(where); }
  draw();
}
function acKindClose(except) { for (const p of document.querySelectorAll("[data-kindpanel]")) if (p !== except && !p.hidden) { p.hidden = true; document.querySelector(`[data-kinds="${p.dataset.kindpanel}"]`).setAttribute("aria-expanded", "false"); } }
document.addEventListener("click", e => {
  const b = e.target.closest("[data-kinds]"), p = e.target.closest("[data-kindpanel]"), all = e.target.closest("[data-kindall]");
  if (b) { const w = b.dataset.kinds, el = document.querySelector(`[data-kindpanel="${w}"]`), open = el.hidden; acKindClose(el); if (open) acKindPanel(w); el.hidden = !open; b.setAttribute("aria-expanded", String(open)); return; }
  if (all) { p.querySelectorAll("input").forEach(x => { x.checked = all.dataset.kindall === "1"; }); acKindSet(p.dataset.kindpanel, all.dataset.kindall === "1" ? [] : Object.keys(TK_KINDS)); return; }
  acKindClose(p);
});
document.addEventListener("keydown", e => { if (e.key === "Escape") acKindClose(null); });
document.addEventListener("change", e => {
  const p = e.target.closest && e.target.closest("[data-kindpanel]"); if (p) acKindSet(p.dataset.kindpanel, [...p.querySelectorAll("input")].filter(x => !x.checked).map(x => x.value));
});
