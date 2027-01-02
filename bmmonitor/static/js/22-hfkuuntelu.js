// Kuuntelu SDR-tikulla (0.54.0b3, FM 0.57.0b1): taajuus, lähetelaji, ääni selaimeen, FT8/FT4-viestit ja WSJT-X:n ääni ja taajuus. Vesiputous: 25-vesiputous.js.
// Tila: S.sdr.hf. Ääni ja viestit: /ws/hfrx, viritys: POST /api/hfrx/tune, asetukset: sdr.wsjtx (hfrx.py).
const HR = {ws: null, audio: false, ctx: null, gain: null, next: 0, carry: [0, 0, 0, 0], frac: 0, lvl: null, sq: null, dec: [], got: false, drop: false, retry: null, want: null, wt: null, dev: null, os: "", open: false, t: 0};
const HR_MODES = ["FM", "USB", "LSB", "CW", "AM", "FT8", "FT4", "DIGI"];
const HR_FT = {FT8: {"160m": 1840, "80m": 3573, "60m": 5357, "40m": 7074, "30m": 10136, "20m": 14074, "17m": 18100, "15m": 21074, "12m": 24915, "10m": 28074, "6m": 50313, "2m": 144174, "70cm": 432174},
  FT4: {"80m": 3575, "40m": 7047.5, "30m": 10140, "20m": 14080, "17m": 18104, "15m": 21140, "12m": 24919, "10m": 28180, "6m": 50318},
  CW: {"160m": 1820, "80m": 3530, "60m": 5353, "40m": 7020, "30m": 10115, "20m": 14030, "17m": 18080, "15m": 21030, "12m": 24900, "10m": 28030, "6m": 50090, "2m": 144050, "70cm": 432050},
  PH: {"160m": 1850, "80m": 3700, "60m": 5354, "40m": 7100, "30m": 10120, "20m": 14200, "17m": 18130, "15m": 21250, "12m": 24950, "10m": 28500, "6m": 50150}};
const HR_BANDS = [...HF_BANDS_UI, "2m", "70cm"], HR_VHF = ["2m", "70cm"];
const HR_STEP = {USB: [1000, 100], LSB: [1000, 100], CW: [1000, 50], AM: [5000, 1000], DIGI: [1000, 100]};
const hrSt = () => (S && S.sdr && S.sdr.hf) || null;
const hrHf = () => { const h = hrSt(); return h && !h.v2 ? h : null; };          // null myös silloin, kun tikku kuuntelee vain 2 metriä (HF-lista)
const hrRow = () => { const h = hrSt(); return h ? (S.sdr.sticks || []).find(r => r.id === h.id) || {} : {}; };
const hrSide = hz => hz < 10e6 && !(hz > 5.2e6 && hz < 5.5e6) ? "LSB" : "USB";
const hrStep = m => m === "FM" ? ((hrSt() || {}).vhf || {}).step || [25000, 12500] : HR_STEP[m];
const hrVoice = m => m === "USB" || m === "LSB";
const hrFreq = (k, b) => { const v = (hrSt() || {}).vhf || {}, x = k === "FM" ? (v.fm || {})[b] : k === "PH" && (v.ph || {})[b]; return x ? x / 1000 : (HR_FT[k] || {})[b]; };          // kHz; 2 m ja 70 cm maan mukaan
const hrBase = m => m === "FM" ? "FM" : m === "FT8" || m === "DIGI" ? "FT8" : m === "FT4" ? "FT4" : m === "CW" ? "CW" : "PH";
const hrCur = () => HR.want || hrSt() || {hz: 0, m: "USB"};
const hrKhz = hz => (hz / 1e6).toLocaleString(LOC(), {minimumFractionDigits: hz % 1000 ? 4 : 3, maximumFractionDigits: 5, useGrouping: false});
function hrMsg(c, t, ms) { tuneMsg($("hrMsg"), t ? `<span class="${c}">${esc(t)}</span>` : "", ms); }

