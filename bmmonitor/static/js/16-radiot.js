// Radiot (0.51): yläpalkin painike → räkki (kaikki radiot) → radiopaneeli. Paneelin muoto radion mukaan: HF-radio, FM-radio tai
// puhelimella käsiradio. Painikkeet tulevat siitä, mitä Hamlib kertoo radion osaavan; muut jäävät pois. Lähetintä ei avata täältä.
// Painikkeiden lyhenteet (BAND, V/M, MODE …) ovat kaikilla kielillä samat kuin radioissa.
const RD = {view: null, list: [], timer: null, pop: null, msg: "", inp: "", rot: {}, step: {}, lock: {}, busy: false, want: null, back: null};
const RD_MODES = ["LSB", "USB", "CW", "CWR", "AM", "FM", "FMN", "PKTLSB", "PKTUSB", "PKTFM", "FM-D", "RTTY", "RTTYR", "C4FM", "D-STAR"];
const RD_MODE = {PKTLSB: "DATA-L", PKTUSB: "DATA-U", PKTFM: "DATA-FM", "FM-D": "DATA-FM", CWR: "CW-R", RTTYR: "RTTY-R"};
const RD_BANDMHZ = {"160m": "1.8", "80m": "3.5", "60m": "5", "40m": "7", "30m": "10", "20m": "14", "17m": "18", "15m": "21", "12m": "24", "10m": "28", "6m": "50", "4m": "70", "2m": "144", "70cm": "430", "23cm": "1200"};
const rdBand = b => b.replace(/(\d+)(c?m)$/, "$1 $2");
const rdMode = m => RD_MODE[m] || m || "";
const rdView = () => document.body.classList.contains("viewonly");
const rdPhone = () => window.matchMedia("(max-width: 760px)").matches;
const rdGet = id => RD.list.find(r => r.id === id);
const rdIsHf = r => r.use === "hf" || (r.use !== "vhf" && r.use !== "uhf" && r.use !== "sat" && r.use !== "lora" && r.rig.bands.includes("20m")) || (r.rig.hz && r.rig.hz < 60e6);

// ---------- yläpalkki ----------
function rdConf() {          // käytössä olevat radiot tilaviestistä: {id, name, st: ok | wait | bad, hz}
  const c = (S.config && S.config.aprsrx) || {}, st = {};
  ((S.aprsrx && S.aprsrx.radios) || []).forEach(r => { st[r.id] = r; });
  const sdr = Object.values(st).filter(r => r.type === "sdr").map(r => ({id: r.id, type: "sdr", tx: false}));      // SDR-tikut eivät ole radiolistassa
  return [...(c.radios || []), ...sdr].filter(r => r.enabled !== false && (c.enabled || r.type === "rig") && st[r.id]).map(r => {
    const x = st[r.id], g = x.rig, up = r.type === "rig" ? !!(g && g.ok) : x.connected;
    return {id: r.id, name: x.name, hz: g && g.hz, live: !!(g && g.ok), st: !up || (g && !g.ok) ? "bad" : x.aprs === false && r.tx ? "wait" : "ok"};
  });
}
const RD_ST = {ok: "toimii", wait: "majakka odottaa", bad: "ei yhteyttä"};
function renderRigMarks() {
  const rs = rdConf(), el = $("rigMarks"), one = rs.length === 1 ? rs[0] : null;
  const t = rs.map(r => `${r.name}: ${r.hz ? (r.hz / 1e6).toFixed(4) + " MHz, " : ""}${T(RD_ST[r.st])}`).join("\n");
  const h = !rs.length ? "" : `<button class="rigmark" id="rigBtn" aria-haspopup="dialog" title="${esc(t)}">${rs.map(r => `<span class="rdot ${r.st}"></span>`).join("")}<span>${
    one ? esc(one.name) : esc(T("Radiot")) + " " + rs.length}</span>${one && one.hz ? ` <span class="f${one.live ? "" : " muted"}">${(one.hz / 1e6).toFixed(3)}</span>` : ""}</button>`;
  if (el.dataset.h !== h) { const foc = document.activeElement && document.activeElement.id === "rigBtn"; el.dataset.h = h; el.innerHTML = h; if (foc && $("rigBtn")) $("rigBtn").focus(); }
}
$("rigMarks").addEventListener("click", e => { if (e.target.closest("#rigBtn")) rdOpen("rack"); });

// ---------- ikkuna ----------
function rdOpen(view) {
  RD.back = document.activeElement; RD.view = view; RD.pop = null; RD.msg = ""; RD.inp = "";
  if (!$("rigDesk")) {
    const d = document.createElement("div");
    d.id = "rigDesk"; d.className = "rd";
    d.innerHTML = `<div class="rd-win" role="dialog" aria-modal="true" tabindex="-1"></div>`;
    document.body.appendChild(d);
    rdEvents(d);
  }
  $("rigDesk").firstElementChild.setAttribute("aria-label", T("Radiot"));
  document.body.classList.add("rd-on");
  RD.fails = 0; rdWait(T("Ladataan…"));
  rdPoll();
}
function rdWait(t, bad) {                 // ennen ensimmäistä vastausta: aina suljettava ikkuna, ja virhe näkyviin
  const w = $("rigDesk") && $("rigDesk").firstElementChild; if (!w || w.dataset.sig === "wait:" + t) return;
  w.dataset.sig = "wait:" + t; w.className = "rd-win";
  w.innerHTML = `<div class="rd-head"><b>${esc(T("Radiot"))}</b><span class="sp"></span><button type="button" class="rd-x" data-go="close" aria-label="${esc(T("Sulje"))}">✕</button></div>
    <div class="rd-wait${bad ? " bad" : ""}" aria-live="polite">${esc(t)}</div>`;
}
function rdClose() {
  clearTimeout(RD.timer); RD.timer = null; RD.view = null; RD.pop = null;
  document.body.classList.remove("rd-on");
  if ($("rigDesk")) $("rigDesk").remove();
  if (RD.back && document.contains(RD.back)) RD.back.focus(); else if ($("rigBtn")) $("rigBtn").focus();
}
async function rdPoll() {
  clearTimeout(RD.timer);
  if (!RD.view) return;
  if (!RD.busy && !document.hidden) {
    let j = null, err = "";
    try {
      const r = await fetchT("/api/rig" + (RD.view !== "rack" ? "?id=" + encodeURIComponent(RD.view) : ""), 9000);
      if (r.ok) j = await r.json(); else err = "HTTP " + r.status;
    } catch (e) { err = e.name === "AbortError" ? T("Ohjelma ei vastannut ajoissa – yritetään uudelleen…") : e.message || String(e); }
    if (!RD.view) return;
    try {
      if (j && j.ok) {
        RD.fails = 0;
        if (!RD.busy) RD.list = j.radios;
        if (RD.view === "rack" && rdPhone() && RD.list.length) RD.view = (RD.list.find(r => r.rig) || RD.list[0]).id;
        rdDraw();
      } else if (++RD.fails >= 2) {         // yksi katko ohi näyttämättä; sen jälkeen syy näkyviin ja yritetään yhä
        const t = T("Radioiden tietoja ei saatu: {e}", {e: (j && j.error) || err || "?"});
        if ($("rigDesk").querySelector(".rd-msg")) { RD.msg = t; rdDraw(); RD.msg = ""; } else rdWait(t, true);
      }
    } catch (e) { console.error(e); rdErrOnce("Radiopaneeli " + (e && e.message) + " " + String(e && e.stack || "").slice(0, 200)); }
  }
  clearTimeout(RD.timer);
  RD.timer = setTimeout(rdPoll, 1000);
}
function rdErrOnce(t) { if (RD.logged !== t) { RD.logged = t; clientLog(t); } }       // piirtovirhe lokiin kerran; kysely jatkuu
async function rdSend(id, op, v) {       // yksi komento kerrallaan; nupin nopeassa käännössä vain viimeisin taajuus lähtee
  if (rdView()) { RD.msg = T("Vain katselu"); rdDraw(); return false; }
  if (RD.busy) { RD.want = [id, op, v]; return false; }
  RD.busy = true;
  const j = await api("/api/rig/set", {id, op, v});
  RD.busy = false;
  RD.msg = j.ok ? "" : j.error || T("Radio ei vastannut");
  if (j.ok && !(RD.want && RD.want[1] === "freq")) RD.list = RD.list.map(r => r.id === id ? j.radio : r);
  const w = RD.want; RD.want = null;
  if (RD.view) rdDraw();
  if (w) return rdSend(...w);
  return !!j.ok;
}

