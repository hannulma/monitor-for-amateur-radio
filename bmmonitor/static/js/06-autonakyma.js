// ---------------- autonäkymä (/car) ----------------
// Iso näkymä autoon: kartta (oma sijainti ja APRS-asemat), viimeisin puhuja ja puheryhmä, viestit, puhe ja pikavastaus.
// Oma sijainti selaimelta (iPadin GPS / Wi-Fi-paikannus; vaatii HTTPS-yhteyden), muuten ohjelman GPS:ltä tai kotisijainti.
const CAR = location.pathname === "/car" || location.hash === "#car";
const CAR_KEY = "bmm.car";
let carMap = null, carMe = null, carMeAcc = null, carSta = null, carFollow = true, carGeo = null, carGeoErr = "", carWake = null;
let carSel = null, carSpoken = new Set(), carLastTalk = "", carStaAt = 0, carToastT = null, carInit = false;
function carPrefs() { try { return JSON.parse(localStorage.getItem(CAR_KEY) || "{}") || {}; } catch (e) { return {}; } }
function carSet(k, v) { const p = carPrefs(); p[k] = v; try { localStorage.setItem(CAR_KEY, JSON.stringify(p)); } catch (e) { /* */ } }
function carCfg() { return (S && S.config && S.config.car) || {}; }
const CAR_REPLIES = ["Ajossa, vastaan myöhemmin", "QRV", "Kiitos, 73"];
function carReplies() { const r = carCfg().replies || []; return r.length ? r : CAR_REPLIES.map(x => T(x)); }
function carToast(msg) {
  const t = $("carToast"); t.textContent = msg; t.hidden = false;
  clearTimeout(carToastT); carToastT = setTimeout(() => { t.hidden = true; }, 3500);
}
function carMyBases() {
  const s = new Set();
  const add = c => { c = String(c || "").toUpperCase().split("-")[0]; if (c) s.add(c); };
  add(S.config.messaging && S.config.messaging.login); add(S.log && S.log.my_call);
  ((S.messaging && S.messaging.watch_bases) || []).forEach(add);
  return s;
}
function carPos() {   // [lat, lon, lähde, suunta|null]
  if (carGeo) return [carGeo.lat, carGeo.lon, "ipad", carGeo.heading];
  const g = gpsPos(); if (g) return [g[0], g[1], "gps", S.gps && S.gps.course != null ? S.gps.course : null];
  const h = covHome(); return h ? [h[0], h[1], "home", null] : null;
}
function carSpeechOk() { return "speechSynthesis" in window; }
function carSay(text) {
  if (!carSpeechOk() || !carPrefs().speak) return;
  try {
    const u = new SpeechSynthesisUtterance(text); u.lang = LOC(); u.rate = 1.0;
    speechSynthesis.speak(u);
  } catch (e) { /* */ }
}
function carSpell(call) { return String(call || "").split("-")[0].split("").join(" "); }   // kutsu kirjain kerrallaan
function carTalker() {
  const act = (S.talkgroups || []).map(r => r.active).filter(Boolean).sort((a, b) => b.start - a.start)[0];
  if (act) return {live: true, ...act};
  const c = (S.calls || [])[0]; return c ? {live: false, ...c} : null;
}
function carTalkHtml(t) {
  if (!t) return `<div class="ctalk"><div class="lbl">${esc(T("Kukaan ei ole vielä puhunut"))}</div></div>`;
  const now = Date.now() / 1000;
  const dur = t.live ? Math.max(0, now - t.start) : null;
  return `<div class="ctalk${t.live ? " live" : ""}"><div class="lbl">${t.live ? "<i></i>" + esc(T("Äänessä nyt")) : esc(T("Viimeksi äänessä"))}</div>
    <div class="call">${esc(t.call || String(t.id || "?"))}</div>
    <div class="nm">${esc(t.name || "")}${t.via ? ` <span class="muted">· ${esc(t.via)}</span>` : ""}</div>
    <div class="tgrow"><span class="tg">TG ${esc(String(t.tg))}</span><span>${esc(t.tg_name || "")}</span>
      <span class="dur">${t.live ? `${Math.floor(dur / 60)}:${String(Math.floor(dur % 60)).padStart(2, "0")}` : esc(ago(t.stop || t.start))}</span></div></div>`;
}
// Tieliikennehälytysten sijainti: viesti (DMR SMS / APRS), jonka teksti on hälytyksen radioteksti, linkittyy kartalle
const carNorm = t => String(t || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toUpperCase().replace(/[^A-Z0-9]/g, "");
function carTrfAlerts() {
  return (S.alerts || []).filter(a => a.service === "traffic" && Array.isArray(a.pos) && a.pos.length === 2 && Date.now() / 1000 - a.time < 6 * 3600);
}
function carMessages() {
  const bases = carMyBases(), out = [], alerts = carTrfAlerts(), used = new Set();
  const place = text => {        // viestin teksti → tieliikennehälytys (sijainti)
    const n = carNorm(text).slice(0, 28); if (n.length < 12) return null;
    const a = alerts.find(x => { const m = carNorm(x.sms || x.short).slice(0, 28); return m.length >= 12 && (n.startsWith(m) || m.startsWith(n)); });
    if (a) used.add(a.seq);
    return a ? {pos: a.pos, ref: a.ref, short: a.short} : null;
  };
  ((S.messaging && S.messaging.aprs_msgs) || []).filter(m => m.dir === "in" && !m.cmd && m.text).forEach(m =>
    out.push({key: "a" + m.time + m.from, t: m.time, from: m.from, text: m.text, kind: "APRS", route: m.route, reply: true, ...place(m.text)}));
  if (carCfg().cq) ((S.messaging && S.messaging.other_msgs) || []).filter(m => m.text && /^(CQ|QST|ALL)$/i.test(String(m.to || "").split("-")[0])).forEach(m =>
    out.push({key: "c" + m.time + m.from, t: m.time, from: m.from, text: m.text, kind: "APRS · " + T("kaikille") + " (" + String(m.to).toUpperCase() + ")",
      route: m.route, reply: true}));
  (S.data || []).filter(d => d.text && bases.has(String(d.to_call || "").toUpperCase().split("-")[0])).forEach(d =>
    out.push({key: "d" + d.start + d.from_call, t: d.start, from: d.from_call || String(d.from_id || ""), text: d.text, kind: "DMR SMS", reply: false, ...place(d.text)}));
  alerts.filter(a => !used.has(a.seq)).forEach(a =>        // hälytys, jota ei lähetetty radioon: näytetään sellaisenaan
    out.push({key: "t" + a.seq, t: a.time, from: "🚧", text: a.short || a.title, kind: T("Tieliikenne"), reply: false, pos: a.pos, ref: a.ref, short: a.short}));
  const hid = new Set(carHidden());
  return out.filter(m => !hid.has(m.key)).sort((a, b) => b.t - a.t).slice(0, 8);
}
function carHidden() { const h = carPrefs().hidden; return Array.isArray(h) ? h : []; }
function carHide(key) { carSet("hidden", [key, ...carHidden().filter(k => k !== key)].slice(0, 300)); if (carSel === key) carSel = null; }
let carPin = null;
function carShowPlace(m) {      // viestin tapahtumapaikka kartalle: kartta siirtyy, merkki ja kuvaus
  if (!carMap || !m.pos) return;
  carFollow = false; $("carFollow").classList.remove("on");
  carMap.setView(m.pos, Math.max(carMap.getZoom(), 14), {animate: true});
  const hit = carTrfL && carTrfL.getLayers().find(l => l.getLatLng && l._trfRef === m.ref);
  if (hit) { hit.openPopup(); return; }
  if (carPin) carPin.remove();
  carPin = L.marker(m.pos, {icon: trfIcon({type: "TRAFFIC_ANNOUNCEMENT", severe: true}, true), keyboard: false})
    .bindPopup(`<b>${esc(m.short || m.text)}</b>`).addTo(carMap).openPopup();
}
function carMsgHtml(m, seen) {
  return `<button type="button" class="cmsg${m.t > seen ? " new" : ""}${carSel === m.key ? " sel" : ""}${m.pos ? " geo" : ""}" data-cm="${esc(m.key)}">
    <div class="h"><b>${esc(m.from)}</b><span>${esc(m.kind)}</span><span style="margin-left:auto">${esc(ago(m.t))}</span><span class="hide" data-hide="${esc(m.key)}" role="button" title="${esc(T("Piilota viesti"))}" aria-label="${esc(T("Piilota viesti"))}">✕</span></div>
    <div class="x">${esc(m.text)}</div>${m.pos ? `<div class="gl">📍 ${esc(T("Näytä kartalla"))}</div>` : ""}</button>`;
}
let carNewN = -1, carTouch = 0;          // uusien viestien määrä viime piirrossa ja palstan viimeisin vieritys käsin
function renderCar() {
  if (!CAR || !S) return;
  if (!carInit) carSetup();
  const z = String({xs: 0.68, s: 0.8, m: 0.9, l: 1}[carCfg().size] || 0.9);
  if ($("car").style.getPropertyValue("--carz") !== z) {
    $("car").style.setProperty("--carz", z); $("car").classList.toggle("xs", carCfg().size === "xs");
    if (carMap) setTimeout(() => carMap.invalidateSize(), 50);
  }
  const p = carPos(), pr = carPrefs();
  $("carMe").textContent = (S.log && S.log.my_call) || (S.config.messaging && S.config.messaging.login) || "";
  $("carSrc").className = "src" + (p && p[2] !== "home" ? " ok" : "");
  $("carSrc").textContent = !p ? T("Ei sijaintia") : p[2] === "ipad" ? T("Sijainti: tämä laite") + (carGeo && carGeo.speed != null ? ` · ${D(carGeo.speed * 3.6)}/h` : "")
    : p[2] === "gps" ? T("Sijainti: ohjelman GPS") : T("Sijainti: koti") + (carGeoErr ? ` (${carGeoErr})` : "");
  $("carClock").textContent = new Date().toLocaleTimeString(LOC(), {hour: "2-digit", minute: "2-digit"});
  $("car").classList.toggle("lb", pr.layout === "b");
  ["carSpeak", "carSpeak2"].forEach(id => $(id).classList.toggle("on", !!pr.speak));
  const t = carTalker(), th = carTalkHtml(t);
  if ($("carTalk").dataset.h !== th) { $("carTalk").innerHTML = th; $("carTalk").dataset.h = th; $("carTalkOvl").innerHTML = th; }
  const prev = (S.calls || []).filter(c => !t || t.live || c !== (S.calls || [])[0]).slice(0, 3);
  $("carPrev").innerHTML = prev.map(c => `<div><b>${esc(c.call || "")}</b><span class="muted">TG ${esc(String(c.tg))}</span><span class="t">${esc(ago(c.stop || c.start))}</span></div>`).join("")
    || `<span class="muted">${esc(T("Ei aiempia yhteyksiä"))}</span>`;
  const seen = +pr.seen || 0, msgs = carMessages(), nnew = msgs.filter(m => m.t > seen).length;
  const mh = msgs.map(m => carMsgHtml(m, seen)).join("") || `<div class="muted" style="padding:8px">${esc(T("Ei viestejä"))}</div>`;
  if ($("carMsgs").dataset.h !== mh) { $("carMsgs").innerHTML = mh; $("carMsgs").dataset.h = mh; }
  if (nnew > carNewN && carNewN >= 0 && Date.now() - carTouch > 15000) {          // uusi viesti esiin, ellei palstaa juuri selata
    const live = $("carTalk").querySelector(".ctalk.live"); $("carMsgH").style.scrollMarginTop = live ? live.offsetHeight + "px" : ""; $("carMsgH").scrollIntoView({block: "start", behavior: "smooth"});
  }
  carNewN = nnew;
  $("carNew").style.display = nnew ? "" : "none"; $("carNew").textContent = T("{n} uutta", {n: nnew});
  const nh = carHidden().length; $("carUnhide").hidden = !nh; $("carUnhide").textContent = T("Palauta piilotetut ({n})", {n: nh});
  const top = msgs.find(m => m.key === carSel) || msgs.find(m => m.t > seen) || msgs[0];
  $("carMsgOvl").innerHTML = top ? carMsgHtml(top, seen).replace('<div class="h">', `<span class="cnt">${nnew || "·"}</span><div style="flex:1;min-width:0"><div class="h">`).replace("</button>", "</div></button>") : "";
  // puhe: uudet viestit ja (valinnainen) uusi puhuja
  if (pr.speak) {
    if (carCfg().speak_msgs !== false) msgs.filter(m => m.t > seen && !carSpoken.has(m.key)).reverse().forEach(m => {
      carSpoken.add(m.key); carSay(T("Viesti asemalta {c}: {t}", {c: carSpell(m.from), t: m.text}));
    });
    if (carCfg().speak_talkers && t && t.live) {
      const k = t.call + "|" + t.tg + "|" + t.start;
      if (k !== carLastTalk) { carLastTalk = k; carSay(T("{c}, puheryhmä {g}", {c: carSpell(t.call), g: t.tg})); }
    }
  } else msgs.forEach(m => carSpoken.add(m.key));
  carTrip(pr); carEmg(pr);
  carOspRender();
  carMapUpdate(p);
  if (Date.now() - carStaAt > 30000) { carStaAt = Date.now(); carLoadStations(); }
  carLayers(p);
}
// Autonäkymän lisätasot: tieliikenne, lentokoneet ja laivat auton ympäriltä (laitteen sijainti kerrotaan ohjelmalle)
let carTrfL = null, carAcL = null, carShipL = null, carTrainL = null, carCamL = null, carPosAt = 0, carPosSent = null, carLayAt = {}, carWxSaid = {};
async function carLayers(p) {
  if (!carMap || !p) return;
  carRepUpdate(p);
  const c = carCfg(), want = {traffic: c.traffic !== false, planes: !!c.planes, ships: !!c.ships, is: !!c.aprs_is}, now = Date.now();
  if (!carTrfL) { carTrfL = L.layerGroup().addTo(carMap); carShipL = L.layerGroup().addTo(carMap); carAcL = L.layerGroup().addTo(carMap);
    carTrainL = L.layerGroup().addTo(carMap); carCamL = L.layerGroup().addTo(carMap); }
  carDtLayers(p, c, now);
  if (!want.traffic) carTrfL.clearLayers();
  if (!want.planes) carAcL.clearLayers();
  if (!want.ships) carShipL.clearLayers();
  if (!want.traffic && !want.planes && !want.ships && !want.is) return;
  const moved = !carPosSent || Math.abs(carPosSent[0] - p[0]) + Math.abs(carPosSent[1] - p[1]) > 0.01;
  if (now - carPosAt > 30000 || (moved && now - carPosAt > 5000)) {
    carPosAt = now; carPosSent = [p[0], p[1]];
    const j = await api("/api/car/pos", {lat: p[0], lon: p[1], ...want});
    if (!j.ok) return;
    carLayAt = {};                                   // uusi sijainti: haetaan tasot heti
    if (want.is && moved) carStaAt = Date.now() - 20000;   // APRS-IS-asemat: suodatin vaihtuu palvelimella, haku pian
  }
  const due = (k, ms) => want[k] && now - (carLayAt[k] || 0) > ms && (carLayAt[k] = now);
  const get = async u => { try { return await (await fetchT(u, 20000)).json(); } catch (e) { return null; } };
  if (due("traffic", 120000)) { const j = await get("/api/traffic/map?car=1"); if (j) trfDraw(carTrfL, j.items || [], true); }
  if (due("planes", 15000)) {
    const j = await get("/api/adsb"); if (j) { carAcL.clearLayers();
      (j.planes || []).filter(a => !a.ground).forEach(a => L.marker([a.lat, a.lon], {icon: adsbIcon(a), keyboard: false}).bindPopup(adsbPopup(a)).addTo(carAcL)); }
  }
  if (due("ships", 60000)) {
    const j = await get("/api/ais"); if (j) { carShipL.clearLayers();
      (j.ships || []).forEach(s2 => L.marker([s2.lat, s2.lon], {icon: aisIcon(s2), keyboard: false}).bindPopup(aisPopup(s2)).addTo(carShipL)); }
  }
}
// Autonäkymä: junat, ajokeli ja kelikamerat (Digitraffic; sijainti vain ohjelmalle)
const carDtAt = {};
async function carDtLayers(p, c, now) {
  const due = (k, ms) => now - (carDtAt[k] || 0) > ms && (carDtAt[k] = now);
  const q = `lat=${p[0].toFixed(4)}&lon=${p[1].toFixed(4)}`;
  const get = async u => { try { return await (await fetchT(u, 30000)).json(); } catch (e) { return null; } };
  if (!c.trains) carTrainL.clearLayers();
  else if (due("trains", 15000)) { const j = await get(`/api/trains?${q}&km=40`); if (j && j.ok) trainDraw(carTrainL, j.trains || []); }
  if (!c.cams) carCamL.clearLayers();
  else if (due("cams", 300000)) { const j = await get(`/api/cams?${q}&km=25`); if (j && j.ok) camDraw(carCamL, j.cams || []); }
  if (!c.roadwx) { $("carWx").hidden = true; return; }
  if (due("roadwx", 120000)) { const j = await get(`/api/roadwx?${q}`); if (j) { carWxData = j; carWxRender(); } }
}
let carWxData = null;
function carOspRender() {     // autonäkymä: openSPOT-hotspotin tila (yhteys, puheryhmä, akku, nyt äänessä)
  const devs = ((S.openspot && S.openspot.devices) || []).slice(0, 2);
  if (carCfg().hotspot === false || !devs.length) { $("carOsp").hidden = true; return; }
  const h = devs.map(d => {
    const st = !d.online ? `<span class="bad">${esc(d.paused ? T("Odottaa") : T("Ei yhteyttä"))}</span>`
      : `<span class="ok">●</span> ${esc(d.connected_to || (d.status ? T(OSP_STATUS[d.status] || d.status) : T("Yhdistetty")))}`;
    const batt = d.batt && d.batt.percent != null ? ` · 🔋 ${esc(d.batt.percent)} %` : "";
    const tal = d.online && d.talking ? `<span class="t"><span class="livebadge">${esc(T("PUHE"))}</span> ${esc(d.talking.call || d.talking.src)}</span>` : "";
    return `<div class="ospline"><b>${esc(d.name || "openSPOT")}</b><span>${st}${batt}</span>${tal}</div>`;
  }).join("");
  const html = `<div class="lbl">${esc(T("Hotspot"))}</div>` + h;
  if ($("carOsp").dataset.h !== html) { $("carOsp").innerHTML = html; $("carOsp").dataset.h = html; }
  $("carOsp").hidden = false;
}
function carWxRender() {
  const w = carWxData;
  if (!w || !carCfg().roadwx) { $("carWx").hidden = true; return; }
  let h = `<div class="lbl">${esc(T("Ajokeli"))}${w.station ? " · " + esc(w.station) + (w.km != null ? " " + esc(D(w.km, w.km < 10 ? 1 : 0)) : "") : ""}</div>`;
  if (!w.ok) h += `<span class="muted">${esc(w.error || "?")}</span>`;
  else if (!w.station) h += `<span class="muted">${esc(T("Ei tiesääasemaa lähellä."))}</span>`;
  else {
    const t = v => v == null ? "–" : dec(Math.round(v * 10) / 10) + " °C";
    if (w.slippery) h += `<div class="wxslip">⚠ ${esc(T("Liukasta"))}${w.keli ? " – " + esc(w.keli) : ""}</div>`;
    h += `<div class="wxrow"><span>${esc(T("Ilma"))} <b>${esc(t(w.air))}</b></span><span>${esc(T("Tie"))} <b>${esc(t(w.road))}</b></span>`
      + (w.keli && !w.slippery ? `<span>${esc(w.keli)}</span>` : "") + (w.warn ? `<span class="warn">${esc(w.warn)}</span>` : "") + `</div>`;
    const more = [w.wind != null ? T("Tuuli {v} m/s", {v: dec(Math.round(w.wind))}) + (w.gust != null ? ` (${dec(Math.round(w.gust))})` : "") : "",
      w.vis != null ? T("Näkyvyys {v} km", {v: dec(Math.round(w.vis * 10) / 10)}) : "", w.precip || "",
      w.friction != null ? T("Kitka {v}", {v: dec(Math.round(w.friction * 100) / 100)}) : "", w.measured ? ago(w.measured) : ""].filter(Boolean);
    if (more.length) h += `<div class="muted wxmore">${esc(more.join(" · "))}</div>`;
    const key = (w.station || "") + "|" + (w.keli || "");
    if (w.slippery && carPrefs().speak && Date.now() - (carWxSaid[key] || 0) > 1800000) {
      carWxSaid[key] = Date.now(); carSay(T("Varoitus: liukasta. {k}", {k: w.keli || ""}));
    }
  }
  if ($("carWx").dataset.h !== h) { $("carWx").innerHTML = h; $("carWx").dataset.h = h; }
  $("carWx").hidden = false;
}
// Junat ja kelikamerat (APRS-kartta ja autonäkymä)
const TRAIN_COL = {long: "#7e57c2", commuter: "#2e7d32", cargo: "#6d4c41", other: "#546e7a"};
function trainLabel(t) { return t.line ? t.line + " " + t.num : [t.type, t.num].filter(x => x !== "" && x != null).join(" "); }
function trainIcon(t) {
  const c = TRAIN_COL[t.cat] || TRAIN_COL.other;
  return L.divIcon({className: "trnicon", iconSize: null, html: `<span style="background:${c}">${esc(trainLabel(t))}</span>`});
}
function trainPopup(t) {
  const cat = {long: T("Kaukojuna"), commuter: T("Lähijuna"), cargo: T("Tavarajuna")}[t.cat] || T("Juna");
  const r = [`<b>${esc(trainLabel(t))}</b> <span class="muted">${esc(cat)}${t.op ? " · " + esc(t.op) : ""}</span>`];
  if (t.from || t.to) r.push(esc([t.from, t.to].filter(Boolean).join(" → ")));
  if (t.speed != null) r.push(esc(t.speed + " km/h"));
  r.push(`<span class="muted">${esc(T("Sijainti {a}", {a: ago(t.ts)}))} · Fintraffic</span>`);
  return r.join("<br>");
}
function trainDraw(layer, list) {
  layer.clearLayers();
  list.forEach(t => L.marker([t.lat, t.lon], {icon: trainIcon(t), keyboard: false, title: trainLabel(t)}).bindPopup(trainPopup(t)).addTo(layer));
}
function camName(c) { return (c.name || c.id).replace(/^[a-z]+\d+_/i, "").replace(/_/g, " "); }
function camPopup(c) {
  const imgs = c.imgs || [];
  return `<div class="campop"><b>${esc(camName(c))}</b><br><img src="${esc(imgs[0] || "")}" alt="" loading="lazy" referrerpolicy="no-referrer">`
    + (imgs.length > 1 ? `<div>${imgs.map((u, i) => `<button type="button" class="pill" data-camimg="${esc(u)}">${i + 1}</button>`).join(" ")}</div>` : "")
    + `<span class="muted">${esc(c.flow ? T("Liikennekamera") : T("Kelikamera"))}${c.ts ? " · " + esc(T("kuva {a}", {a: ago(c.ts)})) : ""} · ${esc(c.src || "Fintraffic")}</span></div>`;
}
function camDraw(layer, list) {
  layer.clearLayers();
  list.forEach(c => L.marker([c.lat, c.lon], {icon: L.divIcon({className: "camicon", iconSize: [22, 22], iconAnchor: [11, 11], html: "📷"}), keyboard: false, title: camName(c)})
    .bindPopup(camPopup(c), {maxWidth: 360, minWidth: 260}).addTo(layer));
}
document.addEventListener("click", e => {
  const b = e.target.closest("[data-camimg]"); if (!b) return;
  const img = b.closest(".campop") && b.closest(".campop").querySelector("img"); if (img) img.src = b.dataset.camimg;
});
let covTrain = null, covCam = null, dtTimer = null, dtMoveT = null;
async function covDtLoad(force) {
  if (!covMap) return;
  const c = covMap.getCenter(), b = covMap.getBounds(), r = covMap.distance(c, b.getNorthEast()) / 1000;
  const q = `lat=${c.lat.toFixed(4)}&lon=${c.lng.toFixed(4)}`;
  const get = async u => { try { return await (await fetchT(u, 30000)).json(); } catch (e) { return null; } };
  if (covMap.hasLayer(covTrain)) { const j = await get(`/api/trains?${q}&km=${Math.min(400, Math.max(20, r)).toFixed(0)}`); if (j && j.ok) trainDraw(covTrain, j.trains || []); }
  if (covMap.hasLayer(covCam) && (force !== "trains")) {
    if (covMap.getZoom() < 8) covCam.clearLayers();
    else { const j = await get(`/api/cams?${q}&km=${Math.min(120, Math.max(10, r)).toFixed(0)}`); if (j && j.ok) camDraw(covCam, j.cams || []); }
  }
}
function covDtTimer() {
  clearInterval(dtTimer); dtTimer = null;
  if (covMap && covMap.hasLayer(covTrain)) dtTimer = setInterval(() => { if (TAB === "aprs" && !document.hidden) covDtLoad("trains"); }, 15000);
}
function carMapUpdate(p) {
  if (!carMap || !p) return;
  const ll = [p[0], p[1]];
  const rot = p[3] != null ? p[3] : 0;
  const html = `<svg width="44" height="44" viewBox="0 0 44 44" style="transform:rotate(${rot}deg)" aria-hidden="true"><circle cx="22" cy="22" r="20" fill="${col("--accent")}" fill-opacity=".18"/>`
    + (p[2] === "home" ? `<circle cx="22" cy="22" r="8" fill="${col("--accent")}" stroke="#fff" stroke-width="3"/>`
      : `<path d="M22 6 L33 34 L22 28 L11 34 Z" fill="${col("--accent")}" stroke="#fff" stroke-width="3" stroke-linejoin="round"/>`) + "</svg>";
  if (!carMe) carMe = L.marker(ll, {icon: L.divIcon({className: "", iconSize: [44, 44], iconAnchor: [22, 22], html}), keyboard: false, zIndexOffset: 1000}).addTo(carMap);
  else { carMe.setLatLng(ll); if (carMe._carHtml !== html) carMe.setIcon(L.divIcon({className: "", iconSize: [44, 44], iconAnchor: [22, 22], html})); }
  carMe._carHtml = html;
  if (carGeo && carGeo.acc) { if (!carMeAcc) carMeAcc = L.circle(ll, {radius: carGeo.acc, color: col("--accent"), weight: 1, fillOpacity: .08, interactive: false}).addTo(carMap);
    else carMeAcc.setLatLng(ll).setRadius(carGeo.acc); }
  if (carFollow) carMap.setView(ll, carMap.getZoom(), {animate: false});
}
async function carLoadStations() {
  if (!carMap) return;
  const get = async u => { try { return await (await fetchT(u, 30000)).json(); } catch (e) { return null; } };
  const [rf, is] = await Promise.all([get("/api/aprsrx/stations?period=1h&mode=all&via=&trail=0"), get("/api/aprsrx/extra?layer=is&period=1h")]);
  const seen = new Set(), items = [];
  [...((rf && rf.stations) || []), ...((is && is.items) || []).map(x => ({...x, call: x.call || x.name}))].forEach(st => {
    if (st.lat == null || seen.has(st.call) || st.kind === "wx") return;
    seen.add(st.call);
    items.push({id: st.call, at: [st.lat, st.lon], icon: () => staIcon(st.kind, false, false, st.sym), label: esc(st.call), perm: true, off: 8, cls: "covlbl"});
  });
  markSync(carMap, carSta, items);
}
function carGeoStart() {
  if (!navigator.geolocation) { carGeoErr = T("selain ei tue sijaintia"); return; }
  if (!window.isSecureContext) { carGeoErr = T("laitteen sijainti vaatii https-yhteyden"); return; }
  navigator.geolocation.watchPosition(pos => {
    const c = pos.coords;
    carGeo = {lat: c.latitude, lon: c.longitude, acc: c.accuracy, heading: c.heading != null && !isNaN(c.heading) && (c.speed || 0) > 1 ? c.heading : (carGeo && carGeo.heading),
      speed: c.speed != null && !isNaN(c.speed) ? c.speed : null, at: Date.now()};
    carGeoErr = ""; renderCar();
  }, err => {
    carGeoErr = err.code === 1 ? T("sijaintilupa puuttuu") : T("laite ei antanut sijaintia");
    if (carGeo && Date.now() - carGeo.at > 120000) carGeo = null;
    renderCar();
  }, {enableHighAccuracy: true, maximumAge: 5000, timeout: 30000});
}
async function carWakeLock() {
  try { if ("wakeLock" in navigator && document.visibilityState === "visible") carWake = await navigator.wakeLock.request("screen"); } catch (e) { /* */ }
}
function carOpenSheet(title, items) {
  $("carSheetH").textContent = title;
  $("carSheetBody").innerHTML = "";
  items.forEach(([label, fn]) => { const b = document.createElement("button"); b.type = "button"; b.textContent = label; b.onclick = () => { $("carSheet").hidden = true; fn(); }; $("carSheetBody").appendChild(b); });
  $("carSheet").hidden = false;
}
function carReply() {
  const msgs = carMessages(), m = msgs.find(x => x.key === carSel) || msgs.find(x => x.reply);
  if (!m) return carToast(T("Ei viestiä, johon vastata"));
  if (!m.reply) return carToast(T("DMR-tekstiviestiin ei voi vastata tästä ohjelmasta"));
  carOpenSheet(T("Vastaa asemalle {c}", {c: m.from}), carReplies().map(r => [r, async () => {
    const j = await api("/api/aprs/send", {to: m.from, text: r, route: m.route === "rf" ? "rf" : undefined});
    carToast(j.ok ? T("Vastaus lähetetty asemalle {c}", {c: m.from}) : j.error || "?");
  }]));
}
function carToggleSpeak() {
  const on = !carPrefs().speak; carSet("speak", on);
  if (on && carSpeechOk()) {    // iPad: puhe sallitaan vasta käyttäjän painalluksesta
    carMessages().forEach(m => { if (m.t <= (+carPrefs().seen || 0)) carSpoken.add(m.key); });
    try { speechSynthesis.cancel(); const u = new SpeechSynthesisUtterance(T("Puhe päällä")); u.lang = LOC(); speechSynthesis.speak(u); } catch (e) { /* */ }
  } else if (carSpeechOk()) speechSynthesis.cancel();
  renderCar();
}
function carSetup() {
  ["touchmove", "wheel"].forEach(n => document.querySelector("#car .cside").addEventListener(n, () => { carTouch = Date.now(); }, {passive: true}));
  carInit = true;
  document.body.classList.add("carmode"); $("car").hidden = false;
  carMap = L.map("carMap", {zoomControl: false, worldCopyJump: true, zoomSnap: 0.5}).setView(carPos() ? carPos().slice(0, 2) : [60.2, 24.9], +carPrefs().zoom || 12);
  baseRegister("car", carMap, {minZoom: 3, maxZoom: 18});
  carSta = L.layerGroup().addTo(carMap);
  carMap.on("moveend resize", () => markDraw(carMap, carSta));
  carMap.on("dragstart", () => { carFollow = false; $("carFollow").classList.remove("on"); });
  carMap.on("zoomend", () => carSet("zoom", carMap.getZoom()));
  watchMapSize(carMap);
  $("carFollow").onclick = () => { carFollow = true; $("carFollow").classList.add("on"); renderCar(); };
  $("carZin").onclick = () => carMap.zoomIn(); $("carZout").onclick = () => carMap.zoomOut();
  $("carLayout").onclick = () => { carSet("layout", carPrefs().layout === "b" ? "a" : "b"); renderCar(); setTimeout(() => carMap.invalidateSize(), 50); };
  $("carTheme").onclick = () => applyTheme(document.documentElement.dataset.theme === "light" ? "dark" : "light");
  ["carSpeak", "carSpeak2"].forEach(id => { $(id).onclick = carToggleSpeak; });
  ["carReply", "carReply2"].forEach(id => { $(id).onclick = carReply; });
  $("carSheetClose").onclick = () => { $("carSheet").hidden = true; };
  $("carSheet").addEventListener("click", e => { if (e.target === $("carSheet")) $("carSheet").hidden = true; });
  const pick = e => {
    const h = e.target.closest("[data-hide]");
    if (h) { e.stopPropagation(); carHide(h.dataset.hide); renderCar(); return; }
    const b = e.target.closest("[data-cm]"); if (!b) return;
    carSel = carSel === b.dataset.cm ? null : b.dataset.cm;
    const m = carMessages().find(x => x.key === b.dataset.cm);
    if (m && m.pos) carShowPlace(m);
    if (m && m.t > (+carPrefs().seen || 0)) carSet("seen", Math.max(...carMessages().map(x => x.t)));   // luettu
    if (m && carPrefs().speak) carSay(T("Viesti asemalta {c}: {t}", {c: carSpell(m.from), t: m.text}));
    renderCar(); };
  $("carUnhide").onclick = () => { carSet("hidden", []); renderCar(); };
  $("carRep").addEventListener("click", carRepPick);
  $("carMsgs").addEventListener("click", pick); $("carMsgOvl").addEventListener("click", pick);
  carGeoStart(); carWakeLock();
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible") carWakeLock(); });
  setInterval(() => { if (S) renderCar(); }, 1000);     // kello ja puheen kesto
  setTimeout(() => carMap.invalidateSize(), 100);
}
async function pollLoop() {
  while (pollMode && !quitting) {
    try {
      const r = await fetchT("/api/snapshot", 10000);
      if (r.status === 401) { location.href = "/login"; return; }
      onSnapshot(await r.text());
    } catch (e) {
      $("dot").className = "dot"; $("statusText").textContent = T("Sovellus ei vastaa – onko se suljettu? Yritetään uudelleen…");
      if (!window.bmmGotState && window.bmmSplash) bmmSplash.set(bmmSplash.texts[2], true);
    }
    await new Promise(res => setTimeout(res, 1500));
  }
}
function connect() {
  if (pollMode) return;
  const ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws`);
  let got = false;
  const guard = setTimeout(() => {          // ei yhtään viestiä 8 s:ssa → HTTP-varatie
    if (got) return;
    clientLog("WebSocket ei avautunut 8 s:ssa (tila " + ws.readyState + ") – siirrytään HTTP-hakuun. " + navigator.userAgent);
    pollMode = true; try { ws.close(); } catch (e) { /* */ } pollLoop();
  }, 8000);
  let parts = null, partTag = "";
  ws.onmessage = ev => {
    if (!got) { got = true; wsOk = true; wsFails = 0; clearTimeout(guard); }
    let data = ev.data;
    if (data.charCodeAt(0) === 1) {           // suuri tila osissa: "\x01tunniste/osa/osia|data"
      const bar = data.indexOf("|"), [tag, i, n] = data.slice(1, bar).split("/");
      if (tag !== partTag) { partTag = tag; parts = []; }
      parts[+i] = data.slice(bar + 1);
      if (parts.filter(x => x !== undefined).length < +n) return;
      data = parts.join(""); parts = null; partTag = "";
    }
    try { onSnapshot(data); } catch (e) { clientLog("Tilan käsittely: " + e.message); throw e; }
  };
  ws.onclose = ev => {
    clearTimeout(guard);
    if (pollMode) return;
    if (!got) {
      wsFails++;
      clientLog("WebSocket suljettu ennen ensimmäistä viestiä (koodi " + ev.code + ") " + navigator.userAgent);
      if (wsFails >= 2 && !wsOk && !quitting) { pollMode = true; pollLoop(); return; }
    }
    if (quitting) { $("dot").className = "dot"; $("statusText").textContent = "Ohjelma on suljettu. Voit sulkea tämän välilehden."; return; }
    $("dot").className = "dot";
    $("statusText").textContent = S && S.update && S.update.busy ? T("Päivitetään – ohjelma käynnistyy uudelleen…")
      : T("Sovellus ei vastaa – onko se suljettu? Yritetään uudelleen…");
    if (!window.bmmGotState && window.bmmSplash) bmmSplash.set(bmmSplash.texts[2], true);
    setTimeout(connect, 2000);
  };
}

const HASH = /^#([a-z]+)(?::([a-z-]+))?$/.exec(location.hash) || [];        // "#välilehti" tai "#välilehti:osio" (ilmoituksen napautus)
const TAB_MOVED = {laitteet: "seuranta", kaverit: "seuranta"};               // poistuneet välilehdet (vanhat linkit ja ilmoitukset)
let TAB = TAB_MOVED[HASH[1]] || (HASH[1] && document.querySelector(`#tabs button[data-tab="${HASH[1]}"]`) ? HASH[1] : "seuranta");
// Välilehtien piilotus (Ohjelma → Ulkoasu). Linkki piilotetulle välilehdelle näyttää sen tilapäisesti.
let tabTemp = null;
function hiddenTabs() { return new Set((S && S.config && S.config.hidden_tabs) || []); }
function applyHiddenTabs() {
  const hid = hiddenTabs(), nav = $("tabs");
  let groupVis = false; const seps = [];
  for (const el of nav.children) {
    if (el.matches("button[data-tab]")) {
      const v = !hid.has(el.dataset.tab) || el.dataset.tab === tabTemp;
      el.style.display = v ? "" : "none";
      if (v) { groupVis = true; seps.forEach(s => { if (s.pending) { s.el.style.display = ""; s.pending = false; } }); }
    } else if (el.classList.contains("tabsep")) {
      el.style.display = "none";
      if (groupVis) seps.push({el, pending: true});
      groupVis = false;
    }
  }
  $("tabHiddenHint").style.display = hid.size ? "" : "none";
}
function firstVisibleTab() {
  const hid = hiddenTabs();
  const b = [...document.querySelectorAll("#tabs button[data-tab]")].find(x => !hid.has(x.dataset.tab));
  return b ? b.dataset.tab : "asetukset";
}
function fillTabPick() {
  const hid = hiddenTabs(); let h = "";
  for (const el of $("tabs").children) {
    if (el.classList.contains("tabsep")) h += '<span class="tpsep" aria-hidden="true"></span>';
    else if (el.matches("button[data-tab]")) {
      const id = el.dataset.tab, name = esc(el.firstChild.textContent.trim());
      h += id === "asetukset"
        ? `<label class="locked"><input type="checkbox" checked disabled> ${name} <span class="muted">(${esc(T("aina näkyvissä"))})</span></label>`
        : `<label><input type="checkbox" data-tp="${id}"${hid.has(id) ? "" : " checked"}> ${name}</label>`;
    }
  }
  if ($("tabPick").dataset.h !== h) { $("tabPick").innerHTML = h; $("tabPick").dataset.h = h; }
}
$("tabPick").addEventListener("change", async e => {
  const cb = e.target.closest("input[data-tp]"); if (!cb) return;
  const hidden = [...$("tabPick").querySelectorAll("input[data-tp]")].filter(x => !x.checked).map(x => x.dataset.tp);
  $("tabPickErr").textContent = "";
  const j = await saveCfg({hidden_tabs: hidden});
  if (!j.ok) { $("tabPickErr").textContent = j.error; return; }
  S.config = j.config; applyHiddenTabs(); fillTabPick();
});
// Valikko siirretään bodyn alle: iPadin Safarissa vierittyvän välilehtirivin (overflow + -webkit-overflow-scrolling)
// sisällä oleva position: fixed -elementti leikkautuu rivin korkeuteen eikä näy.
document.body.appendChild($("tabMenu"));
let tabMenuAt = 0, tabMenuW = window.innerWidth;
function tabMenu(open, kbd) {
  const m = $("tabMenu"), b = $("tabMenuBtn");
  m.hidden = !open; b.setAttribute("aria-expanded", open ? "true" : "false");
  if (open) {        // välilehtirivi vierittyy (overflow) → valikko kiinteänä näkymän koordinaateissa
    tabMenuAt = Date.now();
    const r = b.getBoundingClientRect();
    m.style.top = Math.round(r.bottom + 4) + "px"; m.style.right = Math.max(8, Math.round(window.innerWidth - r.right)) + "px";
    if (kbd) m.querySelector("button").focus();   // kosketuksella ei kohdistusta (iOS vierittäisi riviä ja sulkisi valikon)
  }
}
$("tabMenuBtn").onclick = e => { e.stopPropagation(); tabMenu($("tabMenu").hidden, e.detail === 0); };
window.addEventListener("resize", () => { if (window.innerWidth !== tabMenuW) { tabMenuW = window.innerWidth; tabMenu(false); } });
$("tabs").addEventListener("scroll", () => { if (Date.now() - tabMenuAt > 500) tabMenu(false); });
$("tabMenuTabs").onclick = () => { tabMenu(false); showTab("asetukset"); unfold("cfg-look"); };
document.addEventListener("click", e => { if (!$("tabMenu").hidden && !e.target.closest("#tabMenu")) tabMenu(false); });
$("tabMenu").addEventListener("keydown", e => {
  const items = [...$("tabMenu").querySelectorAll("button")], i = items.indexOf(document.activeElement);
  if (e.key === "Escape") { tabMenu(false); $("tabMenuBtn").focus(); }
  else if (e.key === "ArrowDown") { e.preventDefault(); items[(i + 1) % items.length].focus(); }
  else if (e.key === "ArrowUp") { e.preventDefault(); items[(i - 1 + items.length) % items.length].focus(); }
});
function showTab(tab) {
  tab = TAB_MOVED[tab] || tab;
  // uudelleenpiirto (sama välilehti) piilotetulle välilehdelle → ensimmäinen näkyvä; linkit avaavat piilotetun tilapäisesti
  if (S && hiddenTabs().has(tab) && tab === TAB && tab !== tabTemp) tab = firstVisibleTab();
  tabTemp = S && hiddenTabs().has(tab) ? tab : null;
  TAB = tab;
  if (S) { applyHiddenTabs(); aprsMsgBadge(); }
  document.querySelectorAll("#tabs button").forEach(b => b.classList.toggle("active", b.dataset.tab === tab));
  document.querySelectorAll("main > section, main > .svcgrid, main > .cigrid").forEach(s => { s.style.display = s.dataset.tab === tab ? "" : "none"; });
  if (!S) return;
  if (tab === "asetukset") { fillSettings(); fillTabPick(); if (!LAN_REMOTE) fillLan(); renderPush(); }
  if (tab === "viestit" || tab === "aprs") fillMsg();
  if (tab === "aprs") { fillRx(); fillRf(); fillAis(); fillAdsb(); covShow(); dcShow(); }
  if (tab === "seuranta") { netsShow(); fillBmCfg(); fillWatch(); fillDevices(); }
  if (tab === "lokit") { fillLogCfg(); loadLog(); }
  if (tab === "hf") hfShow();
  if (tab === "hf" || tab === "valvonta" || tab === "asetukset") { sdrAtDraw(); sdrPeek(); }
  if (tab === "winlink") { fillWinlink(); renderWinlink(); }
  if (tab === "valvonta") { updateAlertBadge(); valvStart(); }
  if (tab === "tilastot") loadStats();
  if (tab === "palvelut") { fillServices(); tripFill(); }
  if (tab === "satelliitit") satPoll();
  if (tab === "radiosaa") propShow();
  if (tab === "aktivoinnit") { fillAct(); actMarkSeen(); renderAct(); }
  if (tab === "tyokalut") toolsShow();
  if (tab === "checkin") { fillCheckinForm(); renderCheckin(); }
}
$("tabs").addEventListener("click", e => { const b = e.target.closest("button[data-tab]"); if (b) showTab(b.dataset.tab); });

// Osioiden pienentäminen otsikoiksi. Tila muistetaan tässä selaimessa.
const FOLD_KEY = "bmm.folded";
let folded = new Set();
try { folded = new Set(JSON.parse(localStorage.getItem(FOLD_KEY) || "[]")); } catch (e) { folded = new Set(); }
const FOLD_SEEN_KEY = "bmm.foldSeen";
let foldSeen = new Set();
try { foldSeen = new Set(JSON.parse(localStorage.getItem(FOLD_SEEN_KEY) || "[]")); } catch (e) { foldSeen = new Set(); }
function foldId(sec) {
  if (sec.dataset.fold) return sec.dataset.fold;
  const host = sec.closest("[data-tab]");
  const tab = host ? host.dataset.tab : "x";
  const key = sec.dataset.svc || sec.id;
  if (key) return tab + ":" + key;
  const all = [...document.querySelectorAll("main section")].filter(x => { const h = x.closest("[data-tab]"); return h && h.dataset.tab === tab; });
  return tab + ":" + all.indexOf(sec);
}
// "Uutta"-merkit: luettu vasta, kun osio on auki ja näkyvissä (oikea välilehti, osio ja sen yläosiot avattuina).
function secOpen(key) {
  const sec = document.querySelector(`section[data-fold="${key}"]`);
  if (!sec || TAB !== sec.dataset.tab) return false;
  for (let e = sec; e; e = e.parentElement && e.parentElement.closest("section")) if (e.classList.contains("folded")) return false;
  return true;
}
function secNew(key, n) {             // suljetun osion otsikkoon "· N uutta"
  const sec = document.querySelector(`section[data-fold="${key}"]`); if (!sec) return;
  const h = sec.querySelector(":scope > h2"); if (!h) return;
  let b = h.querySelector(":scope > .newcount");
  if (!b) {
    b = document.createElement("span"); b.className = "newcount";
    const after = h.querySelector(":scope > .count");
    if (after) after.after(b); else h.insertBefore(b, h.querySelector(":scope > label, :scope > span:not(.fold)") || null);
  }
  const t = n ? T("{n} uutta", {n}) : "";
  if (b.textContent !== t) { b.textContent = t; b.style.display = n ? "" : "none"; }
}
function setFold(sec, on, save = true) {
  sec.classList.toggle("folded", on);
  if (!on && S) setTimeout(() => { safe(aprsMsgBadge); safe(wlBadge); safe(updateAlertBadge); safe(renderAct); safe(awCheck); safe(ctSessions); safe(cdPreview); }, 0);
  const b = sec.querySelector(":scope > h2 > .fold");
  if (b) { b.setAttribute("aria-expanded", on ? "false" : "true"); b.title = on ? T("Avaa osio") : T("Pienennä osio otsikoksi"); }
  if (save) rememberFold(sec.dataset.foldId, on);
}
function rememberFold(id, on) {
  if (on) folded.add(id); else folded.delete(id);
  try { localStorage.setItem(FOLD_KEY, JSON.stringify([...folded])); } catch (e) { /* ei tallennusta */ }
}
function setDevFold(card, on) {   // laitekortti: näkyviin jää kaksi ylintä riviä
  card.classList.toggle("folded", on);
  const b = card.querySelector(".fold");
  b.setAttribute("aria-expanded", on ? "false" : "true"); b.title = on ? T("Avaa osio") : T("Pienennä osio otsikoksi");
  rememberFold(card.dataset.fk, on);
  $("devCards").dataset.html = "";   // seuraava piirto tehdään uudella tilalla
}
document.querySelectorAll("main section").forEach(sec => {
  const h = sec.querySelector(":scope > h2");
  if (!h) return;
  sec.dataset.foldId = foldId(sec);
  if (sec.classList.contains("setgroup")) return;     // asetusryhmä: valitaan sivuvalikosta, ei pienennetä
  const b = document.createElement("button");
  b.type = "button"; b.className = "fold"; b.textContent = "▼";
  h.prepend(b);
  h.addEventListener("click", e => {
    const t = e.target.closest("input, select, textarea, label, a, button");
    if (t && t !== b) return;          // otsikon omat valinnat ja kytkimet toimivat normaalisti
    setFold(sec, !sec.classList.contains("folded"));
  });
  let on = folded.has(sec.dataset.foldId);
  if (sec.dataset.foldDefault === "closed" && !foldSeen.has(sec.dataset.foldId)) {   // ensimmäisellä kerralla pienennettynä
    on = true; foldSeen.add(sec.dataset.foldId); rememberFold(sec.dataset.foldId, true);
    try { localStorage.setItem(FOLD_SEEN_KEY, JSON.stringify([...foldSeen])); } catch (e) { /* ei tallennusta */ }
  }
  setFold(sec, on, false);
});
function foldTab(on) {
  document.querySelectorAll("main section").forEach(sec => {
    const host = sec.closest("[data-tab]");
    if (host && host.dataset.tab === TAB && sec.querySelector(":scope > h2 > .fold")) setFold(sec, on);
  });
  if (TAB === "seuranta") document.querySelectorAll("#devCards .devcard").forEach(c => setDevFold(c, on));
}
$("btnCmdSave").onclick = async () => {   // sama tallennus kuin yläosassa, tulos näytetään tässäkin
  $("cmdErr").textContent = "";
  await $("btnMsgSave").onclick();
  $("cmdErr").innerHTML = $("msgErr").innerHTML;
};
$("foldOpen").onclick = () => { tabMenu(false); foldTab(false); };
$("foldClose").onclick = () => { tabMenu(false); foldTab(true); };
// Vieritys kohteeseen; toisen kerran, jos sivu kasvoi välilehden tietojen latautuessa eikä käyttäjä ole itse vierittänyt
let userScroll = 0;
["wheel", "touchmove", "keydown"].forEach(e => addEventListener(e, () => { userScroll = Date.now(); }, {passive: true}));
function goTo(el, block) {
  const t = Date.now(), go = () => el.scrollIntoView({behavior: "smooth", block});
  go();
  setTimeout(() => { const r = el.getBoundingClientRect(); if (el.isConnected && userScroll < t && (r.bottom < 80 || r.top > innerHeight - 80)) go(); }, 1200);
}
function unfold(id) {     // avaa osio ja sen ympäröivät osiot (esim. Asetukset → alaosio) ja vieritä näkyviin
  id = SG_ALIAS[id] || id;
  let s = document.querySelector(`main section[data-fold="${id}"]`);
  let target = s;
  const sg = !s && document.querySelector(`.setgroup[data-sg="${id}"]`);
  if (sg) { sgShow(sg); target = sg.closest(".setlay"); s = sg.closest("main section"); }
  else if (s && s.classList.contains("setgroup")) { sgShow(s); s = s.parentElement && s.parentElement.closest("main section"); }
  while (s) { if (s.classList.contains("folded")) setFold(s, false); s = s.parentElement && s.parentElement.closest("main section"); }
  if (target) setTimeout(() => goTo(target, "start"), 50);
}
$("btnSave").onclick = async () => {
  $("saveErr").textContent = "";
  const r = await fetch("/api/config", {method: "POST", headers: {"Content-Type": "application/json"},
    body: JSON.stringify({talkgroups: $("tgInput").value, data_filter: $("dataFilter").value,
                          min_duration: $("minDur").value, log_csv: $("logCsv").checked})});
  const j = await r.json();
  if (!j.ok) $("saveErr").textContent = j.error; else $("saveErr").innerHTML = '<span class="ok">Tallennettu</span>';
};
$("btnAddFeed").onclick = () => $("feedRows").append(feedRow({enabled: true}));
$("btnMsgSave").onclick = async () => {
  $("msgErr").textContent = "";
  let j;
  try {
    const r = await fetch("/api/config", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({messaging: collectMsg()})});
    j = await r.json();
  } catch (e) { $("msgErr").textContent = String(e); return; }
  if (!j.ok) $("msgErr").textContent = j.error; else { $("msgErr").innerHTML = '<span class="ok">Tallennettu</span>'; if (j.config) S.config = j.config; fillMsg(); }
};
$("mEnabled").onchange = async () => {   // kytkin tallentaa heti, kuten Palvelut-välilehdellä
  const on = $("mEnabled").checked;
  $("mEnabledTxt").textContent = T(on ? "Päällä" : "Pois");
  const r = await fetch("/api/config", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({messaging: collectMsg()})});
  const j = await r.json();
  if (!j.ok) { $("mEnabled").checked = !on; $("mEnabledTxt").textContent = T(!on ? "Päällä" : "Pois"); unfold("aprs-g-conn"); $("aprsErr").textContent = j.error; }
  else { $("aprsErr").textContent = ""; if (j.config) S.config = j.config; render(); }
};