// ---------- viritys: samalla kaistalla taajuus vaihtuu heti; kaistan vaihto käynnistää tikun uudelleen, joten nopeat painallukset kootaan ----------
function hrTune(ch, now) {
  if (!hrSt() || hfView()) return;
  const c = {...hrCur(), ...ch}; HR.want = {hz: Math.round(c.hz), m: c.m}; hrDraw();
  const near = Math.abs(HR.want.hz - (hrSt().c || 0)) < (hrSt().span || 48e4) - 1e4;
  clearTimeout(HR.wt); HR.wt = setTimeout(hrSend, now ? 0 : near ? 60 : 350);
}
async function hrSend() {
  const w = HR.want; if (!w) return;
  const j = await api("/api/hfrx/tune", w);
  if (HR.want !== w) return;                    // käyttäjä ehti jo vaihtaa: uusi lähetys on tulossa
  HR.want = null;
  if (j.ok) { S.sdr.hf = j.hf; S.config = j.config; hrMsg("", ""); } else hrMsg("bad", j.error || T("Viritys epäonnistui"), 10000);
  hrDraw();
}
function hrBand(b) {
  const c = hrCur(), vhf = HR_VHF.includes(b), m = vhf && (hrVoice(c.m) || c.m === "AM") && !HR_VHF.includes(hzBand(c.hz)) ? "FM" : c.m === "FM" && !hrFreq("FM", b) ? "USB" : c.m, k = hrBase(m), f = hrFreq(k, b);          // 2 m ja 70 cm: puhe on yleensä FM:ää
  if (!f) { hrTune({hz: HR_FT.FT8[b] * 1000, m: "FT8"}, true); return; }       // tällä bandilla ei ole vakiintunutta FT4-taajuutta
  const hz = f * 1000; hrTune({hz, m: hrVoice(m) ? hrSide(hz) : m === "AM" ? hrSide(hz) : m}, true);
}
function hrMode(m) {
  const c = hrCur(), b = hzBand(c.hz), f = b && hrFreq(hrBase(m), b), from = hrBase(c.m), to = hrBase(m);
  if (m === c.m) return;
  // puheesta digiin ja takaisin: samalla bandilla lajin oma taajuus; muuten taajuus pysyy
  hrTune({m, ...(f && m !== "AM" && from !== to ? {hz: f * 1000} : {})}, true);
}
function hrSpot(r) {              // HF-listan rivi tikulle
  const md = String(r.tune.m || r.md).toUpperCase(), hz = r.tune.hz;
  hrTune({hz, m: md === "FT8" || md === "FT4" || md === "CW" || md === "AM" || md === "FM" ? md : r.cls === "PH" ? hrSide(hz) : "DIGI"}, true);
  hrListen(true);
  tuneMsg($("hfMsg"), `<span class="ok">${esc(T("Tikku kuuntelee: {c} {f}", {c: r.call, f: MHZ(hz)}))}</span> <button type="button" data-hrstop="1">${esc(T("Lopeta kuuntelu"))}</button>`, 30000);
  $("hfMsg").querySelector("[data-hrstop]").onclick = () => { hrListen(false); tuneMsg($("hfMsg"), ""); };
}

