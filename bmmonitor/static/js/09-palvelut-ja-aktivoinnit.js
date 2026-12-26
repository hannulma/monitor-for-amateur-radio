// ---------------- palvelut ----------------
// mittayksiköt: asetukset ja palvelimen arvot ovat kilometreinä, näyttö valitussa yksikössä
const KM_PER_MI = 1.609344;
const IMPERIAL = () => !!(S && S.config && S.config.units === "imperial");
function D(km, dp = 0) {
  if (km == null || km === "" || isNaN(km)) return "";
  const v = IMPERIAL() ? Number(km) / KM_PER_MI : Number(km);
  return `${v.toLocaleString(LOC(), {minimumFractionDigits: dp, maximumFractionDigits: dp})} ${IMPERIAL() ? "mi" : "km"}`;
}
function SPD(kms) { return `${dec((IMPERIAL() ? kms / KM_PER_MI : kms).toFixed(2))} ${IMPERIAL() ? "mi/s" : "km/s"}`; }
function unitLabels() { document.querySelectorAll(".ukm").forEach(e => { e.textContent = IMPERIAL() ? "mi" : "km"; }); }
const SVC = ["lightning", "warnings", "space", "aurora", "radiation", "traffic", "satellites"];
function svcSec(n) { return document.querySelector(`.svc[data-svc="${n}"]`); }
function fillServices() {
  const c = S.config.services, st = S.services;
  $("locText").value = c.location.label || (c.location.lat != null ? c.location.lat + ", " + c.location.lon : "");
  const tSec = svcSec("traffic");
  tSec.querySelector("[data-provs]").innerHTML = st.provinces.map(p => `<label><input type="checkbox" value="${esc(p)}">${esc(p)}</label>`).join("");
  tSec.querySelector("[data-types]").innerHTML = Object.entries(st.traffic_types).map(([k, v]) => `<label><input type="checkbox" value="${k}">${esc(v)}</label>`).join("");
  unitLabels();
  const mc = svcSec("warnings").querySelector("[data-macountry]");
  mc.innerHTML = `<option value="">${esc(T("– valitse –"))}</option>` + Object.entries(st.ma_countries || {}).map(([k, v]) => `<option value="${esc(k)}">${esc(v)}</option>`).join("");
  SVC.forEach(n => {
    const sec = svcSec(n), cfg = c[n];
    if (cfg.source) sec.dataset.source = cfg.source;
    const en = sec.querySelector(`[data-en]`); en.checked = !!cfg.enabled;
    sec.querySelectorAll("[data-k]").forEach(el => {
      const k = el.dataset.k; let v = cfg[k];
      if (k === "center") v = cfg.center ? cfg.center.label : "";
      if (k === "roads") v = (v || []).join(" ");
      if (k === "areas") v = (v || []).join("; ");
      if (el.dataset.unit === "km") { el.dataset.km = v ?? ""; if (v != null && v !== "" && IMPERIAL()) v = Math.round(v / KM_PER_MI * 10) / 10; }
      if (el.type === "checkbox") el.checked = !!v; else el.value = v ?? "";
      if (el.dataset.unit === "km") el.dataset.shown = el.value;
    });
    if (n === "traffic") {
      sec.querySelectorAll("[data-provs] input").forEach(i => i.checked = (cfg.provinces || []).includes(i.value));
      sec.querySelectorAll("[data-types] input").forEach(i => i.checked = (cfg.types || []).includes(i.value));
    }
    sec.querySelector("[data-err]").textContent = "";
  });
  loadMaAreas();
  renderServices();
}
// lähteen vaihto näyttää lähteen omat kentät; MeteoAlarmissa haetaan maan alueet valintalistaan
document.querySelectorAll("[data-src]").forEach(sel => sel.addEventListener("change", () => {
  svcSec(sel.dataset.src).dataset.source = sel.value;
  if (sel.dataset.src === "warnings") loadMaAreas();
}));
svcSec("warnings").querySelector("[data-macountry]").addEventListener("change", loadMaAreas);
let maAreasFor = null;
async function loadMaAreas() {
  const sec = svcSec("warnings"), country = sec.querySelector("[data-macountry]").value, hint = sec.querySelector("[data-maareahint]");
  if (sec.dataset.source !== "meteoalarm" || !country) { hint.textContent = ""; return; }
  if (maAreasFor === country) return;
  maAreasFor = country; hint.textContent = T("Haetaan alueita…");
  try {
    const j = await (await fetch("/api/services/meteoalarm_areas?country=" + encodeURIComponent(country))).json();
    if (!j.ok) { hint.textContent = j.error; maAreasFor = null; return; }
    $("maAreaList").innerHTML = j.areas.map(a => `<option value="${esc(a.name)}">${esc(a.id)}</option>`).join("");
    hint.textContent = T("Oma sijainti riittää. Halutessasi voit valita alueet itse: listalla ovat ne {n} aluetta, joilla on nyt varoituksia; muut voi kirjoittaa nimellä tai EMMA-tunnuksella.", {n: j.areas.length});
  } catch (e) { hint.textContent = String(e); maAreasFor = null; }
}
function collectSvc(n) {
  const sec = svcSec(n), o = {};
  sec.querySelectorAll("[data-k]").forEach(el => {
    let v = el.type === "checkbox" ? el.checked : el.value;
    if (el.dataset.unit === "km" && v !== "") {
      if (v === el.dataset.shown && el.dataset.km !== "") v = Number(el.dataset.km);   // ei muutettu: tarkka arvo talteen
      else if (IMPERIAL()) v = Math.round(Number(String(v).replace(",", ".")) * KM_PER_MI * 10) / 10;
    }
    o[el.dataset.k] = v;
  });
  if (n === "traffic") {
    o.provinces = [...sec.querySelectorAll("[data-provs] input:checked")].map(i => i.value);
    o.types = [...sec.querySelectorAll("[data-types] input:checked")].map(i => i.value);
  }
  return o;
}
async function saveSvc(n, extra) {
  const err = svcSec(n).querySelector("[data-err]");
  const j = await saveCfg({services: {[n]: {...collectSvc(n), ...(extra || {})}}});
  if (j.ok) { S.config = j.config; err.innerHTML = '<span class="ok">Tallennettu</span>'; setTimeout(() => err.textContent = "", 2500); }
  else err.textContent = j.error;
  return j;
}
document.querySelectorAll("[data-save]").forEach(b => b.onclick = () => saveSvc(b.dataset.save));
// satelliittien hälytysvalinnat: kello taulukossa ja valintaruudut listassa
function toggleSatAlert(norad, on) {
  const set = new Set(S.config.services.satellites.alert_sats || []);
  if (on) set.add(norad); else set.delete(norad);
  return saveSvc("satellites", {alert_sats: [...set]});
}
svcSec("satellites").addEventListener("click", e => {
  const b = e.target.closest("[data-bell]"); if (!b) return;
  const n = Number(b.dataset.bell); toggleSatAlert(n, !(S.config.services.satellites.alert_sats || []).includes(n)).then(renderServices);
});
svcSec("satellites").addEventListener("change", e => {
  const cb = e.target.closest("[data-bellcb]"); if (!cb) return;
  toggleSatAlert(Number(cb.dataset.bellcb), cb.checked).then(renderServices);
});
document.querySelectorAll("[data-en]").forEach(cb => cb.onchange = async () => {
  const n = cb.dataset.en, j = await saveSvc(n, {enabled: cb.checked});
  if (!j.ok) cb.checked = !cb.checked;
  renderServices();
});
$("btnLocSave").onclick = async () => {
  const j = await saveCfg({services: {location: {text: $("locText").value}}});
  $("locErr").innerHTML = j.ok ? '<span class="ok">Tallennettu</span>' : esc(j.error);
  if (j.ok) { S.config = j.config; }
};
$("btnLocGeo").onclick = () => {
  if (!navigator.geolocation) { $("locErr").textContent = "Selain ei tue sijaintia"; return; }
  $("locErr").textContent = "Haetaan sijaintia…";
  navigator.geolocation.getCurrentPosition(async pos => {
    const lat = pos.coords.latitude.toFixed(5), lon = pos.coords.longitude.toFixed(5);
    $("locText").value = lat + ", " + lon;
    const j = await saveCfg({services: {location: {text: lat + ", " + lon}}});
    $("locErr").innerHTML = j.ok ? '<span class="ok">Sijainti tallennettu</span>' : esc(j.error);
    if (j.ok) S.config = j.config;
  }, e => { $("locErr").textContent = T("Sijaintia ei saatu: {e}", {e: e.message}); }, {timeout: 15000});
};
const openDetails = new Set();
document.addEventListener("toggle", e => { const d = e.target; if (d.dataset && d.dataset.did) { d.open ? openDetails.add(d.dataset.did) : openDetails.delete(d.dataset.did); } }, true);
const COLORFI = {yellow: "Keltainen", orange: "Oranssi", red: "Punainen"};
function renderServices() {
  if (!S || !S.services) return;
  const c = S.config.services, st = S.services, L = st.location;
  $("locShow").innerHTML = L.lat != null ? `<b>${L.lat.toFixed(4)}, ${L.lon.toFixed(4)}</b> · lokaattori <b>${esc(L.locator)}</b>` : '<span class="warn">Sijaintia ei ole asetettu</span>';
  SVC.forEach(n => {
    const sec = svcSec(n), on = !!c[n].enabled, s = st[n] || {};
    sec.classList.toggle("off", !on);
    sec.querySelector(".swtxt").textContent = on ? "Päällä" : "Pois";
    if (document.activeElement !== sec.querySelector("[data-en]")) sec.querySelector("[data-en]").checked = on;
    sec.querySelector(".tcenter") && (sec.querySelector(".tcenter").style.opacity = c.traffic.use_location ? .45 : 1);
    sec.querySelector("[data-st]").innerHTML = !on ? "Pois päältä." :
      (s.error ? `<span class="bad">${esc(s.error)}</span>` : s.checked ? esc(T("Tarkistettu {ago}", {ago: ago(s.checked)})) : "Ensimmäinen tarkistus käynnissä…") +
      (s.last_event ? esc(T(" · viimeisin hälytys {ago}", {ago: ago(s.last_event)})) : "") + (s.note ? `<div class="warn">${esc(s.note)}</div>` : "");
    let v = "";
    if (n === "lightning" && on) {
      const near = s.nearest;
      v = `<div class="tiles" style="padding:10px 0 0"><div class="tile"><div class="lbl">${esc(T("Iskuja 60 min / {r}", {r: D(c.lightning.radius_km)}))}</div><div class="val">${esc(s.count_60min ?? "–")}</div></div>
        <div class="tile"><div class="lbl">Lähin isku</div><div class="val">${near ? esc(D(near.km)) : "–"}</div><div class="muted">${near ? esc(near.dir) + " · " + ago(near.time) : ""}</div></div></div>` +
        ((s.strikes || []).length ? `<table style="margin-top:8px"><tbody>${s.strikes.slice(0, 6).map(x => `<tr><td>${fmtTime(x.time)}</td><td class="num">${esc(D(x.km))}</td><td>${esc(x.dir)}</td><td class="muted">${x.ground ? "maasalama" : "pilvisalama"}</td></tr>`).join("")}</tbody></table>` : "");
    }
    if (n === "warnings" && on) {
      const it = s.items || [];
      v = it.length ? `<div class="muted" style="margin-top:8px">Klikkaa nähdäksesi tarkemmin</div><table><tbody>${it.map(w => `<tr><td style="vertical-align:top"><span class="wcol ${esc(w.color)}">${COLORFI[w.color] || esc(w.color)}</span></td>
        <td class="wrap"><details${openDetails.has(w.id) ? " open" : ""} data-did="${esc(w.id)}"><summary style="cursor:pointer"><b>${esc(w.short || w.headline)}</b></summary>
        <div style="margin-top:4px">${esc(w.description)}</div><div class="muted">${esc(w.headline)}</div></details></td></tr>`).join("")}</tbody></table>`
        : (s.checked ? '<div class="muted" style="margin-top:8px">Ei voimassa olevia varoituksia sijainnissasi.</div>' : "");
    }
    if (n === "space" && on) {
      const kp = s.kp, thr = c.space.kp_threshold;
      v = `<div class="tiles" style="padding:10px 0 0"><div class="tile"><div class="lbl">Kp nyt</div><div class="bigkp ${kp >= thr ? "warn" : ""}">${kp != null ? dec(kp.toFixed(1)) : "–"}</div><div class="muted">${kp >= 5 ? "myrsky" : kp >= 4 ? "levoton" : kp != null ? "rauhallinen" : ""}</div></div>
        <div class="tile"><div class="lbl">Suurin 6 h</div><div class="val">${s.kp_max6h != null ? dec(s.kp_max6h.toFixed(1)) : "–"}</div></div></div>` +
        ((s.recent || []).length ? `<div class="muted" style="margin-top:10px">${esc(T("NOAA:n viimeisimmät ilmoitukset (Kp-raja {thr} tai purkaukset)", {thr}))}</div><table><tbody>${s.recent.slice(0, 5).map(x => `<tr><td>${fmtShort(x.time)}</td><td class="wrap">${esc(x.title)}</td></tr>`).join("")}</tbody></table>` : "");
    }
    if (n === "aurora" && on && s.source === "noaa" && s.prob != null) {
      const thr = c.aurora.min_prob, lvlTxt = ["rauhallista", "mahdollisia", "todennäköisiä", "voimakkaita"][s.level || 0];
      v = `<div class="tiles" style="padding:10px 0 0">
        <div class="tile"><div class="lbl">${esc(T("Todennäköisyys {r} säteellä", {r: D(s.radius)}))}</div><div class="val ${s.level ? "warn" : ""}">${esc(s.prob)} %</div><div class="muted">${esc(T(lvlTxt))}</div></div>
        <div class="tile"><div class="lbl">Suoraan yläpuolella</div><div class="val">${esc(s.prob_here)} %</div><div class="muted">${s.forecast_time ? esc(T("ennuste klo {t}", {t: fmtTime(s.forecast_time)})) : ""}</div></div>
        <div class="tile"><div class="lbl">Pimeys</div><div class="val">${s.dark ? "pimeää" : "valoisaa"}</div><div class="muted">${esc(T("aurinko {s}°", {s: dec(String(s.sun))}))}</div></div>
        <div class="tile"><div class="lbl">Pilvisyys</div><div class="val">${s.clouds != null ? Math.round(s.clouds) + "/8" : "–"}</div><div class="muted">${esc(s.clouds != null ? (s.cloud_station || "") : "")}</div></div></div>
        <div class="muted" style="margin-top:4px">${esc(T("NOAA SWPC OVATION. Raja {thr} %.", {thr}))}</div>`;
    }
    if (n === "aurora" && on && s.source !== "noaa" && s.nearest) {
      const thr = c.aurora.threshold_nt, lvlTxt = ["rauhallista", "mahdollisia", "todennäköisiä", "voimakkaita"][s.level || 0];
      const mx = Math.max(thr * 2, ...(s.stations || []).map(x => x.range));
      v = `<div class="tiles" style="padding:10px 0 0">
        <div class="tile"><div class="lbl">${esc(s.nearest.name)} (${esc(D(s.nearest.km))})</div><div class="val ${s.level ? "warn" : ""}">${esc(s.nearest.range)} nT/h</div><div class="muted">${lvlTxt}</div></div>
        <div class="tile"><div class="lbl">Pimeys</div><div class="val">${s.dark ? "pimeää" : "valoisaa"}</div><div class="muted">${esc(T("aurinko {s}°", {s: dec(String(s.sun))}))}</div></div>
        <div class="tile"><div class="lbl">Pilvisyys</div><div class="val">${s.clouds != null ? Math.round(s.clouds) + "/8" : "–"}</div><div class="muted">${esc(s.cloud_station || "")}</div></div></div>
        <table style="margin-top:8px"><tbody>${(s.stations || []).map(x => `<tr><td>${esc(x.name)}</td><td class="num">${esc(x.range)} nT/h</td>
        <td style="width:45%"><div class="hbar"><div style="width:${Math.min(100, x.range / mx * 100).toFixed(1)}%"></div></div></td></tr>`).join("")}</tbody></table>
        <div class="muted" style="margin-top:4px">${esc(T("Asemat pohjoisesta etelään. Raja {thr} nT/h.", {thr}))}</div>`;
    }
    if (n === "radiation" && on && (s.fin_max || s.median != null)) {
      const f = x => dec(x.toFixed(3)), thr = c.radiation.threshold, sc = s.source === "safecast";
      v = `<div class="tiles" style="padding:10px 0 0">
        ${s.nearest ? `<div class="tile"><div class="lbl">${esc(T("Lähin: {name} ({km})", {name: s.nearest.name, km: D(s.nearest.km)}))}</div><div class="val ${s.nearest.dr >= thr ? "bad" : ""}">${f(s.nearest.dr)}</div><div class="muted">µSv/h</div></div>` : ""}
        ${s.area_max ? `<div class="tile"><div class="lbl">${esc(c.radiation.radius_km ? T("Korkein {r} säteellä ({n} asemaa)", {r: D(c.radiation.radius_km), n: s.count}) : T("Korkein Suomessa ({n} asemaa)", {n: s.count}))}</div><div class="val ${s.area_max.dr >= thr ? "bad" : ""}">${f(s.area_max.dr)}</div><div class="muted">${esc(s.area_max.name)}</div></div>` : ""}
        ${sc ? `<div class="tile"><div class="lbl">${esc(T("Mediaani ({n} asemaa)", {n: s.count}))}</div><div class="val ${s.median >= thr ? "bad" : ""}">${f(s.median)}</div><div class="muted">${esc(T("hälytys perustuu tähän"))}</div></div>`
          : `<div class="tile"><div class="lbl">Korkein koko Suomessa</div><div class="val">${f(s.fin_max.dr)}</div><div class="muted">${esc(s.fin_max.name)}</div></div>`}</div>
        <table class="radtab"><tbody>${(s.stations || []).map(x => `<tr${x.dr >= thr ? ' class="over"' : ""}><td>${esc(x.name)}</td><td class="num muted">${x.km != null ? esc(D(x.km)) : ""}</td>
          <td class="num">${esc(f(x.dr))}</td><td class="bar"><div class="hbar"><div style="width:${Math.min(100, x.dr / thr * 100).toFixed(1)}%"></div></div></td></tr>`).join("")}</tbody></table>
        <div class="muted" style="margin-top:4px">${esc(T("µSv/h. Pylvään täysi pituus = hälytysraja {thr} µSv/h.", {thr: f(thr)}))}${sc ? ` ${esc(T("Lähde: Safecast (CC0), cpm muunnettu kertoimella 334 cpm = 1 µSv/h."))} <a href="https://map.safecast.org/" target="_blank" rel="noopener">map.safecast.org</a>` : ""}</div>`;
    }
    if (n === "satellites" && on && s.passes) {
      const al = new Set(c.satellites.alert_sats || []), ps = s.passes;
      const DIR = DIRS8();
      const dir = az => DIR[Math.floor(((az + 22.5) % 360) / 45)];
      const mins = p => Math.max(1, Math.round((p.los - p.aos) / 60)), tNow = Date.now() / 1000;
      const hm = ts => new Date(ts * 1000).toLocaleTimeString(LOC(), {hour: "2-digit", minute: "2-digit"});
      const day = ts => { const d = new Date(ts * 1000), t = new Date(); return d.toDateString() === t.toDateString() ? "" : d.toLocaleDateString(LOC(), {weekday: "short"}) + " "; };
      v = (ps.length ? `<div class="scroll" style="max-height:420px;margin-top:8px"><table class="sattab"><thead><tr><th></th><th>Satelliitti</th><th>Nousu</th><th>Korkein</th><th>Lasku</th><th class="num">Kesto</th><th>Taajuudet</th></tr></thead><tbody>
        ${ps.map(p => `<tr class="${p.aos <= tNow ? "now" : ""}"><td><button class="bell${al.has(p.norad) ? " on" : ""}" data-bell="${esc(p.norad)}" title="${esc(T(al.has(p.norad) ? "Hälytys päällä – klikkaa pois" : "Hälytä tämän satelliitin ylilennoista"))}">🔔</button></td>
          <td><b>${esc(p.name)}</b>${p.visible ? ` <span class="vis" title="${esc(T("Näkyy taivaalla klo {a}–{b}", {a: hm(p.visible.start), b: hm(p.visible.end)}))}">👁 ${esc(hm(p.visible.start))}–${esc(hm(p.visible.end))}</span>` : ""}</td>
          <td>${p.aos <= tNow ? `<span class="ok">${esc(T("nyt"))}</span>` : esc(day(p.aos) + hm(p.aos))} <span class="muted">${esc(dir(p.aos_az))}</span></td>
          <td><b>${esc(p.max_el)}°</b> <span class="muted">${esc(dir(p.tca_az))} ${esc(hm(p.tca))}</span></td>
          <td>${esc(hm(p.los))} <span class="muted">${esc(dir(p.los_az))}</span></td>
          <td class="num">${esc(mins(p))} min</td><td class="muted wrap">${esc((p.freqs || []).join(" · "))}</td></tr>`).join("")}</tbody></table></div>`
        : (s.checked ? `<div class="muted" style="margin-top:8px">${esc(T("Ei ylilentoja seuraavan vuorokauden aikana valituilla rajoilla."))}</div>` : ""))
        + (s.sat_list && s.sat_list.length ? `<details class="satsel" style="margin-top:10px"><summary>${esc(T("Satelliitit ({n}) – valitse hälytettävät", {n: s.sat_list.length}))}</summary><div class="satgrid">
        ${s.sat_list.map(x => `<label title="${esc((x.freqs || []).join(" · "))}"><input type="checkbox" data-bellcb="${esc(x.norad)}" ${al.has(x.norad) ? "checked" : ""}> ${esc(x.name)}</label>`).join("")}</div></details>` : "")
        + (s.data_time ? `<div class="muted" style="margin-top:6px">${esc(T("Ratatiedot päivitetty {t}. Ajat ovat ennusteita (tarkkuus noin 10 s).", {t: fmtShort(s.data_time)}))}</div>` : "");
    }
    if (n === "traffic" && on) {
      const it = s.items || [];
      v = it.length ? `<div class="muted" style="margin-top:8px">${esc(T("{n} voimassa olevaa tiedotetta valituilla ehdoilla · klikkaa nähdäksesi tarkemmin", {n: s.active}))}</div><div class="scroll" style="max-height:360px"><table><tbody>${it.map(x => `<tr><td class="wrap">
        <details${openDetails.has(x.id) ? " open" : ""} data-did="${esc(x.id)}"><summary style="cursor:pointer"><b>${esc(x.short || x.title)}</b></summary>
        <div style="margin-top:4px">${esc(x.what)}</div><div class="muted">${esc(x.where)}</div>${x.comment ? `<div class="muted">${esc(x.comment)}</div>` : ""}</details></td>
        <td class="muted" style="white-space:nowrap;vertical-align:top">${esc(x.why)}<br>${x.time ? fmtShort(x.time) : ""}</td></tr>`).join("")}</tbody></table></div>`
        : (s.checked ? '<div class="muted" style="margin-top:8px">Ei tiedotteita valituilla ehdoilla.</div>' : "");
    }
    const view = sec.querySelector("[data-view]");
    if (view.dataset.html !== v) { view.innerHTML = v; view.dataset.html = v; }
  });
}