// ---------- viritys ----------
const rdSteps = r => (r.rig.hz || 0) < 28e6 ? [10, 100, 1000, 5000] : [100, 1000, 5000, 6250, 12500, 25000];
function rdStep(r) {
  const ss = rdSteps(r), k = r.id + (ss[0] === 10 ? ":hf" : ":fm");
  if (RD.step[k] == null) { let v = null; try { v = +localStorage.getItem("bmm.rdstep." + k); } catch (e) { /* yksityinen ikkuna */ } RD.step[k] = ss.includes(v) ? v : ss[0] === 10 ? 100 : 12500; }
  return RD.step[k];
}
function rdStepNext(r) {
  const ss = rdSteps(r), k = r.id + (ss[0] === 10 ? ":hf" : ":fm");
  RD.step[k] = ss[(ss.indexOf(rdStep(r)) + 1) % ss.length];
  try { localStorage.setItem("bmm.rdstep." + k, RD.step[k]); } catch (e) { /* yksityinen ikkuna */ }
  rdDraw();
}
const rdStepTxt = hz => hz >= 1000 ? (hz / 1000).toLocaleString(LOC()) + " kHz" : hz + " Hz";
function rdTune(id, d) {                  // +1 / −1: muistipaikka tai askel
  const r = rdGet(id), g = r && r.rig;
  if (!g || !g.hz || g.no_set || RD.lock[id]) return;
  RD.rot[id] = (RD.rot[id] || 0) + d * 12;
  if (g.vm === "M" && g.mem.length) { const i = (g.mi + d + g.mem.length) % g.mem.length; g.mi = i; g.hz = g.mem[i].hz; rdDraw(); rdSend(id, "mem", i); return; }
  g.hz += d * rdStep(r); g.vm = "V"; rdDraw(); rdSend(id, "freq", g.hz);
}
const RD_EDGE = {"160m": [1.81, 2], "80m": [3.5, 4], "60m": [5.25, 5.45], "40m": [7, 7.3], "30m": [10.1, 10.15], "20m": [14, 14.35], "17m": [18.068, 18.168], "15m": [21, 21.45], "12m": [24.89, 24.99],
  "10m": [28, 29.7], "6m": [50, 54], "4m": [70, 70.5], "2m": [144, 148], "70cm": [430, 450], "23cm": [1240, 1300]};
function rdDot(t, g) {                    // numerot ilman pistettä: pilkun paikka niin, että taajuus osuu radion bandille (14074 → 14,074; 145500 → 145,500)
  const hit = k => { const v = +(t.slice(0, k) + "." + t.slice(k)); return g.bands.some(b => RD_EDGE[b] && v >= RD_EDGE[b][0] && v <= RD_EDGE[b][1]); };
  return (t.length <= 4 ? [1, 3, 2, 4] : [2, 3, 1, 4]).find(k => k <= t.length && hit(k)) || 3;
}
const rdDigitsHz = (t, g) => { const k = rdDot(t, g); t = t.padEnd(k, "0"); return Math.round(+(t.slice(0, k) + "." + t.slice(k)) * 1e6); };
function rdParse(t, g) {                  // "145,5", "14.074" tai "14074" → Hz
  t = String(t).trim().replace(",", ".");
  if (/^\d{4,8}$/.test(t)) return rdDigitsHz(t, g);
  const v = parseFloat(t);
  return v > 0 && v < 2000 && /^[\d.]+$/.test(t) ? Math.round(v * 1e6) : 0;
}

// ---------- näytön numerot (seitsensegmentti) ----------
const RD_SEG = {a: "M1.6 0H18.4L14.4 4H5.6Z", b: "M20 1.2V16.8L18 17.6L16 15.8V5.2Z", c: "M20 19.2V34.8L16 30.8V20.2L18 18.4Z", d: "M1.6 36H18.4L14.4 32H5.6Z",
  e: "M0 19.2L2 18.4L4 20.2V30.8L0 34.8Z", f: "M0 1.2L4 5.2V15.8L2 17.6L0 16.8Z", g: "M3 18L5 16H15L17 18L15 20H5Z"};
