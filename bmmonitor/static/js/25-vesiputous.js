// Vesiputous SDR-tikun kuunteluun (0.57.0b1): hfdecin rivit piirretään canvasiin, ja signaalin napsautus vaihtaa taajuutta.
// Rivi: W = koko näytekaista (1,2 MHz, 293 Hz:n pisteet; koko 2 m: 2,4 MHz, 586 Hz), N = kanavan ympäristö (48 kHz, 12 Hz:n pisteet). Selain tilaa vain sen, jota se näyttää.
const WF = {rows: [], z: null, off: null, img: null, cols: 0, head: 0, sig: "", lo: null, avg: null, spec: null, mid: 0, hover: null, req: 0, acc: null, map: new Map()};
const WF_ZOOM = [["1000", 1e6, "W", "1 MHz"], ["200", 2e5, "W", "200 kHz"], ["40", 4e4, "N", "40 kHz"], ["10", 1e4, "N", "10 kHz"]];
const WF_2M = ["2000", 2.1e6, "W", "2 MHz"];          // koko 2 metriä kerralla näkyviin
const WF_DEF = {FM: "1000", AM: "200", USB: "200", LSB: "200", CW: "40", DIGI: "10", FT8: "10", FT4: "10"};
const WF_PASS = {USB: [200, 2800], LSB: [-2800, -200], CW: [-250, 250], AM: [-4000, 4000], FM: [-7000, 7000], DIGI: [100, 3100], FT8: [100, 3100], FT4: [100, 3100]};          // kuultava kaista näytön taajuudesta
const WF_H = {spec: 60, axis: 20, map: 180}, WF_RANGE = 72;          // korkeudet (px) ja väriasteikon leveys (0,5 dB)
const WF_RGB = (() => {          // yksi sävy tummasta vaaleaan: voimakkaampi signaali on vaaleampi
  const st = [[0, 10, 16, 28], [.3, 15, 52, 96], [.6, 38, 124, 194], [.82, 126, 200, 240], [1, 246, 252, 255]], out = new Uint8Array(256 * 3);
  for (let i = 0; i < 256; i++) { const t = i / 255, k = Math.max(1, st.findIndex(s => s[0] >= t)), a = st[k - 1], b = st[k], f = (t - a[0]) / (b[0] - a[0]); for (let c = 0; c < 3; c++) out[i * 3 + c] = Math.round(a[c + 1] + f * (b[c + 1] - a[c + 1])); }
  return out;
})();
const wfOpen = () => !!hrSt() && TAB === "hf" && !document.hidden && $("wfBox").open;
const wfV2 = () => !!(hrSt() || {}).v2, wfZooms = () => wfV2() ? [WF_2M, ...WF_ZOOM] : WF_ZOOM;
const wfKey = () => (wfV2() ? "v2" : "") + wfKind(hrCur().m);
const wfKind = m => m === "USB" || m === "LSB" ? "SSB" : m === "FT4" || m === "FT8" ? "DIGI" : m;
function wfZoom() {          // tarkkuus muistetaan lähetelajeittain
  const m = hrCur().m, k = wfKey(), l = wfZooms(); let z = (WF.z || {})[k];
  if (!WF.z) { try { WF.z = JSON.parse(localStorage.getItem("bmm.wfZoom") || "{}") || {}; } catch (e) { WF.z = {}; } z = WF.z[k]; }
  return l.find(x => x[0] === z) || l.find(x => x[0] === (wfV2() && m === "FM" ? "2000" : WF_DEF[m]));
}
const wfWant = () => wfOpen() ? wfZoom()[2] : "";
function wfSub() {          // kerrotaan palvelimelle, mitä rivejä näytetään
  const w = wfWant(); if (!HR.ws || HR.ws.readyState !== 1 || HR.ws._spec === w) return;
  HR.ws._spec = w; HR.ws.send(JSON.stringify({spec: w}));
}
function wfView() {          // näkyvä alue: {a, b, ty}. Leveässä näkymässä alue pysyy paikallaan, kunnes kanava lähestyy reunaa.
  const h = hrSt(), c = hrCur(), z = wfZoom(), p = WF_PASS[c.m], mid = c.hz + (p[0] + p[1]) / 2, s = z[1], C = h.c || c.hz;
  let m = mid;
  if (z[2] === "W") {
    const lim = Math.max(0, (h.v2 ? h.span : 5e5) - s / 2);
    m = s >= (h.v2 ? 2e6 : 1e6) ? C : Math.abs(WF.mid - mid) < s * .4 && Math.abs(WF.mid - C) <= lim ? WF.mid : Math.max(C - lim, Math.min(C + lim, mid));
    WF.mid = m;
  }
  return {a: m - s / 2, b: m + s / 2, ty: z[2]};
}
function wfRow(buf) {
  const v = new DataView(buf), ty = String.fromCharCode(v.getUint8(0)), n = v.getUint16(2, true), bin = v.getFloat32(4, true), c = v.getFloat64(8, true), d = new Uint8Array(buf, 16, n);
  if (!wfOpen()) return;
  const m = hrCur().m, k = ty === "N" && wfKind(m) === "DIGI" ? 3 : 1, a = WF.acc;          // digi: hitaampi vieritys, jotta koko jakso näkyy
  if (k > 1) {
    if (!a || a.c !== c || a.s.length !== n) WF.acc = {c, k: 1, s: Uint16Array.from(d)}; else { for (let i = 0; i < n; i++) a.s[i] += d[i]; a.k++; }
    if (WF.acc.k < k) return;
    const x = WF.acc; WF.acc = null; for (let i = 0; i < n; i++) d[i] = x.s[i] / k;
  }
  const r = {ty, bin, c, n, d}; WF.rows.push(r); if (WF.rows.length > WF_H.map) WF.rows.splice(0, WF.rows.length - WF_H.map);
  if (wfLayout()) wfPaint(r);
  wfFrame();
}
function wfLayout() {          // koko, alue tai laji vaihtui: vanhat rivit piirretään uudelleen. false = juuri piirretty kokonaan
  const cv = $("wfCv"), w = Math.round(cv.clientWidth * (window.devicePixelRatio || 1)), v = wfView(), sig = [w, v.a, v.b, v.ty].join("|");
  if (sig === WF.sig || w < 50) return w >= 50;
  if (WF.sig.split("|")[3] !== v.ty || !WF.view || v.b - v.a !== WF.view.b - WF.view.a) { WF.lo = null; }
  WF.sig = sig; WF.view = v; WF.cols = w; WF.head = 0; WF.avg = null; WF.map.clear();
  const o = WF.off || (WF.off = document.createElement("canvas")); o.width = w; o.height = WF_H.map;
  WF.octx = o.getContext("2d"); WF.octx.fillStyle = `rgb(${WF_RGB[0]},${WF_RGB[1]},${WF_RGB[2]})`; WF.octx.fillRect(0, 0, w, WF_H.map); WF.img = WF.octx.createImageData(w, 1);
  WF.rows.forEach(wfPaint);
  return false;
}
function wfCols(r) {          // rivin pisteet kuvan sarakkeille: useasta pisteestä voimakkain
  const k = r.ty + r.c + "|" + r.bin + "|" + r.n; let m = WF.map.get(k);
  if (!m) {
    const v = WF.view, w = WF.cols, f0 = r.c - r.n / 2 * r.bin, per = (v.b - v.a) / w / r.bin, st = (v.a - f0) / r.bin; m = new Int32Array(w + 1);
    for (let x = 0; x <= w; x++) m[x] = Math.round(st + x * per);
    if (WF.map.size > 40) WF.map.clear();
    WF.map.set(k, m);
  }
  const out = new Uint8Array(WF.cols), d = r.d;
  for (let x = 0; x < WF.cols; x++) { let i = m[x], e = Math.max(i + 1, m[x + 1]), b = 0; if (i < 0 || e > r.n) continue; for (; i < e; i++) if (d[i] > b) b = d[i]; out[x] = b; }
  return out;
}
function wfPaint(r) {
  if (r.ty !== WF.view.ty) return;
  const col = wfCols(r), s = Array.from(col.filter((v, i) => v && i % 3 === 0)).sort((a, b) => a - b); if (!s.length) return;
  const lo = s[Math.floor(s.length * .3)] - 4; WF.lo = WF.lo == null ? lo : WF.lo + .08 * (lo - WF.lo);          // kohinan taso: asteikko säätyy itsestään
  const p = WF.img.data; for (let x = 0; x < WF.cols; x++) { let t = Math.round((col[x] - WF.lo) / WF_RANGE * 255); t = (t < 0 || !col[x] ? 0 : t > 255 ? 255 : t) * 3; p[x * 4] = WF_RGB[t]; p[x * 4 + 1] = WF_RGB[t + 1]; p[x * 4 + 2] = WF_RGB[t + 2]; p[x * 4 + 3] = 255; }
  WF.head = (WF.head + WF_H.map - 1) % WF_H.map; WF.octx.putImageData(WF.img, 0, WF.head);
  if (!WF.avg) WF.avg = Float32Array.from(col); else for (let x = 0; x < WF.cols; x++) WF.avg[x] += .35 * (col[x] - WF.avg[x]);
}
function wfFrame() { if (!WF.req) WF.req = requestAnimationFrame(() => { WF.req = 0; if (wfOpen()) wfDraw(); }); }
function wfTicks(v, w) {          // tasalukuiset taajuudet, vähintään 60 px:n välein
  const min = (v.b - v.a) / w * 60; let s = 1; for (const x of [500, 1000, 2000, 5000, 1e4, 2e4, 5e4, 1e5, 2e5, 5e5]) if ((s = x) >= min) break;
  const out = []; for (let f = Math.ceil(v.a / s) * s; f <= v.b; f += s) out.push(f);
  return out.map(f => [f, (f / 1e6).toLocaleString(LOC(), {minimumFractionDigits: s < 1000 ? 4 : 3, maximumFractionDigits: 4, useGrouping: false})]);
}
function wfMarks() {          // tunnetut taajuudet: FT8, FT4 ja FM:n pikavalinnat
  const h = hrSt(), out = []; for (const k of ["FT8", "FT4"]) for (const f of Object.values(HR_FT[k])) out.push([f * 1000, k]);
  ((h.vhf || {}).quick || []).forEach(q => out.push([q.hz, q.n])); if (h.v2 && !out.some(m => m[0] === h.aprs)) out.push([h.aprs, "APRS"]); return out;
}
function wfCss(n) {          // teeman värit muistissa, luetaan uudelleen parin sekunnin välein
  const t = Date.now(); if (!WF.css || t - WF.css.t > 2000) { const s = getComputedStyle(document.body); WF.css = {t, font: s.fontFamily}; for (const k of ["--accent", "--muted", "--line", "--text", "--warn"]) WF.css[k] = s.getPropertyValue(k).trim(); }
  return WF.css[n];
}
function wfDraw() {
  const cv = $("wfCv"); if (!cv.clientWidth) return;
  wfLayout();
  const dpr = window.devicePixelRatio || 1, W = WF.cols, w = W / dpr, H = WF_H.spec + WF_H.axis + WF_H.map, v = WF.view, g = wfCss, X = f => (f - v.a) / (v.b - v.a) * w;
  if (cv.width !== W || cv.height !== Math.round(H * dpr)) { cv.width = W; cv.height = Math.round(H * dpr); cv.style.height = H + "px"; }
  const c = cv.getContext("2d"), top = WF_H.spec, mapY = top + WF_H.axis, cur = hrCur(), p = WF_PASS[cur.m];
  c.setTransform(dpr, 0, 0, dpr, 0, 0); c.clearRect(0, 0, w, H);
  // kuultava kaista ja näytön taajuus
  const pa = X(cur.hz + p[0]), pb = Math.max(pa + 2, X(cur.hz + p[1])); c.fillStyle = g("--accent"); c.globalAlpha = .2; c.fillRect(pa, 0, pb - pa, mapY); c.globalAlpha = 1;
  if (WF.avg) {
    const lo = WF.lo || 0, y = i => top - 2 - Math.max(0, Math.min(1, (WF.avg[i] - lo) / WF_RANGE)) * (top - 16);
    c.beginPath(); for (let i = 0; i < W; i += 1) c.lineTo(i / dpr, y(i)); c.strokeStyle = g("--accent"); c.lineWidth = 1.25; c.lineJoin = "round"; c.stroke();
    c.lineTo(w, top); c.lineTo(0, top); c.globalAlpha = .12; c.fillStyle = g("--accent"); c.fill(); c.globalAlpha = 1;
  }
  c.font = "11px " + g("font"); c.textBaseline = "top"; c.fillStyle = g("--muted"); c.strokeStyle = g("--line"); c.lineWidth = 1;
  let last = -99; for (const [f, t] of wfMarks().filter(m => m[0] >= v.a && m[0] <= v.b).sort((a, b) => a[0] - b[0])) { const x = X(f), tw = c.measureText(t).width; if (x < last + 6 || x + tw > w) continue; c.fillText(t, x + 3, 1); c.beginPath(); c.moveTo(Math.round(x) + .5, 1); c.lineTo(Math.round(x) + .5, 12); c.stroke(); last = x + 3 + tw; }
  c.textAlign = "center"; c.fillStyle = g("--text");
  for (const [f, t] of wfTicks(v, w)) { const x = X(f), hw = c.measureText(t).width / 2; c.beginPath(); c.moveTo(Math.round(x) + .5, top); c.lineTo(Math.round(x) + .5, top + 4); c.stroke(); if (x > hw && x < w - hw) c.fillText(t, x, top + 5); }
  c.textAlign = "start";
  c.imageSmoothingEnabled = false; const a = WF_H.map - WF.head;
  if (a) c.drawImage(WF.off, 0, WF.head, W, a, 0, mapY, w, a); if (WF.head) c.drawImage(WF.off, 0, 0, W, WF.head, 0, mapY + a, w, WF.head);
  c.strokeStyle = "rgba(255,255,255,.55)"; c.beginPath(); for (const x of [pa, pb]) { c.moveTo(Math.round(x) + .5, mapY); c.lineTo(Math.round(x) + .5, H); } c.stroke();
  if (WF.hover != null) { c.strokeStyle = g("--warn"); c.beginPath(); c.moveTo(Math.round(WF.hover) + .5, 0); c.lineTo(Math.round(WF.hover) + .5, H); c.stroke(); wfTip(); }
}
const wfHz = x => WF.view.a + x / $("wfCv").clientWidth * (WF.view.b - WF.view.a);
function wfPeak(hz, r) {          // voimakkain kohta r hertsin säteellä viimeisissä riveissä; null = ei selvää signaalia
  const l = WF.rows.filter(x => x.ty === WF.view.ty).slice(-8), q = l[l.length - 1]; if (!q) return null;
  const f0 = q.c - q.n / 2 * q.bin, i0 = Math.max(0, Math.round((hz - r - f0) / q.bin)), i1 = Math.min(q.n - 1, Math.round((hz + r - f0) / q.bin)), same = l.filter(x => x.c === q.c), pw = [];
  let top = -1; for (let i = i0; i <= i1; i++) { let s = 0; for (const x of same) s += 10 ** (x.d[i] / 20); pw.push(s / same.length); if (top < 0 || pw[i - i0] > pw[top]) top = i - i0; }
  if (top < 0 || 20 * Math.log10(pw[top]) < WF.lo + 4 + 14) return null;          // vähintään 7 dB kohinan yläpuolella
  let a = 0, b = 0; pw.forEach((v, i) => { if (v > pw[top] / 10) { a += v * i; b += v; } });
  return {hz: f0 + (i0 + top) * q.bin, mid: f0 + (i0 + a / b) * q.bin};
}
function wfPick(hz) {          // napsautettu kohta → näytön taajuus lähetelajin mukaan
  const m = hrCur().m, st = ((hrSt().vhf || {}).step || [])[1] || 12500, near = (x, s) => Math.round(x / s) * s; let p;
  if (m === "FM") { p = wfPeak(hz, 9000); return near(p ? p.mid : hz, hzBand(hz) ? st : Math.min(st, 6250)); }
  if (m === "CW") { p = wfPeak(hz, WF.view.ty === "W" ? 600 : 250); return near(p ? p.hz : hz, 10); }
  if (m === "AM") { p = wfPeak(hz, 3000); return near(p ? p.hz : hz, 1000); }
  return near(hz - (m === "LSB" ? -1500 : 1500), m === "USB" || m === "LSB" ? 100 : 500);
}
function wfTip() {
  const t = $("wfTip"), x = WF.hover, w = $("wfCv").clientWidth, i = Math.max(0, Math.min(WF.cols - 1, Math.round(x / w * WF.cols))), v = WF.avg ? WF.avg[i] : 0;
  t.hidden = false; t.textContent = `${(wfHz(x) / 1e6).toLocaleString(LOC(), {minimumFractionDigits: 4, maximumFractionDigits: 4, useGrouping: false})} MHz` + (v ? ` · ${Math.round((v - 255) / 2)} dB` : "");
  t.style.left = Math.max(0, Math.min(w - t.offsetWidth, x + (x > w - t.offsetWidth - 12 ? -t.offsetWidth - 8 : 8))) + "px";
}
function wfUi() {          // painikkeet ja tilaus; kutsutaan aina, kun kuuntelun näkymä päivittyy
  if (!hrSt() || TAB !== "hf") return;
  const z = wfZoom()[0], x = wfZooms().map(o => `<button type="button" data-wfz="${o[0]}" class="${o[0] === z ? "on" : ""}" aria-pressed="${o[0] === z}">${esc(o[3])}</button>`).join("");
  if ($("wfZoom").dataset.h !== x) { $("wfZoom").dataset.h = x; $("wfZoom").innerHTML = x; }
  $("wfCv").style.cursor = hfView() ? "default" : "crosshair"; $("wfHint").hidden = hfView();
  wfSub(); if (wfOpen()) wfFrame();
}
(() => {
  const box = $("wfBox"), cv = $("wfCv");
  try { if (localStorage.getItem("bmm.wfOpen") === "0") box.open = false; } catch (e) { /* */ }
  box.addEventListener("toggle", () => { try { localStorage.setItem("bmm.wfOpen", box.open ? "1" : "0"); } catch (e) { /* */ } if (!box.open) { WF.rows = []; WF.sig = ""; WF.lo = null; } wfUi(); });
  $("wfZoom").addEventListener("click", e => {
    const b = e.target.closest("[data-wfz]"); if (!b) return;
    WF.z[wfKey()] = b.dataset.wfz; try { localStorage.setItem("bmm.wfZoom", JSON.stringify(WF.z)); } catch (e2) { /* */ }
    wfUi();
  });
  cv.addEventListener("pointermove", e => { if (e.pointerType === "touch" || !WF.view) return; WF.hover = e.offsetX; wfFrame(); });
  cv.addEventListener("pointerleave", () => { WF.hover = null; $("wfTip").hidden = true; wfFrame(); });
  cv.addEventListener("click", e => { if (hfView() || !WF.view) return; hrTune({hz: wfPick(wfHz(e.offsetX))}, true); });
  window.addEventListener("resize", () => { if (wfOpen()) wfFrame(); });
})();