player.onLevel = db => { $("pVu").style.width = Math.max(0, Math.min(100, (db + 60) / 60 * 100)) + "%"; };
player.on(() => { renderPlayer(); render(); renderNets(); });
$("pVol").value = player.volume;
$("pVol").oninput = e => player.setVolume(e.target.value);
$("pChips").addEventListener("click", e => { const b = e.target.closest("[data-leave]"); if (b) player.toggle(Number(b.dataset.leave)); });
setInterval(() => { if (S) render(); }, 1000);   // ei ennen ensimmäistä tilaa
connect();

// ---------------------------------------------------------------------------
// Satelliitit-välilehti: maailmankartta (Natural Earth) ja taivaskartta.
// Paikat ja radat lasketaan palvelimella (/api/satellites/map), sivu piirtää.
// ---------------------------------------------------------------------------
const SAT_COLORS = ["#4fb3ff", "#ffb547", "#3ddc84", "#e879f9", "#ff6b6b", "#2dd4bf", "#a3e635", "#fb923c"];
let satWorld = null, satData = null, satSel = null, satTimer = null, satHit = [];
async function satPoll() {
  clearTimeout(satTimer);
  if (TAB !== "satelliitit") return;
  try {
    if (!satWorld) satWorld = await (await fetchT("/static/world.json", 20000)).json();
    satData = await (await fetchT("/api/satellites/map", 20000)).json();
    drawSatMap(); drawSky();
  } catch (e) {
    $("satNote").textContent = e && e.name === "AbortError" ? T("Ohjelma ei vastannut ajoissa – yritetään uudelleen…") : String(e);
    if (!satData) drawSatMap();
  }
  satTimer = setTimeout(satPoll, 3000);
}
window.addEventListener("resize", () => { if (TAB === "satelliitit") { drawSatMap(); } });
function satColor(i) { return SAT_COLORS[i % SAT_COLORS.length]; }
function hmS(ts) { return new Date(ts * 1000).toLocaleTimeString(LOC(), {hour: "2-digit", minute: "2-digit"}); }
function satWindow(x) {   // nimitagin aikaväli: seuraava ylilento sijaintisi yli
  const p = x.pass; if (!p) return "";
  const now = Date.now() / 1000, d = new Date(p.aos * 1000), t = new Date();
  const day = d.toDateString() === t.toDateString() ? "" : d.toLocaleDateString(LOC(), {weekday: "short"}) + " ";
  return p.aos <= now ? `${T("nyt")}–${hmS(p.los)}` : `${day}${hmS(p.aos)}–${hmS(p.los)}`;
}
// karttanäkymä: keskipiste (pituus, leveys) ja zoom 1–8; kartta jatkuu vaakasuunnassa
const satView = {z: 1, cx: 0, cy: 0, follow: false};
let satPaths = null, satRaf = 0;
function satPathsBuild() {   // maailmankartta Path2D-muotoon (asteina), piirretään muunnoksella
  const land = new Path2D(), bor = new Path2D();
  for (const r of satWorld.land) { for (let i = 0; i < r.length; i += 2) (i ? land.lineTo : land.moveTo).call(land, r[i], r[i + 1]); land.closePath(); }
  for (const r of satWorld.borders) { for (let i = 0; i < r.length; i += 2) (i ? bor.lineTo : bor.moveTo).call(bor, r[i], r[i + 1]); }
  satPaths = {land, bor};
}
function satGeom() {
  const cv = $("satCanvas"), W = cv.clientWidth, fs = cv.closest("section.fs");
  const H = fs ? Math.max(200, cv.parentElement.clientHeight) : Math.round(W / 2);
  const k = (fs ? Math.max(W / 360, H / 180) : W / 360) * satView.z;      // koko ruudulla maailma täyttää myös korkeuden
  const maxCy = Math.max(0, 90 - H / 2 / k);
  satView.cy = Math.max(-maxCy, Math.min(maxCy, satView.cy));
  satView.cx = ((satView.cx + 540) % 360) - 180;
  return {cv, W, H, k, X: lon => W / 2 + (lon - satView.cx) * k, Y: lat => H / 2 - (lat - satView.cy) * k};
}
function satRedraw() { cancelAnimationFrame(satRaf); satRaf = requestAnimationFrame(() => { drawSatMap(); }); }
function drawSatMap() {
  const G = satGeom(), {cv, W, H, k, X, Y} = G, dpr = window.devicePixelRatio || 1;
  if (!W) return;
  const D = satData;
  if (satView.follow && D) { const f = D.sats.find(x => x.norad === satSel); if (f) { satView.cx = f.lon; satView.cy = f.lat; Object.assign(G, satGeom()); } }
  cv.style.height = H + "px"; cv.width = W * dpr; cv.height = H * dpr;
  const g = cv.getContext("2d"); g.setTransform(dpr, 0, 0, dpr, 0, 0);
  const css = getComputedStyle(document.body), col = n => css.getPropertyValue(n).trim();
  const X2 = (lon, off) => W / 2 + (lon + off - satView.cx) * k;
  const offs = [-360, 0, 360].filter(o => X2(180, o) >= 0 && X2(-180, o) <= W);   // näkyvät maailmankopiot
  g.fillStyle = col("--map"); g.fillRect(0, 0, W, H);
  // ruudukko
  const step = satView.z >= 4 ? 10 : 30;
  g.strokeStyle = col("--mapgrid"); g.lineWidth = 1; g.beginPath();
  for (const o of offs) for (let lo = -180; lo < 180; lo += step) { g.moveTo(X2(lo, o), 0); g.lineTo(X2(lo, o), H); }
  for (let la = -90 + step; la < 90; la += step) { g.moveTo(0, Y(la)); g.lineTo(W, Y(la)); }
  g.stroke();
  if (satWorld) {
    if (!satPaths) satPathsBuild();
    for (const o of offs) {
      g.save(); g.setTransform(dpr * k, 0, 0, -dpr * k, dpr * X2(0, o), dpr * Y(0));
      g.fillStyle = col("--land"); g.fill(satPaths.land);
      g.strokeStyle = col("--landline"); g.lineWidth = .6 / k; g.stroke(satPaths.land);
      g.strokeStyle = col("--axis"); g.lineWidth = .5 / k; g.stroke(satPaths.bor);
      g.restore();
    }
  }
  satHit = [];
  $("satCount").textContent = D ? `(${D.sats.length})` : "";
  $("satZoom").textContent = satView.z > 1.01 ? `${dec(satView.z.toFixed(1))}×` : "";
  if (!D) return;
  // polku asteina [lon, lat, …] kaikkiin näkyviin kopioihin, katkaistaan päivämäärärajalla
  const segs = (pts, cb) => { for (const o of offs) { g.beginPath(); let prev = null;
    for (let i = 0; i < pts.length; i += 2) { const lo = pts[i], la = pts[i + 1];
      if (prev === null || Math.abs(lo - prev) > 180) g.moveTo(X2(lo, o), Y(la)); else g.lineTo(X2(lo, o), Y(la)); prev = lo; }
    cb(); } };
  // yö
  { const [dec0, slon] = D.sun, dc = Math.abs(dec0) < .1 ? .1 : dec0, rad = Math.PI / 180;
    g.fillStyle = col("--night");
    for (const o of offs) { g.beginPath();
      for (let lo = -180; lo <= 180; lo += 2) { const la = Math.atan(-Math.cos((lo - slon) * rad) / Math.tan(dc * rad)) / rad; (lo === -180 ? g.moveTo : g.lineTo).call(g, X2(lo, o), Y(la)); }
      if (dc > 0) { g.lineTo(X2(180, o), Y(-90)); g.lineTo(X2(-180, o), Y(-90)); } else { g.lineTo(X2(180, o), Y(90)); g.lineTo(X2(-180, o), Y(90)); }
      g.closePath(); g.fill(); } }
  const loc = D.location;
  D.sats.forEach((x, i) => {
    const c = satColor(i), now = D.time, kk = Math.max(0, Math.round((now - x.track_start) / x.track_step)) * 2;
    g.lineWidth = 1.5; g.setLineDash([3, 4]); g.strokeStyle = c + "88"; segs(x.track.slice(0, kk + 2), () => g.stroke());
    g.setLineDash([]); g.strokeStyle = c; segs(x.track.slice(kk), () => g.stroke());
    const rad = Math.PI / 180, d = x.footprint * rad, f1 = x.lat * rad, l1 = x.lon * rad, ring = [];
    for (let b = 0; b <= 360; b += 4) { const br = b * rad, f2 = Math.asin(Math.sin(f1) * Math.cos(d) + Math.cos(f1) * Math.sin(d) * Math.cos(br));
      const l2 = l1 + Math.atan2(Math.sin(br) * Math.sin(d) * Math.cos(f1), Math.cos(d) - Math.sin(f1) * Math.sin(f2));
      ring.push(((l2 / rad + 540) % 360) - 180, f2 / rad); }
    const inRange = x.el != null && x.el > 0;
    g.lineWidth = inRange ? 2 : 1; g.strokeStyle = c + (inRange ? "" : "99"); segs(ring, () => g.stroke());
    if (inRange) { let wrap = false; for (let j = 2; j < ring.length; j += 2) if (Math.abs(ring[j] - ring[j - 2]) > 180) wrap = true;
      if (!wrap) { g.fillStyle = c + "22"; segs(ring, () => { g.closePath(); g.fill(); }); } }
  });
  const near = lon => { const o = offs.reduce((a, b) => Math.abs(X2(lon, b) - W / 2) < Math.abs(X2(lon, a) - W / 2) ? b : a, offs[0] ?? 0); return X2(lon, o); };
  if (loc) { const px = near(loc[1]), py = Y(loc[0]);
    g.fillStyle = col("--accent"); g.strokeStyle = "#fff"; g.lineWidth = 1.5; g.beginPath(); g.arc(px, py, 4.5, 0, 7); g.fill(); g.stroke(); }
  g.font = "600 12px system-ui, sans-serif"; g.textBaseline = "middle";
  D.sats.forEach((x, i) => {
    const c = satColor(i), px = near(x.lon), py = Y(x.lat), sel = satSel === x.norad;
    if (px < -60 || px > W + 60 || py < -30 || py > H + 30) return;
    g.fillStyle = c; g.strokeStyle = "#fff"; g.lineWidth = sel ? 2.5 : 1.5; g.beginPath(); g.arc(px, py, sel ? 7 : 5.5, 0, 7); g.fill(); g.stroke();
    const win = satWindow(x), txt = win ? `${x.name} · ${win}` : x.name, tw = g.measureText(txt).width + 12;
    let tx = px + 10, ty = py - 14; if (tx + tw > W - 2) tx = px - 10 - tw; if (ty < 10) ty = py + 14;
    g.fillStyle = col("--overlay"); g.strokeStyle = c; g.lineWidth = 1;
    g.beginPath(); g.roundRect ? g.roundRect(tx, ty - 10, tw, 20, 5) : g.rect(tx, ty - 10, tw, 20); g.fill(); g.stroke();
    g.fillStyle = x.pass && x.pass.aos <= D.time ? col("--live") : col("--text"); g.fillText(txt, tx + 6, ty + 1);
    satHit.push({norad: x.norad, x: px, y: py, box: [tx, ty - 10, tw, 20]});
  });
  let note = "";
  if (!D.enabled) note = T("Ota satelliittipalvelu käyttöön Palvelut-välilehdellä.");
  else if (!D.location) note = T("Aseta oma sijainti Palvelut-välilehdellä.");
  else if (!D.sats.length) note = T("Valitse kartalla näytettävät satelliitit Palvelut-välilehdellä hälytettäviksi (🔔).");
  if ($("satNote").textContent !== note) $("satNote").textContent = note;
}
// zoomaus: rulla kursorin kohdalle, raahaus siirtää, nipistys kosketusnäytöllä, tuplaklikkaus lähentää
function satZoomAt(px, py, factor) {
  const {W, H, k} = satGeom();
  const lon = satView.cx + (px - W / 2) / k, lat = satView.cy - (py - H / 2) / k;
  const z = Math.max(1, Math.min(8, satView.z * factor)), k2 = k / satView.z * z;
  satView.z = z; satView.cx = lon - (px - W / 2) / k2; satView.cy = lat + (py - H / 2) / k2;
  satRedraw();
}
{
  const cv = $("satCanvas"), ptrs = new Map(); let drag = null, pinch = null, moved = false;
  cv.addEventListener("wheel", e => { e.preventDefault(); const r = cv.getBoundingClientRect();
    satZoomAt(e.clientX - r.left, e.clientY - r.top, Math.exp(-e.deltaY * (e.deltaMode ? 0.05 : 0.0018))); }, {passive: false});
  cv.addEventListener("pointerdown", e => { cv.setPointerCapture(e.pointerId); ptrs.set(e.pointerId, [e.clientX, e.clientY]); moved = false;
    if (ptrs.size === 1) drag = {x: e.clientX, y: e.clientY, cx: satView.cx, cy: satView.cy};
    if (ptrs.size === 2) { const [a, b] = [...ptrs.values()]; pinch = {d: Math.hypot(a[0] - b[0], a[1] - b[1]), z: satView.z}; drag = null; } });
  cv.addEventListener("pointermove", e => { if (!ptrs.has(e.pointerId)) return; ptrs.set(e.pointerId, [e.clientX, e.clientY]);
    const r = cv.getBoundingClientRect();
    if (pinch && ptrs.size === 2) { const [a, b] = [...ptrs.values()], d = Math.hypot(a[0] - b[0], a[1] - b[1]);
      satZoomAt((a[0] + b[0]) / 2 - r.left, (a[1] + b[1]) / 2 - r.top, (pinch.z * d / pinch.d) / satView.z); moved = true; return; }
    if (drag) { const dx = e.clientX - drag.x, dy = e.clientY - drag.y; if (Math.hypot(dx, dy) > 4) moved = true;
      if (moved) { const {k} = satGeom(); satView.cx = drag.cx - dx / k; satView.cy = drag.cy + dy / k; setFollow(false); satRedraw(); cv.style.cursor = "grabbing"; } } });
  const up = e => { ptrs.delete(e.pointerId); if (ptrs.size < 2) pinch = null; if (!ptrs.size) { drag = null; cv.style.cursor = ""; } };
  cv.addEventListener("pointerup", up); cv.addEventListener("pointercancel", up);
  cv.addEventListener("click", e => {
    if (moved) { moved = false; return; }
    const r = e.target.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top;
    let best = null, bd = 22;
    for (const h of satHit) { const d = Math.hypot(h.x - x, h.y - y);
      const inBox = x >= h.box[0] && x <= h.box[0] + h.box[2] && y >= h.box[1] && y <= h.box[1] + h.box[3];
      if (inBox) { best = h; break; } if (d < bd) { bd = d; best = h; } }
    if (best) { satSel = best.norad; drawSatMap(); drawSky(); }
  });
  cv.addEventListener("dblclick", e => { const r = cv.getBoundingClientRect(); satZoomAt(e.clientX - r.left, e.clientY - r.top, 2); });
}
function setFollow(on) { satView.follow = on; $("satFollow").checked = on; }
$("satPick").onclick = e => {   // Palvelut-välilehdelle satelliittiosioon, avataan jos pienennetty
  e.preventDefault(); e.stopPropagation();
  showTab("palvelut");
  const sec = svcSec("satellites"); if (sec.classList.contains("folded")) setFold(sec, false);
  sec.scrollIntoView({behavior: "smooth", block: "start"});
};
$("satZin").onclick = () => { const {W, H} = satGeom(); satZoomAt(W / 2, H / 2, 1.6); };
$("satZout").onclick = () => { const {W, H} = satGeom(); satZoomAt(W / 2, H / 2, 1 / 1.6); };
$("satWorld").onclick = () => { setFollow(false); Object.assign(satView, {z: 1, cx: 0, cy: 0}); satRedraw(); };
$("satHome").onclick = () => { const L = satData && satData.location; if (!L) return; setFollow(false);
  Object.assign(satView, {z: Math.max(satView.z, 3), cx: L[1], cy: L[0]}); satRedraw(); };