const RD_DIG = {0: "abcdef", 1: "bc", 2: "abged", 3: "abgcd", 4: "fgbc", 5: "afgcd", 6: "afgedc", 7: "abc", 8: "abcdefg", 9: "abfgcd", " ": "", "-": "g"};
function rdLcd(s, label) {
  let x = 0, on = "", off = "";
  for (const ch of s) {
    if (ch === ".") { on += `<path d="M${(x - 3.2).toFixed(1)} 32h4v4h-4Z"/>`; x += 7; continue; }
    for (const k in RD_SEG) { const p = `<path transform="translate(${x} 0)" d="${RD_SEG[k]}"/>`; if ((RD_DIG[ch] || "").includes(k)) on += p; else off += p; }
    x += 26;
  }
  return `<svg viewBox="-2 0 ${x + 9} 38" class="rd-seg" role="img" aria-label="${esc(label)}"><g transform="skewX(-5) translate(4 1)"><g class="off">${off}</g><g>${on}</g></g></svg>`;
}
function rdDigits(hz) {                   // 144800000 → "144.800.00"
  if (!hz) return "---.---.--";
  const n = Math.round(hz / 10), t = String(n).padStart(8, " "), k = t.length - 5;
  return `${t.slice(0, k)}.${t.slice(k, k + 3).replace(/ /g, "0")}.${t.slice(k + 3).replace(/ /g, "0")}`;
}
const rdInpTxt = (t, g) => { const k = Math.min(4, rdDot(t, g)), p = t.padEnd(k + 5, "-"); return (p.slice(0, k) + "." + p.slice(k, k + 3) + "." + p.slice(k + 3, k + 5)).padStart(10, " "); };
const rdHz = hz => hz ? (hz / 1e6).toFixed(4) : "–";
const rdSmeter = g => g.s == null ? null : g.s >= 0 ? 9 + g.s / 10 : Math.max(0, 9 + g.s / 6);       // S1 … S9, sen yli 10 dB = 1
const rdStxt = g => { const s = rdSmeter(g); return s == null ? "" : g.s >= 5 ? `S9+${Math.round(g.s / 10) * 10 || 10}` : "S" + Math.round(s); };
const rdLabel = r => { const g = r.rig; return g.vm === "M" && g.mem[g.mi] ? g.mem[g.mi].n : g.band ? rdBand(g.band) : ""; };
const rdVm = g => g.vm === "M" ? "M" + (g.mi + 1) : "VFO " + g.act;
const rdTone = g => g.tone ? "CTCSS " + (g.tone / 10).toFixed(1) : "";
const rdPct = v => v == null ? "–" : Math.round(v * 100) + " %";
function rdState(r) {                     // [väri, teksti]
  const g = r.rig;
  if (r.type !== "rig" && !r.connected) return ["bad", r.error || T("Ei yhteyttä")];
  if (g && !g.ok) return ["bad", rdRigErr(g)];
  if (r.type === "rig") return ["ok", T("vain radion ohjaus")];
  if (g && g.sat) return ["wait", T("Satelliittitaajuudella")];
  if (r.tx && g && g.aprs === false) return ["wait", T("Majakka odottaa")];
  return ["ok", r.tx ? T(g && g.aprs ? "APRS-taajuudella" : "Lähettää") : T("Kuuntelee")];
}
function rdRigErr(g) {
  return g.error === "no-rigctld" ? T("rigctld-ohjelma (Hamlib) puuttuu") : g.error === "connect" ? T("rigctld ei vastaa") : T("Radio ei vastaa");
}

// ---------- painikkeet: vain ne, joita radio tukee ----------
function rdKeys(r, names) {
  const g = r.rig, c = g.can, set = c.freq && !g.no_set, K = {
    BAND: [set && g.bands.length > 1, T("Vaihda bandia")], "V/M": [set && g.mem.length, T("Taajuus tai muistipaikat"), g.vm === "M"], "A/B": [set, T("Vaihda taajuuksien A ja B välillä")],
    "A=B": [set, T("Kopioi taajuus toiseen muistiin")], MODE: [c.mode && !g.no_set && g.modes.length > 1, T("Vaihda moodia")], "▲": [set, T("Ylös")], "▼": [set, T("Alas")],
    LOW: [c.pwr, T("Pieni lähetysteho"), g.pwr != null && g.pwr <= (g.min.RFPOWER || 0) + 0.11], PWR: [c.pwr, T("Lähetysteho")], SQL: [c.sql, T("Kohinasalpa"), RD.pop && RD.pop[0] === "sql"],
    TONE: [c.tone, T("CTCSS-ääni"), !!g.tone], RPT: [c.shift, T("Toistinväli"), !!g.sh], SPLIT: [c.split && set, T("Lähetä toisella taajuudella (A/B)"), !!g.split],
    STEP: [set, T("Virityksen askel")], LOCK: [set, T("Lukitse säätönuppi"), !!RD.lock[r.id]], "M+": [set, T("Tallenna taajuus muistiin")], MEM: [true, T("Muistipaikat"), RD.pop && RD.pop[0] === "mem"],
    APRS: [set && g.mem.some(e => e.aprs), T("Seuraava APRS-taajuus"), g.aprs === true]};
  return names.filter(n => K[n] && K[n][0]).map(n => `<button type="button" class="rd-k${K[n][2] ? " on" : ""}" data-k="${esc(n)}" aria-label="${esc(n)}: ${esc(K[n][1])}" title="${esc(K[n][1])}"${K[n].length > 2 ? ` aria-pressed="${!!K[n][2]}"` : ""}>${esc(n)}</button>`).join("");
}
function rdKey(id, k) {
  const r = rdGet(id), g = r && r.rig; if (!g) return;
  const next = (xs, cur) => xs[(xs.indexOf(cur) + 1) % xs.length];
  if (k === "BAND") rdSend(id, "band", next(g.bands, g.band));
  else if (k === "V/M") { if (g.vm === "M") rdSend(id, "vfo"); else rdSend(id, "mem", Math.min(g.mi, g.mem.length - 1)); }
  else if (k === "A/B") rdSend(id, "ab");
  else if (k === "A=B") rdSend(id, "aeqb");
  else if (k === "MODE") rdSend(id, "mode", next(rdModes(g), g.mode));
  else if (k === "▲" || k === "▼") rdTune(id, k === "▲" ? 1 : -1);
  else if (k === "LOW") { const lo = (g.min.RFPOWER || 0), low = g.pwr != null && g.pwr <= lo + 0.11; if (!low) RD["pwr:" + id] = g.pwr; rdSend(id, "level", {k: "pwr", v: low ? RD["pwr:" + id] || 0.5 : Math.max(lo, 0.1)}); }
  else if (k === "SQL" || k === "PWR" || k === "TONE" || k === "MEM") rdPop(k.toLowerCase(), id);
  else if (k === "RPT") rdSend(id, "shift", next(["", "-", "+"], g.sh || ""));
  else if (k === "SPLIT") rdSend(id, "split", !g.split);
  else if (k === "STEP") rdStepNext(r);
  else if (k === "LOCK") { RD.lock[id] = !RD.lock[id]; rdDraw(); }
  else if (k === "M+") rdPop("add", id);
  else if (k === "APRS") { const n = g.mem.length, at = g.vm === "M" && g.mem[g.mi] && g.mem[g.mi].aprs; let i = at ? g.mi + 1 : 0; while (!g.mem[i % n].aprs) i++; rdSend(id, "mem", i % n); }
}
const rdModes = g => { const k = RD_MODES.filter(m => g.modes.includes(m)); return k.length ? k : g.modes; };

