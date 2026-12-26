// ---------------- Signaalin reitti: aseman osat ja yhteydet elävänä kaaviona ----------------
// Tiedot /api/signal-kyselystä parin sekunnin välein, vain kun kaavio on näkyvissä. Kortit ovat tavallista HTML:ää
// (näppäimistö ja ruudunlukija toimivat); viivat ja liikkuvat paketit piirretään SVG:nä korttien väliin.
const SR = {data: null, prev: null, at: 0, busy: false, h: "", err: ""};
const SR_URL = "/api/signal";
const SR_KIND = {radio: "Radio", kiss: "Muut ohjelmat (KISS)", openspot: "Hotspot", gps: "GPS", wsjtx: "WSJT-X", acars: "ACARS", bm: "BrandMeister",
  aprsis: "APRS-IS", winlink: "Winlink", log: "Lokipalvelut", track: "Laivat ja lentokoneet", prop: "Radiosää", hf: "DX-klusteri", services: "Palvelut"};
const SR_ICON = {ok: "✓", warn: "!", bad: "✕", wait: "…"};
const SR_STATE = {ok: "toimii", warn: "vaatii huomiota", bad: "poikki", wait: "odottaa"};
const SR_SVC = {lightning: "Salamat", warnings: "Säävaroitukset", space: "Avaruussää", aurora: "Revontulet", radiation: "Säteily", traffic: "Tieliikenne", satellites: "Satelliitit"};
const SR_ROWS = {rf_is: "Radio → verkko", is_rf: "Verkko → radio", digi: "Digi", beacon: "Majakka"};
const SR_UNUSED = {radio: ["Radio", "#radioList"], aprsis: ["APRS-IS", "#mLogin"], openspot: ["Hotspot (openSPOT)", "tool-osp"], log: ["Lokipalvelut", "log-cfg"],
  winlink: ["Winlink", "wl-cfg"], services: ["Palvelut", "tab:palvelut"]};