$("satFollow").onchange = e => { satView.follow = e.target.checked; if (satView.follow && satView.z < 2.5) satView.z = 3; satRedraw(); };
function drawSky() {
  const SD = satData, svg = $("skySvg");
  if (!SD || !SD.sats.length) { svg.innerHTML = ""; $("satInfo").innerHTML = ""; return; }
  let x = SD.sats.find(s => s.norad === satSel);
  if (!x) { x = [...SD.sats].sort((a, b) => ((a.pass || {}).aos || 9e12) - ((b.pass || {}).aos || 9e12))[0]; satSel = x.norad; }
  const i = SD.sats.indexOf(x), c = satColor(i), p = x.pass;
  const R = el => (90 - el) / 90 * 100, P = (az, el) => [R(el) * Math.sin(az * Math.PI / 180), -R(el) * Math.cos(az * Math.PI / 180)];
  const DIR = DIRS8().filter((d, i) => i % 2 === 0);
  let h = `<circle r="100" fill="${col("--map")}" stroke="${col("--landline")}"/><circle r="66.7" fill="none" stroke="${col("--line")}"/><circle r="33.3" fill="none" stroke="${col("--line")}"/>
    <line x1="-100" y1="0" x2="100" y2="0" stroke="${col("--line")}"/><line x1="0" y1="-100" x2="0" y2="100" stroke="${col("--line")}"/>
    <text x="0" y="-105" class="skyl">${DIR[0]}</text><text x="109" y="4" class="skyl">${DIR[1]}</text><text x="0" y="114" class="skyl">${DIR[2]}</text><text x="-109" y="4" class="skyl">${DIR[3]}</text>
    <text x="3" y="-62" class="skyd">30°</text><text x="3" y="-29" class="skyd">60°</text>`;
  if (p && p.path && p.path.length) {
    const pts = p.path.map(q => P(q[1], q[2]).map(v => v.toFixed(1)).join(",")).join(" ");
    h += `<polyline points="${pts}" fill="none" stroke="${c}" stroke-width="2.5" stroke-linejoin="round"/>`;
    const a = P(p.aos_az, 0), l = P(p.los_az, 0), t = P(p.tca_az, p.max_el);
    h += `<circle cx="${a[0]}" cy="${a[1]}" r="4" fill="var(--live)"/><circle cx="${l[0]}" cy="${l[1]}" r="4" fill="var(--bad)"/>
      <circle cx="${t[0]}" cy="${t[1]}" r="3" fill="${c}"/>`;
  }
  if (x.el != null && x.el > 0) { const q = P(x.az, x.el); h += `<circle cx="${q[0]}" cy="${q[1]}" r="6" fill="${c}" stroke="#fff" stroke-width="2"/>`; }
  svg.innerHTML = h;
  const dirN = az => DIRS8()[Math.floor(((az + 22.5) % 360) / 45)];
  const rows = [[T("Korkeus"), D(x.alt)], [T("Nopeus"), SPD(x.speed)]];
  if (x.range != null) rows.push([T("Etäisyys"), D(x.range)]);
  if (x.el != null) rows.push([T("Sinusta"), x.el > 0 ? `${x.az}° ${dirN(x.az)}, ${T("korkeus")} ${dec(String(x.el))}°` : T("horisontin alapuolella")]);
  if (p) {
    rows.push([T("Nousu"), `${hmS(p.aos)} ${dirN(p.aos_az)}`], [T("Korkein"), `${p.max_el}° ${dirN(p.tca_az)} ${hmS(p.tca)}`], [T("Lasku"), `${hmS(p.los)} ${dirN(p.los_az)}`]);
    if (p.visible) rows.push([T("Näkyy"), `👁 ${hmS(p.visible.start)}–${hmS(p.visible.end)}`]);
  }
  if ((x.freqs || []).length) rows.push([T("Taajuudet"), x.freqs.join(" · ")]);
  $("satInfo").innerHTML = `<div style="color:${c};font-weight:700;font-size:15px">${esc(x.name)} <span class="muted" style="font-weight:400;font-size:12px">NORAD ${esc(x.norad)}</span></div>
    ${p ? `<div class="muted">${esc(p.aos <= SD.time ? T("Ylilento käynnissä") : T("Seuraava ylilento {d}", {d: satWindow(x)}))}</div>` : `<div class="muted">${esc(T("Ei ylilentoja seuraavan vuorokauden aikana."))}</div>`}
    <div class="kv">${rows.map(r => `<span>${esc(r[0])}</span><span>${esc(r[1])}</span>`).join("")}</div>`;
}