// ---------- piirto ----------
function rdPut(sel, h) {                  // vain muuttunut osa vaihtuu, kohdistus säilyy
  const el = $("rigDesk") && $("rigDesk").querySelector(sel);
  if (!el || el.dataset.h === h) return;
  const a = document.activeElement, key = el.contains(a) ? a.dataset.k || a.dataset.b || a.dataset.m : null, attr = key && (a.dataset.k ? "k" : a.dataset.b ? "b" : "m");
  if (el.contains(a) && a.matches("input:not([type=range])")) return;                                // kirjoitetaan parhaillaan
  el.dataset.h = h; el.innerHTML = h;
  if (key) { const n = [...el.querySelectorAll(`[data-${attr}]`)].find(x => x.dataset[attr] === key); if (n) n.focus(); }
}
function rdDraw() {
  if (!RD.view || !$("rigDesk")) return;
  const win = $("rigDesk").firstElementChild, r = RD.view === "rack" ? null : rdGet(RD.view), phone = rdPhone();
  if (RD.view !== "rack" && !r) { RD.view = "rack"; }
  const kind = !r ? "rack" : phone ? "hand" : !r.rig || !r.rig.hz ? "solo" : rdIsHf(r) ? "hf" : "fm";
  const sig = kind + ":" + (r ? r.id + ":" + (r.rig ? JSON.stringify([r.rig.can, r.rig.modes, r.rig.bands, r.rig.no_set]) : "") : RD.list.map(x => x.id + !!x.rig).join());
  if (win.dataset.sig !== sig) { win.dataset.sig = sig; win.className = "rd-win rd-" + kind; win.innerHTML = RD_SKEL[kind](r); RD.pop = RD.pop && r ? RD.pop : null; if (!win.contains(document.activeElement)) win.focus(); }
  if (kind === "rack") RD.list.forEach(rdUnit); else RD_FILL[kind](r);
  if (document.activeElement === document.body) win.focus();        // kohdistettu painike poistui: kohdistus pysyy ikkunassa
  rdPut(".rd-msg", RD.msg ? `<span class="bad">${esc(RD.msg)}</span>` : "");
  rdPopDraw();
}
const rdHead = (r, sub) => `<div class="rd-head"><b>${esc(r.name)}</b><span class="rd-sub" data-r="sub">${sub || ""}</span><span class="sp"></span>
  ${RD.list.length > 1 ? `<button type="button" data-go="rack">${esc(T("Kaikki radiot"))}</button>` : LAN_REMOTE ? "" : `<button type="button" data-go="cfg">${esc(T("Radion asetukset"))}</button>`}
  <button type="button" class="rd-x" data-go="close" aria-label="${esc(T("Sulje"))}">✕</button></div>`;
const RD_KNOB = (k, t) => `<div class="rd-knob" data-knob="${k}"><span class="kt">${t}</span><span class="kb" role="slider" tabindex="0" aria-label="${esc(T(k === "pwr" ? "Lähetysteho" : "Kohinasalpa"))}" aria-valuemin="0" aria-valuemax="100">
  <svg viewBox="0 0 92 92" aria-hidden="true"><circle cx="46" cy="46" r="45" class="k0"/><circle cx="46" cy="46" r="38" class="k1"/><g class="kr"><path d="M46 11V30" class="k2"/></g></svg></span><span class="kv"></span></div>`;
const RD_DIAL = `<button type="button" class="rd-dial" aria-label=""><svg viewBox="0 0 270 270" aria-hidden="true"><circle cx="135" cy="135" r="133" class="d0"/><circle cx="135" cy="135" r="126" class="d1"/>
  <g class="dr"><circle cx="135" cy="135" r="117" class="d2"/><circle cx="135" cy="135" r="106" class="d3"/><circle cx="135" cy="135" r="60" class="d4"/><circle cx="135" cy="54" r="19" class="d5"/></g></svg></button>`;