// ---------- ääni ----------
function hrListen(on) {
  HR.audio = on;
  if (on) {
    player.ensureAudio(); HR.ctx = player.ctx; HR.next = 0;         // sama äänikonteksti kuin puheryhmien kuuntelussa (iPadin äänilupa)
    if (!HR.gain) { HR.gain = HR.ctx.createGain(); HR.gain.connect(HR.ctx.destination); }
    HR.gain.gain.value = hrVol();
  }
  hrConnect(true); hrDraw();
}
function hrVol() { let v = .8; try { const x = parseFloat(localStorage.getItem("bmm.hrVol")); if (x >= 0 && x <= 1) v = x; } catch (e) { /* */ } return v; }
function hrPlay(buf) {
  const ctx = HR.ctx; if (!HR.audio || !ctx || ctx.state !== "running") return;
  const x = new Int16Array(buf), step = 12000 / ctx.sampleRate, c = HR.carry, n = x.length;
  // 12 kHz → laitteen näytetaajuus kuutiointerpoloinnilla; neljä edellistä näytettä siirtyvät palasta seuraavaan, joten saumoja ei kuulu
  const at = i => i < 0 ? c[4 + i] : x[i] / 32768, out = [];
  let p = HR.frac;
  for (; p < n; p += step) {
    const i = Math.floor(p), f = p - i, a = at(i - 3), b = at(i - 2), d = at(i - 1), e = at(i);
    out.push(b + .5 * f * (d - a + f * (2 * a - 5 * b + 4 * d - e + f * (3 * (b - d) + e - a))));
  }
  HR.frac = p - n; HR.carry = [at(n - 4), at(n - 3), at(n - 2), at(n - 1)];
  const t = ctx.currentTime;
  if (HR.next < t + .02) HR.next = t + .18;
  if (HR.next > t + .6) HR.drop = true;                                  // viivettä kertynyt: hypätään takaisin lähelle suoraa ääntä
  if (HR.drop) { if (HR.next > t + .25) return; HR.drop = false; }
  const ab = ctx.createBuffer(1, out.length, ctx.sampleRate); ab.getChannelData(0).set(out);
  const s = ctx.createBufferSource(); s.buffer = ab; s.connect(HR.gain); s.start(HR.next); HR.next += ab.duration;
}
function hrConnect(force) {
  const need = !!hrSt() && (HR.audio || (TAB === "hf" && !document.hidden));
  if (HR.ws && (!need || force)) { const w = HR.ws; HR.ws = null; w.onclose = null; try { w.close(); } catch (e) { /* */ } }
  if (!need) { HR.lvl = null; return; }
  if (HR.ws) { wfSub(); return; }          // välilehti vaihtui tai sivu on piilossa: ääni jatkuu, vesiputousta ei lähetetä turhaan
  if (!HR.got) { HR.got = true; fetchT("/api/hfrx", 15000).then(r => r.json()).then(j => { if (j.ok) { HR.dec = j.dec; hrDraw(); } }).catch(() => { HR.got = false; }); }
  const w = HR.ws = new WebSocket((location.protocol === "https:" ? "wss://" : "ws://") + location.host + "/ws/hfrx?spec=" + wfWant() + (HR.audio ? "&audio=1" : ""));
  w.binaryType = "arraybuffer"; w._spec = wfWant(); w.onopen = () => wfSub();
  w.onmessage = e => {
    if (HR.ws !== w) return;
    if (typeof e.data !== "string") { if (new Uint8Array(e.data, 0, 1)[0] === 65) hrPlay(e.data.slice(2)); else wfRow(e.data); return; }          // 65 = A: ääni
    const d = JSON.parse(e.data);
    if (d.lvl != null) { HR.lvl = d.lvl; HR.sq = d.sq; HR.t = Date.now(); hrLevel(); }
    if (d.dec) { HR.dec = HR.dec.concat(d.dec).slice(-400); hrDraw(); }
  };
  w.onclose = () => { if (HR.ws !== w) return; HR.ws = null; HR.got = false; clearTimeout(HR.retry); HR.retry = setTimeout(() => hrConnect(), 2000); };
}