// ---------------------------------------------------------------------------
// Tietoja-rivi ja palaute ylläpidolle
// ---------------------------------------------------------------------------
// ---------------- päivän netit ----------------
let NETS = null, netTimer = null, netFilled = false;
const WEEKDAYS = ["Ma", "Ti", "Ke", "To", "Pe", "La", "Su", "Joka päivä"];
try { $("netFilter").value = localStorage.getItem("bmm.netFilter") || "all"; $("netLimit").value = localStorage.getItem("bmm.netLimit") || "10"; } catch (e) { /* */ }
function netsShow() {
  if (!netFilled) { fillNets(); netFilled = true; }
  netsLoad(); clearInterval(netTimer);
  let tick = 0;   // tila (käynnissä / liikennettä) päivittyy 15 s välein, lista haetaan 2 min välein
  netTimer = setInterval(() => { if (TAB !== "seuranta") return; if (++tick % 8 === 0) netsLoad(); else renderNets(); }, 15000);
}
async function netsLoad(refresh) {
  try { NETS = await (await fetchT("/api/nets" + (refresh ? "?refresh=1" : ""), 30000)).json(); } catch (e) { return; }
  renderNets();
}
function tgWatched(tg) {   // sama tulkinta kuin seurannassa: 244* = 244-alkuiset, 244? = yksi numero perään
  if (tg == null) return false;
  return (S.config.talkgroups || []).some(p => new RegExp("^" + String(p).replace(/[^0-9*?]/g, "").replace(/\*/g, "\\d*").replace(/\?/g, "\\d") + "$").test(String(tg)));
}
function tgActive(tg) { return tg != null && (S.talkgroups || []).some(r => r.tg === tg && r.active); }
function renderNets() {
  if (!NETS || !S) return;
  const t = now(), only = $("netFilter").value === "watched";
  // päättyneet näkyvät vielä tunnin, ettei lista täyty yön aikana pidetyistä neteistä
  const all = NETS.nets.filter(n => (!only || tgWatched(n.tg)) && n.end > t - 3600);
  const lim = Number($("netLimit").value) || 0;
  const list = lim ? all.slice(0, lim) : all;
  $("netCount").textContent = all.length ? (list.length < all.length ? `(${list.length}/${all.length})` : `(${all.length})`) : "";
  $("netEmpty").style.display = list.length ? "none" : "";
  $("netEmpty").textContent = T(S.config.nets && !S.config.nets.enabled ? "Netit eivät ole käytössä." : "Ei nettejä tänään tai huomenna.");
  let day = "", h = "";
  const today = new Date().toDateString();
  list.forEach(n => {
    const d = new Date(n.start * 1000), ds = d.toDateString();
    if (ds !== day) { day = ds; h += `<tr class="netday"><td colspan="5">${esc(ds === today ? T("Tänään") : T("Huomenna"))} · ${esc(d.toLocaleDateString(LOC(), {weekday: "long", day: "numeric", month: "numeric"}))}</td></tr>`; }
    const running = t >= n.start && t < n.end, past = t >= n.end, act = tgActive(n.tg);
    const hm = x => new Date(x * 1000).toLocaleTimeString(LOC(), {hour: "2-digit", minute: "2-digit"});
    const st = running ? (act ? `<span class="st-ok">● ${esc(T("käynnissä – liikennettä"))}</span>` : `<span class="st-ok">${esc(T("käynnissä"))}</span>`)
      : past ? `<span class="muted">${esc(T("päättynyt"))}</span>` : `<span class="muted">${esc(T("alkaa {a}", {a: inTime(n.start - t)}))}</span>`;
    const info = [n.where, n.info].filter(x => x && !/^\s*\d+\s*$/.test(x) && !/^\s*\d*\s*https?:\/\/\S+\s*$/.test(x) && !(n.tg != null && x.trim() === `TG ${n.tg}`)).join(" · ");
    h += `<tr class="netrow${running ? " now" : ""}${past ? " past" : ""}${tgWatched(n.tg) ? " mine" : ""}">
      <td style="white-space:nowrap">${esc(hm(n.start))}–${esc(hm(n.end))}</td>
      <td class="wrap"><span class="nname">${esc(n.name)}</span><div class="muted" style="font-size:12px">${esc(n.source)}${info ? " · " + esc(info.slice(0, 140)) : ""}</div></td>
      <td>${n.tg != null ? `<span class="tg">${n.tg}</span>` : ""}</td><td>${st}</td>
      <td style="white-space:nowrap">${n.tg != null && n.tg > 90 ? (player.isOn(n.tg)
        ? `<button class="netlisten on" data-tg="${n.tg}" title="${esc(T("Lopeta kuuntelu"))}">${ICON_STOP}</button>`
        : `<button class="netlisten" data-tg="${n.tg}" title="${esc(T("Kuuntele"))}">${ICON_TRI}</button>`) : ""}</td></tr>`;
  });
  $("netBody").innerHTML = h;
  $("netSrcStatus").innerHTML = (NETS.sources || []).map(x => `${esc(x.name)}: ${!x.enabled ? esc(T("pois käytöstä"))
    : x.error ? `<span class="err">${esc(x.error)}</span>` : x.fetched ? esc(T("{n} tapahtumaa, haettu {a}", {n: x.events || 0, a: ago(x.fetched)})) : esc(T("ei vielä haettu"))}`).join("<br>");
}
function inTime(sec) {
  sec = Math.max(0, Math.round(sec));
  if (sec < 3600) return T("{n} min päästä", {n: Math.ceil(sec / 60)});
  return T("{h} h {m} min päästä", {h: Math.floor(sec / 3600), m: Math.floor((sec % 3600) / 60)});
}
$("netBody").addEventListener("click", e => {
  const l = e.target.closest(".netlisten"); if (l) { listen(Number(l.dataset.tg)); return; }
});
function ciUseTg(tg) {
  showTab("checkin");
  if (S.checkin && S.checkin.active) return;            // käynnissä olevaa kierrosta ei vaihdeta
  const sel = $("ciTg");
  if ([...sel.options].some(o => o.value === String(tg))) { sel.value = String(tg); $("ciTgOther").style.display = "none"; }
  else { sel.value = "other"; $("ciTgOther").style.display = ""; $("ciTgOther").value = String(tg); }
}
$("netLimit").onchange = () => { try { localStorage.setItem("bmm.netLimit", $("netLimit").value); } catch (e) { /* */ } renderNets(); };
$("netFilter").onchange = () => { try { localStorage.setItem("bmm.netFilter", $("netFilter").value); } catch (e) { /* */ } renderNets(); };
function netSrcRow(x) {
  const d = document.createElement("div"); d.className = "netsrc";
  d.innerHTML = `<input type="checkbox" class="nsen" ${x.enabled !== false ? "checked" : ""} title="${esc(T("Käytössä"))}">
    <input type="text" class="nsname" placeholder="${esc(T("Nimi"))}" value="${esc(x.name || "")}">
    <input type="text" class="nsurl addr" placeholder="https://…/calendar.ics" value="${esc(x.url || "")}">
    <button class="nsdel">${esc(T("Poista"))}</button>`;
  d.querySelector(".nsdel").onclick = () => d.remove();
  return d;
}
function netOwnRow(x) {
  const d = document.createElement("div"); d.className = "netown";
  d.innerHTML = `<input type="text" class="noname" placeholder="${esc(T("Nimi"))}" value="${esc(x.name || "")}">
    <input type="text" class="notg" placeholder="TG" value="${esc(x.tg ?? "")}">
    <select class="noday">${WEEKDAYS.map((w, i) => `<option value="${i}"${(x.day ?? 6) === i ? " selected" : ""}>${esc(T(w))}</option>`).join("")}</select>
    <input type="text" class="notime" placeholder="19:00" value="${esc(x.time || "")}">
    <input type="number" class="nomin" min="5" max="600" value="${esc(x.minutes || 60)}">
    <button class="nodel">${esc(T("Poista"))}</button>`;
  d.querySelector(".nodel").onclick = () => d.remove();
  return d;
}
function fillNets() {
  const c = S.config.nets || {};
  $("netEnabled").checked = !!c.enabled; $("netEnabledTxt").textContent = T(c.enabled ? "Päällä" : "Pois");
  $("netSrcRows").innerHTML = ""; (c.sources || []).forEach(x => $("netSrcRows").append(netSrcRow(x)));
  $("netOwnRows").innerHTML = ""; (c.own || []).forEach(x => $("netOwnRows").append(netOwnRow(x)));
  $("netRemind").checked = !!c.remind; $("netRemindMin").value = c.remind_min || 15;
}
function collectNets() {
  return {nets: {enabled: $("netEnabled").checked, remind: $("netRemind").checked, remind_min: $("netRemindMin").value,
    sources: [...document.querySelectorAll("#netSrcRows .netsrc")].map(d => ({enabled: d.querySelector(".nsen").checked,
      name: d.querySelector(".nsname").value, url: d.querySelector(".nsurl").value})),
    own: [...document.querySelectorAll("#netOwnRows .netown")].map(d => ({name: d.querySelector(".noname").value,
      tg: d.querySelector(".notg").value, day: d.querySelector(".noday").value, time: d.querySelector(".notime").value,
      minutes: d.querySelector(".nomin").value}))}};
}
async function saveNets() {
  $("netErr").textContent = "";
  let j; try { j = await saveCfg(collectNets()); } catch (e) { $("netErr").textContent = String(e); return false; }
  if (!j.ok) { $("netErr").textContent = j.error; $("netCfg").open = true; return false; }
  S.config = j.config; fillNets(); $("netErr").innerHTML = `<span class="ok">${esc(T("Tallennettu"))}</span>`;
  setTimeout(() => netsLoad(), 2500);
  return true;
}
$("btnNetSave").onclick = saveNets;
$("btnNetAddSrc").onclick = () => $("netSrcRows").append(netSrcRow({enabled: true}));
$("btnNetAddOwn").onclick = () => $("netOwnRows").append(netOwnRow({}));
$("btnNetRefresh").onclick = async () => { $("btnNetRefresh").disabled = true; await netsLoad(true); $("btnNetRefresh").disabled = false; };
$("netEnabled").onchange = async () => { $("netEnabledTxt").textContent = T($("netEnabled").checked ? "Päällä" : "Pois"); if (!await saveNets()) $("netEnabled").checked = !$("netEnabled").checked; };