const rdFoot = `<div class="rd-msg" aria-live="polite"></div><div class="rd-pop" hidden></div>`;
const RD_SKEL = {
  rack: () => `<div class="rd-head"><b>${esc(T("Radiot"))}</b><span class="sp"></span>${LAN_REMOTE ? "" : `<button type="button" data-go="add">${esc(T("Lisää radio"))}</button>`}<button type="button" class="rd-x" data-go="close" aria-label="${esc(T("Sulje"))}">✕</button></div>
    <div class="rd-units">${RD.list.map(r => `<section class="rd-unit" data-u="${esc(r.id)}"><div class="un"></div><button type="button" class="ul" data-go="open" aria-label="${esc(r.name)}"></button><div class="uk"></div></section>`).join("") || `<div class="rd-wait">${esc(T("Ei radioita käytössä."))}</div>`}</div>
    ${RD.list.some(r => r.tx && r.rig) ? `<div class="rd-note">${esc(T("Majakka, digi ja viestit odottavat, kun lähettävä radio ei ole APRS-taajuudella. APRS-painike palauttaa sen sinne."))}</div>` : ""}${rdFoot}`,
  solo: r => rdHead(r) + `<div class="rd-face"><div class="rd-plain"></div></div>${rdFoot}`,
  fm: r => rdHead(r) + `<div class="rd-face"><div class="fk">${r.rig.can.sql ? RD_KNOB("sql", "SQL") : ""}${r.rig.can.pwr ? RD_KNOB("pwr", "PWR") : ""}</div>
    <div class="fd"><div class="a"></div><button type="button" class="b" data-k="A/B" aria-label="A/B"></button></div><div class="ft">${r.rig.no_set ? "" : RD_DIAL}</div><div class="fb"></div></div>${rdFoot}`,
  hf: r => rdHead(r) + `<div class="rd-face"><div class="hl"><div class="hm"></div><div class="hmod"></div><div class="hk">${r.rig.can.pwr ? RD_KNOB("pwr", "PWR") : ""}${r.rig.can.sql ? RD_KNOB("sql", "SQL") : ""}</div></div>
    <div class="hc"><div class="hd"></div><div class="ht"><div class="h1"></div>${r.rig.no_set ? "" : RD_DIAL}<div class="h2"></div></div></div><div class="hr"><div class="ht2">BAND</div><div class="hb"></div><div class="ht2">MEMORY</div><div class="hmem"></div></div></div>${rdFoot}`,
  hand: r => `<div class="rd-tabs"></div><div class="rd-face"><div class="pl"></div><div class="pf"></div>${r.rig && !r.rig.no_set && r.rig.can.freq ? `<div class="pa"><button type="button" class="rd-k" data-k="▼" aria-label="${esc(T("Alas"))}">▼</button><button type="button" class="rd-k" data-k="▲" aria-label="${esc(T("Ylös"))}">▲</button></div>
    <div class="pp">${[..."123456789", "CLR", "0", "ENT"].map(k => `<button type="button" data-n="${k}"${k === "CLR" ? ` aria-label="${esc(T("Tyhjennä"))}"` : k === "ENT" ? ` aria-label="${esc(T("Aseta taajuus"))}"` : ""}>${k}</button>`).join("")}</div>` : ""}</div>
    ${rdFoot}<button type="button" class="rd-done" data-go="close">${esc(T("Sulje"))}</button>`,
};
const rdBars = (g, n, max) => { const s = rdSmeter(g), k = s == null ? 0 : Math.round(Math.min(1, s / 15) * n); return g.s == null ? "" : `<span class="rd-bars" role="img" aria-label="${esc(rdStxt(g))}">${Array.from({length: n}, (_, i) => `<i class="${i < k ? "on" : ""}${i >= n * .6 ? " hi" : ""}"></i>`).join("")}</span>`; };
function rdPlainText(r) {                 // radio ilman ohjausta tai ohjaus ei vastaa
  const g = r.rig, bad = g && !g.ok;
  return `<b>${esc(bad ? rdRigErr(g) : r.tx ? T("Taajuus vaihdetaan radiosta") : T("Vain kuuntelu"))}</b><span class="big">${r.type === "rig" ? "–" : esc(r.last ? T("Paketti {t}", {t: ago(r.last)}) : T("Ei vielä paketteja"))}</span>
    <span>${r.type === "rig" ? "" : esc(T("{n} pakettia", {n: r.count})) + ". "}${bad ? esc(T(g.error === "no-rigctld" ? "Asenna Hamlib, niin ohjaus alkaa toimia." : "Tarkista, että radio on päällä ja CAT-portti, malli ja nopeus ovat oikein.")) : esc(T(r.type === "sdr" ? "Taajuus valitaan kohdassa Ohjelma → SDR-tikku." : "Radiolla ei ole tässä ohjelmassa CAT-ohjausta."))}</span>`;
}
function rdUnit(r) {
  const u = `.rd-unit[data-u="${CSS.escape(r.id)}"] `, g = r.rig, [cl, t] = rdState(r), use = BAND_NAME[r.use] || r.use.toUpperCase();
  rdPut(u + ".un", `<b>${esc(r.name)}</b><span>${esc(T(use))}${g && g.model ? " · " + esc(g.model) : ""}</span><span class="sp"></span><span class="st"><span class="rdot ${cl}"></span>${esc(t)}</span>`);
  const live = g && g.hz;
  rdPut(u + ".ul", live ? `<span class="lt"><span>${esc(rdVm(g))}</span><span>${esc(rdLabel(r))}</span><span>${esc(rdMode(g.mode))}</span></span>${rdLcd(rdDigits(g.hz), rdHz(g.hz) + " MHz")}
    <span class="lb">${g.s == null ? "" : `<span>S</span>${rdBars(g, 12)}`}<span class="sp"></span><span>${esc([rdTone(g), g.sh ? "RPT " + g.sh : "", g.split ? "SPLIT" : "", g.pwr == null ? "" : rdPct(g.pwr)].filter(Boolean).join(" · "))}</span></span>` : `<span class="rd-plain">${rdPlainText(r)}</span>`);
  $("rigDesk").querySelector(u + ".ul").classList.toggle("dim", !live || !g.ok);
  rdPut(u + ".uk", live && g.ok && !g.no_set ? rdKeys(r, ["BAND", "V/M", "MODE", "▲", g.can.pwr ? "LOW" : "A/B", "APRS", g.can.sql ? "SQL" : "MEM", "▼"])
    : g && g.no_set ? `<span class="hint">${esc(T("Radion ohjaus näyttää taajuuden, mutta ei salli sen vaihtoa."))}</span>` : LAN_REMOTE ? "" : `<button type="button" data-go="cfg">${esc(T("Radion asetukset"))}</button>`);
}
function rdSub(r) {
  const g = r.rig, [, t] = rdState(r);
  return [g && g.model, r.type === "rig" ? "" : T(BAND_NAME[r.use] || r.use.toUpperCase()), t].filter(Boolean).map(esc).join(" · ");
}
function rdDials(r) {
  const D = $("rigDesk"), g = r.rig, d = D.querySelector(".rd-dial");
  if (d) { d.setAttribute("aria-label", T("Säätönuppi: vedä, rullaa tai käytä nuolinäppäimiä")); d.querySelector(".dr").setAttribute("transform", `rotate(${RD.rot[r.id] || 0} 135 135)`); d.classList.toggle("locked", !!RD.lock[r.id]); }
  D.querySelectorAll(".rd-knob").forEach(k => {
    const val = RD.hold && RD.hold[0] === k.dataset.knob ? RD.hold[1] : g[k.dataset.knob], v = val || 0;
    k.querySelector(".kr").setAttribute("transform", `rotate(${Math.round(v * 270 - 135)} 46 46)`);
    k.querySelector(".kb").setAttribute("aria-valuenow", Math.round(v * 100));
    k.querySelector(".kv").textContent = rdPct(val);
  });
}
const rdFreqBtn = (g, big, small) => RD.pop && RD.pop[0] === "freq" ? `<input type="text" class="rd-fin" inputmode="decimal" placeholder="${rdHz(g.hz)}" aria-label="${esc(T("Taajuus megahertseinä"))}">`
  : `<button type="button" class="rd-f" data-go="freq" title="${esc(T("Kirjoita taajuus"))}"><span class="${big}">${esc(small[0])}</span><span class="${big}2">${esc(small[1])}</span></button>`;