function srVisible() {
  const g = $("srSec"); return !!S && TAB === "asetukset" && !document.hidden && g.classList.contains("on") && g.offsetParent !== null;
}
function srItemName(kind, id) {
  return kind === "log" ? (id === "pskr" ? "PSK Reporter" : SVC_NAME[id] || id) : kind === "track" ? T(id === "ais" ? "Laivat" : "Lentokoneet") : T(SR_SVC[id] || id);
}
// kortin tilateksti: ensin mitä vikaa, muuten mitä kulkee
function srText(n) {
  const d = n.d || {}, L = [];
  const why = {loud: () => T("Äänitaso {a} on liian suuri – pienennä (hyvä on noin 50).", {a: d.level}), low: () => T("Äänitaso {a} on pieni – suurenna (hyvä on noin 50).", {a: d.level}),
    quiet: () => T("Yhdistetty, mutta paketteja ei ole kuultu. Tarkista taajuus, äänitaso ja kohinasalpa."), nofix: () => T("Ei sijaintia vielä. Vie GPS ulos tai ikkunan lähelle."),
    nodata: () => T("Odottaa tietoja"), noclient: () => T("Odottaa ohjelmaa portissa {p}", {p: d.port}), nologin: () => T("APRS-IS-tunnus puuttuu."),
    passcode: () => T("Passcode ei kelpaa – APRS-IS ei välitä lähetyksiä."), nopat: () => T("Pat ei ole käynnissä")}[n.code];
  if (why) L.push(why());
  else if (n.err && !n.items.length) L.push(n.err);
  else if (n.st === "bad" && !n.items.length) L.push(T("Ei yhteyttä"));
  else if (n.st === "wait" && !n.items.length) L.push(T("Yhdistetään…"));
  for (const i of n.items) if (i.st === "bad" && i.err) L.push(`${srItemName(n.kind, i.id)}: ${i.err}`);
  if (n.st === "bad" && n.kind === "radio") L.push(radioFix(d.type));
  if (n.st === "bad" && !n.items.length) return L;
  if (n.kind === "bm" && (d.dev_on || d.dev_off)) L.push(T("Omat laitteet: {a} verkossa, {b} poissa", {a: d.dev_on, b: d.dev_off}));
  if (n.kind === "openspot" && d.net) L.push(T("Verkossa: {n}", {n: d.net}) + (d.mode ? ` (${d.mode})` : ""));
  if (n.kind === "gps" && n.st === "ok") L.push([d.locator, d.sats ? T("{n} satelliittia", {n: d.sats}) : ""].filter(Boolean).join(" · "));
  if (n.kind === "wsjtx" && n.st === "ok") L.push([d.client, d.band, d.mode].filter(Boolean).join(" · "));
  if (n.kind === "aprsis" && d.login) L.push(d.login + (d.server ? " · " + d.server : ""));
  if (n.kind === "kiss" && d.clients) L.push(T("Ohjelmia yhdistetty: {n}", {n: d.clients}));
  if (n.kind === "radio" && d.hz) L.push(dec((d.hz / 1e6).toFixed(3)) + " MHz");
  const cnt = [];
  if (["radio", "aprsis", "kiss"].includes(n.kind) && (n.rx || n.tx)) {
    cnt.push(T("↓ {n} vastaanotettu", {n: n.rx})); if (n.can_tx || n.tx) cnt.push(T("↑ {n} lähetetty", {n: n.tx}));
  }
  const last = Math.max(n.last_rx || 0, n.last_tx || 0);
  if (cnt.length) L.push(cnt.join(" · "));
  if (last && n.st !== "wait") L.push(T("viimeisin {a}", {a: ago(last)}));
  else if (!L.length && n.st === "ok") L.push(T("Yhdistetty"));
  if (n.kind === "radio" && !n.can_tx) L.push(T("Vain vastaanotto"));
  return L;
}
function srCard(n) {
  const kind = T(SR_KIND[n.kind] || n.kind), title = n.name || (n.kind === "acars" ? "ACARS " + ((n.d || {}).src || "") : kind);
  const items = n.items.map(i => `<span class="srchip ${i.st}" title="${esc(i.err || T(SR_STATE[i.st]))}">${SR_ICON[i.st]} ${esc(srItemName(n.kind, i.id))}</span>`).join("");
  return `<button type="button" class="srnode ${n.st}" data-srn="${esc(n.id)}" data-docgo="${esc(n.go)}" title="${esc(T("Avaa asetus"))}">
    <span class="sri" aria-hidden="true">${SR_ICON[n.st]}</span><span class="srb"><span class="srh"><b>${esc(title)}</b>${title !== kind ? ` <span class="muted">${esc(kind)}</span>` : ""}
    <span class="srsr">${esc(T(SR_STATE[n.st]))}</span></span>${items ? `<span class="srchips">${items}</span>` : ""}
    ${srText(n).map((t, i) => `<span class="srt${!i && (n.code || n.st === "bad") ? " lead" : ""}">${esc(t)}</span>`).join("")}</span></button>`;
}
function srApp(a) {
  const rows = a.rows.map(r => {
    const v = r.err ? r.err : !r.on ? T("pois") : r.wait ? T("odottaa") : r.id === "beacon" ? (r.at ? T("viimeisin {a}", {a: ago(r.at)}) : T("päällä")) : T("{n} / 24 h", {n: r.n});
    const nm = (r.id === "rf_is" || r.id === "is_rf" ? "iGate: " : "") + T(SR_ROWS[r.id]);
    return `<button type="button" class="srrow ${r.err ? "bad" : r.wait ? "warn" : r.on ? "ok" : "off"}" data-docgo="${esc(r.go)}"><span aria-hidden="true">${r.err ? "✕" : r.wait ? "!" : r.on ? "✓" : "–"}</span><span class="srn">${esc(nm)}</span><span class="srv">${esc(v)}</span></button>`;
  }).join("");
  return `<div class="srapp" data-srn="app"><div class="srh"><b>Monitor for Amateur Radio</b></div>${a.call ? `<div class="muted">${esc(a.call)}</div>` : ""}${rows ? `<div class="srrows">${rows}</div>` : ""}</div>`;
}
function srRender() {
  const D = SR.data; if (!D) return;
  const bad = D.nodes.filter(n => n.st === "bad" || n.items.some(i => i.st === "bad")), warn = D.nodes.filter(n => n.st === "warn" && !bad.includes(n));
  const errs = D.app.rows.filter(r => r.err).length;
  const cnt = bad.length + errs ? "· " + T("{n} poikki", {n: bad.length + errs}) : warn.length ? "· " + T("{n} huomiota", {n: warn.length}) : "· " + T("kaikki kunnossa");
  if ($("srCount").textContent !== cnt) { $("srCount").textContent = cnt; sgChips(); }
  const col = (side, title, empty) => {
    const ns = D.nodes.filter(n => n.side === side);
    return `<div class="srcol ${side}"><div class="srcolh">${esc(T(title))}</div>${ns.map(srCard).join("") || `<div class="srempty muted">${esc(T(empty))}</div>`}</div>`;
  };
  const un = D.unused.filter(k => SR_UNUSED[k]).map(k => `<a href="#" data-docgo="${esc(SR_UNUSED[k][1])}">${esc(T(SR_UNUSED[k][0]))}</a>`).join(" · ");
  const h = col("in", "Radiot ja laitteet", "Radioita tai laitteita ei ole otettu käyttöön.") + `<div class="srcol mid"><div class="srcolh">${esc(T("Ohjelma"))}</div>${srApp(D.app)}</div>`
    + col("out", "Verkot ja palvelut", "");
  if (SR.h !== h) {
    const f = document.activeElement && document.activeElement.closest("#srCols") ? document.activeElement.dataset.srn : null;
    $("srCols").innerHTML = h; SR.h = h;
    if (f) { const el = srEl(f); if (el) el.focus({preventScroll: true}); }
  }
  const u = un ? `${esc(T("Ei käytössä:"))} ${un}` : "";
  if ($("srUnused").dataset.h !== u) { $("srUnused").innerHTML = u; $("srUnused").dataset.h = u; }
  srLines();
}
function srEl(id) { return [...document.querySelectorAll("#srCols [data-srn]")].find(e => e.dataset.srn === id); }
const SR_NS = "http://www.w3.org/2000/svg";
function srSvg(tag, at) { const e = document.createElementNS(SR_NS, tag); for (const k in at) e.setAttribute(k, at[k]); return e; }
// viivan reitti solmusta ohjelmaan: leveällä kaari korttien välissä, kapealla yhteinen pystyviiva vasemmassa reunassa
function srPath(n, i, total, box, narrow) {
  const a = srEl(n.id), b = srEl("app"); if (!a || !b) return null;
  const A = a.getBoundingClientRect(), B = b.getBoundingClientRect(), ay = A.top + A.height / 2 - box.top, r = v => Math.round(v * 10) / 10;
  if (narrow) {
    const x = 9, ax = A.left - box.left, bx = B.left - box.left, by = B.top + B.height / 2 - box.top, s = by > ay ? 1 : -1;
    return {d: `M${r(ax)} ${r(ay)} H${x + 8} Q${x} ${r(ay)} ${x} ${r(ay + 8 * s)} V${r(by - 8 * s)} Q${x} ${r(by)} ${x + 8} ${r(by)} H${r(bx)}`, mx: r(ax - 9), my: r(ay)};
  }
  const left = n.side === "in", ax = (left ? A.right : A.left) - box.left, bx = (left ? B.left : B.right) - box.left;
  const span = Math.min(B.height - 24, Math.max(0, total - 1) * 22), by = B.top + B.height / 2 - box.top - span / 2 + (total > 1 ? span * i / (total - 1) : 0), mx = (ax + bx) / 2;
  return {d: `M${r(ax)} ${r(ay)} C${r(mx)} ${r(ay)} ${r(mx)} ${r(by)} ${r(bx)} ${r(by)}`, mx: r(mx), my: r((ay + by) / 2)};
}
function srLines() {
  const svg = $("srSvg"), wrap = $("srBox"), box = wrap.getBoundingClientRect(), D = SR.data; if (!D || !box.width) return;
  const narrow = box.width < 700;
  if (wrap.classList.contains("narrow") !== narrow) { wrap.classList.toggle("narrow", narrow); return srLines(); }
  const key = []; const out = [];
  for (const side of ["in", "out"]) {
    const ns = D.nodes.filter(n => n.side === side);
    ns.forEach((n, i) => { const p = srPath(n, i, ns.length, box, narrow); if (p) { out.push([n, p]); key.push(n.id + n.st + n.can_tx + p.d); } });
  }
  const k = Math.round(box.width) + "x" + Math.round(box.height) + key.join("|");
  if (svg.dataset.k === k) return;
  svg.dataset.k = k; svg.setAttribute("width", box.width); svg.setAttribute("height", box.height); svg.setAttribute("viewBox", `0 0 ${box.width} ${box.height}`);
  $("srLinks").replaceChildren(...out.map(([n, p]) => {
    const g = srSvg("g", {class: "srl " + n.st}); g.dataset.srl = n.id;
    g.append(srSvg("path", {d: p.d, "marker-end": "url(#srArr)", ...(n.can_tx ? {"marker-start": "url(#srArr)"} : {})}));
    if (n.st === "bad" || n.st === "warn") {
      g.append(srSvg("circle", {cx: p.mx, cy: p.my, r: 9})); const t = srSvg("text", {x: p.mx, y: p.my + 4, "text-anchor": "middle"}); t.textContent = SR_ICON[n.st]; g.append(t);
    }
    return g;
  }));
}
// liikkuva piste = paketti; montako uutta edellisen kyselyn jälkeen (enintään 3 suuntaansa)
function srFlow() {
  const P = SR.prev, D = SR.data; if (!P || !D) return;
  const old = Object.fromEntries(P.nodes.map(n => [n.id, n]));
  for (const n of D.nodes) {
    const o = old[n.id]; if (!o || n.st === "bad") continue;
    for (const [c, l, rev] of [["rx", "last_rx", false], ["tx", "last_tx", true]]) {
      const more = n[c] > o[c] ? n[c] - o[c] : n[l] && n[l] > (o[l] || 0) ? 1 : 0;
      for (let i = 0; i < Math.min(3, more); i++) setTimeout(() => srDot(n.id, rev), i * 450 + Math.random() * 200);
    }
  }
}
function srDot(id, rev) {
  const g = [...document.querySelectorAll("#srLinks g")].find(x => x.dataset.srl === id), path = g && g.querySelector("path"); if (!path || !srVisible()) return;
  g.classList.add("hit"); setTimeout(() => g.classList.remove("hit"), 900);
  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const len = path.getTotalLength(), dot = srSvg("circle", {r: 5, class: "srdot" + (rev ? " tx" : "")}), t0 = performance.now(), dur = Math.max(700, Math.min(1500, len * 5));
  $("srDots").append(dot);
  const step = t => {
    const f = Math.min(1, (t - t0) / dur), p = path.getPointAtLength(len * (rev ? 1 - f : f));
    if (f >= 1 || !path.isConnected) { dot.remove(); return; }
    dot.setAttribute("cx", p.x); dot.setAttribute("cy", p.y); requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}
async function srLoad() {
  if (SR.busy) return; SR.busy = true; SR.at = Date.now();
  try {
    const j = await (await fetchT(SR_URL, 8000)).json();
    if (j.ok) { SR.prev = SR.data; SR.data = j; srRender(); srFlow(); }
    $("srErr").textContent = "";
  } catch (e) { $("srErr").textContent = T("Ohjelmaan ei saada yhteyttä."); }
  SR.busy = false;
}
setInterval(() => { if (srVisible() && Date.now() - SR.at > 1900) srLoad(); }, 400);
if (window.ResizeObserver) new ResizeObserver(() => { if (srVisible()) srLines(); }).observe($("srBox"));