// ---------------- Radiosää (PSK Reporter) ----------------
const PROP_BANDS = ["160m", "80m", "60m", "40m", "30m", "20m", "17m", "15m", "12m", "10m", "6m", "4m", "2m", "70cm", "23cm"];
const PROP_HF = PROP_BANDS.slice(0, 10);
const PROP_COL = {"160m": "#8e44ad", "80m": "#3b5bdb", "60m": "#1098ad", "40m": "#2f9e44", "30m": "#74b816", "20m": "#f08c00",
  "17m": "#e8590c", "15m": "#e03131", "12m": "#d6336c", "10m": "#ae3ec9", "6m": "#22b8cf", "4m": "#20c997", "2m": "#51cf66",
  "70cm": "#fcc419", "23cm": "#adb5bd"};
const PROP_LAYERS_KEY = "bmm.propLayers", PROP_BANDS_KEY = "bmm.propBands";
const PROP_WORLD = [[-50, -165], [78, 175]];   // Radiosään oletusnäkymä: Pohjois-Amerikka–Japani, n. 50° S – 78° N
let propMap = null, propMine = null, propHf = null, propVhf = null, propGrey = null, propHome = null;
let propData = null, propTimer = null, propTropo = null, propOval = null, tropoData = null;
const propCanvas = window.L ? L.canvas({padding: 0.3}) : null;
function propCfg() { return (S.config && S.config.propagation) || {}; }
function propBandSel() {
  try { const b = JSON.parse(localStorage.getItem(PROP_BANDS_KEY) || "null"); if (Array.isArray(b)) return b; } catch (e) { /* oletus */ }
  return [...PROP_BANDS];
}
function propFillBands() { const sel = new Set(propBandSel()); document.querySelectorAll("[data-pband]").forEach(cb => { cb.checked = sel.has(cb.dataset.pband); }); }
function propSaveBands(list) {
  try { localStorage.setItem(PROP_BANDS_KEY, JSON.stringify(list)); } catch (e) { /* ei tallennusta */ }
  propFillBands(); propLoad();
}
document.querySelectorAll("[data-pband]").forEach(cb => { cb.onchange = () => propSaveBands([...document.querySelectorAll("[data-pband]:checked")].map(x => x.dataset.pband)); });
$("propBandAll").onclick = e => { e.preventDefault(); propSaveBands([...PROP_BANDS]); };
$("propBandHf").onclick = e => { e.preventDefault(); propSaveBands([...PROP_HF]); };
$("propBandVhf").onclick = e => { e.preventDefault(); propSaveBands(PROP_BANDS.slice(10)); };
$("propBandBtn").onclick = e => { e.stopPropagation(); propFillBands(); $("propBandPanel").hidden = !$("propBandPanel").hidden;
  $("propBandBtn").setAttribute("aria-expanded", String(!$("propBandPanel").hidden)); };
document.addEventListener("click", e => { if (!$("propBandPanel").hidden && !e.target.closest("#propBandFilt")) { $("propBandPanel").hidden = true; $("propBandBtn").setAttribute("aria-expanded", "false"); } });
$("propWin").onchange = () => propLoad();
$("propMode").onchange = () => propLoad();

function propLayerOn(k, def) {
  try { const o = JSON.parse(localStorage.getItem(PROP_LAYERS_KEY) || "{}"); return k in o ? !!o[k] : def; } catch (e) { return def; }
}
// Isoympyrä: väliasteet pallon pinnalla (suora viiva Mercatorissa näyttäisi väärän reitin)
function propGc(a, b, n = 24) {
  const r = Math.PI / 180, [la1, lo1, la2, lo2] = [a[0] * r, a[1] * r, b[0] * r, b[1] * r];
  const d = 2 * Math.asin(Math.sqrt(Math.sin((la2 - la1) / 2) ** 2 + Math.cos(la1) * Math.cos(la2) * Math.sin((lo2 - lo1) / 2) ** 2));
  if (!d) return [a, b];
  const out = []; let prev = null;
  for (let i = 0; i <= n; i++) {
    const f = i / n, A = Math.sin((1 - f) * d) / Math.sin(d), B = Math.sin(f * d) / Math.sin(d);
    const x = A * Math.cos(la1) * Math.cos(lo1) + B * Math.cos(la2) * Math.cos(lo2), y = A * Math.cos(la1) * Math.sin(lo1) + B * Math.cos(la2) * Math.sin(lo2);
    const z = A * Math.sin(la1) + B * Math.sin(la2);
    let lon = Math.atan2(y, x) / r; const lat = Math.atan2(z, Math.sqrt(x * x + y * y)) / r;
    if (prev != null) { while (lon - prev > 180) lon -= 360; while (lon - prev < -180) lon += 360; }   // ei hyppyä päivämäärärajalla
    prev = lon; out.push([lat, lon]);
  }
  return out;
}
// Yö/päiväraja: auringon alapiste likimain (tarkkuus muutama aste riittää kartalle)
function propNight(now = new Date()) {
  const r = Math.PI / 180, start = Date.UTC(now.getUTCFullYear(), 0, 0), n = (now - start) / 864e5;
  const g = 2 * Math.PI / 365 * (n - 1 + (now.getUTCHours() - 12) / 24);
  const eot = 229.18 * (0.000075 + 0.001868 * Math.cos(g) - 0.032077 * Math.sin(g) - 0.014615 * Math.cos(2 * g) - 0.040849 * Math.sin(2 * g));
  const dec = 0.006918 - 0.399912 * Math.cos(g) + 0.070257 * Math.sin(g) - 0.006758 * Math.cos(2 * g) + 0.000907 * Math.sin(2 * g);
  const utcMin = now.getUTCHours() * 60 + now.getUTCMinutes() + now.getUTCSeconds() / 60;
  const sunLon = -(utcMin + eot - 720) / 4;
  const pts = [];
  for (let lon = -180; lon <= 180; lon += 2) {
    const lat = Math.atan(-Math.cos((lon - sunLon) * r) / Math.tan(dec || 1e-6)) / r;
    pts.push([lat, lon]);
  }
  const pole = dec > 0 ? -90 : 90;
  return [[pole, -180], ...pts, [pole, 180]];
}
function propDrawGrey() {
  if (!propGrey) return;
  propGrey.clearLayers();
  L.polygon(propNight(), {stroke: false, fillColor: "#000", fillOpacity: 0.28, interactive: false}).addTo(propGrey);
}
async function propInit() {
  if (propMap || !window.L) return;
  // oletuksena suurin osa maailmasta näkyvissä (ei kotiin keskitettyä zoomia); zoomaus käsin kuten ennen
  propMap = L.map("propMap", {zoomControl: true, worldCopyJump: true, zoomSnap: 0.25, trackResize: false}).setView([30, 15], 2);
  fsControl(propMap); watchMapSize(propMap);
  try {
    const w = await (await fetchT("/static/world.json", 20000)).json();
    const polys = w.land.map(r => { const ll = []; for (let i = 0; i + 1 < r.length; i += 2) ll.push([r[i + 1], r[i]]); return ll; });
    propMap.createPane("basePane").style.zIndex = 150;
    L.polygon(polys, {pane: "basePane", stroke: false, fillColor: col("--covland"), fillOpacity: 1, interactive: false}).addTo(propMap);
  } catch (e) { /* ei pohjakarttaa */ }
  baseRegister("prop", propMap, {minZoom: 1, maxZoom: 12});
  propMine = L.layerGroup(); propHf = L.layerGroup(); propVhf = L.layerGroup(); propGrey = L.layerGroup();
  propTropo = L.layerGroup(); propOval = L.layerGroup(); propAct = L.layerGroup(); propBcn = L.layerGroup();
  const layers = {mine: propMine, hf: propHf, vhf: propVhf, tropo: propTropo, oval: propOval, grey: propGrey, act: propAct, bcn: propBcn};
  Object.entries(layers).forEach(([k, l]) => { if (propLayerOn(k, k !== "oval" && k !== "bcn")) l.addTo(propMap); });
  foldLayers(L.control.layers(null, {"Minut kuultiin": propMine, "HF-raportit omalta alueelta": propHf, "VHF/UHF-raportit omalta alueelta": propVhf,
    "Tropoarvio": propTropo, "Revontuliovaali": propOval, "Yö/päiväraja": propGrey, "Aktivoinnit (POTA, WWFF)": propAct, "Majakat (SRAL)": propBcn}, {collapsed: false, position: "topright"}).addTo(propMap),
    propMap, "bmm.propLayersFold");
  const remember = () => { const o = {}; Object.entries(layers).forEach(([k, l]) => { o[k] = propMap.hasLayer(l); });
    try { localStorage.setItem(PROP_LAYERS_KEY, JSON.stringify(o)); } catch (e) { /* ei tallennusta */ } };
  propMap.on("overlayadd overlayremove", remember);
  propMap.on("overlayadd", e => { if (e.layer === propBcn) propBcnDraw(true); });
  propMap.attributionControl.addAttribution('<a href="https://pskreporter.info/" target="_blank" rel="noopener">PSK Reporter</a> (N1DQ), mqtt.pskreporter.info (M0LTE), <a href="https://www.reversebeacon.net/" target="_blank" rel="noopener">RBN</a>');
  propDrawGrey(); propActKey = ""; propActDraw(); propBcnDraw(true);
}
// ---------- Aktivoinnit (POTA, WWFF) ----------
const ACT_HF = PROP_HF, ACT_MODE = {FM: "FM", SSB: "SSB", CW: "CW", DATA: "Data", OTHER: "Muut"};
let propAct = null, propActKey = "", actFilled = false;
// Välilehden merkki: uudet aktivoinnit (ohjelma + kutsu + kohde), ei saman aktivoinnin uudelleenspottauksia.
// Nähdyt muistetaan tässä selaimessa 12 h; ensimmäisellä latauksella nykyiset merkitään nähdyiksi.
const ACT_SEEN_KEY = "bmm.actSeenKeys", ACT_SEEN_HOLD = 12 * 3600;
let actSeenMap = null;
try { const o = JSON.parse(localStorage.getItem(ACT_SEEN_KEY) || "null"); if (o && typeof o === "object") actSeenMap = o; } catch (e) { actSeenMap = null; }
const actKey = x => `${x.prog}|${x.call}|${x.ref}`;
function actSaveSeen() {
  const t = Date.now() / 1000;
  for (const k of Object.keys(actSeenMap)) if (t - actSeenMap[k] > ACT_SEEN_HOLD) delete actSeenMap[k];
  try { localStorage.setItem(ACT_SEEN_KEY, JSON.stringify(actSeenMap)); } catch (e) { /* */ }
}
function actMarkSeen() {
  const sp = (S && S.act && S.act.spots) || [];
  if (!S || !S.act || !S.act.updated) return;
  actSeenMap = actSeenMap || {};
  const t = Date.now() / 1000; let ch = false;
  sp.forEach(x => { const k = actKey(x); if (!actSeenMap[k]) ch = true; actSeenMap[k] = t; });
  if (ch || Math.random() < 0.05) actSaveSeen();
}
function actCfg() { return (S.config && S.config.activations) || {}; }
function actChips(id) { return [...document.querySelectorAll(`#${id} input`)]; }
function fillAct() {
  const c = actCfg();
  $("actEnabled").checked = !!c.enabled; $("actEnabledTxt").textContent = T(c.enabled ? "Päällä" : "Pois");
  $("actArea").value = c.area || "country";
  $("actAreaKm").value = Math.round(IMPERIAL() ? (c.area_km || 100) / KM_PER_MI : (c.area_km || 100));
  $("actKmBox").style.display = $("actArea").value === "km" ? "" : "none";
  actChips("actProgs").forEach(cb => { cb.checked = (c.programs || []).includes(cb.value); });
  const bands = c.bands || [];
  actChips("actBands").forEach(cb => { cb.checked = cb.value === "HF" ? ACT_HF.some(b => bands.includes(b)) : bands.includes(cb.value); });
  const modes = c.modes || [];
  actChips("actModes").forEach(cb => { cb.checked = modes.includes(cb.value); });
  for (const [id, k] of [["actAlFriends", "alert_friends"], ["actAlNew", "alert_new"], ["actAlPlanned", "alert_planned"], ["actAlArrive", "alert_arrive"],
    ["actSms", "sms"], ["actJotaAl", "jota"], ["actJotaLog", "jota_log"]]) $(id).checked = !!c[k];
  if (document.activeElement !== $("actWwffKey")) $("actWwffKey").value = c.wwff_key || "";
  actFilled = true;
}
$("actWwffKey").addEventListener("change", async () => {
  $("actErr").textContent = "";
  const j = await saveCfg({activations: {wwff_key: $("actWwffKey").value.trim()}});
  if (j && j.ok === false) $("actErr").textContent = j.error || "";
});
function actForm() {
  const bands = [];
  actChips("actBands").filter(cb => cb.checked).forEach(cb => { if (cb.value === "HF") bands.push(...ACT_HF); else bands.push(cb.value); });
  const akm = parseFloat($("actAreaKm").value);
  $("actKmBox").style.display = $("actArea").value === "km" ? "" : "none";
  return {enabled: $("actEnabled").checked, area: $("actArea").value,
    ...(akm > 0 ? {area_km: Math.round(IMPERIAL() ? akm * KM_PER_MI : akm)} : {}),
    programs: actChips("actProgs").filter(cb => cb.checked).map(cb => cb.value), bands,
    modes: actChips("actModes").filter(cb => cb.checked).map(cb => cb.value),
    alert_friends: $("actAlFriends").checked, alert_new: $("actAlNew").checked, alert_planned: $("actAlPlanned").checked, alert_arrive: $("actAlArrive").checked,
    sms: $("actSms").checked, jota: $("actJotaAl").checked, jota_log: $("actJotaLog").checked};
}
async function actSave() {
  $("actErr").textContent = "";
  const j = await saveCfg({activations: actForm()});
  if (j && j.ok === false) { $("actErr").textContent = j.error || ""; fillAct(); return; }
  $("actEnabledTxt").textContent = T($("actEnabled").checked ? "Päällä" : "Pois");
}
document.querySelectorAll('[data-tab="aktivoinnit"] input:not(#spRef):not(#spFreq):not(#spCmt):not(#spTest):not(#actWwffKey), #actArea').forEach(el => { el.addEventListener("change", actSave); });
function actDir(x) {   // etäisyys ja ilmansuunta kotoa
  return {d: x.km != null ? D(x.km) : "", b: x.brg != null ? DIRS8()[Math.round(x.brg / 45) % 8] : "", deg: x.brg != null ? x.brg + "°" : ""};
}
function actWhen(ts) {
  const d = new Date(ts * 1000), n = new Date();
  const day = d.toDateString() === n.toDateString() ? "" : d.toLocaleDateString(LOC(), {weekday: "short", day: "numeric", month: "numeric"}) + " ";
  return day + d.toLocaleTimeString(LOC(), {hour: "2-digit", minute: "2-digit"});
}
// ---------- Oma aktivointi (aktivointiavustaja) ----------
let asData = null, asBusy = false, asLastRev = -1, asPick = {pota: null, wwff: null}, asFormTouched = false;
async function asLoad(force) {
  if (!force && !secOpen("act-assist")) return;
  let j; try { j = await (await fetchT("/api/activations/assist?radius=" + encodeURIComponent($("asRadius").value || ""), 15000)).json(); } catch (e) { return; }
  if (j.ok) { asData = j; renderAssist(); }
}
function asNearList(prog, items) {
  const cur = asPick[prog];
  if (cur === null) asPick[prog] = items.length ? items[0].ref : "";     // ehdotus: lähin
  const opts = items.map(x => `<label><input type="radio" name="as_${prog}" value="${esc(x.ref)}"${asPick[prog] === x.ref ? " checked" : ""}>
    <b>${esc(x.ref)}</b> ${esc(x.name || "")}<span class="muted">${esc(D(x.km, x.km < 10 ? 1 : 0))} ${esc(DIRS8()[Math.round(x.dir / 45) % 8])}</span></label>`).join("");
  return opts + `<label><input type="radio" name="as_${prog}" value=""${!asPick[prog] ? " checked" : ""}> <span class="hint">${esc(T(items.length ? "ei tätä ohjelmaa" : "ei kohteita lähellä"))}</span></label>`;
}
function renderAssist() {
  const d = asData; if (!d) return;
  const m = d.mine, on = d.active;
  const di = d.dir, fmtD = t => t ? new Date(t * 1000).toLocaleDateString(LOC()) : "";
  const pc = Object.entries(di.pota).map(([cc, v]) => `POTA ${cc} ${v.n}`).join(", ");
  $("asDir").textContent = di.empty ? T("Kohdeluetteloita ei ole vielä ladattu.") : T("Kohdeluettelot: {p} · WWFF {w} ({t})",
    {p: pc || "POTA –", w: di.wwff.n, t: fmtD(di.wwff.t || Math.max(0, ...Object.values(di.pota).map(v => v.t || 0)))})
    + (di.stale ? " · " + T("yli 30 päivää vanha") : "") + (di.error ? " · " + di.error : "");
  $("asUpdate").disabled = di.busy;
  $("asWhere").textContent = d.pos ? T(d.pos.src === "gps" ? "Sijainti GPS:ltä: {p}" : "Sijainti kotisijainnista (GPS ei käytössä): {p}",
    {p: `${dec(d.pos.lat.toFixed(4))}, ${dec(d.pos.lon.toFixed(4))}${d.pos.cc ? " (" + d.pos.cc + ")" : ""}`}) : T("Sijainti puuttuu: kytke GPS tai aseta kotisijainti");
  $("asSetup").style.display = on ? "none" : ""; $("asRun").style.display = on ? "" : "none";
  $("asStart").style.display = on ? "none" : ""; $("asRunBtns").style.display = on ? "" : "none";
  if (!asFormTouched) {
    $("asFreq").value = m.mhz || (d.rig.mhz ? String(d.rig.mhz) : "");
    $("asMode").value = [...$("asMode").options].some(o => o.value === m.mode) ? m.mode : "SSB";
    $("asAprs").checked = m.aprs !== false; $("asRadius").value = String(m.radius || 5);
    if (!on) $("asSota").value = m.sota || "";
  }
  if (!on) {
    const hp = asNearList("pota", d.near.pota), hw = asNearList("wwff", d.near.wwff);
    if ($("asPota").dataset.h !== hp) { $("asPota").innerHTML = hp; $("asPota").dataset.h = hp; }
    if ($("asWwff").dataset.h !== hw) { $("asWwff").innerHTML = hw; $("asWwff").dataset.h = hw; }
    $("asState").textContent = "";
  } else {
    const c = d.counts, P = {pota: "POTA", wwff: "WWFF", sota: "SOTA"};
    $("asCounts").innerHTML = Object.entries(c).map(([k, v]) => `<div class="c${v.n >= v.need ? " done" : ""}"><div class="muted">${P[k]} ${esc(v.ref)}</div>
      <div><span class="n">${v.n}</span> / ${v.need} ${v.n >= v.need ? `<span class="ok">✓ ${esc(T("aktivointi kelpaa"))}</span>` : `<span class="muted">${esc(T("puuttuu {n}", {n: v.need - v.n}))}</span>`}</div>
      <div class="bar"><div style="width:${Math.min(100, Math.round(100 * v.n / v.need))}%"></div></div></div>`).join("");
    $("asSince").textContent = T("Aktivointi alkoi {t}. POTA ja SOTA lasketaan UTC-päivän mukaan, WWFF kaikista aktivoinneista yhteensä.", {t: fmtShort(m.start)});
    $("asState").textContent = `(${[m.pota, m.wwff, m.sota].filter(Boolean).join(" · ")})`;
  }
}
for (const p of ["pota", "wwff"]) $("as" + (p === "pota" ? "Pota" : "Wwff")).addEventListener("change", e => { if (e.target.name === "as_" + p) asPick[p] = e.target.value; });
["asFreq", "asMode", "asAprs", "asSota"].forEach(id => $(id).addEventListener("input", () => { asFormTouched = true; }));
$("asRadius").onchange = () => { asPick = {pota: null, wwff: null}; asFormTouched = true; asLoad(true); };
$("asRig").onclick = () => { if (asData && asData.rig.mhz) { $("asFreq").value = String(asData.rig.mhz); asFormTouched = true; }
  if (asData && asData.rig.mode) { const mm = asData.rig.mode.toUpperCase().replace(/^(USB|LSB)$/, "SSB"); if ([...$("asMode").options].some(o => o.value === mm)) $("asMode").value = mm; }
  if (!(asData && asData.rig.mhz)) $("asErr").textContent = T("Radion taajuutta ei saatu (radion ohjaus)"); };