const rdSplitF = hz => { const t = rdDigits(hz).trim(); return [t.slice(0, -3), t.slice(-3)]; };
const RD_FILL = {
  solo: r => { rdPut(".rd-sub", rdSub(r)); rdPut(".rd-plain", rdPlainText(r)); },
  fm(r) {
    const g = r.rig;
    rdPut(".rd-sub", rdSub(r));
    rdPut(".fd .a", `<div class="lt"><button type="button" data-k="MEM">${esc(rdVm(g))} · ${esc(rdLabel(r))}</button><span>${esc(rdTone(g))}</span><span>${g.sh ? "RPT " + esc(g.sh) : ""}</span><button type="button" data-k="STEP" title="${esc(T("Virityksen askel"))}">${esc(rdStepTxt(rdStep(r)))}</button></div>
      <div class="fr"><span class="ab">${esc(g.act)}</span>${rdFreqBtn(g, "f1", rdSplitF(g.hz))}<span class="sp"></span><span class="fm">${esc(rdMode(g.mode))}</span></div>${rdBars(g, 28)}${g.no_set ? `<div class="hint">${esc(T("Radion ohjaus näyttää taajuuden, mutta ei salli sen vaihtoa."))}</div>` : ""}`);
    rdPut(".fd .b", `<span class="ab">${g.act === "A" ? "B" : "A"}</span><span class="f3">${rdHz(g.other[0])}</span><span class="sp"></span><span>${esc(rdMode(g.other[1]))}</span>`);
    rdPut(".fb", rdKeys(r, ["BAND", "V/M", "A/B", "MODE", "TONE", "RPT", "MEM", "M+", "APRS"]));
    rdDials(r);
  },
  hf(r) {
    const g = r.rig, s = rdSmeter(g);
    rdPut(".rd-sub", rdSub(r));
    rdPut(".hm", s == null ? "" : rdNeedle(s, rdStxt(g)));
    rdPut(".hmod", rdModes(g).slice(0, 12).map(m => `<button type="button" class="rd-k${m === g.mode ? " on" : ""}" data-m="${esc(m)}" aria-pressed="${m === g.mode}">${esc(rdMode(m))}</button>`).join(""));
    rdPut(".hd", `<div class="lt"><span>${esc(rdVm(g))}</span><span>${esc(rdLabel(r))}</span><span>${g.split ? "SPLIT" : ""}</span><span>${esc(rdMode(g.mode))}</span></div><div class="fr">${rdFreqBtn(g, "f1", rdSplitF(g.hz))}</div>
      <div class="lt lo"><span>${g.act === "A" ? "B" : "A"} ${rdHz(g.other[0])} ${esc(rdMode(g.other[1]))}</span><button type="button" data-k="STEP" title="${esc(T("Virityksen askel"))}">${esc(rdStepTxt(rdStep(r)))}</button></div>`);
    rdPut(".h1", rdKeys(r, ["V/M", "A/B", "A=B"]));
    rdPut(".h2", rdKeys(r, ["SPLIT", "STEP", "LOCK"]));
    rdPut(".hb", g.bands.map(b => `<button type="button" class="rd-k${b === g.band ? " on" : ""}" data-b="${b}" aria-label="${esc(rdBand(b))}">${RD_BANDMHZ[b] || b}</button>`).join("") + rdKeys(r, ["M+"]));
    rdPut(".hmem", rdMemRows(g) + `<button type="button" class="mr me" data-k="MEM">${esc(T("Muokkaa muistipaikkoja"))}</button>`);
    rdDials(r);
  },
  hand(r) {
    const g = r.rig, live = g && g.hz;
    rdPut(".rd-tabs", RD.list.map(x => `<button type="button" data-go="tab" data-id="${esc(x.id)}" aria-pressed="${x.id === r.id}" class="${x.id === r.id ? "on" : ""}"><b>${esc(x.name)}</b><span><i class="rdot ${rdState(x)[0]}"></i>${x.rig && x.rig.hz ? (x.rig.hz / 1e6).toFixed(3) : esc(T(x.connected ? "Kuuntelee" : "Ei yhteyttä"))}</span></button>`).join(""));
    rdPut(".pl", live ? `<button type="button" class="lt" data-k="MEM"><span>${esc(rdVm(g))}</span><span>${esc(rdLabel(r))}</span><span>${esc(rdMode(g.mode))}</span></button>${rdLcd(RD.inp ? rdInpTxt(RD.inp, g) : rdDigits(g.hz), rdHz(g.hz) + " MHz")}${rdBars(g, 14)}
      <div class="lt lo"><span>${esc(RD.inp ? T("Kirjoita taajuus ja paina ENT") : rdState(r)[1])}</span><span>${esc([rdTone(g), g.sh ? "RPT " + g.sh : ""].filter(Boolean).join(" · "))}</span></div>` : `<div class="rd-plain">${rdPlainText(r)}</div>`);
    rdPut(".pf", live && g.ok && !g.no_set ? rdKeys(r, ["BAND", "V/M", "MODE", "A/B", "TONE", "RPT", "LOW", "SQL", "STEP", "MEM", "M+", "APRS"]) : g && g.no_set ? `<span class="hint">${esc(T("Radion ohjaus näyttää taajuuden, mutta ei salli sen vaihtoa."))}</span>` : "");
  },
};
function rdNeedle(s, txt) {               // viisarimittari: S1–S9 vasemmalla, dB S9:n yli oikealla
  const P = (d, r) => { const a = (d - 90) * Math.PI / 180; return [(135 + r * Math.cos(a)).toFixed(1), (196 + r * Math.sin(a)).toFixed(1)]; };
  const arc = (a, b) => `M${P(a, 132).join(" ")}A132 132 0 0 1 ${P(b, 132).join(" ")}`, at = x => x <= 9 ? -46 + x * 6 : 8 + (x - 9) * 5.8;
  const marks = [[1, "1"], [3, "3"], [5, "5"], [7, "7"], [9, "9"], [11, "+20"], [13, "+40"], [15, "+60"]];
  return `<svg viewBox="0 0 270 164" class="rd-meter" role="img" aria-label="${esc(txt)}"><rect x="1.5" y="1.5" width="267" height="161" rx="7" class="m0"/><path d="${arc(-46, 8)}" class="m1"/><path d="${arc(9, 45)}" class="m2"/>${
    marks.map(([v, t]) => { const a = at(v), [x, y] = P(a, 156); return `<path d="M${P(a, 132).join(" ")}L${P(a, 142).join(" ")}" class="${v > 9 ? "m2 t" : "m1"}"/><text x="${x}" y="${+y + 5}" class="${v > 9 ? "hi" : ""}">${t}</text>`; }).join("")
    }<text x="24" y="142">S</text><g transform="rotate(${at(Math.min(15.4, s)).toFixed(1)} 135 196)"><path d="M135 196V50" class="m3"/></g><path d="M95 161a40 30 0 0 1 80 0Z" class="m4"/></svg>`;
}
const rdMemRows = g => g.mem.map((e, i) => `<button type="button" class="mr${g.vm === "M" && g.mi === i ? " on" : ""}" data-mem="${i}"${g.no_set ? " disabled" : ""}><span>${esc(e.n)}</span><span>${rdHz(e.hz)}</span><span>${esc(rdMode(e.m))}</span></button>`).join("");

