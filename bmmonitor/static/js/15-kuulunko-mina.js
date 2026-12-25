// ---------------- Kuulunko minä?: kuka on kuullut omat lähetykset (APRS, DMR, HF) ----------------
// Tiedot /api/heardme-kyselystä 5 s välein, vain kun osio on näkyvissä. Mitään ei lähetetä.
const HM = {data: null, at: 0, busy: false, h: "", open: new Set()};
const HM_URL = "/api/heardme";
const HM_ICON = {ok: "✓", warn: "!", wait: "…", none: "–", off: "–"};
const HM_STATE = {ok: "kuuluu", warn: "vaatii huomiota", wait: "odottaa", none: "ei tietoja", off: "ei käytössä"};
const HM_KIND = {pos: "sijainti", msg: "viesti", status: "tilaviesti", obj: "objekti", gate: "verkosta radioon", telem: "telemetria", wx: "säätiedot", other: "muu paketti"};
const HM_Q = {good: ["hyvä", "ok"], fair: ["kohtalainen", "warn"], poor: ["heikko", "bad"]};
const HM_HINT = {
  both: ["Majakka lähtee radion lisäksi suoraan verkkoon. Silloin APRS-IS ei näytä, mikä iGate kuuli radiolähetyksen.", "#bcRoute"],
  owngate: ["Osan paketeista vei verkkoon vain oma iGatesi. Se odottaa ensin muita, joten muut iGatet eivät kuulleet niitä tai olivat hitaampia.", ""],
  nopath: ["Majakan lähetyspolku on tyhjä, joten digit eivät toista sitä.", "#bcPath"],
  nois: ["Ohjelma ei ole yhteydessä APRS-IS-verkkoon, joten iGatet eivät näy.", "#mLogin"],
  noradio: ["Ohjelmalla ei ole käytössä radiota, joten digit näkyvät vain verkon kautta.", "#radioList"],
  anon: ["Osan paketeista toisti digi, joka ei lisää kutsuaan polkuun.", ""]};
