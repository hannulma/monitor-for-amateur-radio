// ---------------- Matkavahti: mitä edessä on, kun asema liikkuu ----------------
// Palvelin arvioi (tripwatch.py); sivu näyttää tilan Palvelut-välilehdellä ja autonäkymässä. Toistimia ei näytetä.
const TRIP = {data: null, at: 0, busy: false, posAt: 0, sent: null, said: new Set(), flag: null};
const TRIP_URL = "/api/trip";
const TRIP_ICON = {traffic: "🚧", slip: "⚠", warn: "⚠"};
function tripCfg() { return (S && S.config && S.config.trip) || {}; }
function tripKmShow(km) { return IMPERIAL() ? Math.round(km / KM_PER_MI) : km; }
function tripFill() {
  const c = tripCfg(), sec = $("tripSec"); if (sec.contains(document.activeElement) && document.activeElement !== $("tripOn")) return;
  $("tripOn").checked = !!c.enabled; $("tripCall").value = c.call || ""; $("tripKm").value = tripKmShow(c.ahead_km || 30); $("tripGap").value = c.min_gap || 5;
  $("tripDest").value = c.dest ? c.dest.label || `${c.dest.lat}, ${c.dest.lon}` : "";
  $("tripWorks").checked = c.works !== false; $("tripWeights").checked = !!c.weights; $("tripWx").checked = c.roadwx !== false; $("tripWarn").checked = c.warnings !== false; $("tripSms").checked = !!c.sms;
  $("tripErr").textContent = ""; tripRender();
}
async function tripSave(part) {
  const j = await saveCfg({trip: part}); if (!j.ok) return j;
  S.config = j.config; TRIP.at = 0; return j;
}
$("tripSave").onclick = async () => {
  const c = tripCfg(), km = +$("tripKm").value, d = $("tripDest").value.trim(), same = c.dest && d === (c.dest.label || `${c.dest.lat}, ${c.dest.lon}`);
  const j = await tripSave({call: $("tripCall").value, ahead_km: IMPERIAL() ? (km === tripKmShow(c.ahead_km || 30) ? c.ahead_km : km * KM_PER_MI) : km, min_gap: $("tripGap").value,
    works: $("tripWorks").checked, weights: $("tripWeights").checked, roadwx: $("tripWx").checked, warnings: $("tripWarn").checked, sms: $("tripSms").checked,
    ...(same ? {} : {dest: d || null})});
  if (!j.ok) { $("tripErr").textContent = j.error; return; }
  document.activeElement.blur(); tripFill(); $("tripErr").innerHTML = `<span class="ok">${esc(T("Tallennettu"))}</span>`;
};
$("tripOn").onchange = async e => { const j = await tripSave({enabled: e.target.checked}); if (!j.ok) $("tripErr").textContent = j.error; tripRender(); };
function tripStateText(d) {
  if (!d || !tripCfg().enabled) return T("Pois päältä.");
  if (d.state === "nopos") return T("Odottaa sijaintia: avaa autonäkymä, ota GPS käyttöön tai lähetä sijaintisi radiolla (APRS).");
  if (d.state === "off") return T("Käynnistyy…");
  const src = d.src === "device" ? T("autonäkymän laite") : d.src === "gps" ? T("ohjelman GPS") : d.call;
  return [d.state === "moving" ? T("Liikkeellä") : T("Paikallaan – kertoo edessä olevista asioista, kun lähdet liikkeelle"), d.speed != null ? D(d.speed) + "/h" : "", src, ago(d.at),
    d.dest_km != null ? T("määränpäähän {d}", {d: D(d.dest_km)}) : ""].filter(Boolean).join(" · ");
}
function tripRender() {
  const c = tripCfg(), d = TRIP.data, on = !!c.enabled;
  $("tripSec").classList.toggle("off", !on); $("tripOnTxt").textContent = T(on ? "Päällä" : "Pois");
  const st = tripStateText(d), sh = esc(st) + ((on && d && d.notes) || []).map(n => `<div class="warn">${esc(n)}</div>`).join("");
  if ($("tripStatus").dataset.h !== sh) { $("tripStatus").innerHTML = sh; $("tripStatus").dataset.h = sh; }
  const h = !on || !d || d.state !== "moving" ? "" : `<div class="triplist">${d.ahead.length ? d.ahead.map(e => `<div class="tl${e.severe ? " sev" : ""}"><span aria-hidden="true">${TRIP_ICON[e.kind] || ""}</span><span>${esc(e.line)}</span>${e.src ? `<span class="muted">${esc(e.src)}</span>` : ""}</div>`).join("")
    : `<div class="muted">${esc(T("Edessä ei ole tiedossa mitään."))}</div>`}</div>`;
  if ($("tripView").dataset.h !== h) { $("tripView").innerHTML = h; $("tripView").dataset.h = h; }
}
async function tripLoad() {
  if (TRIP.busy) return; TRIP.busy = true; TRIP.at = Date.now();
  try { const j = await (await fetchT(TRIP_URL, 10000)).json(); if (j.ok) TRIP.data = j; } catch (e) { /* seuraavalla kerralla */ }
  TRIP.busy = false;
}
// autonäkymä: laitteen sijainti ohjelmalle, edessä olevat asiat omaan ruutuunsa ja puheena
async function carTrip(pr) {
  const c = tripCfg(), now = Date.now(), box = $("carTrip");
  if (!c.enabled) { box.hidden = true; if (TRIP.flag) { TRIP.flag.remove(); TRIP.flag = null; } return; }
  if (carGeo && now - carGeo.at < 60000 && now - TRIP.posAt > 10000) {
    TRIP.posAt = now;
    api("/api/car/pos", {lat: carGeo.lat, lon: carGeo.lon, src: "ipad", course: carGeo.heading ?? null, speed: carGeo.speed != null ? carGeo.speed * 3.6 : null});
  }
  if (now - TRIP.at > 10000) await tripLoad();
  for (const a of (S.alerts || [])) {
    if (a.service !== "trip" || TRIP.said.has(a.seq)) continue;
    TRIP.said.add(a.seq);
    if (pr.speak && now / 1000 - a.time < 120) carSay(a.short || a.title);
  }
  const d = TRIP.data; if (!d) return;
  const rows = d.state === "moving" ? d.ahead.slice(0, 3).map((e, i) => `<button type="button" class="tline${e.severe ? " sev" : ""}" data-tripi="${i}"><span class="km">${e.km != null ? esc(e.km < 0.5 ? T("Nyt") : D(e.km)) : TRIP_ICON[e.kind] || ""}</span><span>${esc(e.text)}</span></button>`).join("")
    || `<span class="muted">${esc(T("Edessä ei ole tiedossa mitään."))}</span>` : `<span class="muted">${esc(tripStateText(d))}</span>`;
  const h = `<div class="lbl">${esc(T("Matkavahti"))}${c.dest ? " · 🏁 " + esc(d.dest_km != null ? D(d.dest_km) : c.dest.label || "") : ""}</div>${rows}`;
  if (box.dataset.h !== h) { box.innerHTML = h; box.dataset.h = h; }
  box.hidden = false;
  if (carMap && !TRIP.menu) { TRIP.menu = true; carMap.on("contextmenu", tripDestMenu); }
  const k = c.dest ? c.dest.lat + "," + c.dest.lon : "";
  if (carMap && (TRIP.flag ? TRIP.flag._k : "") !== k) {
    if (TRIP.flag) TRIP.flag.remove();
    TRIP.flag = c.dest ? L.marker([c.dest.lat, c.dest.lon], {icon: L.divIcon({className: "camicon", iconSize: [26, 26], iconAnchor: [13, 13], html: "🏁"}), keyboard: false}).addTo(carMap) : null;
    if (TRIP.flag) { TRIP.flag._k = k; TRIP.flag.on("click", tripDestMenu); }
  }
}
function tripDestMenu(e) {        // pitkä painallus kartalla: määränpää (tallentuu vain ohjelmaan)
  if (!tripCfg().enabled) return;
  const set = async (dest, msg) => { const j = await tripSave({dest}); carToast(j.ok ? msg : j.error || "?"); renderCar(); };
  const it = [];
  if (e.type === "contextmenu") it.push([T("Aseta määränpääksi"), () => set({lat: e.latlng.lat, lon: e.latlng.lng}, T("Määränpää asetettu"))]);
  if (tripCfg().dest) it.push([T("Poista määränpää"), () => set(null, T("Määränpää poistettu"))]);
  if (it.length) carOpenSheet(T("Matkavahti"), it);
}
document.addEventListener("click", e => {            // autonäkymän osat ovat sivulla vasta tämän skriptin jälkeen
  const b = e.target.closest("[data-tripi]"), x = b && TRIP.data && TRIP.data.ahead[+b.dataset.tripi]; if (!x) return;
  if (carPrefs().speak) carSay(x.line);
  if (x.pos) carShowPlace({pos: x.pos, ref: x.ref, short: x.text, text: x.text});
});
setInterval(async () => { if (S && !CAR && TAB === "palvelut" && !document.hidden) { if (tripCfg().enabled && Date.now() - TRIP.at > 10000) await tripLoad(); tripRender(); } }, 2000);