// ---------- alaikkuna: muistipaikat, tallennus, CTCSS, kohinasalpa, teho ----------
function rdPop(kind, id) {
  RD.pop = RD.pop && RD.pop[0] === kind && RD.pop[1] === id ? null : [kind, id];
  if (kind === "mem" && RD.pop) RD.edit = null;
  rdDraw();
  const el = $("rigDesk").querySelector(kind === "freq" ? ".rd-fin" : ".rd-pop input, .rd-pop button"); if (el && RD.pop) el.focus();
}
function rdPopDraw() {
  const el = $("rigDesk").querySelector(".rd-pop"), p = RD.pop, r = p && rdGet(p[1]), g = r && r.rig;
  if (!p || !g || p[0] === "freq") { if (!el.hidden) { el.hidden = true; el.dataset.sig = ""; el.innerHTML = ""; } return; }
  const sig = p.join() + (p[0] === "mem" && !RD.edit ? JSON.stringify([g.mem, g.vm, g.mi]) : p[0] === "tone" ? g.tone : "") + !!RD.edit;
  if (el.dataset.sig === sig) return;
  el.dataset.sig = sig; el.hidden = false;
  const head = t => `<div class="ph"><b>${esc(t)}</b><span class="sp"></span><button type="button" class="rd-x" data-go="popx" aria-label="${esc(T("Sulje"))}">✕</button></div>`;
  if (p[0] === "tone") el.innerHTML = head(T("CTCSS-ääni")) + `<div class="pt"><button type="button" class="rd-k${g.tone ? "" : " on"}" data-tone="0">${esc(T("pois"))}</button>${g.tones.map(t => `<button type="button" class="rd-k${t === g.tone ? " on" : ""}" data-tone="${t}">${(t / 10).toFixed(1)}</button>`).join("")}</div>`;
  else if (p[0] === "sql" || p[0] === "pwr") el.innerHTML = head(T(p[0] === "sql" ? "Kohinasalpa" : "Lähetysteho")) + `<div class="pr"><input type="range" min="0" max="100" value="${Math.round((g[p[0]] || 0) * 100)}" data-lev="${p[0]}" aria-label="${esc(T(p[0] === "sql" ? "Kohinasalpa" : "Lähetysteho"))}"><output>${rdPct(g[p[0]])}</output></div>`;
  else if (p[0] === "add") el.innerHTML = head(T("Tallenna taajuus muistiin")) + `<form class="pf2" data-add><span>${rdHz(g.hz)} MHz ${esc(rdMode(g.mode))}</span><input type="text" name="n" maxlength="20" placeholder="${esc(T("Nimi"))}" aria-label="${esc(T("Nimi"))}">
    <label><input type="checkbox" name="aprs"> ${esc(T("APRS-taajuus"))}</label><button type="submit">${esc(T("Tallenna"))}</button></form><div class="hint">${esc(T("APRS-taajuuksilla majakka, digi ja viestit toimivat. Muilla taajuuksilla ne odottavat."))}</div>`;
  else if (RD.edit) el.innerHTML = head(T("Muokkaa muistipaikkoja")) + `<div class="pe">${RD.edit.map((e, i) => `<div class="er" data-i="${i}"><input type="text" maxlength="20" value="${esc(e.n)}" data-e="n" aria-label="${esc(T("Nimi"))}"><span>${rdHz(e.hz)} ${esc(rdMode(e.m))}</span><label><input type="checkbox" data-e="aprs"${e.aprs ? " checked" : ""}> APRS</label><button type="button" data-del="${i}" aria-label="${esc(T("Poista"))}: ${esc(e.n)}">✕</button></div>`).join("") || `<div class="hint">${esc(T("Ei muistipaikkoja."))}</div>`}</div>
    <div class="pb"><button type="button" data-go="esave">${esc(T("Tallenna"))}</button><button type="button" data-go="ecancel">${esc(T("Peruuta"))}</button><span class="sp"></span><button type="button" data-go="ereset">${esc(T("Palauta valmiit"))}</button></div><div class="hint">${esc(T("APRS-taajuuksilla majakka, digi ja viestit toimivat. Muilla taajuuksilla ne odottavat."))}</div>`;
  else el.innerHTML = head(T("Muistipaikat")) + `<div class="hmem">${rdMemRows(g)}</div><div class="pb">${g.no_set ? "" : `<button type="button" data-k="M+">${esc(T("Tallenna taajuus muistiin"))}</button>`}<button type="button" data-go="edit">${esc(T("Muokkaa"))}</button></div>`;
}
async function rdSaveMem(id, mem) {
  if (rdView()) { RD.msg = T("Vain katselu"); rdDraw(); return; }
  const j = await api("/api/rig/mem", {id, mem});
  RD.msg = j.ok ? "" : j.error;
  if (j.ok) { RD.list = RD.list.map(r => r.id === id ? j.radio : r); RD.edit = null; RD.pop = null; }
  rdDraw();
}