function hmVisible() {
  const g = $("hmSec"); return !!S && TAB === "asetukset" && !document.hidden && g.classList.contains("on") && g.offsetParent !== null;
}
function hmSig(r) {      // DMR-signaali: "−71 dBm (S9+20) · BER 0,4 %"
  const L = [];
  if (r.rssi != null) {
    const d = r.rssi + 93, s = d >= 0 ? "S9" + (d >= 5 ? "+" + Math.round(d / 10) * 10 : "") : "S" + Math.max(0, Math.round(9 + d / 6));
    L.push(`${String(r.rssi).replace("-", "−")} dBm (${s})`);
  }
  if (r.ber != null) L.push(`BER ${dec(r.ber)} %`);
  if (r.loss) L.push(T("hukka {p} %", {p: dec(r.loss)}));
  return L.join(" · ");
}
function hmDist(w) { return w.km == null ? "" : `${D(w.km, w.km < 10 ? 1 : 0)} ${DIRS8()[Math.round(w.az / 45) % 8]}`; }
function hmPath(r) {     // kuka kuuli yhden APRS-lähetyksen
  const d = [...r.digis, ...(r.anon ? [T("tuntematon digi")] : [])], L = [];
  if (d.length) L.push(T("toisti {c}", {c: d.join(", ")}));
  if (r.gate) L.push(T("verkkoon vei {c}", {c: r.gate}));
  else if (r.own_gate) L.push(T("verkkoon vei oma iGate"));
  if (!L.length || (!r.ext && !d.length && r.self)) return T(r.self || r.own_gate ? "vain oma asema kuuli" : r.fresh ? "odotetaan tietoa" : "ei tietoa kuulijoista");
  return L.join(" · ");
}
const hmTime = t => fmtTime(t).replace(/([:.]\d\d)[:.]\d\d(?=\D*$)/, "$1");
function hmCard(st, title, body) {
  return `<div class="hmcard s-${st}"><div class="hmh"><span class="hmi" aria-hidden="true">${HM_ICON[st]}</span><h3>${esc(T(title))}</h3><span class="srsr">${esc(T(HM_STATE[st]))}</span></div>${body}</div>`;
}
function hmLine(cls, html) { return `<div class="hml ${cls}">${html}</div>`; }
function hmLink(go, txt) { return go ? ` <a href="#" data-docgo="${esc(go)}">${esc(T(txt || "Avaa asetus"))} →</a>` : ""; }
function hmTable(head, rows) {      // head: [teksti, numero?, luokka?]
  return `<div class="hmscroll"><table><thead><tr>${head.map(([t, n, k]) => `<th class="${n ? "num " : ""}${k || ""}">${esc(T(t))}</th>`).join("")}</tr></thead><tbody>${
    rows.map(r => `<tr>${r.map((c, i) => `<td class="${head[i][1] ? "num " : ""}${head[i][2] || ""}">${c}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
}
function hmMore(key, title, html) { return `<details data-hmk="${key}"${HM.open.has(key) ? " open" : ""}><summary>${esc(title)}</summary>${html}</details>`; }
function hmAprs(A) {
  const L = A.stations.map(s => {
    const p = {c: s.call, a: s.heard, b: s.n};
    const t = {ok: "{c} kuuluu: {a} / {b} lähetystä kuultiin", lately: "{c}: kolmesta viimeisestä lähetyksestä ei ole tietoa ({a} / {b} kuultiin)",
      none: "{c}: {b} lähetystä, mutta kuulijoista ei ole tietoa", self: "{c}: vain oma asemasi on kuullut ({b} lähetystä)", wait: "{c}: lähetetty juuri, odotetaan tietoa kuulijoista"}[s.code];
    return hmLine("lead s-" + s.st, esc(T(t, p))) + (s.last ? hmLine("", esc(T("Viimeksi {a}", {a: ago(s.last.t)}) + ": " + hmPath(s.last))) : "");
  });
  if (A.far) L.push(hmLine("", esc(T("Pisin suora matka: {km}, {c}", {km: D(A.far.km, A.far.km < 10 ? 1 : 0), c: A.far.call}))));
  for (const k of A.hints) if (HM_HINT[k]) L.push(hmLine("hmhint", esc(T(HM_HINT[k][0])) + hmLink(HM_HINT[k][1])));
  if (A.who.length) L.push(hmTable([["Kuulija", 0, "hmc"], ["Tehtävä"], ["Etäisyys", 1], ["Suoraan", 1], ["Yhteensä", 1, "hmopt"], ["Viimeksi"]], A.who.map(w => [
    `<b>${esc(w.call)}</b>${w.own ? ` <span class="muted">${esc(T("oma"))}</span>` : ""}`, esc([w.digi ? T("digi") : "", w.gate ? "iGate" : ""].filter(Boolean).join(", ")),
    esc(hmDist(w)), w.direct, w.n, esc(ago(w.last))])));
  L.push(hmLine("muted", esc(T("Suoraan = asema kuuli sinut ilman välittäjää. APRS-IS välittää samasta paketista vain ensimmäisen kopion, joten kaikki kuulleet iGatet eivät näy."))));
  L.push(hmMore("aprs", T("Viimeisimmät lähetykset"), hmTable([["Aika"], ["Asema", 0, "hmc"], ["Sisältö"], ["Kuka kuuli"]],
    A.rows.map(r => [esc(hmTime(r.t)), esc(r.src), esc(T(HM_KIND[r.k] || r.k)), `<span class="${r.ext ? "" : "muted"}">${esc(hmPath(r))}</span>`]))));
  return hmCard(A.st, "APRS", L.join(""));
}
function hmWhere(r) {
  return r.k === "pos" ? T("sijainti") : (r.group ? "TG " + r.tg + (r.tg_name ? " " + r.tg_name : "") : "→ " + r.to) + (r.k === "data" ? " · " + T("viesti tai sijainti") : "");
}
function hmDmr(M) {
  const l = M.last, L = [hmLine("lead s-ok", esc(T("Viimeksi {a}", {a: ago(l.t)}) + ": " + hmWhere(l) + (l.via ? " · " + l.via : "")))];
  const q = M.rows.find(r => r.k === "voice" && r.q);
  if (q) {
    L.push(hmLine("", `${q.t !== l.t ? esc(hmTime(q.t)) + ": " : ""}${esc(hmSig(q))} <span class="hmq ${HM_Q[q.q][1]}">${esc(T(HM_Q[q.q][0]))}</span>${q.osp ? ` <span class="muted">openSPOT</span>` : ""}`));
    if (q.q === "poor") L.push(hmLine("hmhint", esc(T(q.rssi != null && q.rssi > -95
      ? "Signaali on vahva, mutta siinä on paljon virheitä. Hotspotin tai radion taajuus voi olla sivussa."
      : "Signaali on heikko. Kokeile parempaa paikkaa tai antennia."))));
  } else if (M.voice) L.push(hmLine("", esc(T("Lähetyksesi tuli perille BrandMeisteriin. Toistin tai hotspot ei ilmoita signaalin laatua (RSSI ja BER)."))));
  L.push(hmMore("dmr", T("Viimeisimmät lähetykset"), hmTable([["Aika"], ["Vastaanottaja"], ["Kautta"], ["Kesto", 1, "hmopt"], ["Signaali"]], M.rows.map(r => [
    esc(hmTime(r.t)), esc(hmWhere(r)), esc(r.via), esc(r.k === "voice" && r.dur != null ? dur(r.dur) : ""),
    esc(hmSig(r)) + (r.q ? ` <span class="hmq ${HM_Q[r.q][1]}">${esc(T(HM_Q[r.q][0]))}</span>` : "")]))));
  return hmCard(M.st, "DMR", L.join(""));
}
function hmHf(H) {
  const L = [hmLine("lead s-ok", esc(T("{n} asemaa kuuli sinut viimeisen 6 tunnin aikana", {n: H.n}))),
    hmLine("", esc(T("Viimeksi {a}", {a: ago(H.last.t)}) + `: ${H.last.call} (${H.last.b})`) + (H.far ? " · " + esc(T("kauimpana {c}, {km} ({b})", {c: H.far.call, km: D(H.far.km), b: H.far.b})) : ""))];
  L.push(hmTable([["Bandi"], ["Kuulijoita", 1], ["Kauimpana"], ["Paras SNR", 1], ["Lähetelajit", 0, "hmopt"], ["Viimeksi"]], H.bands.map(b => [
    `<b>${esc(b.b)}</b>`, b.rx, esc(`${b.call} ${D(b.km)}`), b.best == null ? "" : esc(String(b.best).replace("-", "−") + " dB"), esc(b.modes.join(", ")), esc(ago(b.last))])));
  L.push(hmLine("muted", esc(T("Lähteet: PSK Reporter ja Reverse Beacon Network (Radiosää)."))));
  return hmCard("ok", "HF ja digimoodit", L.join(""));
}
function hmRender() {
  const X = HM.data; if (!X) return;
  const title = {ok: "Kyllä, sinut kuullaan.", warn: "Tarkista lähetyksesi: katso huomiot alta.", wait: "Lähetys lähti juuri. Odotetaan tietoa kuulijoista.",
    none: "Omia lähetyksiä ei ole vielä näkynyt.", nocall: "Oma kutsu puuttuu, joten omia lähetyksiä ei voi tunnistaa."}[X.st];
  const cards = [], rest = [];
  if (X.aprs.st === "none" || X.aprs.st === "off") rest.push(["APRS", X.aprs.st === "off" ? "radiota tai APRS-IS-tunnusta ei ole otettu käyttöön" : "omia lähetyksiä ei ole näkynyt", X.aprs.st === "off" ? "#radioList" : ""]);
  else cards.push(hmAprs(X.aprs));
  if (X.dmr.rows.length) cards.push(hmDmr(X.dmr)); else rest.push(["DMR", X.dmr.st === "off" ? "ei yhteyttä BrandMeisteriin" : "omia lähetyksiä ei ole näkynyt", ""]);
  if (X.hf.st === "ok") cards.push(hmHf(X.hf));
  else rest.push(["HF ja digimoodit", X.hf.st === "off" ? "Radiosää ei ole käytössä" : "kukaan ei ole raportoinut kutsuasi viimeisen 6 tunnin aikana", X.hf.st === "off" ? "prop-cfg" : ""]);
  const h = `<div class="hmtop s-${X.st}">${esc(T(title))}${X.st === "nocall" ? hmLink("#logMyCall", "Aseta oma kutsu") : ""}</div>` + bcnWait() + (X.st === "nocall" ? "" : cards.join("")
    + rest.map(([a, t, go]) => `<div class="hmrest"><span aria-hidden="true">–</span> <b>${esc(T(a))}:</b> ${esc(T(t))}${hmLink(go)}</div>`).join(""));
  const cnt = "· " + T(X.st === "nocall" ? "kutsu puuttuu" : HM_STATE[X.st]);
  if ($("hmCount").textContent !== cnt) { $("hmCount").textContent = cnt; sgChips(); }
  if (HM.h === h) return;
  const b = $("hmBody"), f = [...b.querySelectorAll("a, summary, button")].indexOf(document.activeElement), sc = [...b.querySelectorAll(".hmscroll")].map(e => e.scrollLeft);
  b.innerHTML = h; HM.h = h;
  b.querySelectorAll(".hmscroll").forEach((e, i) => { if (sc[i]) e.scrollLeft = sc[i]; });
  if (f >= 0) { const el = b.querySelectorAll("a, summary, button")[f]; if (el) el.focus({preventScroll: true}); }
}
$("hmBody").addEventListener("toggle", e => { const k = e.target.dataset && e.target.dataset.hmk; if (k) HM.open[e.target.open ? "add" : "delete"](k); }, true);
async function hmLoad() {
  if (HM.busy) return; HM.busy = true; HM.at = Date.now();
  try {
    const j = await (await fetchT(HM_URL + "?period=" + $("hmPeriod").value, 8000)).json();
    if (j.ok) { HM.data = j; hmRender(); }
    $("hmErr").textContent = "";
  } catch (e) { $("hmErr").textContent = T("Ohjelmaan ei saada yhteyttä."); }
  HM.busy = false;
}
$("hmPeriod").onchange = () => { HM.at = 0; hmLoad(); };
setInterval(() => { if (hmVisible() && Date.now() - HM.at > 4900) hmLoad(); }, 500);