$("asUpdate").onclick = async () => {
  $("asErr").textContent = ""; $("asUpdate").disabled = true; $("asMsg").textContent = T("Ladataan kohdeluetteloita… (WWFF-hakemisto on useita megatavuja)");
  const j = await api("/api/activations/assist/update", {});
  $("asMsg").textContent = "";
  if (!j.ok) { $("asErr").textContent = j.error; $("asUpdate").disabled = false; return; }
  if (j.result && j.result.errors.length) $("asErr").textContent = j.result.errors.join("; ");
  asPick = {pota: null, wwff: null}; asData = j; renderAssist();
};
function asBody() { return {mhz: $("asFreq").value.trim(), mode: $("asMode").value, aprs: $("asAprs").checked, radius: +$("asRadius").value}; }
$("asStart").onclick = async () => {
  $("asErr").textContent = "";
  const j = await api("/api/activations/assist/start", {...asBody(), pota: asPick.pota || "", wwff: asPick.wwff || "", sota: $("asSota").value.trim()});
  if (!j.ok) { $("asErr").textContent = j.error; return; }
  asFormTouched = false; asData = j; renderAssist();
  $("asMsg").innerHTML = `<span class="ok">${esc(T("Aktivointi aloitettu. Ilmoita, kun olet äänessä."))}</span>`;
};
$("asSave").onclick = async () => {
  $("asErr").textContent = "";
  const j = await api("/api/activations/assist/start", asBody());
  if (!j.ok) { $("asErr").textContent = j.error; return; }
  asFormTouched = false; asData = j; renderAssist(); $("asMsg").innerHTML = `<span class="ok">${esc(T("Tallennettu"))}</span>`;
};
$("asStop").onclick = async () => {
  const b = $("asStop");
  if (!b.dataset.armed) { b.dataset.armed = "1"; b.textContent = T("Vahvista lopetus"); setTimeout(() => { b.dataset.armed = ""; b.textContent = T("Lopeta aktivointi"); }, 6000); return; }
  b.dataset.armed = ""; b.textContent = T("Lopeta aktivointi");
  const j = await api("/api/activations/assist/stop", {});
  asPick = {pota: null, wwff: null}; asFormTouched = false;
  if (j.ok) { asData = j; renderAssist(); }
  $("asMsg").innerHTML = j.note ? `<span class="muted">${esc(j.note)}</span>` : "";
};
$("asLog").onclick = () => { const m = asData && asData.mine; openQso({freq: m && m.mhz ? m.mhz : "", mode_label: m && m.mode && m.mode !== "DATA" ? m.mode : undefined}); };
$("asAnnounce").onclick = async () => {
  $("asErr").textContent = ""; $("asAnnounce").disabled = true; $("asMsg").textContent = T("Lähetetään…");
  const j = await api("/api/activations/assist/announce", asBody());
  setTimeout(() => { $("asAnnounce").disabled = false; }, 3000);
  if (!j.ok) { $("asMsg").innerHTML = `<span class="bad">${esc(j.error || "")}</span>`; return; }
  asFormTouched = false; asData = j; renderAssist();
  const r = j.result || {}, N = {pota: "POTA", wwff: "WWFF", aprs: "APRS"};
  const lines = Object.entries(r).filter(([k]) => N[k]).map(([k, v]) => v.ok
    ? `<div><span class="ok">✓ ${N[k]}</span> ${esc(v.demo ? T("demotila: ei lähetetty") : k === "aprs" ? T("objekti lähetetty ({v})", {v: v.via || ""}) : v.spot ? `${v.spot.reference} ${v.spot.frequency} kHz ${v.spot.mode}` : "")}</div>`
    : `<div><span class="bad">✗ ${N[k]}</span> ${esc(v.error || "")}</div>`);
  if (r.error) lines.unshift(`<div class="bad">${esc(r.error)}</div>`);
  $("asMsg").innerHTML = lines.join("") || `<span class="muted">${esc(T("Ei lähetettävää: valitse kohde tai APRS-objekti"))}</span>`;
};
setInterval(() => { if (TAB === "aktivoinnit" && !document.hidden) asLoad(); }, 15000);
function renderAct() {
  const A = S && S.act; if (!A) return;
  if (S.log && S.log.rev !== asLastRev && secOpen("act-assist")) { asLastRev = S.log.rev; asLoad(); }   // laskuri päivittyy kirjauksesta
  const sp = A.spots || [];
  // välilehden merkki: uudet aktivoinnit, kun välilehti ei ole auki
  const aOpen = secOpen("act-list");
  if (A.updated && (actSeenMap === null || aOpen)) actMarkSeen();   // ensimmäinen haku tai lista auki ja näkyvissä
  const fresh = actSeenMap ? sp.filter(x => !actSeenMap[actKey(x)]) : [];
  const fr = fresh.filter(x => x.friend).length, nn = fresh.length;
  $("actBadge").style.display = A.enabled && nn && !aOpen ? "" : "none";
  secNew("act-list", A.enabled && !aOpen ? nn : 0);
  $("actBadge").title = nn ? T("Uusia aktivointeja: {n}", {n: nn}) + (fr ? " · " + T("kavereita: {n}", {n: fr}) : "") : "";
  $("actBadge").textContent = (fr ? "★ " : "") + nn;
  if (propMap && TAB === "radiosaa") propActDraw();
  if (covMap && TAB === "aprs") covActDraw();
  if (TAB !== "aktivoinnit") return;
  if (!actFilled) fillAct();
  const cc = A.home_cc || "";
  $("actArea").options[0].textContent = cc ? T("Kotimaa ({cc})", {cc}) : T("Kotimaa");
  $("actWhere").textContent = !A.home ? T("Kotisijaintia ei ole asetettu: alueena käytetään koko maailmaa. Aseta sijainti kohdassa Ohjelma → Kotisijainti.")
    : cc ? "" : T("Kotisijainnin maata ei tunnistettu (esim. merellä): Kotimaa-valinta näyttää aktivoinnit enintään 500 km:n päästä.");
  $("actState").innerHTML = !A.enabled ? esc(T("Haku ei ole päällä. Kytke se päälle otsikon kytkimestä, niin ohjelma hakee aktivoinnit minuutin välein."))
    : A.error ? `<span class="err">${esc(T("Haku epäonnistui: {e}", {e: A.error}))}</span>`
    : A.updated ? esc(T("Päivitetty {t} · maailmalla nyt {n} aktivointia", {t: ago(A.updated), n: A.total})) : esc(T("Haetaan…"));
  $("actCount").textContent = A.enabled ? `(${sp.length})` : "";
  const h = sp.map((x, i) => `<tr data-ai="${i}" class="click${x.friend ? " live" : ""}" title="${esc(T("Kirjaa yhteys lokiin"))}">
      <td style="white-space:nowrap">${esc(utcHM(x.time))}</td><td><span class="prog ${esc(x.prog)}">${esc(x.prog.toUpperCase())}</span></td>
      <td><b>${esc(x.call)}</b></td>
      <td><b>${esc(x.ref)}</b> <span class="muted">${esc(x.name || "")}</span></td>
      <td class="num">${x.khz ? esc((x.khz / 1000).toFixed(3)) : ""}</td>
      <td>${esc(x.mode || "")}</td><td class="num" style="white-space:nowrap">${esc(actDir(x).d)}</td><td title="${esc(actDir(x).deg)}">${esc(actDir(x).b)}</td>
      <td style="white-space:nowrap">${x.friend ? `<span class="ok">★ ${esc(T("kaveri"))}</span> ` : ""}${actTuneBtn(x, i)}</td></tr>`).join("");
  if ($("actBody").dataset.html !== h) { $("actBody").innerHTML = h; $("actBody").dataset.html = h; }
  $("actEmpty").style.display = sp.length ? "none" : "";
  $("actEmpty").textContent = A.enabled ? T("Ei käynnissä olevia aktivointeja valituilla suodattimilla.") : "";
  const pl = A.planned || [];
  $("actPlanCount").textContent = pl.length ? `(${pl.length})` : "";
  const ph = pl.map(p => `<tr${p.friend ? ' class="live"' : ""}><td style="white-space:nowrap">${esc(actWhen(p.start))}</td>
      <td><span class="prog ${esc(p.prog)}">${esc(p.prog.toUpperCase())}</span></td><td><b>${esc(p.call)}</b>${p.friend ? " ★" : ""}</td>
      <td><b>${esc(p.ref)}</b> <span class="muted">${esc(p.name || "")}</span></td><td>${esc(p.freqs || "")}</td>
      <td class="num" style="white-space:nowrap">${esc(actDir(p).d)}</td><td title="${esc(actDir(p).deg)}">${esc(actDir(p).b)}</td></tr>`).join("");
  if ($("actPlanBody").dataset.html !== ph) { $("actPlanBody").innerHTML = ph; $("actPlanBody").dataset.html = ph; }
  $("actPlanEmpty").style.display = pl.length ? "none" : "";
  const J = A.jota || {}, fmtD = ts => new Date(ts * 1000).toLocaleDateString(LOC(), {day: "numeric", month: "numeric", year: "numeric"});
  const jh = J.active ? `<div class="ok" style="font-weight:600;margin-bottom:6px">${esc(T("JOTA-JOTI on käynnissä nyt!"))}</div>`
    : `<div style="margin-bottom:6px">${esc(T("Seuraava JOTA-JOTI: {a}–{b} ({n} päivän päästä).", {a: fmtD(J.start), b: fmtD(J.end - 1), n: J.days}))}</div>`;
  if ($("actJota").dataset.html !== jh) { $("actJota").innerHTML = jh; $("actJota").dataset.html = jh; }
  renderSpReplies(); smsHints(); spMaybeUpdate();
  $("actWwffKeyBox").style.display = A.wwff_direct === "app" ? "none" : "";
}
$("actBody").addEventListener("click", e => {
  const tr = e.target.closest("tr[data-ai]"); if (!tr) return;
  const x = ((S.act && S.act.spots) || [])[+tr.dataset.ai]; if (!x) return;
  const m = (x.mode || "").toUpperCase(), ml = modeList().includes(m) ? m : (["USB", "LSB"].includes(m) ? "SSB" : "");
  openQso({call: x.call, band: x.band || "", freq: x.khz ? String(+(x.khz / 1000).toFixed(4)) : "", mode_label: ml || undefined,
    pota_ref: x.prog === "pota" ? x.ref : "", wwff_ref: x.prog === "wwff" ? x.ref : "", act_name: x.name});
});
// Oma aktivointi APSPOTin kautta (APRS-viesti): ! <ohjelma> <kohde> <MHz> <moodi> <kommentti>
const SP_REF = {POTA: /^[A-Z0-9]{1,4}-\d{4,5}$/, WWFF: /^[A-Z0-9]{1,4}FF-\d{4}$/, SOTA: /^[A-Z0-9]{1,4}\/[A-Z0-9]{2}-\d{3}$/};
const SP_PH = {POTA: "FI-0012", WWFF: "OHFF-0123", SOTA: "OH/UU-001"};
const SP_KEY = "bmm.selfSpot";
function spText() {
  const p = $("spProg").value, ref = $("spRef").value.trim().toUpperCase(), f = $("spFreq").value.trim().replace(",", ".");
  let mode = $("spMode").value; if (mode === "FT8" && p !== "POTA" && !spDirect()) mode = "DATA";
  const cmt = $("spCmt").value.replace(/\s+/g, " ").trim() + ($("spTest").checked && !spDirect() ? " test" : "");
  const err = !SP_REF[p].test(ref) ? T("Tarkista kohteen tunnus (esim. {x})", {x: SP_PH[p]})
    : !spPlan() && (!/^\d{1,5}(\.\d{1,4})?$/.test(f) || !(+f > 1)) ? T("Anna taajuus megahertseinä, esim. 7.144 tai 145.500") : "";
  let text = `! ${p} ${ref} ${f} ${mode}${cmt ? " " + cmt.trim() : ""}`;
  return {text, err: err || (text.length > 67 ? T("Viesti on liian pitkä ({n}/67 merkkiä) – lyhennä kommenttia", {n: text.length}) : "")};
}
const spWwffDirect = () => !!(S && S.act && S.act.wwff_direct);
const spCanDirect = () => $("spProg").value === "POTA" || ($("spProg").value === "WWFF" && spWwffDirect());
const spDirect = () => spCanDirect() && $("spVia").value === "direct";
let spParkT = null, spParkRef = "";
function spParkCheck() {
  clearTimeout(spParkT);
  const p = $("spProg").value, ref = $("spRef").value.trim().toUpperCase();
  const can = p === "POTA" || (p === "WWFF" && spWwffDirect());
  if (!can || !SP_REF[p].test(ref)) { $("spPark").textContent = ""; spParkRef = ""; return; }
  if (p + ref === spParkRef) return;
  spParkT = setTimeout(async () => {
    spParkRef = p + ref; $("spPark").textContent = T("Tarkistetaan kohde…");
    try {
      const j = await (await fetchT("/api/activations/park?prog=" + (p === "WWFF" ? "wwff" : "pota") + "&ref=" + encodeURIComponent(ref), 20000)).json();
      if ($("spRef").value.trim().toUpperCase() !== ref || $("spProg").value !== p) return;
      $("spPark").innerHTML = !j.ok ? `<span class="muted">${esc(T("Kohdetta ei voitu tarkistaa: {e}", {e: j.error || ""}))}</span>`
        : j.park ? `<span class="ok">✓ ${esc(j.park.ref)} ${esc(j.park.name)}${j.park.location ? " · " + esc(j.park.location) : ""}</span>`
        : `<span class="bad">${esc(T(p === "WWFF" ? "Kohdetta {x} ei löydy WWFF:stä" : "Kohdetta {x} ei löydy POTAsta", {x: ref}))}</span>`;
    } catch (e) { $("spPark").textContent = ""; spParkRef = ""; }
  }, 600);
}
const spPlan = () => spDirect() && $("spProg").value === "WWFF" && $("spWhen").value === "plan";
const SP_BANDS = ["160m", "80m", "60m", "40m", "30m", "20m", "17m", "15m", "12m", "10m", "6m", "4m", "2m", "70cm", "23cm"];
const SP_PIN_KEY = "bmm.wwffPin";
let spPlanReady = false;
function spPlanInit() {
  if (spPlanReady) return; spPlanReady = true;
  $("spBand").innerHTML = `<option value="">${esc(T("(ei valittu)"))}</option>` + SP_BANDS.map(b => `<option>${b}</option>`).join("");
  let pin = ""; try { pin = localStorage.getItem(SP_PIN_KEY) || ""; } catch (e) { /* */ }
  if (!/^[A-Za-z0-9]{4,12}$/.test(pin)) { const a = new Uint32Array(1); crypto.getRandomValues(a); pin = String(a[0] % 900000 + 100000); }
  $("spPin").value = pin;
  if (!$("spDate").value) {                    // oletus: huomenna klo 10
    const d = new Date(Date.now() + 86400000), z = n => String(n).padStart(2, "0");
    $("spDate").value = `${d.getFullYear()}-${z(d.getMonth() + 1)}-${z(d.getDate())}`; $("spTime").value = "10:00";
  }
}
function spPlanRange() {
  const d = $("spDate").value, tm = $("spTime").value;
  if (!/^\d{4}-\d{2}-\d{2}$/.test(d) || !/^\d{2}:\d{2}/.test(tm)) return null;
  const a = new Date(`${d}T${tm.slice(0, 5)}:00`); if (isNaN(a)) return null;
  const b = new Date(a.getTime() + (+$("spDur").value || 2) * 3600000);
  const u = x => x.toISOString().slice(0, 16).replace("T", " ");
  const lt = x => x.toLocaleString(LOC(), {weekday: "short", day: "numeric", month: "numeric", hour: "2-digit", minute: "2-digit"});
  return {a, b, utcA: u(a), utcB: u(b).slice(11), loc: `${lt(a)}–${b.toLocaleTimeString(LOC(), {hour: "2-digit", minute: "2-digit"})}`};
}
function spUpdate() {
  const p = $("spProg").value;
  $("spRef").placeholder = SP_PH[p];
  const direct = spDirect(), dp = direct && p === "POTA", dw = direct && p === "WWFF", plan = spPlan();
  $("spViaBox").style.display = spCanDirect() ? "" : "none";
  $("spWhenBox").style.display = dw ? "" : "none";
  $("spPlanRow").style.display = plan ? "" : "none";
  $("spFreqBox").style.display = plan ? "none" : "";
  $("spHintPlan").style.display = plan ? "" : "none";
  if (plan) spPlanInit();
  $("spViaDirect").textContent = T(p === "WWFF" ? "Suoraan WWFF:ään" : "Suoraan POTAan");
  $("spTestLbl").style.display = dp ? "none" : "";
  $("spHintPota").style.display = dp ? "" : "none";
  $("spHintWwff").style.display = dw && !plan ? "" : "none";
  $("spHintApspot").style.display = direct ? "none" : "";
  $("spSend").textContent = T(dp ? "Lähetä POTAan" : plan ? "Lisää WWFF:n agendaan" : dw ? "Lähetä WWFF:ään" : "Lähetä ilmoitus");
  spParkCheck();
  const ft8 = p === "POTA" || dw;
  [...$("spMode").options].forEach(o => { if (o.value === "FT8") o.disabled = !ft8; });
  if ($("spMode").value === "FT8" && !ft8) $("spMode").value = "DATA";
  const t = spText();
  if (plan) {
    const r = spPlanRange();
    $("spPlanUtc").textContent = r ? T("UTC: {a}–{b}", {a: r.utcA, b: r.utcB}) : "";
    $("spPreview").textContent = r ? T("Suunniteltu WWFF:ään: {t}", {t: `${(S && S.log && S.log.my_call) || "?"} ${$("spRef").value.trim().toUpperCase()} ${r.loc} ${$("spBand").value} ${$("spMode").value}`.replace(/\s+/g, " ")}) : "";
  } else if (direct) {
    const call = (S && S.log && S.log.my_call) || "?", f = $("spFreq").value.trim().replace(",", ".");
    const khz = +f > 0 ? String(+(+f * 1000).toFixed(2)) : "?";
    const tt = `${call} ${$("spRef").value.trim().toUpperCase()} ${khz} kHz ${$("spMode").value}`;
    $("spPreview").textContent = dw ? T("Ilmoitus WWFF:ään: {t}", {t: tt}) : T("Ilmoitus POTAan: {t}", {t: tt});
  } else $("spPreview").textContent = T("Viesti APSPOTille: {t}", {t: t.text}) + ` (${t.text.length}/67)`;
}
try {
  const o = JSON.parse(localStorage.getItem(SP_KEY) || "{}");
  if (o.prog) $("spProg").value = o.prog; if (o.ref) $("spRef").value = o.ref; if (o.freq) $("spFreq").value = o.freq; if (o.mode) $("spMode").value = o.mode;
  if (o.via) $("spVia").value = o.via === "pota" ? "direct" : o.via;
  if (o.when) $("spWhen").value = o.when;
} catch (e) { /* ei tallennettua */ }
["spProg", "spRef", "spFreq", "spMode", "spCmt", "spTest"].forEach(id => $(id).addEventListener("input", spUpdate));
["spProg", "spMode", "spTest", "spVia", "spWhen", "spDate", "spTime", "spDur", "spBand"].forEach(id => $(id).addEventListener("change", spUpdate));
spUpdate();
let spWwffSeen = null;
function spMaybeUpdate() { const w = spWwffDirect(); if (w !== spWwffSeen) { spWwffSeen = w; spUpdate(); } }
$("spSend").onclick = async () => {
  const t = spText();
  if (t.err) { $("spMsg").innerHTML = `<span class="bad">${esc(t.err)}</span>`; return; }
  try { localStorage.setItem(SP_KEY, JSON.stringify({prog: $("spProg").value, ref: $("spRef").value.trim().toUpperCase(),
    freq: $("spFreq").value.trim(), mode: $("spMode").value, via: $("spVia").value, when: $("spWhen").value})); } catch (e) { /* */ }
  $("spMsg").textContent = T("Lähetetään…"); $("spSend").disabled = true;
  if (spPlan()) {
    const r = spPlanRange(), pin = $("spPin").value.trim(), test = $("spTest").checked;
    if (!r) { $("spSend").disabled = false; $("spMsg").innerHTML = `<span class="bad">${esc(T("Anna alkamispäivä ja -aika"))}</span>`; return; }
    try { localStorage.setItem(SP_PIN_KEY, pin); } catch (e) { /* */ }
    const j = await api("/api/activations/selfspot", {kind: "agenda", ref: $("spRef").value.trim().toUpperCase(),
      start: r.a.toISOString(), end: r.b.toISOString(), band: $("spBand").value, mode: $("spMode").value,
      comment: $("spCmt").value.trim(), pin, test});
    setTimeout(() => { $("spSend").disabled = false; }, 3000);
    const what = j.ok ? `${j.agenda.reference} ${(j.park && j.park.name) || ""} ${r.loc} (${r.utcA}–${r.utcB} UTC)`.replace(/\s+/g, " ") : "";
    $("spMsg").innerHTML = j.ok ? `<span class="ok">${esc(j.demo ? T("Demotila: ilmoitusta ei lähetetty ({t})", {t: what})
        : j.test ? T("Koeilmoitus kunnossa: WWFF tarkisti tiedot, mutta ilmoitusta ei julkaistu ({t}).", {t: what})
        : T("Lisätty WWFF:n agendaan: {t}. Muokkaus ja poisto WWFF:n sivuilla PIN-koodilla {p}.", {t: what, p: pin}))}</span>`
      : `<span class="bad">${esc(j.error || "")}</span>`;
    if (j.ok && !j.test) { $("spTest").checked = false; spUpdate(); }
    return;
  }
  if (spDirect()) {
    const wwff = $("spProg").value === "WWFF", test = wwff && $("spTest").checked;
    const j = await api("/api/activations/selfspot", {prog: wwff ? "wwff" : "pota", ref: $("spRef").value.trim().toUpperCase(),
      mhz: $("spFreq").value.trim().replace(",", "."), mode: $("spMode").value, comment: $("spCmt").value.trim(), test});
    setTimeout(() => { $("spSend").disabled = false; }, 3000);
    const tt = j.ok ? `${j.spot.reference} ${(j.park && j.park.name) || ""} ${j.spot.frequency} kHz ${j.spot.mode}`.replace(/\s+/g, " ") : "";
    $("spMsg").innerHTML = j.ok ? `<span class="ok">${esc(j.demo ? T("Demotila: ilmoitusta ei lähetetty ({t})", {t: `${j.spot.activator} ${j.spot.reference} ${j.spot.frequency} kHz ${j.spot.mode}`})
        : j.test ? T("Koeilmoitus kunnossa: WWFF tarkisti tiedot, mutta ilmoitusta ei julkaistu ({t}).", {t: tt})
        : T(wwff ? "Lähetetty WWFF:ään: {t}. Ilmoitus näkyy Aktivoinnit-listassa seuraavalla haulla." : "Lähetetty POTAan: {t}. Ilmoitus näkyy Aktivoinnit-listassa seuraavalla haulla.", {t: tt}))}</span>`
      : `<span class="bad">${esc(j.error || "")}</span>` + (j.error ? `<br><span class="muted">${esc(T("Voit lähettää ilmoituksen myös APSPOTin kautta (Lähetystapa)."))}</span>` : "");
    if (j.ok && !j.test) { $("spCmt").value = ""; $("spTest").checked = false; spUpdate(); }
    return;
  }
  const j = await api("/api/aprs/send", {to: "APSPOT", text: t.text});
  $("spSend").disabled = false;
  $("spMsg").innerHTML = j.ok ? `<span class="ok">${esc(T("Lähetetty APSPOTille. Vahvistus näkyy alla, kun palvelu vastaa (yleensä alle minuutissa)."))}</span>`
    : `<span class="bad">${esc(j.error || "")}</span>`;
  if (j.ok) { $("spCmt").value = ""; $("spTest").checked = false; spUpdate(); }
};
function renderSpReplies() {
  const ms = ((S.messaging && S.messaging.aprs_msgs) || []).filter(m => /^APSPOT$/i.test(m.from || "") || /^APSPOT$/i.test(m.to || ""))
    .sort((a, b) => b.time - a.time).slice(0, 6);
  const h = ms.length ? `<div class="muted" style="margin-top:8px">${esc(T("Viimeisimmät viestit APSPOTin kanssa"))}</div>` + ms.map(m =>
    `<div style="font-size:13px"><span class="muted">${esc(fmtShort(m.time))}</span> ${m.dir === "in" ? "←" : "→"} ${esc(m.text || "")}</div>`).join("") : "";
  if ($("spReplies").dataset.html !== h) { $("spReplies").innerHTML = h; $("spReplies").dataset.html = h; }
}
const covActSvg = (c, fr) => `<svg width="18" height="18" viewBox="0 0 18 18"><path d="M3.5 1.5v15" stroke="${col("--bg")}" stroke-width="3.2"/>`
  + `<path d="M3.5 1.5v15" stroke="${c}" stroke-width="1.6"/><path d="M4.3 2h11l-3 3.6 3 3.6h-11z" fill="${c}" stroke="${col("--bg")}" stroke-width="${fr ? 2 : 1.1}"/></svg>`;
