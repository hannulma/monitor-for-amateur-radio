// ---------------- APRS-asetukset: automaattinen tallennus ja ryhmien tila ----------------
const AUTO_SKIP = new Set(["rxEnabled", "mEnabled", "mTest", "symSearch", "covSymOn", "folAdd"]);
const autoTimers = {};
document.addEventListener("change", e => {
  const t = e.target;
  if (!t.matches || !t.matches("input, select, textarea") || AUTO_SKIP.has(t.id) || (t.dataset && t.dataset.mix)) return;
  const sub = t.closest(".gsub[data-autosave]"); if (!sub || !sub.dataset.autosave) return;
  const grp = sub.closest(".agroup"), delay = t.closest("#radioList") ? 1200 : 300;
  sub.dataset.autosave.split(" ").forEach(id => { clearTimeout(autoTimers[id]); autoTimers[id] = setTimeout(() => autoSave(id, grp), delay); });
});
async function autoSave(id, grp) {
  const b = $(id); if (!b || !b.onclick) return;
  const mark = grp.querySelector("[data-gsaved]");
  mark.className = "gsaved muted"; mark.textContent = T("Tallennetaan…");
  try { await b.onclick(); } catch (e) { /* virhe näkyy kentän vieressä */ }
  const err = b.parentElement.querySelector(".err");
  const bad = !!(err && err.textContent.trim() && !err.querySelector(".ok") && !/…$/.test(err.textContent.trim()));
  mark.className = "gsaved " + (bad ? "bad" : "ok");
  mark.textContent = bad ? err.textContent.trim() : "✓ " + T("Tallennettu");
  if (!bad) { if (err) err.textContent = ""; setTimeout(() => { if (mark.textContent.startsWith("✓")) mark.textContent = ""; }, 4000); }
}
function gchip(id, parts) {
  const h = parts.filter(Boolean).map(([cls, txt]) => `<span class="${cls}">${esc(txt)}</span>`).join(" · ");
  const el = $(id); if (el && el.dataset.h !== h) { el.innerHTML = h; el.dataset.h = h; }
}
function renderAprsGroups() {
  const c = S.config, rx = c.aprsrx || {}, m = c.messaging || {}, a = (S.messaging && S.messaging.aprs) || {};
  const live = ((S.aprsrx && S.aprsrx.radios) || []).filter(r => r.active);
  const con = live.filter(r => r.connected);
  gchip("gcConn", [
    !rx.enabled ? ["muted", T("radiot pois")] : !live.length ? ["muted", T("ei radioita")]
      : con.length ? ["ok", "● " + con.map(r => r.name).join(", ")] : ["bad", "● " + T("radio ei yhteydessä")],
    !m.enabled ? ["muted", T("APRS-IS pois")] : a.connected ? ["ok", "● APRS-IS"] : ["bad", "● " + T("APRS-IS ei yhteyttä")],
    (rx.kiss_server || {}).enabled ? ["muted", T("KISS {n} asiakasta", {n: ((S.aprsrx && S.aprsrx.kiss) || {}).clients || 0})] : null]);
  const b = rx.beacon || {}, g = rx.igate || {}, dg = rx.digi || {};
  const gp = S.config.gps || {}, gs = S.gps || {};
  gchip("gcPos", [
    gp.enabled ? (gs.fix >= 2 ? ["ok", "GPS " + (gs.locator || "")] : ["bad", T("GPS ei sijaintia")]) : null,
    b.enabled ? ["ok", b.pos_source === "gps" && b.smart ? T("majakka SmartBeaconing") : T("majakka {n} min", {n: b.interval || 30})] : ["muted", T("majakka pois")],
    b.status && b.status !== "off" ? ["ok", T("tilaviesti {n} min", {n: b.status_interval || 30})] : null]);
  gchip("gcIgate", [
    g.enabled ? ["ok", T("iGate päällä")] : ["muted", T("iGate pois")],
    g.is_rf ? ["ok", T("Verkko → radio")] : null,
    dg.enabled ? ["ok", T("toisto päällä")] : ["muted", T("toisto pois")]]);
  const nr = (m.recipients || []).length;
  gchip("gcMsg", [
    m.rf_tx ? ["ok", T("radiolähetys sallittu")] : ["muted", T("vain APRS-IS")],
    nr ? ["muted", T("{n} vastaanottajaa", {n: nr})] : ["bad", T("ei vastaanottajia")],
    m.commands_enabled !== false ? ["muted", T("komennot päällä")] : null]);
  const ais = c.ais || {}, ad = c.adsb || {};
  gchip("gcMap", [["muted", T("laivat {s}", {s: T(ais.enabled ? "päällä" : "pois")})], ["muted", T("lentokoneet {s}", {s: T(ad.enabled ? "päällä" : "pois")})],
    rx.is_km ? ["muted", T("APRS-IS-asemat {n} km", {n: rx.is_km})] : null]);
  gchip("gcAlerts", [
    rx.alerts ? ["ok", T("hiljaisuus {n} min", {n: rx.silence_min})] : ["muted", T("hiljaisuushälytys pois")]]);
  scardSync();
}
// ---------------- asetussivu: sivuvalikko, kortit ja ohjepalsta (malli A) ----------------
const SG_ALIAS = {"aprs-station": "aprs-g-pos", "aprs-settings-pos": "aprs-g-pos"};
function scardSync() {      // kortin kytkin pois → vain otsikko ja tila näkyvät
  const st = $("bcStatus"), on = $("bcStatusOn");
  if (st && on && document.activeElement !== on) on.checked = st.value !== "off";
  document.querySelectorAll(".scard[data-sw]").forEach(c => {
    const cb = $(c.dataset.sw); if (!cb) return;
    if (c.classList.contains("off") === cb.checked) c.classList.toggle("off", !cb.checked);
  });
}
const setLangBase = window.setLang;       // ohjepalstan teksti on kopio: kielen vaihtuessa se tehdään uudelleen
window.setLang = l => { setLangBase(l); document.querySelectorAll(".setlay > .setmain > .setgroup.on").forEach(g => sgShow(g)); };
function sgLay(el) { return el && el.closest(".setlay"); }
function sgShow(g, focus = false) {
  if (typeof g === "string") g = document.querySelector(`.setgroup[data-sg="${SG_ALIAS[g] || g}"]`);
  const lay = sgLay(g); if (!lay) return;
  lay.querySelectorAll(":scope > .setmain > .setgroup").forEach(x => x.classList.toggle("on", x === g));
  lay.querySelectorAll(":scope > .setnav > button[data-sgo]").forEach(b => {
    const on = b.dataset.sgo === g.dataset.sg; b.classList.toggle("on", on); b.setAttribute("aria-current", on ? "true" : "false"); });
  try { localStorage.setItem("bmm.sg." + lay.dataset.setlay, g.dataset.sg); } catch (e) { /* */ }
  if (g.querySelector(".scard .shelp")) sgHelp(g.querySelector(".scard .shelp") && g.querySelector(".scard .shelp").closest(".scard"), lay);
  else sgNotes(g, lay);
  scardSync();
  if (focus) { const b = lay.querySelector(`.setnav > button[data-sgo="${g.dataset.sg}"]`); if (b && window.matchMedia("(max-width: 760px)").matches) b.scrollIntoView({block: "nearest", inline: "center"}); }
}
function sgNotes(g, lay) {     // korteittain jakamaton ryhmä: ohjepalstaan ryhmän ohjetekstit
  const aside = lay.querySelector(":scope > .sethelp"); if (!aside) return;
  const h = g.querySelector(":scope > h2");
  aside.querySelector(".shc").textContent = h ? "· " + [...h.childNodes].filter(n => n.nodeType === 3 || n.tagName === "SPAN" && !n.className).map(n => n.textContent).join("").trim() : "";
  const box = aside.querySelector(".shb"); box.replaceChildren(); aside.style.paddingTop = "";
  aside.classList.toggle("empty", !g.querySelector(".shnote"));
  g.querySelectorAll(".shnote").forEach(n => { const c = n.cloneNode(true); c.querySelectorAll("[id]").forEach(x => x.removeAttribute("id")); c.className = ""; c.removeAttribute("style"); const d = document.createElement("p"); d.append(...c.childNodes); box.append(d); });
}
function sgChips() {      // sivuvalikon tilarivit ryhmien otsikoiden tilamerkeistä
  document.querySelectorAll(".setnav [data-sgchip]").forEach(ch => {
    const g = document.querySelector(`.setgroup[data-sg="${ch.dataset.sgchip}"]`), c = g && g.querySelector(":scope > h2 > .count");
    const t = c ? c.textContent.replace(/\s+/g, " ").trim().replace(/^[·–-]\s*/, "") : "";
    if (ch.textContent !== t) ch.textContent = t;
  });
}
function sgHelp(card, lay) {    // ohjepalstaan kortin ohje (kopio ilman id-tunnisteita)
  lay = lay || sgLay(card); if (!lay) return;
  const aside = lay.querySelector(":scope > .sethelp"); if (!aside) return;
  lay.querySelectorAll(".scard.focus").forEach(c => { if (c !== card) c.classList.remove("focus"); });
  const src = card && card.querySelector(":scope > .shelp");
  if (card && !src && card.closest(".setgroup")) { sgNotes(card.closest(".setgroup"), lay); return; }
  aside.classList.toggle("empty", !src);
  if (!src) { aside.querySelector(".shc").textContent = ""; aside.querySelector(".shb").textContent = ""; aside.style.paddingTop = ""; return; }
  card.classList.add("focus");
  const h = card.querySelector("h3");
  aside.querySelector(".shc").textContent = h ? "· " + h.textContent.trim() : "";
  const cl = src.cloneNode(true); cl.querySelectorAll("[id]").forEach(x => x.removeAttribute("id"));
  aside.querySelector(".shb").innerHTML = cl.innerHTML;
  sgAlign(card, aside);
}
// Ohje kortin kohdalle: asetusosion laatikko leikkaa ylivuodon (overflow: hidden), jolloin sticky ei toimi ja
// pitkän ryhmän alempien korttien ohje jäi palstan yläreunaan näkymättömiin.
function sgAlign(card, aside) {
  aside.style.paddingTop = "";
  if (!card || getComputedStyle(aside).display === "none") return;
  const base = parseFloat(getComputedStyle(aside).paddingTop) || 16;
  const off = card.getBoundingClientRect().top - aside.getBoundingClientRect().top;
  const ch = aside.querySelector(".shh").offsetHeight + aside.querySelector(".shb").offsetHeight + 16;
  aside.style.paddingTop = Math.max(base, Math.min(off, aside.clientHeight - ch - base)) + "px";
}
document.querySelectorAll(".setlay .setgroup").forEach(g => {
  if (!g.querySelector(".scard .shelp")) g.querySelectorAll(":scope > .inner > .note, :scope > .inner > .hint, :scope > .inner > .scb > .note, :scope > .inner > .scb > .hint").forEach(n => {
    if (!n.id && !n.querySelector("[id], button, input, select") && (n.classList.contains("note") || n.textContent.trim().length > 120)) n.classList.add("shnote"); });
});
document.querySelectorAll(".setlay").forEach(lay => {
  let want = null; try { want = localStorage.getItem("bmm.sg." + lay.dataset.setlay); } catch (e) { /* */ }
  const g = (want && lay.querySelector(`.setgroup[data-sg="${want}"]`)) || lay.querySelector(".setgroup");
  sgShow(g);
  lay.querySelector(".setnav").addEventListener("click", e => { const b = e.target.closest("button[data-sgo]"); if (b) sgShow(b.dataset.sgo, true); });
  lay.querySelector(".setnav").addEventListener("keydown", e => {       // nuolinäppäimet ryhmästä toiseen
    if (!["ArrowDown", "ArrowUp", "ArrowLeft", "ArrowRight"].includes(e.key)) return;
    const bs = [...lay.querySelectorAll(".setnav > button[data-sgo]")], i = bs.indexOf(document.activeElement); if (i < 0) return;
    const n = bs[(i + (e.key === "ArrowDown" || e.key === "ArrowRight" ? 1 : bs.length - 1)) % bs.length];
    e.preventDefault(); n.focus(); sgShow(n.dataset.sgo, true);
  });
  const main = lay.querySelector(".setmain");
  main.addEventListener("focusin", e => { const c = e.target.closest(".scard"); if (c) sgHelp(c, lay); });
  main.addEventListener("mouseover", e => { const c = e.target.closest(".scard"); if (c && !c.classList.contains("focus")) sgHelp(c, lay); });
  main.addEventListener("click", e => {
    const b = e.target.closest(".shbtn"); if (!b) return;
    const c = b.closest(".scard"); c.classList.toggle("showhelp"); sgHelp(c, lay);
  });
});
document.addEventListener("change", e => { if (e.target.closest && e.target.closest(".scard")) scardSync(); });
$("bcStatusOn").addEventListener("change", () => {    // tilaviestin kytkin: pois = "off", päälle = oma teksti
  const on = $("bcStatusOn").checked;
  if (!on) $("bcStatus").value = "off"; else if ($("bcStatus").value === "off") $("bcStatus").value = "text";
});