// ---------- tapahtumat ----------
function rdEvents(d) {
  const idOf = t => { const u = t.closest(".rd-unit"); return t.closest(".rd-pop") && RD.pop ? RD.pop[1] : u ? u.dataset.u : RD.view; };
  d.addEventListener("click", e => {
    if (e.target === d) { rdClose(); return; }
    const t = e.target.closest("button"); if (!t) return;
    const id = idOf(t), x = t.dataset, go = x.go, r = rdGet(id);
    if (x.k) { RD.inp = ""; rdKey(id, x.k); }
    else if (x.m) rdSend(id, "mode", x.m);
    else if (x.b) rdSend(id, "band", x.b);
    else if (x.mem) { rdSend(id, "mem", +x.mem); if (RD.pop) { RD.pop = null; rdDraw(); } }
    else if (x.tone) { rdSend(id, "tone", +x.tone); RD.pop = null; rdDraw(); }
    else if (x.del) { rdEditRead(); RD.edit.splice(+x.del, 1); d.querySelector(".rd-pop").dataset.sig = ""; rdPopDraw(); }
    else if (x.n) rdPad(id, x.n);
    else if (go === "close") rdClose();
    else if (go === "rack") { RD.view = "rack"; RD.pop = null; RD.msg = ""; rdDraw(); }
    else if (go === "open" || go === "tab") { RD.view = go === "tab" ? x.id : id; RD.pop = null; RD.msg = ""; RD.inp = ""; rdDraw(); rdPoll(); }
    else if (go === "freq") { if (r.rig.can.freq && !r.rig.no_set) rdPop("freq", id); }
    else if (go === "popx") { RD.pop = null; RD.edit = null; rdDraw(); }
    else if (go === "edit") { RD.edit = r.rig.mem.map(m => ({...m})); rdPopDraw(); }
    else if (go === "ecancel") { RD.edit = null; rdPopDraw(); }
    else if (go === "esave") { rdEditRead(); rdSaveMem(id, RD.edit); }
    else if (go === "ereset") rdSaveMem(id, null);
    else if (go === "cfg") { rdClose(); docGo((RD.list.find(x => x.id === id) || {}).type === "sdr" ? "cfg-sdr" : "radio:" + id); }
    else if (go === "add") { rdClose(); showTab("aprs"); unfold("aprs-g-conn"); }
  });
  d.addEventListener("submit", e => {
    e.preventDefault();
    const f = e.target, r = rdGet(RD.pop[1]), g = r.rig;
    const same = m => m.hz === Math.round(g.hz) && m.m === g.mode;                                     // sama taajuus uudelleen: korvataan
    rdSaveMem(r.id, [...g.mem.filter(m => !same(m)), {n: f.elements.n.value.trim() || rdHz(g.hz), hz: Math.round(g.hz), m: g.mode, aprs: f.elements.aprs.checked, tone: g.tone || 0, sh: g.sh || "", of: g.sh ? g.of || 0 : 0}]);
  });
  let lev = null;
  d.addEventListener("input", e => { const t = e.target; if (t.dataset.lev) { t.nextElementSibling.value = t.value + " %"; clearTimeout(lev); lev = setTimeout(() => rdSend(RD.pop ? RD.pop[1] : RD.view, "level", {k: t.dataset.lev, v: t.value / 100}), 150); } });
  d.addEventListener("keydown", e => {
    const t = e.target;
    if (t.classList.contains("rd-fin") && e.key === "Enter") { const hz = rdParse(t.value, rdGet(RD.view).rig); if (!hz) { RD.msg = T("Tarkista taajuus"); RD.pop = null; rdDraw(); return; } t.blur(); RD.pop = null; rdSend(RD.view, "freq", hz); return; }
    const dir = {ArrowUp: 1, ArrowRight: 1, ArrowDown: -1, ArrowLeft: -1}[e.key];
    if (dir && t.closest(".rd-dial")) { e.preventDefault(); rdTune(RD.view, dir); }
    else if (dir && t.closest(".rd-knob")) { e.preventDefault(); const k = t.closest(".rd-knob").dataset.knob; rdLevel(k, (rdGet(RD.view).rig[k] || 0) + dir * 0.05, true); }
    else if (e.key === "Tab") {           // kohdistus pysyy ikkunassa
      const f = [...d.querySelectorAll("button:not([disabled]), input, [tabindex='0']")].filter(x => x.offsetParent), a = f[0], z = f[f.length - 1];
      if (f.length && (e.shiftKey ? document.activeElement === a || document.activeElement === d.firstElementChild : document.activeElement === z)) { e.preventDefault(); (e.shiftKey ? z : a).focus(); }
    }
  });
  d.addEventListener("focusout", e => { if (e.target.classList && e.target.classList.contains("rd-fin") && RD.pop && RD.pop[0] === "freq") setTimeout(() => { if (RD.pop && RD.pop[0] === "freq" && RD.view) { RD.pop = null; rdDraw(); } }, 0); });
  // nupit: iso nuppi suhteellinen (12° = askel), pienet nupit pystyveto
  let grab = null;
  const ang = (el, e) => { const b = el.getBoundingClientRect(); return Math.atan2(e.clientY - b.top - b.height / 2, e.clientX - b.left - b.width / 2) * 180 / Math.PI; };
  d.addEventListener("pointerdown", e => {
    const big = e.target.closest(".rd-dial"), kn = e.target.closest(".rd-knob .kb");
    if (big) { grab = {el: big, a: ang(big, e), acc: 0}; big.setPointerCapture(e.pointerId); }
    else if (kn) { const k = kn.parentElement.dataset.knob; grab = {el: kn, k, y: e.clientY, x: e.clientX, v: rdGet(RD.view).rig[k] || 0}; kn.setPointerCapture(e.pointerId); }
  });
  d.addEventListener("pointermove", e => {
    if (!grab) return;
    if (grab.k) { rdLevel(grab.k, grab.v + (grab.y - e.clientY + e.clientX - grab.x) / 160, false); return; }
    const a = ang(grab.el, e); let x = a - grab.a; if (x > 180) x -= 360; if (x < -180) x += 360;
    grab.a = a; grab.acc += x;
    if (Math.abs(grab.acc) >= 12) { const n = Math.trunc(grab.acc / 12); grab.acc -= n * 12; for (let i = 0; i < Math.min(5, Math.abs(n)); i++) rdTune(RD.view, Math.sign(n)); }
  });
  const drop = () => { if (grab && grab.k && RD.hold) rdLevel(grab.k, RD.hold[1], true); grab = null; };
  d.addEventListener("pointerup", drop); d.addEventListener("pointercancel", drop);
  let wheel = 0;
  d.addEventListener("wheel", e => { if (!e.target.closest(".rd-dial, .rd-f")) return; e.preventDefault(); wheel += e.deltaY; if (Math.abs(wheel) >= 40) { rdTune(RD.view, wheel < 0 ? 1 : -1); wheel = 0; } }, {passive: false});
}
function rdLevel(k, v, send) {
  v = Math.max(0, Math.min(1, v));
  RD.hold = send ? null : [k, v];
  const r = rdGet(RD.view); if (!r) return;
  if (send) { r.rig[k] = v; rdSend(r.id, "level", {k, v}); }
  rdDials(r);
}
function rdEditRead() {
  $("rigDesk").querySelectorAll(".rd-pop .er").forEach(row => { const e = RD.edit[+row.dataset.i]; e.n = row.querySelector('[data-e="n"]').value; e.aprs = row.querySelector('[data-e="aprs"]').checked; });
}
function rdPad(id, k) {                   // käsiradion numeronäppäimet: 145500 ENT = 145,500 MHz
  if (k === "CLR") RD.inp = "";
  else if (k === "ENT") { if (RD.inp) { const hz = rdDigitsHz(RD.inp, rdGet(id).rig); RD.inp = ""; if (hz >= 1e5) rdSend(id, "freq", hz); else RD.msg = T("Tarkista taajuus"); } }
  else if (RD.inp.length < 8) { RD.inp += k; RD.msg = ""; }
  rdDraw();
}
document.addEventListener("keydown", e => {        // Esc: alaikkuna → räkki → kiinni, vaikka kohdistus olisi kadonnut poistetun painikkeen mukana
  if (e.key !== "Escape" || !RD.view) return;
  e.stopPropagation(); e.preventDefault();
  if (RD.pop) { RD.pop = null; RD.edit = null; rdDraw(); } else if (RD.view !== "rack" && RD.list.length > 1 && !rdPhone()) { RD.view = "rack"; RD.msg = ""; rdDraw(); } else rdClose();
}, true);
document.addEventListener("visibilitychange", () => { if (!document.hidden && RD.view) rdPoll(); });