// APRS-kartan Aktivoijat-taso: APRS:ssä näkyvät asemat, joilla on käynnissä oleva tai pian alkava aktivointi
// Aktivoinnit ilman APRS-sijaintia (käynnissä olevat spotit ja suunnitellut): merkki kohteen kohdalle
const actBase = c => String(c || "").toUpperCase().split("/").filter(Boolean).sort((x, y) => y.length - x.length)[0] || "";
function covActRefs() {
  const withPos = new Set(((S.act && S.act.aprs) || []).map(a => actBase(a.call.split("-")[0])));
  const out = [], seen = new Set();
  for (const [x, planned] of [...((S.act && S.act.spots) || []).map(x => [x, false]), ...((S.act && S.act.planned) || []).map(x => [x, true])]) {
    if (x.lat == null || x.lon == null || withPos.has(actBase(x.call))) continue;
    const k = x.prog + "|" + x.ref + "|" + actBase(x.call);
    if (seen.has(k)) continue;
    seen.add(k); out.push({...x, planned});
  }
  return out.slice(0, 200);
}
const covActRefSvg = (c, fr, planned) => `<svg width="16" height="16" viewBox="0 0 16 16"><circle cx="8" cy="8" r="6.2" fill="${planned ? col("--bg") : c}" fill-opacity="${planned ? 0.85 : 0.35}" stroke="${c}" stroke-width="${fr ? 2.6 : 1.8}"${planned ? ' stroke-dasharray="3 2"' : ""}/>`
  + `<path d="M6 4.2v7.6M6.4 4.5h4.4l-1.2 1.5 1.2 1.5H6.4z" stroke="${c}" stroke-width="1.1" fill="${c}"/></svg>`;
