// ---------------- Kuuluvuus suunnittain: kuinka kaukaa oma vastaanotin kuulee (Valvonta) ----------------
const RG_SRC = {adsb: ["Lentokoneet (ADS-B)", "{n} konetta"], msg: ["Lentokoneiden viestit", "{n} konetta"], ais: ["Laivat (AIS)", "{n} laivaa"], aprs: ["APRS-asemat", "{n} asemaa"]};
const RG_HINT = {adsb: "Etäisyys riippuu koneen korkeudesta: matkalentokorkeudelta radiohorisontti on yli 400 km:n päässä, matalalta paljon lähempänä.",
  msg: "Mukana ovat ACARS- ja VDL2-viestit, joissa kone kertoo paikkansa. Etäisyys riippuu koneen korkeudesta: matkalentokorkeudelta radiohorisontti on yli 400 km:n päässä.",
  ais: "Laivojen antennit ovat matalalla, joten tavallinen kantama on joitakin kymmeniä kilometrejä. Selvästi pidempi etäisyys kertoo poikkeuksellisen hyvästä kelistä.",
  aprs: "Mukana ovat asemat, jotka radio kuuli suoraan ilman toistavaa asemaa (digiä)."};
let RG = null, rgAt = 0, rgBusy = false, rgFed = -1, rgSel = -1;
const rgGet = k => { try { return localStorage.getItem("bmm.rg." + k) || ""; } catch (e) { return ""; } };
const rgPut = (k, v) => { try { localStorage.setItem("bmm.rg." + k, v); } catch (e) { /* valinta unohtuu, kun sivu suljetaan */ } };
const rgDir = i => `${i * 30}° ${DIRS8()[Math.round(i * 30 / 45) % 8]}`;
function rangeSvg(sec, w) {          // 12 sektoria, säteen pituus = pisin etäisyys; renkaat tasaisin välein käyttäjän yksikössä
  const u = IMPERIAL() ? KM_PER_MI : 1, top = Math.max(...sec.map(s => s.km)) / u, step = [1, 2, 5, 10, 20, 25, 50, 100, 200, 250].find(x => top / x <= 4) || 500;
  const n = Math.max(2, Math.ceil(top / step)), R = Math.max(90, Math.min(190, (w - 150) / 2)), cx = w / 2, cy = R + 34, h = 2 * R + 68, k = R / (n * step * u), rad = Math.PI / 180;
  const at = (deg, r) => [cx + Math.sin(deg * rad) * r, cy - Math.cos(deg * rad) * r], f = v => v.toFixed(1), xy = p => f(p[0]) + " " + f(p[1]);
  const rings = Array.from({length: n}, (x, i) => `<circle cx="${f(cx)}" cy="${f(cy)}" r="${f((i + 1) * R / n)}"/>`).join("");
  const wedge = sec.map((s, i) => { if (!s.km) return ""; const r = Math.max(4, s.km * k), a = i * 30;
    return `<path data-i="${i}" tabindex="0" role="img" aria-label="${esc(rgText(i))}" d="M${xy([cx, cy])}L${xy(at(a - 13.6, r))}A${f(r)} ${f(r)} 0 0 1 ${xy(at(a + 13.6, r))}Z"><title>${esc(rgText(i))}</title></path>`; }).join("");
  // renkaiden etäisyydet kahden sektorin väliin sinne, missä on eniten tyhjää
  let gap = 1, best = Infinity; for (let i = 0; i < 12; i++) { const v = Math.max(sec[i].km, sec[(i + 1) % 12].km) + (i % 3 === 0 || i % 3 === 2 ? 0 : .01); if (v < best) { best = v; gap = i; } }
  const has = sec.map((s, i) => ({...s, i})).filter(s => s.km), far = has.reduce((a, b) => b.km > a.km ? b : a, has[0]), near = has.reduce((a, b) => b.km < a.km ? b : a, has[0]);
  // pisimmän ja lyhyimmän sektorin etäisyys kärjen viereen; pääilmansuunnassa sektorin sisään, koska ulkona on suunnan nimi
  const tips = (near.i === far.i ? [far] : [far, near]).map(s => { const inn = s.i % 3 === 0 && s.km * k > 70, p = at(s.i * 30, s.km * k + (inn ? -26 : 12)), x = Math.sin(s.i * 30 * rad), a = inn || Math.abs(x) < .3 ? "middle" : x > 0 ? "start" : "end";
    return {x: p[0], y: p[1] + 5, a, mid: p[0] + (a === "start" ? 24 : a === "end" ? -24 : 0), t: D(s.km, s.km < 10 ? 1 : 0), inn}; });
  const marks = Array.from({length: n}, (x, i) => { const p = at(gap * 30 + 15, (i + 1) * R / n); if (tips.some(q => Math.abs(q.mid - p[0]) < 44 && Math.abs(q.y - p[1] - 4) < 15)) return ""; return `<text x="${f(p[0])}" y="${f(p[1] + 4)}">${((i + 1) * step).toLocaleString(LOC())}${i === n - 1 ? " " + (IMPERIAL() ? "mi" : "km") : ""}</text>`; }).join("");
  const none = sec.map((s, i) => i).filter(i => !sec[i].km && i % 3), lone = none.length <= 3 ? none.map(i => { const p = at(i * 30, R + 12), x = Math.sin(i * 30 * rad); return `<text x="${f(p[0])}" y="${f(p[1] + 4)}" text-anchor="${x > 0 ? "start" : "end"}">${esc(T("ei havaintoja"))}</text>`; }).join("") : "";
  return `<svg viewBox="0 0 ${Math.round(w)} ${Math.round(h)}" width="${Math.round(w)}" height="${Math.round(h)}" role="group" aria-label="${esc(T("Kuuluvuus suunnittain"))}"><g class="rings">${rings}</g><g class="wedges">${wedge}</g>`
    + `<g class="marks" text-anchor="middle">${marks}</g><g class="marks">${lone}</g><g class="dirs" text-anchor="middle"><text x="${f(cx)}" y="${f(cy - R - 14)}">${esc(T("Pohjoinen"))}</text><text x="${f(cx)}" y="${f(cy + R + 26)}">${esc(T("Etelä"))}</text></g>`
    + `<g class="dirs"><text x="${f(cx - R - 10)}" y="${f(cy + 5)}" text-anchor="end">${esc(T("Länsi"))}</text><text x="${f(cx + R + 10)}" y="${f(cy + 5)}">${esc(T("Itä"))}</text></g><g class="tips">${tips.map(q => `<text${q.inn ? ' class="inn"' : ""} x="${f(q.x)}" y="${f(q.y)}" text-anchor="${q.a}">${esc(q.t)}</text>`).join("")}</g></svg>`;
}
const rgText = i => { const s = RG.sectors[i]; return `${rgDir(i)}: ${s.km ? D(s.km, s.km < 10 ? 1 : 0) + " · " + T(RG_SRC[RG.src][1], {n: s.n}) : T("ei havaintoja")}`; };
function renderRange() {
  if (!$("rgPlot")) return;
  const g = RG, q = g && g.home !== false, src = q ? g.src : rgGet("src") || "adsb";
  const chips = Object.entries(RG_SRC).map(([k, v]) => `<button type="button" data-src="${k}" class="${k === src ? "on" : ""}" aria-pressed="${k === src}">${esc(T(v[0]))}${q ? ` <small>${g.counts[k]}</small>` : ""}</button>`).join("");
  if ($("rgSrc").dataset.h !== chips) { $("rgSrc").dataset.h = chips; $("rgSrc").innerHTML = chips; }
  const rs = q && g.src === "aprs" ? g.radios : [], ro = rs.length ? `<option value="">${esc(T("Kaikki radiot"))}</option>` + rs.map(r => `<option value="${esc(r.id)}">${esc(r.name)}</option>`).join("") : "";
  if ($("rgRadio").dataset.h !== ro) { $("rgRadio").dataset.h = ro; $("rgRadio").innerHTML = ro; } $("rgRadio").hidden = !ro; if (ro) $("rgRadio").value = g.radio;
  if (!g) { $("rgPlot").innerHTML = `<div class="empty">${esc(T("Ladataan…"))}</div>`; return; }
  if (!q) { $("rgPlot").innerHTML = `<div class="empty">${esc(T("Aseta kotisijainti Palvelut-välilehdellä."))}</div>`; $("rgInfo").textContent = ""; $("rgTbl").hidden = true; return; }
  const has = g.sectors.some(s => s.km), w = Math.min(680, $("rgPlot").clientWidth || 520);
  $("rgHint").textContent = T(RG_HINT[g.src]) + " " + T("Tyhjä suunta ei aina tarkoita estettä: sieltä ei ehkä ole ollut liikennettä."); $("rgTbl").hidden = !has;
  if (!has) { rgSel = -1; $("rgPlot").innerHTML = `<div class="empty">${esc(T("Ei vielä havaintoja tältä ajalta. Kuvio täyttyy, kun oma vastaanotin kuulee asemia."))}</div>`; $("rgInfo").textContent = ""; return; }
  $("rgPlot").innerHTML = rangeSvg(g.sectors, w);
  $("rgBody").innerHTML = g.sectors.map((s, i) => `<tr><td>${esc(rgDir(i))}</td><td class="num">${s.km ? esc(D(s.km, s.km < 10 ? 1 : 0)) : "–"}</td><td class="num">${s.n || "–"}</td></tr>`).join("");
  rgInfo(rgSel);
}
function rgInfo(i) {          // valittu sektori tai yhteenveto
  const g = RG; if (!g || !g.sectors) return; let t;
  if (i >= 0) t = rgText(i);
  else { const m = g.sectors.reduce((a, s, j) => s.km > g.sectors[a].km ? j : a, 0); t = T("Pisin: {d} suunnasta {s}", {d: D(g.sectors[m].km, g.sectors[m].km < 10 ? 1 : 0), s: rgDir(m)}) + " · " + T(RG_SRC[g.src][1], {n: g.n}); }
  $("rgInfo").textContent = t;
  $("rgPlot").querySelectorAll("path").forEach(p => p.classList.toggle("sel", +p.dataset.i === i));
}
async function rangeLoad() {
  if (rgBusy) return; rgBusy = true;
  try {
    const q = new URLSearchParams({src: rgGet("src"), period: $("rgPeriod").value, radio: rgGet("src") === "aprs" ? rgGet("radio") : ""});
    const j = await (await fetchT("/api/range?" + q, 30000)).json(); if (j.ok) { RG = j; rgAt = Date.now(); renderRange(); }
  } catch (e) { rgAt = Date.now() - 50000; } finally { rgBusy = false; }
}
$("rgPeriod").value = rgGet("period") || "7d"; if (!$("rgPeriod").value) $("rgPeriod").value = "7d";
$("rgPeriod").onchange = () => { rgPut("period", $("rgPeriod").value); rangeLoad(); };
$("rgRadio").onchange = () => { rgPut("radio", $("rgRadio").value); rangeLoad(); };
$("rgSrc").onclick = e => { const b = e.target.closest("button[data-src]"); if (!b) return; rgPut("src", b.dataset.src); rgSel = -1; rangeLoad(); };
$("rgPlot").addEventListener("pointerover", e => { const p = e.target.closest("path"); if (p) rgInfo(+p.dataset.i); });
$("rgPlot").addEventListener("pointerleave", () => rgInfo(rgSel));
$("rgPlot").addEventListener("focusin", e => { const p = e.target.closest("path"); if (p) rgInfo(+p.dataset.i); });
$("rgPlot").addEventListener("focusout", () => rgInfo(rgSel));
$("rgPlot").addEventListener("click", e => { const p = e.target.closest("path"); rgSel = p && rgSel !== +p.dataset.i ? +p.dataset.i : -1; rgInfo(rgSel); });
let rgW = 0; window.addEventListener("resize", () => { const w = $("rgPlot").clientWidth; if (w && Math.abs(w - rgW) > 12 && RG) { rgW = w; renderRange(); } });
function rangeTick() {          // Valvonta-välilehden piirto: haku kerran minuutissa, kun osio on auki
  if ($("rgPlot").offsetParent && Date.now() - rgAt > 60000) rangeLoad();
}
// Lentokoneiden viestien paikat lukee tulkki, joka toimii selaimessa: uudet viestit käydään läpi kerran minuutissa, ja ohjelma saa takaisin vain paikat
async function rangeFeed() {
  const a = (S && S.acars) || {}; if (!a.enabled || a.count === rgFed || document.hidden && LAN_REMOTE) return;
  tkLoad(); for (let i = 0; i < 40 && tkState === 1; i++) await new Promise(r => setTimeout(r, 250)); if (tkState !== 2) return;
  for (let i = 0; i < 25; i++) {
    const n = a.count, j = await api("/api/acars/fresh"); if (!j.ok) return;
    if (!j.msgs.length && j.upto <= rgFed) { rgFed = n; return; }
    const pos = []; let k = 0;
    for (const m of j.msgs) {
      if (++k % 50 === 0) await new Promise(r => setTimeout(r, 0));
      let p = null; try { p = tkPos(m); } catch (e) { /* outo viesti */ }
      if (p && p.lat != null) pos.push({id: m.id, lat: p.lat, lon: p.lon, alt: p.alt, t: tkPosTime(m, p)});
    }
    const r = await api("/api/acars/derived", {upto: j.upto, pos}); if (!r.ok) { rgFed = n; return; }          // katselukäyttäjä: ohjelman oma ikkuna hoitaa
    if (r.n) rgAt = 0;          // uusia paikkoja: kuvio haetaan heti uudelleen
    if (j.msgs.length < 400) { rgFed = n; return; }
  }
}
setInterval(() => { rangeFeed().catch(() => { /* yhteys poikki: seuraava kierros */ }); }, 60000); setTimeout(() => { rangeFeed().catch(() => { /* */ }); }, 8000);