// ---------- näkymä ----------
function hrLevel() {
  const v = HR.lvl == null || Date.now() - HR.t > 3000 ? null : HR.lvl, w = v == null ? 0 : Math.max(2, Math.min(100, (v + 90) * 1.25));
  $("hrLvl").style.width = w + "%"; $("hrLvlTxt").textContent = v == null ? "" : Math.round(v) + " dB";
  const fm = hrCur().m === "FM" && v != null, t = !fm ? "" : T(HR.sq ? "Signaali kuuluu" : "Kohinasalpa kiinni"), e = $("hrSqTxt"); if (e.textContent !== t) e.textContent = t; e.className = HR.sq ? "ok" : "muted";
}
const hrTime = t => new Date(t * 1000).toLocaleTimeString(LOC(), {hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false, timeZone: "UTC"});
function hrDecRows() {
  const cq = $("hrCq").checked, rows = HR.dec.filter(d => !cq || d.cq).slice(-120).reverse();
  let last = null;
  return rows.map(d => {
    const sep = last != null && d.t !== last; last = d.t;
    return `<div class="hrd${d.cq ? " cq" : ""}${sep ? " sep" : ""}"><span class="tm">${esc(hrTime(d.t))}</span><span class="sn">${d.snr > 0 ? "+" : ""}${d.snr}</span><span class="df">${d.df}</span><b>${esc(d.msg)}</b><span class="muted">${esc(d.flag)} ${esc(d.name)}</span>${d.need ? `<span class="hft need ${esc(d.need)}">${esc(T(HF_NEED[d.need]))}</span>` : ""}</div>`;
  }).join("");
}
function hrWsHtml(h) {
  const w = h.wsjtx, os = S.sdr.os, dis = hfView() ? " disabled" : "", lin = os === "linux", mac = os === "mac", devs = HR.dev || [], cable = devs.filter(d => d.cable);
  const inp = lin ? `bmmonitor_hf.monitor (${T("tai")} Monitor of ${w.name})` : mac ? w.dev || "BlackHole 2ch" : (w.dev || "CABLE Input (VB-Audio Virtual Cable)").replace(/^CABLE Input/, "CABLE Output");
  let x = `<label class="chk"><input type="checkbox" id="hrW"${w.on ? " checked" : ""}${dis}> ${esc(T("Anna tikun ääni ja taajuus WSJT-X:lle"))}</label>
    <div class="hint">${esc(T("WSJT-X, JTDX ja JS8Call kuulevat tikun äänen ja vaihtavat sen taajuutta kuin radion. Tikulla ei voi lähettää."))}</div>`;
  if (!w.on) return x;
  if (!lin) {
    const link = mac ? ["BlackHole 2ch", "https://existential.audio/blackhole/"] : ["VB-CABLE", "https://vb-audio.com/Cable/"];
    x += `<div class="frow"><div class="fld"><label for="hrDev">${esc(T("Virtuaalinen äänikaapeli"))}</label><select id="hrDev"${dis}><option value="">${esc(T("Valitse…"))}</option>${devs.concat(w.dev && !devs.some(d => d.name === w.dev) ? [{name: w.dev}] : []).map(d => `<option value="${esc(d.name)}"${d.name === w.dev ? " selected" : ""}>${esc(d.name)}</option>`).join("")}</select></div>
      <button type="button" id="hrDevs">${esc(T("Hae laitteet"))}</button></div>`;
    if (HR.dev && !cable.length) x += `<div class="note warn">${esc(T("Virtuaalista äänikaapelia ei löytynyt. Asenna {n}, joka on maksuton, ja paina Hae laitteet:", {n: link[0]}))} <a href="${link[1]}" target="_blank" rel="noopener">${esc(link[1].replace(/^https:\/\/|\/$/g, ""))}</a></div>`;
  }
  x += `<div class="hrw"><b>${esc(T("WSJT-X:n asetukset (File → Settings)"))}</b><ol>
    <li>${esc(T("Radio: Rig = Hamlib NET rigctl, Network Server = {a}, PTT Method = VOX, Split Operation = None.", {a: "127.0.0.1:" + w.port}))}</li>
    <li>${esc(T("Audio: Input = {d}.", {d: inp}))}</li><li>${esc(T("Paina Test CAT: painike muuttuu vihreäksi. Älä käytä lähetystä (Enable Tx, Tune)."))}</li></ol></div>`;
  const dot = (c, t) => `<div><span class="${c}">●</span> ${esc(t)}</div>`;
  x += dot(w.error ? "bad" : w.play ? "ok" : "warn", w.error || (w.play ? T("Ääni menee laitteeseen {d}", {d: w.play}) : lin || w.dev ? T("Ääni käynnistyy…") : T("Valitse virtuaalinen äänikaapeli.")));
  if (!w.error) x += dot(w.clients ? "ok" : "muted", w.clients ? T("WSJT-X ohjaa taajuutta") : T("WSJT-X ei ole vielä ottanut yhteyttä taajuuden ohjaukseen"));
  return x;
}
function hrDraw() {
  const h = hrSt(); $("hrSec").hidden = !h && !((S && S.sdr && S.sdr.sticks) || []).some(r => r.here);
  $("hrMain").hidden = !h; if (!h) $("hrCount").textContent = "";
  if (!h || TAB !== "hf") return;
  const c = hrCur(), r = hrRow(), v = hfView(), ft = c.m === "FT8" || c.m === "FT4", b = hzBand(c.hz), set = (id, x) => { const e = $(id); if (e.dataset.h !== x) { e.dataset.h = x; e.innerHTML = x; } };
  $("hrCount").textContent = `${MHZ(c.hz)} ${c.m === "DIGI" ? T("Digi") : c.m}`;
  if (document.activeElement !== $("hrHz")) $("hrHz").value = hrKhz(c.hz);
  $("hrHz").disabled = v;
  set("hrModes", HR_MODES.map(m => `<button type="button" data-hrm="${m}" class="${m === c.m ? "on" : ""}" aria-pressed="${m === c.m}"${v ? " disabled" : ""}>${esc(m === "DIGI" ? T("Muu digi") : m)}</button>`).join(""));
  const st = hrStep(c.m), lbl = s => s >= 1000 ? dec(String(s / 1000)) + " kHz" : s + " Hz";
  set("hrSteps", st && !v ? [-st[0], -st[1], st[1], st[0]].map(s => `<button type="button" data-hrs="${s}">${s < 0 ? "−" : "+"}${lbl(Math.abs(s))}</button>`).join("") : "");
  $("hrBands").hidden = !!h.v2; set("hrBands", v || h.v2 ? "" : HR_BANDS.map(x => `<button type="button" data-hrb="${x}" class="${x === b ? "on" : ""}" aria-pressed="${x === b}"><b>${esc(rdBand(x))}</b></button>`).join(""));
  const fm = c.m === "FM"; $("hrSqBox").hidden = !fm || v; if (fm && document.activeElement !== $("hrSq")) $("hrSq").value = h.sq == null ? 3 : h.sq;
  $("hrQuick").hidden = !fm || v; if (fm && !v) set("hrQuick", ((h.vhf || {}).quick || []).filter(q => !h.v2 || q.hz >= h.lim[0] && q.hz <= h.lim[1]).map(q => `<button type="button" data-hrq="${q.hz}" class="${q.hz === c.hz ? "on" : ""}" aria-pressed="${q.hz === c.hz}"><b>${esc(q.n)}</b> ${esc(MHZ(q.hz))}</button>`).join(""));
  set("hrGo", HR.audio ? `${ICON_STOP} ${esc(T("Lopeta kuuntelu"))}` : `${ICON_PLAY} ${esc(T("Kuuntele"))}`); $("hrGo").classList.toggle("primary", !HR.audio);
  const bad = r.st === "bad", wait = !bad && r.st !== "ok";
  let s = !bad && (wait || HR.want) ? `<span class="warn">●</span> ${esc(T(r.busy ? "Testataan…" : "Viritetään…"))}` : "";       // muu tila on tikun omalla rivillä
  if (!bad && ft && h.empty >= 4) s += `${s ? "<br>" : ""}${esc(T("Minuutin aikana ei ole kuulunut viestejä. Tarkista HF-antenni ja kello, ja kokeile tarvittaessa toista HF-vastaanoton tapaa."))} <button type="button" class="linkbtn" id="hrCfg">${esc(T("Tikun asetukset"))}</button>`;
  if (!bad && h.v2) s += `${s ? "<br>" : ""}${esc(T("APRS {a} ja satelliitit {b} puretaan koko ajan. Kuuntelutaajuus ei vaikuta niihin.", {a: MHZ(h.aprs), b: MHZ(h.sat)}))}`;
  else if (!bad && HR_VHF.includes(b)) s += `${s ? "<br>" : ""}${esc(T("2 m ja 70 cm tarvitsevat niille sopivan antennin, HF-antenni kuulee ne huonosti."))}`;
  if (HR.audio && HR.ctx && HR.ctx.state !== "running") s += `${s ? " · " : ""}<span class="warn">${esc(T("Selain estää äänen. Paina Kuuntele uudelleen."))}</span>`;
  set("hrState", s);
  const box = $("hrDecBox"); box.hidden = !ft && !HR.dec.length;
  if (!box.hidden) {
    set("hrDecInfo", esc(!ft ? T("Viestit puretaan, kun lajina on FT8 tai FT4.") : h.slot ? T("Viimeisin jakso {t} UTC: {n} viestiä", {t: hrTime(h.slot.t), n: h.slot.n}) : T("Ensimmäiset viestit tulevat, kun kokonainen jakso on kuultu (FT8: 15 s, FT4: 7,5 s).")));
    if (Date.now() - (HR.hold || 0) > 4000) set("hrDec", hrDecRows());
  }
  const wb = $("hrWs"); if (!wb.contains(document.activeElement) || document.activeElement.type === "checkbox") set("hrWs", hrWsHtml(h));
  if (h.wsjtx.on && !HR.dev && S.sdr.os !== "linux" && $("hrWsBox").open) hrDevices();
  hrLevel(); wfUi();
}
function renderHfrx() {
  const h = hrSt();
  if (!h && HR.audio) HR.audio = false;
  hrConnect(); hrDraw();
}
async function hrDevices() {
  HR.dev = HR.dev || [];
  try { const j = await (await fetchT("/api/hfrx/devices", 20000)).json(); HR.dev = j.devices || []; } catch (e) { HR.dev = []; }
  const w = (hrSt() || {}).wsjtx || {}, c = HR.dev.find(d => d.cable);
  if (w.on && !w.dev && c && !hfView()) await hrWsSave({dev: c.name});        // ainoa järkevä valinta tehdään valmiiksi
  hrDraw();
}
async function hrWsSave(ch) {
  const j = await saveCfg({sdr: {wsjtx: {...(hrSt() || {}).wsjtx, ...ch}}});
  if (j.ok) { S.config = j.config; Object.assign(S.sdr.hf.wsjtx, ch); } else hrMsg("bad", j.error || T("Tallennus epäonnistui"), 10000);
  hrDraw();
}
$("hrSec").addEventListener("click", e => {
  const b = e.target.closest("button"); if (!b) return;
  if (b.dataset.hrm) hrMode(b.dataset.hrm);
  else if (b.dataset.hrs) hrTune({hz: hrCur().hz + +b.dataset.hrs});
  else if (b.dataset.hrb) hrBand(b.dataset.hrb);
  else if (b.dataset.hrq) hrTune({hz: +b.dataset.hrq, m: "FM"}, true);
  else if (b.id === "hrGo") hrListen(!(HR.audio && HR.ctx && HR.ctx.state === "running"));
  else if (b.id === "hrCfg") docGo("cfg-sdr");
  else if (b.id === "hrDevs") { HR.dev = null; hrDevices(); }
});
$("hrSec").addEventListener("change", e => {
  const t = e.target;
  if (t.id === "hrHz") {
    const x = parseFloat(t.value.replace(",", ".").replace(/[^\d.]/g, "")), hz = x >= 1e5 ? x : x >= 1000 ? x * 1000 : x * 1e6;       // 14.2 MHz, 14200 kHz tai hertsit
    if (x > 0) { const m = hrCur().m, vh = HR_VHF.includes(hzBand(hz)); t.blur(); hrTune({hz, ...(hrVoice(m) ? {m: vh && !HR_VHF.includes(hzBand(hrCur().hz)) ? "FM" : hrSide(hz)} : m === "FM" && hz < 28e6 ? {m: hrSide(hz)} : {})}, true); } else hrMsg("bad", T("Tarkista taajuus"), 6000);
  } else if (t.id === "hrSq") api("/api/hfrx/tune", {sq: +t.value}).then(j => { if (j.ok) { S.sdr.hf = j.hf; S.config = j.config; } hrDraw(); });
  else if (t.id === "hrW") hrWsSave({on: t.checked});
  else if (t.id === "hrDev") { t.blur(); hrWsSave({dev: t.value}); }
  else if (t.id === "hrCq") hrDraw();
});
$("hrHz").addEventListener("keydown", e => {
  const s = hrStep(hrCur().m); if (!s) return;
  if (e.key === "ArrowUp" || e.key === "ArrowDown") { e.preventDefault(); hrTune({hz: hrCur().hz + (e.key === "ArrowUp" ? 1 : -1) * s[e.shiftKey ? 0 : 1]}); $("hrHz").value = hrKhz(HR.want.hz); }
});
$("hrVol").value = hrVol();
$("hrVol").addEventListener("input", () => { const v = +$("hrVol").value; try { localStorage.setItem("bmm.hrVol", String(v)); } catch (e) { /* */ } if (HR.gain) HR.gain.gain.value = v; });
$("hrWsBox").addEventListener("toggle", () => hrDraw());
["pointermove", "pointerdown"].forEach(ev => $("hrDec").addEventListener(ev, () => { HR.hold = Date.now(); }, {passive: true}));
document.addEventListener("visibilitychange", () => hrConnect());