function covActDraw() {
  if (!covAct) return;
  const L2 = (S.act && S.act.aprs) || [], R = covActRefs();
  const key = L2.map(a => [a.call, a.lat, a.lon, a.ts, a.ref, a.at_ref].join(",")).join("|")
    + "#" + R.map(x => [x.call, x.ref, x.planned, x.start || x.time].join(",")).join("|") + IMPERIAL() + LANG + covLabels;
  if (key === covActKey) return; covActKey = key;
  const items = [], lines = [], color = p => p === "pota" ? "#1d9e75" : "#ef9f27";
  R.forEach(x => items.push({id: ["ref", x.prog, x.ref, x.call].join("|"), at: [x.lat, x.lon], z: 400, off: 8, cls: "covlbl", perm: covLabels,
    icon: () => L.divIcon({className: "stamark", iconSize: [16, 16], iconAnchor: [8, 8], html: covActRefSvg(color(x.prog), x.friend, x.planned)}),
    label: `${esc(x.call)} · ${esc(x.ref)}${x.planned ? " · " + esc(actWhen(x.start)) : ""}`,
    popup: () => {
      const what = x.planned ? T("Suunniteltu aktivointi {t}", {t: actWhen(x.start)}) + (x.freqs ? " · " + x.freqs : "")
        : [x.khz ? (x.khz / 1000).toFixed(3) + " MHz" : "", x.mode || "", T("ilmoitettu {a}", {a: ago(x.time)})].filter(Boolean).join(" · ");
      return `<b>${esc(x.call)}</b>${x.friend ? " ★" : ""} <span class="prog ${esc(x.prog)}">${esc(x.prog.toUpperCase())}</span><br>`
        + `<b>${esc(x.ref)}</b> ${esc(x.name || "")}<br>${esc(what)}<br><span class="muted">${esc(T("Merkki kohteen kohdalla – aktivoijan omaa APRS-sijaintia ei ole kuultu."))}</span>`;
    }}));
  L2.forEach(a => {
    const c = color(a.prog), id = ["act", a.prog, a.ref, a.call].join("|");
    if (a.rlat != null && a.rlon != null && !a.at_ref) {
      const sig = [a.lat, a.lon, a.rlat, a.rlon, c, a.name].join("|");
      lines.push({id: id + "l", sig, make: () => L.polyline([[a.lat, a.lon], [a.rlat, a.rlon]], {color: c, weight: 2, dashArray: "4 5", opacity: 0.8, interactive: false})},
        {id: id + "r", sig, make: () => L.circleMarker([a.rlat, a.rlon], {radius: 5, color: c, weight: 2, fill: false}).bindTooltip(`${esc(a.ref)} ${esc(a.name || "")}`)});
    }
    items.push({id, at: [a.lat, a.lon], z: 500, off: 9, cls: "covlbl", perm: covLabels, label: `${esc(a.call)} · ${esc(a.ref)}`,
      icon: () => L.divIcon({className: "stamark", iconSize: [18, 18], iconAnchor: [9, 9], html: covActSvg(c, a.friend)}),
      popup: () => {
        const what = a.planned ? T("Suunniteltu aktivointi {t}", {t: actWhen(a.start)}) + (a.freqs ? " · " + a.freqs : "")
          : [a.khz ? (a.khz / 1000).toFixed(3) + " MHz" : "", a.mode || ""].filter(Boolean).join(" ");
        const where = a.at_ref ? T("Kohteessa") : a.ref_km != null ? T("{d} kohteesta", {d: D(a.ref_km, a.ref_km < 10 ? 1 : 0)}) : "";
        return `<b>${esc(a.call)}</b>${a.friend ? " ★" : ""} <span class="prog ${esc(a.prog)}">${esc(a.prog.toUpperCase())}</span><br>`
          + `<b>${esc(a.ref)}</b> ${esc(a.name || "")}<br>${esc(what)}<br><span class="muted">${esc(where)}${where ? " · " : ""}`
          + `${esc(T("APRS-sijainti {a}", {a: ago(a.ts)}))} · ${esc(a.source === "rf" ? T("radiolla") : "APRS-IS")}</span>`;
      }});
  });
  markSync(covMap, covAct, items, lines);
}
function propActDraw() {
  if (!propAct) return;
  const sp = ((S.act && S.act.spots) || []).filter(x => x.lat != null && x.lon != null);
  const key = sp.map(x => x.prog + x.call + x.ref + x.time).join("|");
  if (key === propActKey) return; propActKey = key;
  propAct.clearLayers();
  sp.forEach(x => {
    const pota = x.prog === "pota", c = pota ? "#1d9e75" : "#ef9f27";
    const tip = `<b>${esc(x.call)}</b> ${esc(x.prog.toUpperCase())} ${esc(x.ref)}<br>${esc(x.name || "")}<br>${x.khz ? esc((x.khz / 1000).toFixed(3)) + " MHz " : ""}${esc(x.mode || "")} · ${esc(utcHM(x.time))} UTC`;
    const mk = pota ? L.circleMarker([x.lat, x.lon], {radius: x.friend ? 8 : 6, color: "#fff", weight: x.friend ? 2 : 1, fillColor: c, fillOpacity: 0.9})
      : L.marker([x.lat, x.lon], {icon: L.divIcon({className: "", iconSize: [12, 12],
          html: `<div style="width:11px;height:11px;background:${c};border:${x.friend ? 2 : 1}px solid #fff"></div>`})});
    mk.bindTooltip(tip).addTo(propAct);
  });
}
